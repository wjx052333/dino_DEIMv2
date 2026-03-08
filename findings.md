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

## 10. Nanobot 架构调研（2026-03-08）

### Nanobot 核心架构

```
Channel (Telegram/Discord/飞书...)
  → InboundMessage → MessageBus → AgentLoop → Tools → LLM
  ← OutboundMessage ← MessageBus ← Response ← ToolCalls
```

**关键扩展点：**

| 扩展方式 | 入口 | 描述 |
|----------|------|------|
| MCP Server | `config.json → tools.mcpServers` | 独立进程，stdio/HTTP |
| 原生 Tool | `nanobot/agent/tools/` | 继承 `Tool` 基类 |
| Skill | `~/.nanobot/workspace/skills/` | `SKILL.md` 文件 |
| Heartbeat | `HEARTBEAT.md` | 定时任务触发 |
| Cron | `cron` tool | `at/every/cron` 调度 |

**现有 DEIMv2 资产（可复用）：**
- SQLite DB：`output/detections.db`（tracks + detections）
- 图像文件：`output/video_detections/{video}/{track_id}/best.jpg`
- Flask REST API：8 个端点（已运行在 :15000）

---

## 11. Nanobot 扩展方案对比

### 方案 A：MCP Server（⭐⭐⭐⭐⭐ 推荐）

**思路**：封装 DEIMv2 DB 为标准 MCP Server，nanobot 以 stdio 连接。

```
detect_video.py → SQLite DB ← MCP Server (deimv2_mcp.py)
                                      ↑
nanobot → mcp_deimv2_query_tracks / search_by_class / get_image
```

工具示例：
- `query_tracks(video_name, class_name, min_confidence)` → 返回轨迹列表
- `get_track_image(track_id, video_name)` → 返回 base64 图像
- `get_statistics()` → 统计摘要
- `search_detections(time_range, class_name)` → 时间段查询

**工作量**：中，~200 行（基于 `fastmcp` 库）

**优点**：MCP 标准协议，可接入任何 MCP 客户端；完全解耦；支持图像传输

**缺点**：需要额外的 mcp 依赖；图像 base64 编码有体积限制

---

### 方案 B：Nanobot 原生 Tool 插件（⭐⭐⭐⭐）

**思路**：继承 `Tool` 基类，直接调用 `db_manager.py`，注册到 ToolRegistry。

**工作量**：小，~150 行（但与 nanobot 源码耦合）

**优点**：最快执行路径，无额外进程

**缺点**：高耦合，不可复用

---

### 方案 C：Skill + 现有 REST API（⭐⭐⭐ 零代码）

**思路**：写一个 `SKILL.md`，教 nanobot 通过 `web_fetch` 调用 :15000 的 Flask API。

**工作量**：极小，~50 行 Markdown

**优点**：零代码，复用现有 API，最快实现

**缺点**：依赖 Flask 服务运行；图像需要 URL 访问；LLM 理解 API 可能不稳定

---

### 方案 D：事件推送（实时告警）（⭐⭐⭐）

**思路**：检测循环中满足条件时，主动推消息给 nanobot（via channel API 或 webhook）。

```python
# detect_video.py 中
if class_name == "person" and confidence > 0.9:
    requests.post(nanobot_webhook, json={"alert": "high-confidence person detected"})
```

**工作量**：小，~50 行

**优点**：真正实时推送，无需轮询

**缺点**：单向，nanobot 无法主动查询历史；需 nanobot 保持运行

---

### 方案 E：Heartbeat 定期分析（⭐⭐ 最轻量）

**思路**：用 nanobot heartbeat，每 N 分钟自动读 SQLite，生成摘要推送到聊天。

**工作量**：极小，写 `HEARTBEAT.md` + 配置

**优点**：利用现有机制，无需新代码

**缺点**：非实时（批量），无法交互查询

---

### 方案对比矩阵

| 维度 | A: MCP | B: 原生 Tool | C: Skill+API | D: 事件推送 | E: Heartbeat |
|------|:---:|:---:|:---:|:---:|:---:|
| 实现工作量 | 中 | 中 | 极小 | 小 | 极小 |
| 实时性 | 查询 | 查询 | 查询 | ✅ 实时 | 定时 |
| 交互查询 | ✅ | ✅ | ✅ | ❌ | ❌ |
| 图像传输给 LLM | ✅ base64 | ✅ | ❌ 需URL | ✅ | 有限 |
| 标准化/可复用 | ✅ MCP 标准 | ❌ | ✅ | ❌ | ❌ |
| 额外依赖 | fastmcp | 无 | Flask 服务 | 无 | 无 |
| 与 nanobot 耦合 | 无 | 高 | 无 | 低 | 无 |

**推荐组合：A + D**
- MCP Server：交互查询（"找所有出现的人"、"track 99 图像"）
- 事件推送：实时告警（检测到特定目标时主动通知）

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

