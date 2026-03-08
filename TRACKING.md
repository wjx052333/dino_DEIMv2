# DEIMv2 多目标追踪系统

基于 DEIMv2 目标检测器的实时多目标追踪（MOT）实现。

## 快速开始

### 仅检测（基础功能）

```bash
uv run python detect_video.py -s m -t person -i data/atrium_video.avi -o output/
```

输出：`output/atrium_video_det_m.mp4`（仅有检测框）

### 检测 + 追踪（新增功能）

```bash
uv run python detect_video.py -s m -t person -i data/atrium_video.avi -o output/ --track
```

输出：`output/atrium_video_track_m.mp4`（检测框 + 轨迹 ID）

## 命令行参数

| 参数 | 说明 | 示例 |
|------|------|------|
| `-s, --size` | 模型大小 (必需) | `m`, `l`, `x` |
| `-t, --targets` | 检测类别 (可选) | `person`, `person,car` |
| `-i, --input` | 输入视频/目录 | `data/video.avi` |
| `-o, --output` | 输出目录 | `output/` |
| `--threshold` | 置信度阈值 | `0.5` |
| `--track` | 启用追踪 | `--track` |
| `--track-thresh` | 追踪置信度阈值 | `0.5` |

## 模型选择指南

| 模型 | 参数 | COCO AP | 速度 | 推荐场景 |
|------|------|--------|------|---------|
| `s` | 9.7M | 50.9 | 快 | 实时应用 |
| `m` | 18.1M | 53.0 | 中等 | **推荐** |
| `l` | 32.2M | 56.0 | 较慢 | 高精度需求 |
| `x` | 50.3M | 57.8 | 最慢 | 离线分析 |

## 追踪算法

### SimpleTracker（轻量级，已实现）
- **方法**：纯 IoU 匹配
- **速度**：1-2ms/帧
- **特点**：稳定、代码简洁
- **适用**：稀疏-中等密度、较慢运动场景

**参数设置：**
```python
SimpleTracker(
    iou_thresh=0.3,    # 最小 IoU 匹配阈值
    min_hits=3,        # 3 帧确认为有效轨迹
    max_age=30         # 丢失后保留 30 帧
)
```

### ByteTracker（完整实现，参考）
- **方法**：IoU + Kalman 滤波 + 低置信度检测恢复
- **速度**：3-5ms/帧
- **特点**：SOTA 精度，更复杂
- **见文件**：`byte_tracker.py`（可选用）

## 输出说明

### 追踪视频格式
```
帧 1: 5 个轨迹
  ID 1 (0.95) [x1, y1, x2, y2]
  ID 2 (0.92) [x1, y1, x2, y2]
  ...
帧 2: 轨迹续接 (ID 1, ID 2 可能有新位置或消失)
  ID 1 (0.94) [x1, y1, x2, y2]
  ID 3 (0.91) [x1, y1, x2, y2]  ← 新出现的轨迹
  ...
```

### 颜色编码
- 每个 track_id 分配唯一颜色（HSV 色板）
- 同一个人跨帧的 bbox 颜色相同 → 同一 track_id

## 性能指标

**测试视频：** `atrium_video.avi` (800×600, 4542 帧, 7.5 fps)

| 操作 | 时间 | 结果 |
|------|------|------|
| 纯检测 (-s m) | ~6 分钟 | 21 MB |
| 检测 + 追踪 (-s m) | ~8 分钟 | 132 MB |
| 检测速度 | ~8ms/帧 | ✓ |
| 追踪速度 | ~1-2ms/帧 | ✓ |

## 代码结构

```
detect_video.py
├── DEIMv2 模型加载
├── SimpleTracker 初始化
├── 主循环（逐帧处理）
│   ├── 前向推理（检测）
│   ├── 追踪更新（可选）
│   └── 可视化渲染
└── 输出视频保存

simple_tracker.py
├── Detection（检测对象）
├── Track（轨迹对象，自管理状态）
└── SimpleTracker（主追踪器）
```

## 常见问题

### Q: 追踪 ID 跳变很快？
A: 调整 `iou_thresh`（更高→更严格匹配）或 `min_hits`（更高→更稳定）

### Q: 人丢失后很难恢复？
A: 增加 `max_age`（目前 30 帧≈4 秒@7.5fps）或升级到 ByteTracker

### Q: 追踪框抖动厉害？
A: 提高检测置信度阈值 `--threshold`，减少误检

### Q: 如何用于实时视频流？
A: 修改 `process_video` 中的 `cv2.VideoCapture` 为实时源（如摄像头或 RTSP）

## 下一步工作

1. **ReID 集成**：保存每个 track 的特征用于长期身份识别
2. **特征匹配**：混合 IoU + 外观特征
3. **跨摄像头追踪**：多摄像头场景中的身份对齐
4. **属性检索**：基于颜色、体型等属性的离线查询

## 引用

- **DEIMv2**: Real-Time Object Detection Meets DINOv3
  - GitHub: https://github.com/Intellindust-AI-Lab/DEIMv2
  - Paper: https://arxiv.org/abs/2509.20787

- **ByteTrack**: Multi-Object Tracking by Associating Every Detection Box
  - GitHub: https://github.com/ifzhang/ByteTrack
  - Paper: https://arxiv.org/abs/2110.06864
