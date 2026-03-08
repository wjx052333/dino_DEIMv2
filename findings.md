# Findings: 数据持久化系统的技术调研

## 0. 配置方案

### 新建 `config.py`
```python
# 检测结果存储配置
class StorageConfig:
    # 数据库
    DATABASE_PATH = 'output/detections.db'
    DB_MODE = 'append'  # 'clean' 或 'append'

    # 图像存储
    IMAGE_ROOT_DIR = 'output/video_detections'
    JPEG_QUALITY = 60  # 可调参数（1-100）
    SAVE_MAX_CONFIDENCE_ONLY = True  # 仅保存最高信心帧

    # Web 界面
    WEB_HOST = '127.0.0.1'
    WEB_PORT = 5000

    # 批量操作
    BATCH_INSERT_SIZE = 100  # 每批插入多少条记录
```

### 命令行参数
```bash
uv run python detect_video.py -s m -t person -i data/ -o output/ --track \
    --db-mode append \
    --jpeg-quality 75
```

### 方案：两表模型（推荐）

#### Table: `tracks`（轨迹汇总）
```sql
CREATE TABLE tracks (
    track_id INTEGER PRIMARY KEY,
    video_name TEXT NOT NULL,
    class_id INTEGER NOT NULL,
    class_name TEXT NOT NULL,
    start_frame INTEGER NOT NULL,
    end_frame INTEGER NOT NULL,
    total_frames INTEGER NOT NULL,
    duration_sec REAL,           -- 基于 FPS 计算
    avg_confidence REAL,
    start_timestamp DATETIME,
    end_timestamp DATETIME,
    image_count INTEGER,
    image_dir TEXT                -- 图像存储目录
);
```

#### Table: `detections`（逐帧检测）
```sql
CREATE TABLE detections (
    detection_id INTEGER PRIMARY KEY AUTOINCREMENT,
    track_id INTEGER NOT NULL,
    video_name TEXT NOT NULL,
    frame_id INTEGER NOT NULL,
    timestamp DATETIME,
    x1 REAL, y1 REAL, x2 REAL, y2 REAL,  -- bbox 坐标
    confidence REAL,
    class_id INTEGER,
    class_name TEXT,
    image_path TEXT,              -- 裁剪图像路径
    image_size INTEGER,           -- 图像文件大小（字节）
    FOREIGN KEY(track_id) REFERENCES tracks(track_id)
);
```

### 索引策略
```sql
CREATE INDEX idx_tracks_video ON tracks(video_name);
CREATE INDEX idx_tracks_class ON tracks(class_name);
CREATE INDEX idx_detections_track ON detections(track_id);
CREATE INDEX idx_detections_timestamp ON detections(timestamp);
```

---

## 2. 文件系统结构

```
output/
├── detections.db                    # 数据库文件
├── video_detections/                # 图像存储根目录
│   ├── atrium_video/                # 按视频名
│   │   ├── track_1/
│   │   │   ├── frame_100.jpg
│   │   │   ├── frame_101.jpg
│   │   │   └── ...
│   │   ├── track_2/
│   │   │   ├── frame_50.jpg
│   │   │   └── ...
│   │   └── ...
│   ├── sherbrooke_video/
│   │   └── ...
│   └── ...
├── atrium_video_det_m.mp4
├── atrium_video_track_m.mp4
└── ...
```

---

## 3. 关键实现模块

### `db_manager.py`（~150 行）
```python
class DetectionDatabase:
    def __init__(self, db_path='output/detections.db'):
        self.conn = sqlite3.connect(db_path)
        self.init_schema()

    def init_schema(self):
        # 创建表和索引
        pass

    def insert_track(self, track_info):
        # 插入轨迹汇总
        pass

    def insert_detection(self, detection_info):
        # 插入逐帧检测
        pass

    def query_tracks(self, video_name=None, class_name=None):
        # 查询轨迹
        pass

    def query_detections(self, track_id):
        # 查询某轨迹的所有检测
        pass
```

### `image_storage.py`（~80 行）
```python
class ImageStorage:
    def __init__(self, root_dir='output/video_detections'):
        self.root_dir = root_dir

    def save_crop(self, frame, bbox, video_name, track_id, frame_id, quality=95):
        # 1. 裁剪图像
        # 2. 创建目录（如果不存在）
        # 3. 保存为 JPEG
        # 4. 返回文件路径和大小
        pass

    def get_track_images(self, video_name, track_id):
        # 返回某轨迹的所有图像路径列表
        pass
```

### `detect_video.py` 集成点
```python
# 主循环中添加：
db = DetectionDatabase()
img_storage = ImageStorage()

for frame_id, frame in enumerate(video):
    dets = model(frame)
    tracks = tracker.update(dets)

    for track in tracks:
        # 保存图像
        img_path = img_storage.save_crop(frame, track.tlbr, ...)

        # 保存数据库记录
        db.insert_detection({
            'track_id': track.track_id,
            'frame_id': frame_id,
            'timestamp': calculate_timestamp(frame_id, fps),
            'bbox': track.tlbr,
            'confidence': track.conf,
            'image_path': img_path,
            ...
        })
```

---

## 4. 时间戳计算

```python
def calculate_timestamp(frame_id, fps, start_time=None):
    """将帧 ID 转换为时间戳"""
    seconds = frame_id / fps
    if start_time:
        return start_time + timedelta(seconds=seconds)
    else:
        return f"{int(seconds//60)}:{int(seconds%60):02d}"
```

---

## 5. 轨迹时长计算

```python
def finalize_tracks(db, fps):
    """视频处理完后，更新所有轨迹的时长信息"""
    for track in db.query_all_tracks():
        duration_sec = (track.end_frame - track.start_frame) / fps
        db.update_track_duration(track.track_id, duration_sec)
```

---

## 5b. 最高信心帧选择

关键修改：在轨迹结束时，从该轨迹的所有检测中选择信心最高的帧

```python
def select_best_confidence_image(detections):
    """从轨迹的所有检测中选择信心最高的"""
    best_det = max(detections, key=lambda d: d.confidence)
    return best_det  # 只保存这一帧的图像

# 在 track lifecycle 中：
# 当 track 被删除时，调用上述函数选择最高信心帧
```

**优势**：
- 存储空间：从 2.3 GB → ~15 MB（节省 99%！）
- 仍保留最有代表性的图像
- 数据库大小不变

## 6. 查询示例

## 6b. Web 查看界面设计

### 后端：Flask API

```python
@app.route('/api/videos', methods=['GET'])
def list_videos():
    """返回所有视频及其轨迹统计"""
    return {
        'videos': [
            {
                'name': 'atrium_video.avi',
                'track_count': 523,
                'detection_count': 45420,
                'duration': '10:10'
            }
        ]
    }

@app.route('/api/tracks', methods=['GET'])
def list_tracks(video_name=None, class_name=None):
    """查询轨迹列表，支持过滤"""
    filters = {
        'video_name': video_name,
        'class_name': class_name
    }
    return db.query_tracks(**filters)

@app.route('/api/track/<int:track_id>', methods=['GET'])
def get_track_detail(track_id):
    """获取轨迹详情及其图像"""
    return {
        'track_info': {...},
        'image_path': 'video_detections/atrium_video/track_1/frame_123.jpg',
        'detections': [...]  # 该轨迹的所有检测
    }
```

### 前端：HTML/Bootstrap

- 顶部：视频选择器、类别过滤
- 主体：轨迹表格（ID、类别、时长、置信度）
- 侧边栏：选中轨迹的图像预览和详情

---

## 7. 数据库大小估算（更新）

**测试场景**：atrium_video.avi (4542 帧, 7.5 fps, 分辨率 800×600)

**新方案（仅保存最高信心帧）**：
- 轨迹总数：~500 条
- **图像总数**：500 张（每条轨迹 1 张最高信心帧）
- **单张大小**：~30 KB（JPEG 60%）
- **图像总大小**：500 × 30 KB = **~15 MB**
- **数据库大小**：~4.5 MB（元数据）
- **总存储**：**~20 MB**（节省 99%！）

| 方案 | 图像数量 | 存储大小 | 优势 |
|------|---------|--------|------|
| 全帧保存 | 45,420 | 2.3 GB | 完整轨迹 |
| **最高信心（选中）** | **500** | **~20 MB** | **极优空间，保留代表性** |
| 跳帧保存（每3帧） | 15,140 | ~750 MB | 平衡方案 |

假设平均每帧 10 个检测：
- **检测总数**：45,420 条记录
- **轨迹总数**：~500 条
- **每条检测元数据**：~100 字节
- **数据库大小**：~4.5 MB（仅元数据）
- **图像大小**：~50 KB/图 × 45,420 = 2.3 GB
- **总存储**：~2.3 GB（主要是图像）

**优化**：
- 可选跳帧存储（如每 3 帧存一张）→ 节省 2/3 空间
- 可选灰度存储 → 再节省 2/3 空间

---

---

## 8. 性能考虑

| 操作 | 耗时 | 备注 |
|------|------|------|
| 插入单条检测 | ~1-2 ms | 无索引时较慢 |
| 批量插入 1000 条 | ~50 ms | 使用 transaction |
| 查询轨迹汇总 | ~10 ms | 有索引 |
| 保存图像 | ~30 ms | 包括压缩 |

**总额外耗时**：~40-50ms/帧（可接受）

---

## 9. 实现优先级

| 优先级 | 功能 | 必要性 |
|--------|------|--------|
| 🔴 P0 | 数据库建表、CRUD | **必须** |
| 🔴 P0 | 图像裁剪和保存 | **必须** |
| 🔴 P0 | 轨迹时长计算 | **必须** |
| 🟡 P1 | 查询接口 | **应该有** |
| 🟡 P1 | 批量插入优化 | 性能考虑 |
| 🟢 P2 | 数据导出 | 后续功能 |
| 🟢 P2 | Web 查看界面 | 可视化 |

