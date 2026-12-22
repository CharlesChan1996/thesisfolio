---
name: office-docx
description: 创建或编辑 Word 文档（.docx）：报告、合同要点、周报、带标题/表格/图片/样式的文档。用户要写 Word、生成 docx、改 docx 时使用。
---

# Word 文档（python-docx）

本机 Python（项目根目录下 `python/python.exe`，已预装 `python-docx`）可直接读写 .docx，无需 pip install。
用 `write` 工具把脚本写到项目目录再运行：`cd <项目根目录> && python/python.exe -X utf8 gen_doc.py`。

## 生成新文档（示例）

```python
from docx import Document
from docx.shared import Pt, Cm, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn

doc = Document()
style = doc.styles['Normal']
style.font.name = '微软雅黑'
style.font.size = Pt(10.5)
style.element.rPr.rFonts.set(qn('w:eastAsia'), '微软雅黑')   # 中文字体必须同时设置 eastAsia

doc.add_heading('报告标题', level=0)
doc.add_heading('一、结论', level=1)
p = doc.add_paragraph('正文段落。')
run = p.add_run('加粗片段'); run.bold = True

table = doc.add_table(rows=1, cols=3)
table.style = 'Table Grid'          # 需要边框时用 Table Grid
hdr = table.rows[0].cells
for i, t in enumerate(['品种', '收盘', '涨跌']):
    hdr[i].text = t
row = table.add_row().cells
row[0].text, row[1].text, row[2].text = 'RB0', '3306', '+1.2%'

doc.add_picture('chart.png', width=Cm(15))   # 图片：先 matplotlib 出 png
doc.add_page_break()
doc.save('report.docx')
```

## 编辑已有文档

- 读取：`doc = Document('a.docx')`；遍历 `doc.paragraphs` / `doc.tables`；保留原样式，只改文本。
- 替换占位符：遍历段落 `run.text = run.text.replace('{{日期}}', '2026-12-22')`（跨 run 的占位符需要合并 run 或用 `paragraph.text = ...` 重写）。
- 用 `doc.core_properties` 设置标题/作者/日期等元数据。

## 检查

生成后用 `python/python.exe -c "from docx import Document; d=Document('report.docx'); print(len(d.paragraphs), len(d.tables))"` 验证文件可打开。
如需读取/转 Markdown 内容摘要用 doc-reader 技能。
