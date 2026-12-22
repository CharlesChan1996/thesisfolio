# Roadmap

| 版本 | 主题 | 内容 |
|---|---|---|
| **v0.1.2** ✅ | 数据正确性与可复现性补丁 | 复权更新全量替换与回退拒绝；OHLC 校验；交易所映射与 000001 歧义修复；默认全历史；最小日线回测示例；启动脚本入库；发布流程单一化 |
| **v0.1.1** ✅ | 开箱即用的研究执行台 | 数据湖（AKShare→Parquet，DuckDB/vnpy_duckdb）、数据导入向导、vn.py 回测框架、pi-web AI 工作台、quant 工具/自选面板/数据面板、Office 技能、web search、aktools MCP、公开新闻源表、Windows 安装包 |
| **v0.2.0** | 研究记忆（五件事 1） | Research Ledger（Markdown wiki + SQLite 索引）；`research` pi 扩展（工具 + `/research` 面板）；`/inbox` 面板；`research-memory` skill；`/watchlist` 联动「记一条想法」 |
| **v0.2.x** | 持续观察 + 影响检测（2、3） | 定时观察调度（行情 + `research_desk/channels.tsv` 新闻源 + 公告）；thesis 触发规则；待复核收件箱 + 通知；观察落库去重 |
| **v0.3.0** | 自主研究（4） | 双侧证据检索规范（支持/反证/替代解释）；证据原文快照 + 哈希 + 引用校验；`ask_user` 确认更新判断版本 |
| **v0.4.0** | 判断验证（5） | prediction → 到期按数据湖行情结算 → outcome；校准统计（信心分桶/品种/类型）；周/月复盘报告 |

## 近期任务（v0.2.0 起点）

- [ ] `research` SQLite schema + Markdown 同步脚本
- [ ] pi 扩展 `/research` 面板 + `thesis_*` 工具
- [ ] observer 定时任务（使用 `research_desk/channels.tsv`）
- [ ] 预测到期结算脚本（`verify.py`）
- [x] 回测数据示例配置：支持任意导入数据做简单回测
- [ ] 英文 README 完整版
