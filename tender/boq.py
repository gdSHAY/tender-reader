"""Read agreed XLSX templates, retaining source-cell addresses and raw values."""
from collections import defaultdict
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext
from io import BytesIO
from zipfile import ZipFile
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter
from .responses import finding, key

ALIASES = {
    "分部": ("分部","分部名称","分部工程","分部工程名称"),
    "编码": ("编码","项目编码","清单编码","子目编码"),
    "名称": ("名称","项目名称","清单名称","子目名称"),
    "特征": ("特征","项目特征","项目特征描述","子目特征描述"),
    "单位": ("单位","计量单位"), "工程量": ("工程量","数量","清单工程量"),
    "暂估价": ("暂估价","材料暂估价"), "暂列金额": ("暂列金额",),
    "单价": ("单价","综合单价","单价（元）"), "合价": ("合价","合计金额","金额","合价（元）")
}
REQUIRED = {"编码","名称","单位","工程量"}

def decimal(value):
    try:
        n = Decimal(str(value).replace(",","").strip())
        if n.is_finite() and abs(n) < Decimal("1e16") and n.as_tuple().exponent >= -12:
            return n
    except (InvalidOperation, ValueError):
        pass
    return None

def cell_value(cell, column):
    value = cell.value
    if value is None:
        return ""
    if column == "编码" and isinstance(value,int) and cell.number_format.strip("0")=="":
        return str(value).zfill(len(cell.number_format))
    return str(value).strip()

def read_boq(content, mappings=None):
    mappings = mappings or {}
    with ZipFile(BytesIO(content)) as archive:
        if sum(i.file_size for i in archive.infolist()) > 80*1024*1024:
            raise ValueError("工作簿解压后超过 80 MB")
    wb = load_workbook(BytesIO(content),read_only=True,data_only=True)
    rows, warnings, totals = [], [], []
    if set(mappings)-set(wb.sheetnames):
        wb.close()
        raise ValueError("列映射与当前工作簿的工作表名称不一致")
    try:
        for sheet in wb:
            if sheet.max_column and sheet.max_column > 256 or sheet.max_row and sheet.max_row > 50000:
                raise ValueError("单表范围超过 50000 行或 256 列")
            columns = {}
            found = False
            for index, cells in enumerate(sheet.values, 1):
                # The value iterator is used only for headings; data rows need formatting and addresses.
                if index > 30: break
                headings = [str(x or "").strip() for x in cells]
                columns = {name: next(i for i,h in enumerate(headings) if h in aliases)
                           for name,aliases in ALIASES.items() if any(h in aliases for h in headings)}
                if sheet.title in mappings:
                    config = mappings[sheet.title]
                    if index != config["header"]: continue
                    columns = {col: int(pos)-1 for col,pos in config["columns"].items()}
                    if not REQUIRED <= columns.keys() or any(i<0 or i>=len(cells) for i in columns.values()) or len(set(columns.values())) != len(columns):
                        raise ValueError(f"{sheet.title}：列映射不完整或重复")
                if REQUIRED <= columns.keys():
                    found = True
                    break
            if not found:
                warnings.append(f"{sheet.title}：前30行没有完整表头，未参与计算")
                continue
            section = sheet.title if len(wb.sheetnames)>1 else "未分部"
            for row_num,cells in enumerate(sheet.iter_rows(min_row=index+1),index+1):
                vals = {col:cell_value(cells[i],col) for col,i in columns.items()}
                if vals.get("分部"): section=vals["分部"]
                if not any(vals.values()): continue
                if vals["名称"] in ALIASES["名称"] and vals["编码"] in ALIASES["编码"]: continue
                total_labels={"合计","总计","本表合计"}
                if (vals["名称"] in total_labels or vals["编码"] in total_labels) and "合价" in columns:
                    totals.append({"values":vals,"sheet":sheet.title,"row":row_num,
                                   "cells":{"合价":f"{get_column_letter(columns['合价']+1)}{row_num}","名称":f"{get_column_letter(columns['名称']+1)}{row_num}"}})
                    continue
                if vals["名称"] in ("小计","合计","总计","本页小计","分部小计","本表合计") or vals["编码"] in ("小计","合计","总计"): continue
                if not vals["编码"] and not vals["名称"] and not vals["工程量"]:
                    continue
                if not vals["名称"] or not vals["编码"]:
                    warnings.append(f"{sheet.title}!{row_num}：缺项目编码或名称，待人工检查")
                    continue
                vals["分部"]=section
                coords={col:f"{get_column_letter(i+1)}{row_num}" for col,i in columns.items()}
                rows.append({"values":vals,"sheet":sheet.title,"row":row_num,"cells":coords})
        if not rows:
            raise ValueError("未读到明细。表头需含项目编码、项目名称、计量单位、工程量；公式请在 Excel 重算并保存。")
        return {"rows":rows,"warnings":warnings,"totals":totals}
    finally:
        wb.close()

def source(file,row,column):
    v=row["values"]
    actual_col = column if column in row["cells"] else "名称"
    return {"file":file["id"],"name":file["name"],"slot":file["slot"],"sheet":row["sheet"],
            "version":file["version"],"cell":row["cells"].get(column,row["cells"]["名称"]),"row":row["row"],
            "quote":v.get(actual_col,""),"method":"xlsx"}

def compare(base, offer, pairs=(), baseline=False):
    groups = defaultdict(lambda:[[],[]])
    linked = [{},{}]
    for pair in pairs:
        identity = ("人工配对", pair["id"])
        for side,code in enumerate(("base","offer")):
            ref=pair[code]
            linked[side][(ref["sheet"],ref["row"])]=identity
    for side,(_,parsed) in enumerate((base,offer)):
        for row in parsed["rows"]:
            v=row["values"]
            identity = linked[side].get((row["sheet"],row["row"]), (v["分部"],v["编码"]))
            groups[identity][side].append(row)
    results=[]
    for identity,(left,right) in groups.items():
        v0=(left or right)[0]["values"]
        title=" / ".join((v0["分部"],v0["编码"],v0["名称"]))
        evidence=[]
        problems=[]
        if len(left)!=1 or len(right)!=1:
            state = "需核对" if max(len(left),len(right))>1 else ("缺行" if left else "多行")
            problems.append(f"招标 {len(left)} 行；报价 {len(right)} 行。请按分部及特征核对。")
            evidence=[source(file,row,"名称") for (file,_),rows in zip((base,offer),(left,right)) for row in rows]
        else:
            a,b=left[0],right[0]
            fields = ["名称","特征","单位","工程量","暂估价","暂列金额"]
            if identity[0]=="人工配对":fields.extend(["分部","编码"])
            if baseline:fields.extend(["单价","合价"])
            for col in fields:
                av,bv=a["values"].get(col,""),b["values"].get(col,"")
                if col=="工程量":
                    if decimal(av) is None or decimal(bv) is None:
                        problems.append("工程量缺失或无法复算")
                    elif decimal(av)!=decimal(bv):
                        problems.append(f"工程量：{av} → {bv}")
                    else: continue
                elif av!=bv: problems.append(f"{col}：{av} → {bv}")
                else: continue
                evidence.extend([source(base[0],a,col),source(offer[0],b,col)])
            v=b["values"]
            if not baseline and ("单价" in v or "合价" in v):
                qty,price,total=(decimal(v.get(k,"")) for k in ("工程量","单价","合价"))
                if None in (qty,price,total):
                    problems.append("单价或合价缺值，无法复算")
                    evidence.extend(source(offer[0],b,c) for c in ("单价","合价") if c in v)
                else:
                    with localcontext() as context:
                        context.prec = 64
                        calculated=(qty*price).quantize(Decimal(".01"),rounding=ROUND_HALF_UP)
                    if calculated!=total:
                        problems.append(f"合价：填报 {total}，按两位小数复算 {calculated}")
                        evidence.extend(source(offer[0],b,c) for c in ("工程量","单价","合价"))
            state="有差异" if problems else "一致"
            if not evidence: evidence=[source(base[0],a,"工程量"),source(offer[0],b,"工程量")]
        # Stable across pure row reordering and new files with unchanged business values.
        signature=[[r["values"] for r in rows] for rows in (left,right)]
        results.append(finding("15",key(*identity),title,state,"；".join(problems) or "字段与约定的行金额规则通过",evidence,signature))
    if not baseline:
        results.extend(check_totals(*offer))
    return results


def check_totals(file, parsed):
    """Check one explicitly labelled sheet total against its stated line amounts."""
    by_sheet=defaultdict(list)
    for total in parsed.get("totals",[]):
        by_sheet[total["sheet"]].append(total)
    results=[]
    for sheet, totals in by_sheet.items():
        items=[r for r in parsed["rows"] if r["sheet"]==sheet]
        amounts=[decimal(r["values"].get("合价")) for r in items]
        total=decimal(totals[0]["values"].get("合价"))
        ev=[source(file,r,"合价") for r in totals]
        if len(totals)!=1 or not amounts or None in amounts or total is None:
            state,info="需核对","总计行不唯一或存在无法读取的金额，暂不能核对整表合计。"
        else:
            with localcontext() as context:
                context.prec=64
                computed=sum(amounts,Decimal(0))
            state="一致" if computed==total else "有差异"
            info=f"填报合计 {total}，{len(items)} 行明细合价求和 {computed}（本表口径）。"
            ev.extend(source(file,r,"合价") for r in items)
        results.append(finding("15","total:"+sheet,sheet+" / 合价汇总",state,info,ev,[str(total),sorted(str(a) for a in amounts)]))
    return results
