# Task Plan: 检测结果数据持久化系统

## Goal
将 DEIMv2 检测到的目标信息系统地保存到 SQLite 数据库，包括：
- **结构化元数据**：时间戳、目标类别、检测置信度、轨迹 ID、出现时长等
- **裁剪图像**：检测框内的目标小图，存储为文件
- **查询接口**：支持按轨迹 ID、时间范围、目标类别等查询

## Phases

### Phase 1: 数据库设计 & 目录结构规划（设计）
- [ ] 分析需要存储的数据字段
- [ ] 设计 SQLite Schema（tracks 表、detections 表）
- [ ] 规划文件系统结构（按日期/视频/track_id 组织图片）
- [ ] 确定数据库文件位置和备份策略

### Phase 2: 核心模块实现（编码）
- [ ] 创建 `db_manager.py`：数据库初始化、CRUD 操作
- [ ] 创建 `image_storage.py`：图像裁剪、压缩、保存
- [ ] 修改 `detect_video.py`：集成数据存储逻辑
- [ ] 实现追踪中途的时长计算（开始帧、结束帧、总帧数）

### Phase 3: 验证 & 测试（测试）
- [ ] 运行完整流程，生成数据库和图像文件
- [ ] 验证数据完整性和一致性
- [ ] 查询功能测试（按 ID、时间、类别查询）
- [ ] 性能评估（数据库大小、查询速度）

### Phase 4: 可选扩展（优化）
- [ ] 导出 CSV/JSON 报告
- [ ] Web 查看界面
- [ ] 图像缩略图生成

## Key Decisions ✅

**数据库设计选择**：
- 两个表：`tracks` (轨迹汇总) + `detections` (逐帧检测)
- 理由：查询轨迹统计时高效

**图像存储方式**：
- 按视频名 → 轨迹 ID 的层级组织
- **仅保存每个轨迹中信心最高的帧**（节省空间 ~ 95%）
- 文件名包含 confidence 以便排序

**数据库操作模式**：
- 支持**两种模式**（命令行参数选择）
  - `--db-mode clean`：每次运行清空重建（测试模式）
  - `--db-mode append`：追加到现有数据库（积累模式）

**Web 查看界面**：
- ✅ 需要实现
- 功能：列表、搜索、图像预览、轨迹详情

**JPEG 质量**：
- ✅ 配置化（可调）
- 默认值：60%
- 通过 `pyproject.toml` 配置或命令行参数指定

**查询工具**：
- CLI 工具（可选，后续）
- Web 界面为主要交互方式

---

# Task Plan: Nanobot × DEIMv2 集成扩展

## Goal
让 nanobot 能对 DEIMv2 视频检测结果进行二次利用，包括：
- **信息检索**：查询轨迹、按类别/时间/置信度搜索
- **图像访问**：获取最佳帧图像传给 LLM 分析
- **实时告警**：检测到特定目标时主动推送
- **统计分析**：生成检测摘要报告

## 方案决策（待定）

> ❓ 选择以下哪种或哪种组合方案？

| 方案 | 描述 | 工作量 | 适合场景 |
|------|------|--------|----------|
| **A: MCP Server** | fastmcp 封装 DB，nanobot 通过 stdio 连接 | 中 | 查询 + 图像 |
| **B: 原生 Tool** | 继承 Tool 基类，直接调用 db_manager | 中 | 高性能查询 |
| **C: Skill+API** | SKILL.md 教 nanobot 用 web_fetch 调 :15000 | 极小 | 零代码快速验证 |
| **D: 事件推送** | 检测循环中 HTTP POST 到 nanobot channel | 小 | 实时告警 |
| **E: Heartbeat** | HEARTBEAT.md 定时分析 | 极小 | 定期摘要 |
| **A+D 组合** | MCP 查询 + 事件推送告警 | 中 | 完整方案 |

## Phases（草案，待方案确认后细化）

### Phase N: MCP Server 实现（如选方案 A）
- [ ] 安装 `fastmcp` 依赖
- [ ] 创建 `deimv2_mcp.py`：封装 db_manager 的 5-6 个工具
- [ ] 在 nanobot `config.json` 注册 stdio MCP server
- [ ] 测试查询工具和图像返回

### Phase N+1: 事件推送（如选方案 D）
- [ ] 在 `detect_video.py` 添加告警触发逻辑
- [ ] 实现 HTTP 推送到 nanobot 消息接口
- [ ] 配置告警阈值和目标类别

### Phase N+2: Skill 文档（补充）
- [ ] 创建 `SKILL.md` 说明检测数据查询能力
- [ ] 写使用示例 prompt



- Phase 1: ✅ 完成（设计讨论）
- Phase 2: 3-4 小时（实现编码）
  - db_manager.py：数据库操作
  - image_storage.py：图像裁剪和保存
  - detect_video.py 集成：添加存储逻辑
- Phase 3: 2-3 小时（Web 界面）
  - Flask/FastAPI 后端
  - HTML 前端（列表、搜索、预览）
- Phase 4: 1-2 小时（测试验证）
- **总计**：6-9 小时

## 实现优先级

| 优先级 | 功能 | 状态 |
|--------|------|------|
| 🔴 P0 | 数据库建表、CRUD | → Phase 2 |
| 🔴 P0 | 图像裁剪（仅最高信心帧） | → Phase 2 |
| 🔴 P0 | 轨迹时长计算 | → Phase 2 |
| 🔴 P0 | DB 模式选择（clean/append） | → Phase 2 |
| 🟡 P1 | Web 查看界面 | → Phase 3 |
| 🟡 P1 | 配置化 JPEG 质量 | → Phase 2 |
| 🟢 P2 | CLI 查询工具 | 后续 |
| 🟢 P2 | 数据导出（CSV/JSON） | 后续 |

