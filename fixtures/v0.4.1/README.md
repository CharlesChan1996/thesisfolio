# v0.4.1 样例数据（脱敏 / 模拟）

这些文件只用于离线测试和验收演示，**不会随用户空库自动展示**。

- `sample_a/report.md`：样例 A 的港口周报原件文本（模拟）
  - 发布时间：2026-12-18 15:20（Asia/Shanghai）
  - 首次获取：2026-12-18 15:20:08
  - 修正：预估到港量 180 万吨 → 172 万吨（-8 万吨）
- `sample_a/metadata.json`：与原件对应的来源、时间、版本和行情口径
- `market/M0_daily.json`：豆粕主连 2026-12-14 至 2026-12-18 日线样本（模拟）
- `watchlist.json`：样例自选
- `sessions/legacy_v3.jsonl`：带分支、历史工具结果和缺失图片附件的旧会话样本；其中 `__CWD__` 由验收脚本替换为当前工作区

种子脚本：

```bash
THESISFOLIO_DATA_DIR=<tmp>/data THESISFOLIO_RESEARCH_DIR=<tmp>/research \
  python scripts/workbench_data.py seed-demo
```

脚本把样例 A 写入临时数据根目录的 `research.db` 与 `research/raw/`，并写入 M0 样例日线和自选；不会触碰默认用户数据。
