# v0.4.1 内部试用工作台（Pi SDK 最小宿主）

> 状态：**内部试用已验收**（2026-12-27）。旧版 pi-web 仍是默认入口（`启动量化工作台.cmd` 未改）；本页只说明试用入口、边界、验收证据和回退方式。

## 1. 试用入口与运行方式

- 启动试用：双击 `启动研究工作台（试用）.cmd`，或：

```bash
python scripts/launch_workbench.py --no-browser
```

- 默认仅在本机 `127.0.0.1` 的 `30161–30170` 中选空闲端口；页面地址打印在终端。旧版 `启动量化工作台.cmd` / `scripts/launch_web.py` 不变。
- 复用现有安装环境的 `runtime/node`、`runtime/pi-web/node_modules/@earendil-works/pi-coding-agent`、`pi-agent`（`PI_CODING_AGENT_DIR`）和 `THESISFOLIO_DATA_DIR` / `THESISFOLIO_RESEARCH_DIR`。
- 开发环境没有安装包运行时，可显式传入：

```bash
python scripts/launch_workbench.py --agent-dir <pi-agent> \
  --data-dir <data> --research-dir <research> \
  --pi-sdk <.../pi-coding-agent/dist/index.js> \
  --python <python-with-pandas>
```

- 试用页面：只读本地资料/行情 + Pi 真实会话（流式回答、工具确认、停止、失败保留草稿、重试、关闭重开恢复、会话只读保护、能力面板）。数据/新闻/行情三屏和统一全局草稿属于 **v0.4.2**，本版只显示研究页。

## 2. 组件与边界

| 组件 | 路径 | 职责 |
|---|---|---|
| 本地宿主 | `workbench/server.mjs` | 仅绑定 `127.0.0.1`；固定 API 路由，无任意命令执行接口；Host/Origin/本地令牌校验；CSP；前端不接触密钥 |
| Pi SDK 适配 | `workbench/lib/pi-runtime.mjs`、`session-snapshot.mjs` | 加载现有 Pi 设置、`pi/thesisfolio` 扩展与 skills；会话创建/恢复/锁/只读；事件流与确认框；MCP 可选 |
| 研究页 | `workbench/public/` | 原型风格暗色界面；本地资料只读预览与引用；流式聊天、停止、错误/重试、工具日志默认折叠；会话切换/新建；能力抽屉 |
| 本地资料接口 | `scripts/workbench_data.py` | 只读 `research.db` / 原始快照 / 数据湖摘要与自选；`seed-demo` 只写显式临时目录 |
| 样例与验收 | `fixtures/v0.4.1/`、`workbench/acceptance.mjs` | 脱敏/模拟样例 A 周报、M0 日线、自选、旧会话；离线 mock 模型验收 |
| 启动器 | `scripts/launch_workbench.py`、`启动研究工作台（试用）.cmd` | 启动/复用试用服务，自动打开浏览器；旧入口保持默认 |

安全约束：

- 仅本机访问；非 `127.0.0.1/localhost` Host 或跨源 Origin 被拒绝；所有 `/api/*` 需要本次启动的随机令牌（页面注入 meta，前端不接触模型 API Key）。
- 本地资料只读；`seed-demo` 只写显式指定目录；样例默认不进入用户空库。
- 危险工具（`bash` / `powershell` / `write` / `edit`）触发确认框，拒绝时阻断执行。
- 同一会话有文件锁；第二个窗口/进程打开同一会话时进入只读，不写入、不改原文件；旧版缺元数据会话在 `data/workbench/compat-copies/` 副本打开；不兼容版本只读展示。

## 3. 验收证据（0.4.1-01 ～ 05）

### 0.4.1-01 旧版对照与试用路径

- 样例已保存：`fixtures/v0.4.1/sample_a/report.md`（样例 A 港口周报，模拟；发布 `2026-12-18 15:20`，首次获取 `15:20:08`）、`sample_a/metadata.json`、`market/M0_daily.json`（5 根样例日线）、`watchlist.json`、`sessions/legacy_v3.jsonl`（分支 + 历史工具结果 + 缺失图片附件）。
- v0.4.0 数据路径需要两个独立命令并人工衔接：`scripts/ui_data.py data`（约 2.25 s，返回 1 个数据集）与 `scripts/research.py query`（约 0.31 s，命中 2 条研究记录）；新工作台一次 `/api/materials` 同时返回资料、行情摘要与自选（首次冷启动约 2.13 s）。
- 普通 Pi + 文件目录的完整人工对照与“近一年豆粕日线及最近进口消息”全程操作记录，按计划在 **v0.4.9** 重跑；本版保留样例、对照口径与已知歧义（如 `M0` 主连与具体合约、中文名到代码映射由 v0.4.3 统一）。

### 0.4.1-02 单一本地宿主

- 宿主通过 Pi SDK 管理会话；继续调用现有 `scripts/workbench_data.py` / 扩展内的 `scripts/quant_api.py`、`scripts/research.py` 等 Python 入口。
- 核对并使用 `PI_CODING_AGENT_DIR`、`THESISFOLIO_DATA_DIR`、`THESISFOLIO_RESEARCH_DIR`、工作目录与 Pi SDK 版本；设置抽屉展示实际路径与版本。
- 验收已覆盖：无令牌 401、跨源 403、非法 Host 拒绝、固定 API 无任意命令路由、前端页面不含模型 Key 字段。

### 0.4.1-03 加载 Pi 真实能力

- 通过 `DefaultResourceLoader` 加载现有模型设置、`pi/thesisfolio` 扩展与 skills；确认 `/today` 等 7 个旧面板命令被标记为“依赖旧面板、暂不可用”，而工具与查询继续可用。
- 通过真实 Pi SDK 会话调用已有行情工具 `market_data_status` 和研究查询 `research_query`，两者均返回正常结果。
- 缺少可选包或 `mcp.json` 中命令不存在时只列入能力警告，其余工具仍可用；MCP 配置存在时通过 `createMcpExtension()` 加载，未配置不影响本地能力。确认框/选择框/输入框通过前端模态框实现，取消/停止会关闭等待。

### 0.4.1-04 真实对话

- 样例 A 引用发送后流式返回；回答包含 `2026-12-18 15:20`、首次获取 `15:20:08` 与 `国家粮油信息中心 / 港口周报`，并保留模型来源与消息时间。
- 第二次慢回答可停止，状态显示“已停止”，会话保留 aborted 助手记录且不再继续生成。
- 工具确认：`bash` 调用触发确认框，允许后真实执行并返回折叠日志；拒绝被阻断。
- 模型失败时保留会话与错误提示，前端恢复草稿/引用；换新请求 ID 重试成功；相同请求 ID 幂等，不重复执行已完成任务。SSE 重连不自动重发 POST。
- 未配置模型时仍读取本地资料、行情和能力列表；提问被明确拒绝，不伪造回答。

### 0.4.1-05 会话恢复与资料保护

- 关闭宿主/窗口后重新启动，自动恢复最近会话并继续追加，不重复创建会话。
- 同一会话同时打开时，第二实例只读并拒绝发送（409），显示返回旧版入口链接；原会话文件不被改动。
- 旧会话样本打开：显示分支数、历史工具结果、缺失附件占位；旧会话/缺少元数据的会话在副本打开，原文件 SHA-256 不变；不兼容 v4 会话只读展示、不迁移、不截断。
- 明确区分 Pi 对话记录（会话目录 JSONL）与研究库长期记录（`research.db` / `research/`）；两者不互相覆盖。

## 4. 自动化验收与复现

```bash
# 全部 Python 测试（含新工作台接口/安全/Node 单元测试/Pi SDK 验收）
python -m pytest tests -q

# 只跑离线验收（真实 Pi SDK + 本地 mock OpenAI 兼容模型，不耗 API）
node workbench/acceptance.mjs --report fixtures/v0.4.1/acceptance_report.json

# 只跑会话快照单元测试
node --test workbench/tests/unit.test.mjs
```

2026-12-27 结果：

- `python -m pytest tests -q`：**52 passed**（原有 47 + 新工作台 5 项）。
- `node workbench/acceptance.mjs`：**36/36 checks passed**，报告见 `fixtures/v0.4.1/acceptance_report.json`。
- 真实模型冒烟（本机已有 DeepSeek 配置，复制到临时目录，用样例 A 提问）：回答与原件一致（2026-12-18 15:20、首次获取 15:20:08、来源国家粮油信息中心 / 港口周报）；临时目录已删除，不随仓库保存任何 Key。该冒烟不进入离线自动测试，避免网络与费用依赖。

## 5. 兼容性清单与失败样例

| 场景 | 当前行为 |
|---|---|
| Pi SDK 1.10.0 / 会话 v3 | 正常加载、恢复、继续 |
| 旧会话 v3 缺少思考级别元数据 | 在 `data/workbench/compat-copies/` 副本打开，原文件不变 |
| 旧会话 v2 | 在副本打开，原文件不变 |
| 会话 v4 或损坏文件 | 只读展示/明确错误，不迁移、不截断 |
| 同一会话第二个写入者 | 只读展示，拒绝发送，提供旧版入口 |
| 未配置模型 / 断网 | 本地资料与行情仍可读；提问明确失败并保留草稿 |
| 模型返回 500/超时 | 错误提示，不产生已完成结论；可重试 |
| `bash` 等危险工具 | 必须人工确认；拒绝则阻断 |
| MCP 命令缺失 / 可选包缺失 | 能力抽屉说明受影响项，其余工具仍可用 |
| SSE 断线重连 | 按事件序号补齐/刷新状态，不自动重发写入请求 |

## 6. 回退与移除

- 旧版默认入口未改；停止试用宿主后会回到原 v0.4.0 pi-web 工作流。
- 移除试用入口：删除 `启动研究工作台（试用）.cmd`、`workbench/`、`scripts/launch_workbench.py`、`scripts/workbench_data.py`、`fixtures/v0.4.1/` 即可（不影响旧版代码与数据）；`data/workbench/` 只包含试用会话锁/兼容副本，可按需保留或删除。
- 本版没有迁移或重写任何现有 Pi 会话/研究库；没有发布安装包，也没有切换默认桌面入口。
