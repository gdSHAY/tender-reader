from io import BytesIO
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter


def text_cell(sheet, row):
    sheet.append(row)
    for cell in sheet[sheet.max_row]:
        # User text and PDF quotes are data, even if they begin with =, +, -, @.
        if isinstance(cell.value, str):
            cell.data_type = "s"
        cell.alignment = Alignment(wrap_text=True, vertical="top")


def workbook(doc):
    wb = Workbook()
    summary = wb.active
    summary.title = "读标清单"
    text_cell(summary, ["条目ID", "类别", "字段或条款", "当前值", "自动提取值", "自动判定", "当前判定", "已完成", "人工修改", "人工复核", "备注", "PDF物理页码", "原文", "判定原因"])
    evidence_sheet = wb.create_sheet("原文证据")
    text_cell(evidence_sheet, ["条目ID", "字段或条款", "PDF物理页码", "原文", "识别方式", "起始位置", "结束位置"])
    for item in doc["items"]:
        evs = item["evidence"]
        text_cell(summary, [item["id"], item["category"], item["label"], item["value"], item["auto_value"],
                            item["auto_status"], item["status"], "是" if item["done"] else "否",
                            "是" if item["edited"] else "否", "是" if item["reviewed"] else "否", item["notes"],
                            ", ".join(str(ev["page"]) for ev in evs) or "未找到",
                            "\n\n".join(ev["quote"] for ev in evs) or "未找到", item["reason"]])
        for ev in evs:
            text_cell(evidence_sheet, [item["id"], item["label"], ev["page"], ev["quote"], ev["method"], ev["start"], ev["end"]])
    info = wb.create_sheet("文件说明")
    for row in [["文件", doc["name"]], ["SHA256", doc["sha256"]], ["解析时间", doc["created"]],
                ["页码说明", "PDF物理页码从1开始，可能与页面印刷编号不同。"],
                ["证据说明", "原文为原生文本层或OCR转录；OCR请对照页面核对。人工修改不改写自动值和原文。"],
                ["遗漏说明", "未找到只表示没有识别到，不代表原文件不存在。此工具是候选清单，需人工阅读全文。"],
                ["解析提示", "\n".join(doc.get("warnings", [])) or "无"]]:
        text_cell(info, row)
    for sheet in wb:
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions
        for cell in sheet[1]:
            cell.fill = PatternFill("solid", fgColor="173C35")
            cell.font = Font(color="FFFFFF", bold=True)
        for column in range(1, sheet.max_column+1):
            sheet.column_dimensions[get_column_letter(column)].width = 24
        if sheet == summary:
            for col in ["D", "E", "M"]:
                sheet.column_dimensions[col].width = 60
        if sheet == evidence_sheet:
            sheet.column_dimensions["D"].width = 90
        if sheet == info:
            sheet.column_dimensions["B"].width = 100
    output = BytesIO()
    wb.save(output)
    return output.getvalue()
