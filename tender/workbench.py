"""Project-scoped, versioned review workspace for local bidder-side submissions."""
from datetime import datetime, timezone
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4
from typing import Literal
import json
import re

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from openpyxl import Workbook
from openpyxl.utils import get_column_letter
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from .boq import read_boq, compare, ALIASES
from .export import text_cell
from .parser import parse_pdf
from .responses import duration, pdf_lines, response_checks, service_checks, TERM

PDF = {"招标文件","投标函","技术标","资格附件","补遗"}
EXCEL = {"招标清单","报价清单"}
ACTIONS = {"替换清单","调整截标时间","替换工期","记录澄清"}
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
SAMPLE = Path(__file__).resolve().parents[1] / "samples" / "workbench"

def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

def active(case,slot):
    return next((f for f in reversed(case["files"]) if f["slot"]==slot),None)

def pending(case):
    return next((a for a in reversed(case["changes"]) if a["status"]=="待新版清单"),None)

def parsed(db, file):
    if file.get("custom"):
        return json.loads(db.execute("SELECT body FROM review_sheet_views WHERE id=?",(file["id"],)).fetchone()[0])
    return json.loads(db.execute("SELECT parsed FROM review_blobs WHERE hash=?",(file["hash"],)).fetchone()[0])

def refresh(db,case):
    def lines(file):
        return list(pdf_lines(file,parsed(db,file))) if file else []
    tender=active(case,"招标文件")
    replies=[]
    for role in ("投标函","技术标","资格附件"):
        replies.extend(lines(active(case,role)))
    override=next((c["evidence"] for c in reversed(case["changes"]) if c["action"]=="替换工期"),None)
    requirements=lines(tender)
    rows=response_checks(requirements,replies,override) if tender else []
    if case.get("edition")=="general":
        rows.extend(service_checks(requirements,replies))
        case["service_matrix_version"]=1
    base,offer=active(case,"招标清单"),active(case,"报价清单")
    if base and offer:
        pairs=[p for p in case.get("pairs",[]) if (p["base_file"],p["offer_file"])==(base["id"],offer["id"])]
        rows+=compare((base,parsed(db,base)),(offer,parsed(db,offer)),pairs)
    case["rows"]=rows

Edition = Literal["engineering", "general"]

def blank(title, edition: Edition = "engineering"):
    return {"id":uuid4().hex,"edition":edition,"name":title,"version":0,"files":[],"rows":[],"changes":[],"reviews":[],"created":now()}

def insert_case(db,case):
    db.execute("INSERT INTO review_cases(id,body,edition) VALUES (?,?,?)",
               (case["id"],json.dumps(case,ensure_ascii=False),case["edition"]))

def save(db,case):
    db.execute("UPDATE review_cases SET body=? WHERE id=?",(json.dumps(case,ensure_ascii=False),case["id"]))

def get_case(db,case_id,version=None):
    row=db.execute("SELECT body,edition FROM review_cases WHERE id=?",(case_id,)).fetchone()
    if not row: raise HTTPException(404,"标段不存在")
    case=json.loads(row[0])
    case["edition"]=row[1]
    if version is not None and case["version"]!=version: raise HTTPException(409,"标段已更新，请刷新后重试")
    return case

def scoped_file(case,file_id):
    f=next((f for f in case["files"] if f["id"]==file_id),None)
    if not f: raise HTTPException(404,"本标段未找到该文件")
    return f

def parse_input(store,slot,content):
    if slot in EXCEL: return read_boq(content)
    with TemporaryDirectory(dir=store.root) as tmp:
        path=Path(tmp)/"document.pdf"
        path.write_bytes(content)
        return parse_pdf(path)

def cache(db,digest,content,result):
    db.execute("INSERT OR IGNORE INTO review_blobs VALUES (?,?,?)",
               (digest,content,json.dumps(result,ensure_ascii=False)))

def attach(db,case,slot,name,digest,result,mappings=None):
    previous=active(case,slot)
    change=pending(case) if slot=="招标清单" else None
    if slot=="补遗" and any(f["slot"]==slot and f["hash"]==digest for f in case["files"]):return False
    if previous and previous["hash"]==digest and (change or previous.get("mappings",{})==(mappings or {})):
        if change: raise HTTPException(409,"此文件与待替换的旧清单完全相同，请核查附件")
        return False
    file={"id":uuid4().hex,"slot":slot,"name":name,"hash":digest,"time":now(),
          "version":1+sum(f["slot"]==slot for f in case["files"])}
    if slot in PDF:
        file["warnings"]=[f"第{p['number']}页：{p['warning']}" for p in result if p["warning"]]
    else: file["warnings"]=result["warnings"]
    if mappings:
        file.update(custom=True,mappings=mappings)
        db.execute("INSERT INTO review_sheet_views VALUES (?,?)",(file["id"],json.dumps(result,ensure_ascii=False)))
    case["files"].append(file)
    old={r["id"]:r for r in case["rows"] if r["module"]=="15"}
    refresh(db,case)
    if change:
        new={r["id"]:r for r in case["rows"] if r["module"]=="15"}
        change.update(status="待负责人确认",replacement=file["id"])
        # Compare baseline rows independently, even if an offer has not arrived.
        if previous:
            delta=compare((previous,parsed(db,previous)),(file,result),baseline=True)
            change["affected"]=[{"title":r["title"],"info":r["info"],"evidence":r["evidence"]}
                                for r in delta if r["state"]!="一致"]
        changed=[i for i in old.keys()|new.keys() if i not in old or i not in new
                 or old[i]["fingerprint"]!=new[i]["fingerprint"]]
        change["reopened"]=[(new.get(i) or old[i])["title"] for i in sorted(changed)]
    return True

def latest_review(case,row):
    latest=next((r for r in reversed(case["reviews"]) if r["row"]==row["id"]),None)
    if pending(case) and row["module"]=="15": return "待新版清单",latest
    if not latest:return "未复核",None
    if latest["fingerprint"]!=row["fingerprint"] or latest.get("expired"):return "待重核",latest
    return latest["decision"],latest

def view(case):
    for row in case["rows"]:
        row["review_state"],row["review"]=latest_review(case,row)
    case["waiting"]=bool(pending(case))
    deadline=next((c for c in reversed(case["changes"]) if c["action"]=="调整截标时间"),None)
    case["deadline"]=deadline["evidence"] if deadline else None
    return case

def evidence_label(e):
    loc=f"第{e['page']}页" if "page" in e else f"{e['sheet']}!{e['cell']}"
    return f"{e['name']} v{e.get('version',1)} · {loc} · {e['quote']}"

def export(case,module):
    book=Workbook()
    sheet=book.active
    sheet.title={"05":"投标响应矩阵","15":"报价清单差异","06":"补遗影响与返工"}[module]
    if module=="06":
        text_cell(sheet,["处置","状态","依据","负责人","替换附件","受影响的清单行","重新核查","确认说明","登记时间","确认人","确认时间"])
        for c in case["changes"]:
            replacement=scoped_file(case,c["replacement"])["name"] if c.get("replacement") else ""
            text_cell(sheet,[c["action"],c["status"],evidence_label(c["evidence"]),c["owner"],replacement,
                             "\n".join(x["title"]+" "+x["info"] for x in c["affected"]),
                             "\n".join(c["reopened"]),c.get("note",""),c["time"],c.get("closed_by",""),c.get("closed_at","")])
        details=book.create_sheet("变更行证据")
        text_cell(details,["补遗","清单行","变更","原始位置与值"])
        for c in case["changes"]:
            for row in c["affected"]:
                for ev in row["evidence"]:text_cell(details,[c["evidence"]["name"],row["title"],row["info"],evidence_label(ev)])
    else:
        text_cell(sheet,["核查项","自动判断","说明","人工状态","负责人","复核备注"])
        details=book.create_sheet("原始证据")
        text_cell(details,["核查项","文件","类别","物理页或单元格","原文或原值"])
        for row in case["rows"]:
            if row["module"]!=module:continue
            state,review=latest_review(case,row)
            text_cell(sheet,[row["title"],row["state"],row["info"],state,(review or {}).get("owner",""),(review or {}).get("note","")])
            for e in row["evidence"]:
                text_cell(details,[row["title"],e["name"],e["slot"],str(e["page"]) if "page" in e else e["sheet"]+"!"+e["cell"],e["quote"]])
        log=book.create_sheet("复核历史")
        text_cell(log,["核查项","操作者","决定","备注","时间","依据所在版本"])
        for r in case["reviews"]:
            if r["row"].startswith(module+"-"):
                text_cell(log,[r["title"],r["owner"],r["decision"],r["note"],r["time"],"\n".join(r["basis"])])
    meta=book.create_sheet("版本与解析提示")
    text_cell(meta,["标段",case["name"],"工作台版本",case["version"]])
    text_cell(meta,["用途","原文件","版本","SHA256","解析提示"])
    for f in case["files"]:
        text_cell(meta,[f["slot"],f["name"],f["version"],f["hash"],"\n".join(f["warnings"])])
    for tab in book:
        tab.freeze_panes="A2"
        tab.auto_filter.ref=tab.dimensions
        for i in range(1,tab.max_column+1):tab.column_dimensions[get_column_letter(i)].width=34
    out=BytesIO()
    book.save(out)
    return out.getvalue()

class New(BaseModel):
    edition:Edition="engineering"
    name:str=Field(min_length=1,max_length=120)

class Review(BaseModel):
    version:int
    owner:str=Field(min_length=1,max_length=80)
    note:str=Field(default="",max_length=500)
    decision:str="已核对"

class Directive(Review):
    file:str
    page:int
    quote:str=Field(min_length=1,max_length=4000)
    action:str

def router(store):
    api=APIRouter(prefix="/api/review")
    with store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS review_cases (id TEXT PRIMARY KEY,body TEXT NOT NULL,edition TEXT NOT NULL DEFAULT 'engineering')")
        if "edition" not in {col[1] for col in db.execute("PRAGMA table_info(review_cases)")}:
            db.execute("ALTER TABLE review_cases ADD COLUMN edition TEXT NOT NULL DEFAULT 'engineering'")
        db.execute("CREATE INDEX IF NOT EXISTS review_cases_edition ON review_cases(edition)")
        db.execute("CREATE TABLE IF NOT EXISTS review_sheet_views (id TEXT PRIMARY KEY,body TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS review_blobs (hash TEXT PRIMARY KEY,content BLOB NOT NULL,parsed TEXT NOT NULL)")

        legacy=db.execute("SELECT id FROM review_cases WHERE edition='general' AND json_extract(body,'$.service_matrix_version') IS NULL AND json_array_length(body,'$.files')>0").fetchall()
        for (cid,) in legacy:
            case=get_case(db,cid)
            refresh(db,case)
            case["version"]+=1
            save(db,case)

    def mutate(id,version,operation):
        with store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            case=get_case(db,id,version)
            if operation(db,case) is not False:
                case["version"]+=1
                # Expire decisions permanently when the item changes or disappears,
                # including a later round trip back to an old value.
                current={r["id"]:r["fingerprint"] for r in case["rows"]}
                for review in case["reviews"]:
                    if current.get(review["row"])!=review["fingerprint"]:review["expired"]=True
                save(db,case)
            return view(case)

    @api.get("/cases")
    def cases(edition:Edition|None=None):
        query="SELECT id,json_extract(body,'$.name'),edition FROM review_cases"
        args=()
        if edition:
            query+=" WHERE edition=?"
            args=(edition,)
        with store.connect() as db:
            return [dict(id=id,name=name,edition=kind) for id,name,kind in db.execute(query+" ORDER BY rowid DESC",args)]

    @api.post("/cases")
    def create(data:New):
        if not data.name.strip():raise HTTPException(400,"请输入标段名")
        case=blank(data.name.strip(),data.edition)
        with store.connect() as db:insert_case(db,case)
        return view(case)

    @api.get("/cases/{id}")
    def detail(id:str):
        with store.connect() as db:return view(get_case(db,id))

    from .review_mapping import install_mapping_routes
    install_mapping_routes(api, store, get_case, mutate, refresh, active, parsed)

    @api.post("/cases/{id}/files")
    async def upload(id:str,slot:str=Form(...),version:int=Form(...),file:UploadFile=File(...),mapping:str=Form("")):
        ext=".pdf" if slot in PDF else ".xlsx"
        if slot not in PDF|EXCEL or not (file.filename or "").lower().endswith(ext):
            raise HTTPException(400,"文件类别或扩展名不符")
        raw=await file.read(50*1024*1024+1)
        await file.close()
        if len(raw)>50*1024*1024:raise HTTPException(413,"单文件上限 50 MB")
        if not raw.startswith(b"%PDF-" if slot in PDF else b"PK"):
            raise HTTPException(400,"原始文件内容与所选 PDF / XLSX 类别不符")
        from .review_mapping import decode_mapping
        mappings = decode_mapping(mapping) if mapping and slot in EXCEL else {}
        digest=sha256(raw).hexdigest()
        def import_file():
            with store.connect() as db:
                get_case(db,id,version)
                hit=db.execute("SELECT parsed FROM review_blobs WHERE hash=?",(digest,)).fetchone()
            try:
                if mappings: result=read_boq(raw,mappings)
                else: result=json.loads(hit[0]) if hit and hit[0]!="null" else parse_input(store,slot,raw)
            except Exception as exc:raise HTTPException(400,"解析失败："+(str(exc)[:180] or type(exc).__name__)) from exc
            def persist(db,case):
                cache(db,digest,raw,None if mappings else result)
                if not mappings and db.execute("SELECT parsed IS ? FROM review_blobs WHERE hash=?",("null",digest)).fetchone()[0]:
                    db.execute("UPDATE review_blobs SET parsed=? WHERE hash=?", (json.dumps(result,ensure_ascii=False),digest))
                return attach(db,case,slot,Path(file.filename.replace("\\","/")).name,digest,result,mappings)
            return mutate(id,version,persist)
        return await run_in_threadpool(import_file)

    @api.get("/cases/{id}/files/{fid}")
    def source(id:str,fid:str):
        with store.connect() as db:
            f=scoped_file(get_case(db,id),fid)
            raw=db.execute("SELECT content FROM review_blobs WHERE hash=?",(f["hash"],)).fetchone()[0]
        from urllib.parse import quote
        return Response(raw,media_type="application/pdf" if f["slot"] in PDF else XLSX,
                        headers={"Content-Disposition":"inline; filename*=UTF-8''"+quote(f["name"],safe="")})

    @api.get("/cases/{id}/files/{fid}/lines")
    def lines(id:str,fid:str):
        with store.connect() as db:
            f=scoped_file(get_case(db,id),fid)
            if f["slot"]!="补遗":raise HTTPException(400,"请先选择补遗")
            return list(pdf_lines(f,parsed(db,f)))

    @api.post("/cases/{id}/rows/{rid}")
    def review(id:str,rid:str,data:Review):
        def apply(db,case):
            row=next((r for r in case["rows"] if r["id"]==rid),None)
            if not row:raise HTTPException(404,"核查项已变化")
            if pending(case) and row["module"]=="15":raise HTTPException(409,"旧清单待替换，暂不能签核")
            if data.decision not in {"已核对","退回修改"} or not data.owner.strip():raise HTTPException(400,"请选择决定并填写负责人")
            case["reviews"].append({"row":rid,"title":row["title"],"fingerprint":row["fingerprint"],
                                    "owner":data.owner.strip(),"decision":data.decision,"note":data.note,
                                    "time":now(),"basis":[evidence_label(e) for e in row["evidence"]]})
        return mutate(id,data.version,apply)

    @api.post("/cases/{id}/changes")
    def register(id:str,data:Directive):
        def apply(db,case):
            f=scoped_file(case,data.file)
            if f["slot"]!="补遗" or data.action not in ACTIONS or not data.owner.strip():raise HTTPException(400,"请选择补遗处置和负责人")
            ev=next((e for e in pdf_lines(f,parsed(db,f)) if e["page"]==data.page and e["quote"]==data.quote),None)
            if not ev:raise HTTPException(400,"依据必须是补遗指定物理页的原文行")
            if any(c["action"]==data.action and c["evidence"]==ev for c in case["changes"]):return False
            if data.action=="替换清单" and ("清单" not in ev["quote"] or not re.search(r"作废|替换|修订|新[版的]|重发|重新|为准|更正",ev["quote"])):
                raise HTTPException(400,"请选择明确提及清单作废、修订或替换的依据行")
            if data.action=="替换清单" and pending(case):raise HTTPException(409,"请先处理前一份待补附件")
            if data.action=="调整截标时间" and not re.search(r"(?:20\d{2}\s*[年/.-]|\d{1,2}\s*月\s*\d{1,2}\s*日)",ev["quote"]):
                raise HTTPException(400,"请选择明确列出调整后递交日期的原文行")
            if data.action=="替换工期" and (not TERM.search(ev["quote"]) or not duration(ev["quote"])):
                raise HTTPException(400,"请选择含工期与单一明确期限的原文行")
            c={"id":uuid4().hex,"action":data.action,"evidence":ev,"owner":data.owner.strip(),"time":now(),
               "status":"待新版清单" if data.action=="替换清单" else "待负责人确认",
               "affected":[],"reopened":[],"note":data.note}
            case["changes"].append(c)
            if data.action=="替换工期":
                refresh(db,case)
                c["reopened"]=["工期承诺"]
            elif data.action=="调整截标时间":c["reopened"]=["核对并更新标段递交日程"]
        return mutate(id,data.version,apply)

    @api.post("/cases/{id}/changes/{cid}/close")
    def close(id:str,cid:str,data:Review):
        def apply(db,case):
            c=next((x for x in case["changes"] if x["id"]==cid),None)
            if not c:raise HTTPException(404,"处置不存在")
            if c["status"]=="待新版清单":raise HTTPException(409,"新版附件尚未到齐")
            if c["status"]=="已确认":return False
            if c["action"]=="替换清单":
                affected=set(c["reopened"])
                unresolved=[r for r in case["rows"] if r["module"]=="15" and r["title"] in affected
                            and latest_review(case,r)[0]!="已核对"]
                if unresolved:raise HTTPException(409,"请先核对受影响的报价行，再关闭补遗处置")
            if not data.owner.strip() or not data.note.strip():raise HTTPException(400,"请填写确认人和处理结果")
            c.update(status="已确认",closed_by=data.owner.strip(),closed_at=now(),note=data.note)
        return mutate(id,data.version,apply)

    @api.get("/cases/{id}/export/{module}")
    def download(id:str,module:str):
        if module not in ("05","06","15"):raise HTTPException(404)
        with store.connect() as db:case=get_case(db,id)
        return Response(export(case,module),media_type=XLSX,headers={"Content-Disposition":f'attachment; filename="review-{module}.xlsx"'})

    return api
