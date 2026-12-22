---
name: office-xlsx
description: 创建或编辑 Excel 工作簿（.xlsx）：表格、公式、格式、条件高亮、图表、数据透视式汇总。用户要做 Excel、导出 xlsx、加工表格时使用。
---

# Excel 工作簿（openpyxl / xlsxwriter / pandas）

项目根目录 `python/python.exe` 已预装 `openpyxl`、`xlsxwriter`、`pandas`。用 `write` 写脚本再运行。

## 两种库怎么选

| 场景 | 用 |
|---|---|
| 读已有 xlsx、改单元格/样式、写公式 | `openpyxl` |
| 从零生成带图表/专业格式的新表 | `xlsxwriter` 或 `openpyxl` |
| 批量数据读写 | `pandas`（`read_excel` / `to_excel`） |

## openpyxl 示例

```python
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.chart import LineChart, Reference

wb = Workbook(); ws = wb.active; ws.title = '行情'
ws.append(['日期', '收盘', '成交量'])
for d, c, v in data: ws.append([d, c, v])
for cell in ws[1]:
    cell.font = Font(bold=True); cell.fill = PatternFill('solid', fgColor='DDEBF7')
ws['D2'] = '=B2-C2'        # 公式（写字符串）
ws.column_dimensions['A'].width = 12

chart = LineChart(); chart.title = '收盘走势'
chart.add_data(Reference(ws, min_col=2, min_row=1, max_row=ws.max_row), titles_from_data=True)
chart.set_categories(Reference(ws, min_col=1, min_row=2, max_row=ws.max_row))
ws.add_chart(chart, 'F2')
wb.save('out.xlsx')
```

- 修改已有文件：`wb = load_workbook('in.xlsx')`，保存前保留原 sheet/格式。
- **公式没有缓存值**：openpyxl 写公式后，`load_workbook(data_only=True)` 读到 `None`，在 Excel/WPS 打开才会计算。需要数值时同时写数值或在脚本里用 pandas 计算后写值。
- 读取已有文件不要用 `data_only=False` 把公式当数；`pd.read_excel` 读到的是缓存值。

## xlsxwriter 生成（带图表，不能用它读文件）

```python
import xlsxwriter
wb = xlsxwriter.Workbook('out.xlsx'); ws = wb.add_worksheet('数据')
bold = wb.add_format({'bold': True, 'bg_color': '#DDEBF7'})
ws.write_row(0, 0, ['日期', '收盘'], bold)
ws.write_column(1, 0, dates); ws.write_column(1, 1, closes)
ch = wb.add_chart({'type': 'line'}); ch.add_series({'values': "='数据'!$B$2:$B$101"})
ws.insert_chart('D2', ch); wb.close()
```
