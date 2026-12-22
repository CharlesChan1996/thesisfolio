---
name: doc-reader
description: 读取 Word/Excel/PowerPoint/PDF 文档内容并转成 Markdown 摘要（markitdown / python-docx / openpyxl / pymupdf）。用户让你看/总结/提取一个 office 文件或 PDF 时使用。
---

# 读取文档

项目根目录 `python/python.exe` 已预装 `markitdown`（含 docx/pptx/xlsx/pdf 支持）、`python-docx`、`openpyxl`、`python-pptx`、`pymupdf(fitz)`。

## 最快：markitdown 转 Markdown

```bash
python/python.exe -X utf8 -m markitdown "文件.docx" > out.md      # 也支持 .xlsx .pptx .pdf
```
或 Python：
```python
from markitdown import MarkItDown
md = MarkItDown().convert("报表.xlsx").text_content
print(md[:3000])
```

## 需要精确结构时

| 文件 | 做法 |
|---|---|
| .docx | `from docx import Document; d=Document(p)` 遍历 `d.paragraphs`（`p.style.name`、`p.text`）与 `d.tables`（`[[c.text for c in r.cells] for r in t.rows]`） |
| .xlsx | `openpyxl.load_workbook(p, data_only=True)` 读单元格值；或 `pandas.read_excel(p, sheet_name=None)` 读全部 sheet |
| .pptx | `from pptx import Presentation;` 遍历 `slide.shapes`，`shape.has_text_frame` / `shape.has_table` |
| .pdf | `import fitz; doc=fitz.open(p); text='\n'.join(page.get_text() for page in doc)`；或用 markitdown |

引用原文时保留页码/表名/行号，便于回溯。文件很大时只截取需要的页/表输出。
