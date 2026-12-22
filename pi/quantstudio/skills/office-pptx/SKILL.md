---
name: office-pptx
description: 创建 PowerPoint 演示文稿（.pptx）：封面、章节页、要点列表、表格、图表图片、备注。用户要做 PPT、汇报材料、路演稿时使用。
---

# PowerPoint 演示文稿（python-pptx）

项目根目录 `python/python.exe` 已预装 `python-pptx`、`matplotlib`、`pandas`。先用 matplotlib 出图（png），再插入 PPT。

## 基本套路（16:9）

```python
from pptx import Presentation
from pptx.util import Inches, Pt

prs = Presentation()
prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)

# 封面
s = prs.slides.add_slide(prs.slide_layouts[0])
s.shapes.title.text = '2026 年度期货策略汇报'
s.placeholders[1].text = 'QuantStudio · 2026-12-22'

# 标题 + 要点
s = prs.slides.add_slide(prs.slide_layouts[1])
s.shapes.title.text = '核心结论'
tf = s.placeholders[1].text_frame; tf.text = '第一条结论'
for line in ['第二条', '第三条']:
    p = tf.add_paragraph(); p.text = line; p.level = 0

# 表格
s = prs.slides.add_slide(prs.slide_layouts[5]); s.shapes.title.text = '数据表'
tbl = s.shapes.add_table(2, 3, Inches(0.8), Inches(1.6), Inches(10), Inches(1.5)).table
for i, t in enumerate(['品种', '收盘', '涨跌']): tbl.cell(0, i).text = t
for i, t in enumerate(['RB0', '3306', '+1.2%']): tbl.cell(1, i).text = t

# 图片（图表）
s = prs.slides.add_slide(prs.slide_layouts[5]); s.shapes.title.text = '收盘走势'
s.shapes.add_picture('chart.png', Inches(1), Inches(1.5), width=Inches(9))

prs.save('out.pptx')
```

- 用 `prs.slide_layouts` 的 0/1/5 常见版式；中文字体可在 run 上设 `run.font.name = '微软雅黑'`。
- 图表：matplotlib 保存 `chart.png`（`fig.savefig('chart.png', dpi=200, bbox_inches='tight')`），再 `add_picture`。
- 幻灯片备注：`slide.notes_slide.notes_text_frame.text = '讲稿…'`。
- 生成后检查：`python/python.exe -c "from pptx import Presentation; p=Presentation('out.pptx'); print(len(p.slides))"`。
