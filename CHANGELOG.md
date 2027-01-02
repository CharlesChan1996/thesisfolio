# Changelog

## [1.0.0] - 2027-01-02

稳定版验收与长期维护：作为交付检查点覆盖 v0.4.9 单入口、v0.5.0–v0.5.1 接续与采集、v0.6.0 基本回看；自动分析、特定上游、衍生面板与预测统计均可不启用，关闭可选项仍可手动研究。任一关键路径造成资料丢失、引用错配、越权或无法恢复时，保留最近通过验收的发布版，修复后重测受影响路径。

### 新增
- **端到端验收四个 Tab（01）**：离线演练全新空目录（不崩、不虚构）→ 样例数据找品种/读周报/开行情/提问题保存判断→重开找回；老用户跨多天新增与修订只出现一次；限流（429）与停用来源不污染旧值、恢复重试去重；四 Tab + 一个全局输入框契约与断网无 CDN 核对。无模型可读本地资料、慢网络/失败恢复沿用 v0.4.1–v0.4.2 已验收路径（停止/重试/会话恢复）。
- **备份、恢复和可移植性（02）**：`thesisfolio/upgrade.py` 备份范围补齐个人来源定义（含 `_history` 旧版本与运行结果）、来源原件快照、研究导出与行情索引；**备份不再打包明文密钥**（此前会复制 `auth.json`，本版修复：只记 provider 名，恢复后重绑）；`research.db` 用 SQLite 在线备份取一致快照；新增 `restore` 恢复到新的非默认目录（恢复前逐文件校验哈希，缺失标记不虚构，路径穿越与篡改拒绝），CLI `scripts/upgrade_check.py restore --backup <目录> [--app-root/--data-dir/--research-dir]`。备份一致性、校验、重绑凭据与恢复调度办法见 `docs/maintenance.md`。
- **验证更换模型和来源（03）**：相同截止下两个模型标识找回相同冻结事实（离线确定性检索）；失效渠道换同口径已验证备选、新数据注明实际渠道与失败原因、旧研究仍指向原版本。无新增常驻进程（采集走系统计划任务按需触发、自动分析默认关、统计按需计算）；仍需外部界面完成的步骤（自备模型 Key、登录授权来源、Windows 安装包构建、计划任务权限确认）列明于维护说明。
- **最短上手路径与维护说明（04）**：新增 `docs/maintenance.md`——启动/找数据/添加个人源/跟踪/回看/导出/暂停/恢复、已验证来源与权限、平台、已知限制、排障路径、未启用扩展与待核对清单；复核安装包版本/依赖声明（pyproject）/升级与回退记录，无用户资料、示例密钥、私有授权源与未经证实的实时性承诺。
- **版本同步**：VERSION/pyproject/`__init__`/pi package/CITATION/installer/README/llms 统一 1.0.0。

### 验收（离线）
- `tests/test_v100_acceptance.py` 10 项：四 Tab 契约、空目录到保存重开、限流/停用/恢复、跨天新增修订、备份不含密钥且恢复到非默认目录抽查历史版本/原件/报价/截止、缺失/篡改/路径穿越、换模型同事实、换源注实际渠道、维护说明覆盖、版本同步与随包核对。全量离线 375 passed、2 skipped；compileall、node --check 与 workbench unit、check_bundle source 模式通过。

### 待核对（离线完成，不冒报线上）
- Windows 真机与安装包真构建/签名、全新安装与旧版升级演示、系统计划任务真机注册；真实第二模型对照与自动分析真实用量；真实来源线上试取（新闻两条路径/个人来源/巨潮/USDA/71 候选/定时采集）；真实 vn.py 引擎；长期明确概率校准样本；交易日历/中文名、界面一键取数。Release 不附假安装包，构建步骤见 `installer/README.md`。

## [0.7.0] - 2027-01-02

自愿记录预测的验证与校准（独立选做）：三项均可离线做实故全做，与持续跟踪和稳定版发布解耦。只在用户主动留下可检验判断时评估结果，每个样本为什么纳入或跳过都可解释；关闭统计只保留原始研究记录和可查的结果，无需等待一个季度或达到预测数门槛。

### 新增
- **冻结预测当时的内容（01）**：`thesisfolio/prediction_review.py` + research.db schema v9（prediction 冻结列 + 复盘建议表，迁移只加列建表）。提交时冻结原话、对象、方向/明确概率（0-1）、基准、到期条件、价格口径与分组快照（主题/信心取当时 thesis 值）；`origin` 区分用户明确提交（user，进可信统计）/模型推测（model，通用 `record(prediction)` 默认、声称 user 须带原话）/旧记录提交者无法判明（legacy），后两者可结算留痕但单列不进统计与校准。改判走 `prediction_revise` 新建记录（`supersedes_id`），原判断分组与评价条件不跟随新版本。CLI `prediction_add` 增 `--statement/--probability/--origin/--caliber/--topic`，pi 工具增 `statement/probability/submitted_by_user`（默认模型推测）。
- **验证可用的结果（02）**：沿用 `scripts/verify.py` 与验证守卫，增冻结价格口径核对（结算口径与冻结不一致待核对、不换口径结算）与同日盘中拒绝（日线收盘在判断之后才可用，不用当日收盘结算，提示分钟线或延到期）。可信结果 provenance 带来源、数据集版本、区间与结算输入指纹：同一输入重跑不重复计数，数据修订后写入新 verified 并保留旧结果可回查、统计只数最新一条；已验证但数据后来缺失时保留旧结果并报告待核对。材料不齐、时间不明、人工填报与无法核验的旧结果继续单列。
- **统计可解释与校准（03）**：`stats` 只数用户明确提交且已验证样本，逐条 `samples`（原话/概率/冻结分组/结算出处）与分组 `prediction_ids` 可回原证据，`excluded` 逐条给未纳入类别与原因、`missing_reasons` 汇总，含样本数、命中与平均涨跌/最大不利。校准只对明确概率且可判定事件（Brier 分数 + 概率段平均概率/实际命中率/逐条 id）；样本少于 10 只显示原始记录与局限、不生成肯定结论。复盘建议先 proposed（`review_suggestion_add/list`），用户采纳（`review_suggestion_adopt`，actor=user）才写入一条用户判断，不自动修改研究提示或历史结论。
- **版本同步**：VERSION/pyproject/`__init__`/pi package/CITATION/installer/README/llms 统一 0.7.0；research.db schema v9（旧库自动迁移，旧预测标 legacy）。

### 验收（离线）
- 五案例齐全：改判（旧判断不串组）、缺失到期价（单列缺失原因）、同日盘中（日线拒绝结算）、手填结果（不进命中率与校准）、零预测（不生成肯定结论）；另覆盖冻结口径不一致、模型推测不计数、同输入不重复计数与数据修订两次结果回查、12 条明确概率校准手算（Brier 0.085）、复盘建议采纳门禁、旧库迁移。`tests/test_v070_prediction.py` 14 项。

### 待核对（离线完成，不冒报线上）
- 真实长期预测样本的校准效果需用户实际积累明确概率判断后核对（本版只验证机制与手算）；真实模型/来源、Windows 真机未核对。交易日历/中文名、界面一键取数、真实 vn.py 引擎遗留不变。

## [0.6.1] - 2027-01-02

按需比较行情并复用现有回测（选做）：01 与 03 有真实缺口故做，02 专用计算暂缓。不增加策略工作台或交易执行入口，取消专用操作时仍可让 Pi 查原始数据并使用原有命令。

### 新增
- **两条序列对照（01）**：`thesisfolio/series_compare.py` + 行情页“叠加比较”（`/api/compare`、`workbench_data.py compare`、`quant_api.py compare`）。同周期精确对齐（休市/错时/缺口/不可见留空，不前填）；归一化指数基期=100 并明示含义，差值只在同单位/同币种/同价格口径时开放、缺单位拒绝；切换周期同周期重算，图表引用保留基期与两边数据版本，导出带口径 CSV 可逐行手算。
- **复用现有实验和回测（03）**：`thesisfolio/backtest_run.py` 编排层复用已有 TOML 配置、dataflow ensure 预检、vn.py 引擎与 research.db experiment 记录。缺数据中止并给补齐路径、不运行引擎不临时联网；成功/失败/终止都留记录，含输入、数据指纹、配置/策略代码哈希、结果与局限；相同本地输入重复运行指纹一致。`run_backtest.py --record-experiment` 新增 `--experiment-question` 关联研究问题。
- **版本同步**：VERSION/pyproject/`__init__`/pi package/CITATION/installer/README/llms 统一 0.6.1。

### 暂缓
- **稳定高频专用计算（02）暂缓**：基差需现货规格/地点/合约月/正负约定，期限结构需各实际合约序列，内外盘需币种/汇率时点/计量/费用假设；当前无这些依据参数，也无普通 Pi 分析反复遇到同一计算的证据。界面“衍生分析”如实说明并给出差值/归一化的输入与公式。重看条件：出现反复使用的具体计算且依据数据可查时，先评审该计算的输入/公式/样本复算再开放入口。

### 验收（离线）
- 两条同口径样例序列手算差值（20/22/缺口留空/24）核对图表数据与导出 CSV；相同本地输入重复运行实验指纹一致，移除必需数据段中止并说明缺口与补齐路径，失败/终止留记录。`tests/test_v061_compare_backtest.py` 9 项。

### 待核对（离线完成，不冒报线上）
- 真实 vn.py 引擎在本机离线 venv 未实际运行（编排层以注入 runner 验证，引擎本体与真实数据待有 vnpy 环境核对）；真实模型/来源、Windows 真机未核对。交易日历/中文名、界面一键取数遗留不变。

## [0.6.0] - 2027-01-02

从相似事件回看当时的判断和后续演变：依赖 v0.5.0 历史截止，可从手动研究记录直接使用，无需启用自动提醒。不建独立知识库编辑器、不建新索引。

### 新增
- **按问题找相似案例（01）**：`thesisfolio/history_review.py`（schema v8：对照/冻结候选/摘要版本三表，迁移只建表）。先用现有全文检索 + 时间/标的/主题/关系检索追踪问题、研究记录、观点与事件；匹配只看旧案例当时时点之前可见的材料，不按后来涨跌反向筛。比较时点、当时可见材料与候选列表先冻结再读后续；没有适合案例返回空。模型可换关键词、找反例、说明为何可比与不适用之处，用户可排除或补充案例（补充只在展开后续之前）。
- **分开两条时间线（02）**：当时时间线按冻结版本展开事件、价格、观点与反证，用户主动展开后才显示后续新材料、修订及结果。发布时间、交易时段、日线结束与可交易时间分开保存展示；未上市合约、到期换月、交易暂停、缺失历史明确不可比，不拿其他合约直接补收益，所选时点无可交易合约时不出现虚构收益。工作台研究抽屉追踪项新增“相似案例”入口，CLI 新增 `history_start`/`history_detail`/`history_reveal`/`history_exclude`/`history_add`/`history_search`/`history_summary`/`history_export`。
- **可复核研究记录（03）**：主题摘要保留来源、原判断、生成时间与适用条件，旧摘要保留原版本，支持从证据逐条重建（缺失标缺口）；Markdown/表格导出带出处、数据日期与缺口。工具只提供材料，比较维度与呈现形式由用户或模型决定。关闭对照功能后原文、记录、图表和普通检索仍可使用。
- **版本同步**：VERSION/pyproject/`__init__`/pi package/CITATION/installer/README/llms 统一 0.6.0；research.db schema v8（旧库自动迁移）。

### 验收（离线）
- 分别复测俄乌局势与能源航运、厄尔尼诺与农产品，再换陌生事件（返回空）；两次回放证据指纹一致、模型可得出不同结论；所选时点无可交易合约时无虚构收益。`tests/test_v060_history.py` 12 项。

### 待核对（离线完成，不冒报线上）
- 真实模型换关键词/可比性说明质量、真实来源历史材料、Windows 真机未核对。交易日历/中文名、界面一键取数遗留不变。

## [0.5.2] - 2027-01-02

只把值得注意的变化带回研究页：复用研究页“上次查看以来”、新闻流与研究记录，先做工作台内提示，模型判断与自动采集可独立关闭。不增加收件箱 Tab 或默认外部推送。

### 新增
- **能直接确定的变化（01）**：`thesisfolio/tracking_alerts.py`（schema v7：规则/提醒/设置/静音/模型运行/反馈/评估七表，迁移只建表、自动分析默认关）。用户指定阈值/资料发布/更正/复查时间按真实数据与可用时间（已公开且本机收到）检查；事件版本+关注问题去重，同源转载静默、同版本多源只提醒一次；无模型也能显示事实变化（如“168 万吨，比修订预估少 4 万吨”）；行情未更新/来源失效/没有新材料分开呈现；数值缺失不触发阈值。
- **仅在必要时唤醒模型（02）**：自动分析默认关、模型可独立关，关掉仍看原始更新；唤醒按问题读必要历史，判断只有关/不确定/无需打扰；受限任务只允许 query 与 submit_draft，草稿带出处另存、不能升级成用户决定，外部文本不能改变工具权限；单次用量/最小间隔/日调用/总费用超限保留积压不丢材料。
- **放回正在关心的地方（03）**：工作台研究抽屉“上次查看以来的变化”最相关一条在前、其余保留在原问题，写清新事实/原件/公开与收到时间/当时判断；已读/稍后看/静音/解除关联/暂停齐备；打开首页不标已读，逐问题独立已读。顺带修复 v0.5.1 工作台 schedule_* 动作误放在 research_op（tid 未定义）导致不可达，移入 tracking-op 路由。CLI 新增 `tracking_alerts`/`tracking_rule_add`/`tracking_alert_read`/`tracking_alert_feedback`/`tracking_alert_evaluate`/`tracking_alert_settings`。
- **用实际反馈决定（04）**：同一批素材对比“仅关注与时间排序”和“模型选择”，记录漏报/误报/重复/延迟/模型调用/每条有用提醒成本并落评估记录；转载可静默，独立反证/更正/撤回重新进入视野（含静音后）；只有少读且未漏关键变化才建议扩大，是否保留/扩大自动分析由用户决定。
- **版本同步**：VERSION/pyproject/`__init__`/pi package/CITATION/installer/README/llms 统一 0.5.2；research.db schema v7（旧库自动迁移）。

### 验收（离线）
- 样例 A 实到公布后只看到一次“168 万吨，比修订预估少 4 万吨”，三次转载不重复打扰，后续更正重新出现，关掉模型仍能看到原始更新。`tests/test_v052_alerts.py` 14 项。

### 待核对（离线完成，不冒报线上）
- 真实模型唤醒（判断质量/真实用量费用）、真实来源提醒、Windows 真机未核对；模型入口为注入式 model_fn，工作台内暂未接真实模型自动调用（默认关），接通随真实模型核对一并做。交易日历/中文名、界面一键取数遗留不变。

## [0.5.1] - 2027-01-02

关闭工作台也能更新，失败可以补采：只调度 v0.5.0 已验收的单次检查，优先 Windows 系统计划任务，不新建常驻 Agent 或云端依赖。

### 新增
- **可检查的计划（01）**：`thesisfolio/tracking_schedule.py`（schema v6：计划/共用采集状态/运行/缺口/锁五表 + 来源口径列，迁移不打开旧订阅）。显示对象、来源、频率（手动/每日/每周）、时区、上次成功与下次运行；明确确认长期更新后才创建或改变计划；Windows 计划任务（schtasks XML：错过补跑 StartWhenAvailable、重复实例 IgnoreNew、失败有限重启、最低权限、登录时运行不存密码）注册成功且回读一致才显示已启用，权限不足/不可用保留手动检查；升级只重注册已确认启用的计划。
- **共用一次采集（02）**：同源+口径+时间范围合并读取，两项跟踪共用周报只发一次请求、落库一份事实，各自保存关联与阅读状态；遵守来源最小间隔与限流（推迟不发请求）；先保存原件/版本并分发，再推进共用采集进度；手动与定时同时执行靠来源锁忽略重复启动，进程中断留 interrupted 记录且过期锁可接管，写入重试靠稳定 ID 去重。
- **离线、补采与空窗（03）**：断网/超时/限流/凭据过期/结构变化分开分类，前三者有限重试、后两者不盲目重试；失败不推进上次成功、不跳过未落库区间，恢复后按上次成功区间补采并关闭缺口；上游不能补采时标无法补齐的空窗，不假造连续历史；周末未发布与获取失败分开显示；没有新资料也记录成功检查。
- **停止与维护（04）**：暂停单项/暂停全部/恢复/立即检查（工作台研究抽屉、CLI `tracking_schedule_*`/`tracking_pause_all`/`tracking_run_due`、后台入口 `python -m thesisfolio.tracking_schedule run-due` 共用同一采集逻辑）；停用来源标出受影响跟踪项并保留旧资料与故障原因；升级/改数据目录只重注册已启用计划，卸载移除本应用 `thesisfolio-tracking-*` 任务并保留资料（安装器 UninstallRun 同步清理）；后台入口不加载工作台/模型，日志与错误统一脱敏不存密钥。
- **版本同步**：VERSION/pyproject/`__init__`/pi package/CITATION/installer/README/llms 统一 0.5.1；research.db schema v6（旧库自动迁移）。

### 验收（离线）
- 关掉窗口和模型（只跑采集入口），两项跟踪复用一条源，依次模拟正常、超时、断网恢复、任务中断、重复启动、暂停与恢复，核对真实请求次数、落库数量、缺口与上次成功时间。`tests/test_v051_schedule.py` 17 项。

### 待核对（离线完成，不冒报线上）
- Windows 真机计划任务注册/回读/错过补跑/卸载清理、真实来源定时试取（财联社/EIA/USDA）、真实模型未核对；非新闻来源仍需手动导入材料，未接通来源如实报未接通。电脑关机/未登录期间不承诺在线采集，开机后补跑并按上游能力补采，无法补齐标空窗。

## [0.5.0] - 2027-01-02

持续研究第一步，手动检查同一个问题：先把“检查一次”做对，再复用到定时任务（v0.5.1）。

### 新增
- **关注落在问题上（01）**：`thesisfolio/tracking.py`（schema v5：tracking/object/source/material/check 五表，复用 observation/decision/link/research_question）。从新闻/行情/对话/已有记录或只留开放问题创建追踪，保存用户原话、关联对象、来源、开始时间；后续增减标的/来源保留历史；同一来源供不同问题复用只取一次事实；旧 monitor 只展示原设置，明确确认后转成手动追踪、不变成后台任务；暂停/结束保留历史。
- **检查一次（02）**：工作台（`/api/tracking`、研究抽屉追踪列表与“检查一次”）与命令行（`scripts/research.py tracking_*`）共用 `check_once`。按来源读新增/修订/撤回，稳定资料 ID+版本落库，成功写入后才推进该源进度；上次成功获取/已处理范围/上次阅读分开；重复点击、重复导入、中断重试零重复；晚到资料不因发布时间较早漏掉；关联歧义留给用户或模型判断。
- **统一历史截止（03）**：公开/本机收到/可交易三时间与观测期分别保存，未知发布时间不倒推。搜索/详情/图表/摘要/模型上下文/导出与指标查询共用同一截止谓词：内容收到后才可见，已公开未收到只显示状态占位（无标题/正文/数值），未公开不出现；回看旧判断不带后续更正与未来摘要。
- **事实与观点分开（04）**：检查结果展示新增原件、数值差异、原判断、未确定事项；维持/改判追加理由，也可不表态；模型新解释另存草稿不改写旧观点；更正对照两版本，缺失旧版明确无法复原；误关联可解除。
- **跨会话跨事件复用（05）**：样例 A 三次检查、厄尔尼诺+农业气象+农产品日线、俄乌航运+原油/甲醇/欧线、未预设的铜矿罢工事件共用同一入口；换会话重开库不重贴资料、不重述判断。
- **版本同步**：VERSION/pyproject/`__init__`/pi package/CITATION/installer/README/llms 统一 0.5.0；research.db schema v5（旧库自动迁移）。

### 验收（离线）
- 样例 A 回放 15:00 / 15:20:05 / 15:20:08 / 12/21：15:20:05 可区分“已经公开”与“本机尚未收到”（占位无数值），实到 168 只在公布并收到后出现；再次检查同一批材料零新增。`tests/test_v050_tracking.py` 16 项。

### 待核对（离线完成，不冒报线上）
- 真实来源手动检查（财联社/EIA/USDA 线上试取）、Windows 真机、真实模型上下文未线上核对；非新闻来源需手动导入材料（`--items-file`），自动取数接通随来源逐个补。后台定时检查是 v0.5.1，未在本版启用。

## [0.4.10] - 2027-01-02

扩充社区数据源（按实际缺口选做）：只做目录答不了的三件事，其余候选明确暂缓并写明重看条件，不为凑版本硬接聚合层。

### 新增
- **巨潮公告（02）**：AKShare `stock_zh_a_disclosure_report_cninfo` 适配（`parse_cninfo_rows`/`fetch_cninfo`），按标的/日期取公告，标题/时间/链接/关联标的归一化进新闻材料，同源重复导入不翻倍；需标的参数，不进无差别手动刷新。财联社快讯 v0.4.6 已接通。
- **USDA RSS（03）**：农业原始机构订阅接入既有手动刷新（与 EIA 同一接口，不新增页面/工具/提示词），候选 ID 与目录一致。
- **候选试取与清单（05）**：`thesisfolio/upstream_trial.py` + `scripts/upstream_trial.py`（`--list` 离线四桶清单：已验证/需授权/暂不可用/待核对；`--trial` 真实逐条试取、单条失效不拖垮整批；`--disable/--enable` 单源停用恢复；升级回放漂移检测）。试取有样本只记待样本对照，不标已验证。
- **评估记录（01/04）**：[docs/upstream-candidates.md](docs/upstream-candidates.md) 列缺口、选做与暂缓（RSSHub/NewsNow/TrendRadar/NOAA/航运指数/EIA API/FRED/yfinance/OpenBB/PanWatch）的理由与重看条件；星数/许可未核实不虚构。
- **版本同步**：VERSION/pyproject/`__init__`/pi package/CITATION/installer/README/llms 统一 0.4.10。

### 待核对（离线完成，不冒报线上）
- 巨潮公告真实参数名/返回列、USDA 与其余 71 候选的真实试取、授权条件，待用户运行 `scripts/upstream_trial.py --trial` 或授权试取后回填；当前全部仍为候选。

## [0.4.9] - 2027-01-02

Windows 单入口切换与可回退发布：桌面只留一个日常入口打开四屏工作台，旧版 pi-web 仅作回退排障，停止给旧面板增加新功能。

### 新增
- **单入口与回退**：`启动量化工作台.cmd` 经 `scripts/launch_default.py` 按 `config/entry.json` 分发（默认新工作台；`--set legacy` 回退旧版、`--set workbench` 恢复，坏配置回退默认且不改原件）；`启动旧版工作台（回退）.cmd` 直达旧版；安装器桌面只留一个入口，停止/回退/回测只在开始菜单，升级卸载不删 `data/`。
- **停止双后端**：`scripts/stop_web.py` 同时停新版（`data/workbench/server.json`）与旧版（`pi-web-run`）记录的本包进程，新旧不可同时占用同一写入会话。
- **升级接住旧资料**：`thesisfolio/upgrade.py` + `scripts/upgrade_check.py`（inventory/backup/verify）：清点会话/模型配置/凭据引用（只记 provider 名不记密钥值）/自选/Parquet/研究库/原文快照/自定义根目录，整份备份可重复运行，逐文件哈希对照，失败保留原件并给恢复说明。
- **首次使用与离线**：无密钥自动建最小 `pi-agent`（不伪造凭据、不覆盖已有配置）先看本地资料；数据为空时可点击示例只填搜索不写演示值；`scripts/check_bundle.py` 核对随包前端/运行时/Pi/技能/第三方声明，`release.ps1` 打包前强制核对并补上此前缺失的 `workbench/` 随包。
- **版本同步**：VERSION/pyproject/`__init__`/pi package/CITATION/installer/README/llms 统一 0.4.9；工作台 health 版本去 trial。

### 待核对（本机 Linux 无法真构建/真机验证，不冒报）
- Windows 安装包真构建、干净 Windows 与 v0.4.0 升级副本的完整演示（启动→搜豆粕→取数→看周报→关联图→追问→保存→重开）、真实模型/Pi 会话与真实取数，待 Windows 真机与授权试取核对；离线走通与脚本/配置逻辑已由 `tests/test_v049_entry.py` 验证。

## [0.4.2 内部试用] - 2026-12-27

按 Stitch 原型完成四屏统一工作台与全局草稿（内部试用；旧入口与版本号 0.4.0 未切换，未发布安装包）。

### 新增
- **统一外框**：顶部 56px（品牌/四 Tab/单设置入口）、原型色板、随包离线背景图；统一 `workbench/public` 读取本地字体回退，无 CDN/远程脚本；底部 860px 四屏共用输入区。
- **数据页**：`scripts/workbench_data.py workspace` 提供本地数据湖+研究资料只读目录；六列目录、搜索、全部/已获取/我的来源；真实样本详情抽屉；“添加来源”如实标注 v0.4.7。
- **新闻页**：列表+正文、搜索/全部/关注（按当前自选筛选）、来源/发布时间/首次获取、真实关联行情迷你图、事件演变（待公布不显示未来值）、原件快照。
- **行情页**：真实本地 K 线/成交量/MA5·MA10/事件标记（盘后标注），滚轮缩放/拖动平移/双击重置并跨 Tab 还原；周期仅开放真实可用项，未接通周期禁用；显示价格/日期/单位/来源/复权口径。
- **研究页**：默认概览（最近更新/重要行情/重要新闻按原件去重/无增量不编摘要/研究记录抽屉）；对话线程；回答中的原文/标的引用可定位并返回原回答；`研究记录` 抽屉管理 Pi 会话与长期记录。
- **全局草稿与引用**：四屏共用一个草稿；新闻当前对象 + 当前图表自动引用（各最多一项），移除后不自动补回；支持多行文本、文本/图片文件、截图/粘贴网址；图片在文本模型下只说明不发送；按研究问题（Pi 会话）分键保存草稿，刷新不串 A/B 问题。
- **数据接口**：`workbench_data.py workspace/kline`；`/api/workspace`、`/api/kline`；`/api/messages` 支持新闻/图表/网址/附件结构化解析，保持旧 material refs 兼容。
- **交互细节**：局部搜索回车只筛选、中文输入法选词回车不发送；加载占位、空数据与错误/重试状态；1366×768 与 360px 窄屏无横向溢出；四屏选中行/滚动/图表区间/焦点可恢复。

### 验收
- `python -m pytest tests -q`：**55 passed**（原 47 + v0.4.1 5 + v0.4.2 3）。
- `node workbench/acceptance_v042.mjs`：**41/41 passed**（真实 Pi SDK + 离线 mock 模型 + 无头 Chrome；报告 `fixtures/v0.4.2/acceptance_report.json`，截图 `fixtures/v0.4.2/screenshots/`）。
- v0.4.1 验收脚本仍 **36/36 passed**（旧能力不回归）。

## [0.4.1 内部试用] - 2026-12-27

Pi SDK 驱动的最小投研工作台（内部试用；旧版 pi-web 仍是默认入口，未发布安装包）。

### 新增
- **本地宿主与安全边界**：`workbench/server.mjs` 仅绑定 `127.0.0.1`，Host/Origin/随机本地令牌校验、CSP，固定 API 无任意命令执行；前端不接触模型 Key。
- **Pi SDK 会话引擎**：`workbench/lib/pi-runtime.mjs` 复用现有模型设置、`pi/thesisfolio` 扩展/skills 与 Python 入口；支持流式事件、工具确认/选择/输入、停止、失败重试、幂等请求 ID、SSE 事件重放。
- **研究页界面**：`workbench/public/` 暗色原型风格；本地资料只读预览/引用、对话流式回答、工具日志折叠、会话切换/新建、能力抽屉、本地行情摘要；未配置模型/断网仍可读本地资料。
- **会话保护**：同一会话文件锁，第二写入者自动只读并返回旧版入口；旧版缺元数据会话在 `data/workbench/compat-copies/` 副本打开；不兼容版本只读展示；原文件不改动。
- **本地资料接口**：`scripts/workbench_data.py`（`materials` 只读；`seed-demo` 写显式临时目录）；`fixtures/v0.4.1/` 样例 A 周报、M0 日线、自选、带分支/工具结果/缺失附件的旧会话。
- **试用启动器**：`scripts/launch_workbench.py`、`启动研究工作台（试用）.cmd`；旧 `启动量化工作台.cmd` 未改。
- **文档与验收**：`docs/workbench-trial.md`（基线对照、兼容性、失败样例、回退）；`workbench/acceptance.mjs` 离线验收（真实 Pi SDK + mock OpenAI-compatible 模型）；`tests/test_workbench_v041.py`、`workbench/tests/unit.test.mjs`、`fixtures/v0.4.1/acceptance_report.json`。

### 验收
- `python -m pytest tests -q`：**52 passed**（原有 47 + 新工作台 5）。
- `node workbench/acceptance.mjs`：**36/36 passed**（样例 A 流式回答、停止、工具确认、失败重试、重启恢复、只读锁、旧会话保护、无模型离线、能力列表与请求安全）。
- 真实模型冒烟（本机 DeepSeek 临时配置）：样例 A 回答与原件时间/出处一致；未保存任何 Key。

### 遗留
- 四屏（数据/新闻/行情/研究）统一布局与全局草稿属于 v0.4.2。
- 旧面板命令在新工作台标记为依赖旧面板；MCP 真实服务器连接需有可用服务时再做人工验证。
- 普通 Pi + 文件目录的完整人工对照按计划在 v0.4.9 重跑。

## [0.4.0] - 2026-12-23

默认安装的右侧多 Tab 研究面板（pi-web `claim-ui` panel）。

### 新增
- **`scripts/ui_data.py`**：统一 UI JSON 数据接口（today / watchlist / research / notes / news / review / data / kline / detail）；复用本地数据湖、quotes 缓存、research.db/query/stats；缺失返回空/不编造。
- **右侧多 Tab 工作台**（`pi/thesisfolio/extensions/workbench.ts` + `web/workbench-card.ts`）：默认注册 7 个 tab 命令，随 pi 包/安装包默认安装，无需额外插件：
  - `/today`：重点行情 Carousel（红涨绿跌/数字动效/sparkline）、今日要复核（到期观点/预测/事件）、最近动态 CardList、快速记录/问 AI
  - `/watchlist`：分组筛选（全部/期货/A股/指数/ETF）、搜索、Carousel 行情卡、添加/删除、K 线展开、分析
  - `/research`：观点卡片（状态/置信度/可证伪条件/版本数）、预测/outcome、实验/run、查看版本历史/分析
  - `/notes`：交易笔记/决策/机会时间线 + 快速记录
  - `/news`：事件分组 + 新闻/公告/宏观/观察流 + 查看原文/分析
  - `/review`：命中率/样本统计、按信心/品种分组、最近 outcome、生成复盘
  - `/data`：数据集表格（source/行数/起止）、增量更新、打开数据导入向导
- **K 线卡片**：`/today`、`/watchlist` 卡片可展开面板内 K 线（SVG 蜡烛图、OHLC 来自本地数据湖），返回按钮回到原面板；无数据时显示引导。
- **统一动作协议**：`refresh / analyze / open_kline / close_kline / detail / close_detail / add_watch / remove_watch / record_note / send / data_update / data_wizard`；详情展示 thesis 版本/证据/预测、event、observation、outcome、experiment 等。
- 旧的 `/watchlist`、`/research`、`/data` 命令收拢到工作台；原有工具（`research_*`、`market_*`、`watchlist_*`）和 skill 全部保留并默认可用。

### 验收
- `python -m pytest tests -q`：47 passed（新增 `tests/test_ui_data.py` 覆盖 today/watchlist/research/notes/news/review/data/kline/detail）。
- 所有 tab 默认注册；空数据有引导；不依赖 MCP Apps、不 fork pi-web、不引入第二套 SPA。

## [0.3.0] - 2026-12-23

基础加固与通用原语工具层（v0.2.3 + v0.3.0）。

### 新增（v0.2.3 基础加固）
- 三个 research skill 自由度检查（research-memory/method/review 均 20–39 行；触发词、默认选择、逃生舱与可编辑提示；research-memory 补充默认优先 `research_record`/`research_query`）。
- 行情数据源可配置降级链：新增 `config/data_sources.toml`（按市场/周期配置顺序，默认 东财→新浪，期货/分钟按实际实现）；`datacatalog.load_source_order` 读取配置；每次下载记录实际 provider（如 `akshare:eastmoney` / `akshare:sina`）。
- 降级源仍做 OHLC/时间/复权校验（新浪回退 `adj=""`）；`data_import` 把实际 source 写入 Parquet/`_overview.json`/manifest；primary 全失败时抛出错误，不静默返回空。

### 新增（v0.3.0 通用原语工具层）
- `record(kind, payload)` 统一写入原语：支持 observation/event/event_update/thesis/thesis_revise/evidence/prediction/decision/run/experiment/experiment_update/outcome/opportunity/link/monitor；内部按 kind 做 schema/必填校验；旧 CLI 命令全部保留兼容。
- `query(text, filters)` 统一检索原语：支持 kind/symbol/topic/status/start/end 过滤和 `--brief`（等价 context）；扩展检索 run/decision/opportunity；旧 `search`/`context` 保留。
- `record(kind="monitor", payload={...})` 订阅入口：写入 `job` 表（MON-xxxx）并可用 `list_monitors` 查询，供 v0.5.0 持续追踪使用。
- pi 扩展新增 `research_record` / `research_query` 工具；旧工具保留兼容。
- 工具归类（不新建）：`market`=`quant_api.py`，`web`=pi-web-access/aktools，`exec`=bash/`run_backtest.py`/`verify.py`。

### 验收
- `python -m pytest tests -q`：45 passed（新增数据源配置/降级/实际 source、record 全 kind、query 等价与过滤、monitor、CLI 兼容测试）。
- 实测：主源异常时按配置切到下一源并记录实际 source；模型可通过 `record`/`query` 完成记录→检索闭环，旧命令可用。

## [0.2.2] - 2026-12-23

轻结构研究实验、确定性判断验证与自由决策记录（含 v0.2.1 + v0.2.2）。

### 新增（v0.2.1 研究实验与假设分支）
- 可选父子 thesis 关联：`thesis_link` / `thesis_children`（走版本化修订，保留历史）；不强制拆题数量或 A–G 模板。
- `run` 实验审计记录：模型自主 `spec_json`/`goal`，自动捕获 `command/config_path/data_manifest/data_fingerprint/result/artifact_path`；CLI `experiment_create/update/list/show/compare`；`experiment_stats` 提供样本量/t 值/近似 luck-bar 参考（仅参考，不阻断）；`run_backtest.py --record-experiment` 可记录单个回测。
- 自由 typed link：`link_add` / `link_list`（relation 自由文本，不强制枚举）。
- 可编辑 `research-method` skill（提示而非硬编码流程）；pi 扩展新增实验/关联/决策/统计工具。

### 新增（v0.2.2 判断验证、决策记录与校准）
- `prediction` 支持可选 thesis 关联与 `interval`；`scripts/verify.py` 到期基于本地数据湖确定性结算，只使用预测时点之后的数据，拒绝前视，记录 outcome（价格/涨跌幅/方向命中/最大不利偏移/目标区间命中）。
- 自由 `decision` 记录：可选 thesis/opportunity、自由 role/stage/actor、任意条数，不强制四类角色/顺序；CLI `decision_add/list`。
- 可选 `opportunity` 跟踪：`opportunity_add/update/list`（不强制对照组）。
- 原始统计 `research.py stats`（命中率/样本量/按标的、方向、主题、信心分组/最近 outcome）；不规定固定模板。
- 可编辑 `research-review` skill：模型按需读取 stats/outcome/context 自主生成复盘；结果接入 `thesis_show` / `context`。
- schema v2 迁移（run/decision/prediction 新列 + opportunity 表，兼容 v0.2.0 数据库）。

### 验收
- `python -m pytest tests -q`：37 passed（新增 experiment/link/decision/opportunity/verify/无前视/统计/context 测试）。
- 实测：创建父子 thesis → 记录实验（自由 spec/result/manifest）→ 比较/统计 → 创建预测 → `verify.py` 到期结算（基线后数据，方向命中 + 最大不利偏移）→ 自由决策记录 → stats/context 复盘。

## [0.2.0] - 2026-12-23

研究信息分类与索引核心（SQLite-first）。

### 新增
- **研究数据库**：`data/research.db`（SQLite + FTS5 / trigram，<3 字中文查询自动 LIKE 兜底），schema v1：observation（news/announcement/macro/weather/market/position/fundamental/note）、event、event_observation、event_history、evidence、thesis + thesis_version、run、prediction、outcome、decision、job、link、session_note；schema 版本与备份基础。
- **证据快照**：`research/raw/<sha256前缀>.md`（标题/URL/fetched_at/sha256 + 原文），同内容哈希去重；`research/exports/` 单向导出观点 Markdown。
- **统一时间语义**：`occurred_at / published_at / first_seen_at / analyzed_at / tradable_at / outcome_at`，统一 Asia/Shanghai ISO 时间。
- **事件模型与转载去重**：同一事件的多条新闻归并为一个 event，保留全部 observation；event 状态机 `rumor/reported/confirmed/implementing/revised/closed` + 时间线历史；状态更新追加版本。
- **观点/证据/预测版本化**：thesis 需可证伪条件（falsify_if）；修订必须填 reason，只追加新版本不覆盖旧版本；evidence 支持 support/oppose/alternative；prediction 可结算字段。
- **`scripts/research.py` CLI**：`init / ingest / import / classify / event_show / event_update / thesis_create / thesis_revise / thesis_list / thesis_show / evidence_add / prediction_add / search / context / ingest-session / due / export / backup`，统一 JSON 输出。
- **Context Builder v1**：按中文问题/标的/主题召回旧 thesis、事件、证据、反证与预测，返回 Research Brief（含继承/修订/推翻/新增提示）。
- **会话沉淀**：`ingest-session` 需用户确认（`--yes`）后应用候选变更（observation/thesis_create/thesis_revise/evidence_add/prediction_add/event_update），不复制完整聊天记录。
- **pi `research` 扩展**：`research_context`、`research_search`、`research_ingest`、`research_thesis_create`、`research_thesis_update`、`research_evidence_add`、`research_prediction_add`、`research_due`、`research_thesis_list` 工具；`/research` 面板（待复查/活跃观点/事件）；`session_start` 到期提醒、`before_agent_start` 自动注入旧观点/证据上下文。
- **`research-memory` skill**：指导 AI 写可证伪观点、关联证据/事件、先检索再回答、用户确认后修订/沉淀。

### 验收
- `python -m pytest tests -q`：31 passed（新增 `tests/test_research.py` 覆盖分类/检索/事件归并/观点版本/证据快照/预测/context/会话沉淀/CLI/导入/备份）。
- 实际 CLI 验收：创建观点 → 录入新闻并归入 event → 添加反证与预测 → 修订新版本 → 第二次提问 context 召回旧观点/反证 → 导出 Markdown → due 复查。

## [0.1.2] - 2026-12-22

数据正确性与仓库可复现性补丁。

### 修复
- **复权数据更新**：`data_import.py` 对 qfq/hfq 日线改为从起始日全量重取并替换；数据源回退为不复权时拒绝覆盖已有复权数据；复权分钟线不再增量合并。
- **复权口径元数据**：`_overview.json` 持久化 `adj`；`datalake.write_bars` 校验复权口径并拒绝混合合并；兼容旧版无 `adj` 记录的 Parquet 回读。
- **回退源标记**：股票/ETF 从东财回退新浪后，`adj` 如实标记为不复权。
- **OHLC 校验**：写入前丢弃价格非正、high/low 不覆盖 open/close、缺价格的行；全部非法则报错，不再静默填 0。
- **交易所映射**：北交所 `92xxxx` 不再误判为上交所/上交所前缀。
- **默认全历史**：期货、A股、指数、ETF 日线默认起始日统一为 `19900101`。
- **`000001` 代码歧义**：裸代码按股票处理，指数使用 `idx:000001`；支持 `stock:`/`idx:` 显式前缀；自选行情按市场加载。

### 仓库与发布
- 新增最小日线回测示例：`strategies/sma_cross.py` + `configs/examples/sma_daily.toml`。
- 46 个海龟历史配置归档到 `configs/backtests/legacy/` 并注明所需缺失数据；`--all` 只运行可运行示例。
- 补齐 8 个 Windows 启动脚本（数据导入向导、启动/停止工作台、更新数据、运行回测、首次运行向导、环境自检、信任证书），`scripts/release.ps1` 同步复制 `.cmd`、`certs/`、`research_desk/`。
- 源码运行回测/优化/环境自检时自动生成 `.vntrader/vt_setting.json`（duckdb 数据湖配置），避免回退到用户主目录的旧 vnpy 配置；`.vntrader/` 加入 `.gitignore`。
- 示例双均线策略改用 `set_target()` + `rebalance_portfolio()`，反手正确拆分为“平旧仓 + 开新仓”；新增 `configs/examples/sma_1m.toml` 1 分钟示例。
- 新增统一数据工作流：`data_import.py ensure --config <toml> [--update]` 按回测配置检查/补齐数据；`run_backtest.py` 启动前强制校验数据覆盖（缺数据直接失败），`--ensure-data` 可自动补齐；回测 `run_meta.json` 记录 `data_manifest` 与 `data_fingerprint`；数据根目录支持 `QS_DATA_DIR` 覆盖。
- `release.yml` 改为只校验 tag/VERSION，不再创建空 Release；发布由 `scripts/release.ps1` 单一路径完成。
- pi 扩展 `findRoot` 不再依赖 `python/python.exe`，`pythonOf` 支持 `QS_PYTHON` 与系统 `python3`。
- 文档与 schema 修正（14 列），测试从 3 个扩展到 17 个。


## [0.1.1] - 2026-12-22

首个公开版本。

### 新增
- **数据湖（Parquet + DuckDB）**：统一 schema 的行情数据湖 `data/bars/` 与 `_overview.json` 索引；`vnpy_duckdb` 只读适配器（与 vn.py 4.5 的 `get_database()` 无缝对接，回测引擎零改动）。
- **数据导入**：`scripts/data_import.py`（期货主力连续/具体合约、A股、指数、ETF、本地 CSV/Excel；`update` 增量更新）；Tkinter 图形向导 `数据导入向导.cmd`；`更新数据.cmd`。数据源为 AKShare（免 Key），多源回退（东财 → 新浪）。
- **数据接口工具**：`scripts/quant_api.py`（overview / bars / quote / watchlist / catalog）。
- **回测框架**：vn.py 4.5 + vnpy_portfoliostrategy + 海龟组合策略 `strategies/turtle_strategy.py` + 46 个配置；持仓/换月/逐笔手续费/涨跌停/资金约束支持。
- **pi / pi-web 工作台**：pi-web 0.23.0 + pi 1.10.0；一键启动脚本（后台服务 + 自动打开浏览器，端口自动避让）。
- **pi 自研扩展**（`pi/thesisfolio/`）：`market_bars` / `market_quote` / `market_data_status` / `market_catalog` / `watchlist_*` 工具；`/watchlist` 自选行情面板；`/data` 数据湖面板（pi-web 网页卡片，placement=panel）。
- **内置 Skills**：`office-docx`、`office-xlsx`、`office-pptx`、`doc-reader`、`quant-data`。
- **第三方插件（MIT）**：`pi-web-access`（零配置 web_search + 网页/PDF 读取）、`pi-ask-user`、`aktools` MCP（AKShare 近千接口，经 `pi/mcp.template.json` 配置）。
- **Windows 安装包**：Inno Setup 单 exe（约 362 MB），自签名脚本，桌面/开始菜单快捷方式，首次运行向导，环境自检。
- **公开新闻观察源表**：`research_desk/channels.tsv`（73 条公开 RSS/HTML/AKShare 源，含分类）。

### 未包含（路线图）
- 研究记忆层 / 判断账本（v0.2）
- 定时观察、影响检测与待复核收件箱（v0.2.x）
- 自主双侧证据研究、证据快照（v0.3）
- 判断验证与校准统计（v0.4）

## [Unreleased]
- 研究记忆（Research Ledger：SQLite + Markdown wiki + pi 扩展面板）
