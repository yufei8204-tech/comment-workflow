"""将外部文本按字面值保存，避免评论被表格程序当成公式。"""
def save_xlsx(workbook, path):
    for sheet in workbook:
        for row in sheet.iter_rows():
            for cell in row:
                if cell.data_type == "f":
                    cell.data_type = "s"
    with open(path, "xb") as stream:
        workbook.save(stream)
