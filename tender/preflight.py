"""Cross-document bidder preflight, source provenance and version-bound human decisions."""
from hashlib import sha256
from io import BytesIO
import json
import re
import unicodedata
from urllib.parse import quote
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from openpyxl import Workbook
from openpyxl.utils import get_column_letter
from pydantic import BaseModel, Field

from . import edition_general as general
from . import preflight_similarity as similarity
from .edition_engineering import collect
from .export import text_cell
from .responses import pdf_lines
from .workbench import Edition, XLSX, active, evidence_label, get_case, now, parsed

NUMBER = re.compile(r"^\s*(?:[一二三四五六七八九十\d]+[、.．]\s*)?(?:采购项目编号|招标项目编号|招标编号|采购编号|项目编号)\s*[：:]\s*([^，,。；;\s]{2,100})")
NAME = re.compile(r"^\s*(?:[一二三四五六七八九十\d]+[、.．]\s*)?(?:招标项目名称|采购项目名称|工程名称|项目名称)\s*[：:]\s*([^。；;，,]{2,160})")
SIGN = re.compile(r"签章|盖章|公章|签字|签名|电子印章")
NEUTRAL = {"已核对","无需材料"}
GOOD = {"金额一致","未超限价"}


def digest(value):
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def current_lines(db, case, slots):
    result = []
    for slot in slots:
        f = active(case, slot)
        if f:
            result.extend(pdf_lines(f, parsed(db, f)))
    return result


def identity(findings, label, pattern, reference, replies, manual=""):
    def extract(items):
        return [(match[1].strip(), e) for e in items if (match := pattern.search(e["quote"]))]
    def comparable(value):
        return re.sub(r"\s+", "", unicodedata.normalize("NFKC", value)).casefold()
    refs, found = extract(reference), extract(replies)
    expected = {comparable(value) for value, _ in refs}
    evidence = [e for _, e in refs + found]
    if manual:
        expected.add(comparable(manual))
    mismatch = [(v,e) for v,e in found if comparable(v) not in expected]
    if not expected or not found:
        status, note = "待核对", "招标或响应材料缺少可识别的带标签字段，请查看原件。"
    elif len(expected) != 1 or any(e.get("method") == "ocr" for e in evidence):
        status, note = "待核对", "参考值存在多种写法，或原文来自 OCR，请核对对应页和标段。"
    elif mismatch:
        status, note = "发现差异", "响应文件出现其他值：" + "、".join(dict.fromkeys(v for v,_ in mismatch))
    else:
        status, note = "已比对", "当前版本带标签的字段写法一致。"
    if manual:
        note += " 商务资料登记值：" + manual
    findings.append(("identity-"+label, "项目信息", label, status, note, evidence))


def rules(db, edition):
    return [dict(id=r[0],title=r[1],trigger=r[2],keyword=r[3],mode=r[4],enabled=bool(r[5]))
            for r in db.execute("SELECT id,title,trigger,keyword,mode,enabled FROM preflight_rules WHERE edition=? ORDER BY rowid",(edition,))]


def apply_rules(findings, entries, requirements, replies):
    for rule in entries:
        if not rule["enabled"]:
            continue
        trigger=rule["trigger"].casefold()
        hits=[e for e in requirements if trigger and trigger in e["quote"].casefold()]
        if trigger and not hits:
            continue
        keyword=rule["keyword"].casefold()
        matches=[e for e in replies if keyword in e["quote"].casefold()]
        if not replies:
            status,detail="待补材料","尚未读取到投标函、技术标或资格附件正文。"
        elif rule["mode"]=="须出现":
            status,detail=("待核对","响应原文含指定文字，适用性须核实。") if matches else ("未找到","响应文本中未检出指定文字，请核对其他表述。")
        else:
            status,detail=("发现差异","响应文本中发现禁用表达，请核对上下文。") if matches else ("已比对","在已解析的响应正文中未检出禁用表达。")
        detail+=" 规则："+rule["mode"]+"「"+rule["keyword"]+"」。"
        findings.append(("rule-"+rule["id"],"企业规则",rule["title"],status,detail,hits+matches))


class Rule(BaseModel):
    title: str=Field(min_length=1,max_length=100)
    trigger: str=Field(default="",max_length=100)
    keyword: str=Field(min_length=1,max_length=100)
    mode: str=Field(pattern="^(须出现|禁用词)$")


class Switch(BaseModel):
    enabled: bool


def report(db, edition, case_id):
    case, pack = general.pack(db, case_id)
    if case["edition"] != edition:
        raise HTTPException(404, "当前版本没有该项目")
    commerce = general.workspace(db, case, pack)
    reqs = commerce["requirements"]
    tender = current_lines(db,case,["招标文件"])
    replies = current_lines(db,case,["投标函","技术标"])
    findings = []
    identity(findings,"项目编号",NUMBER,tender,replies,commerce["basis"].get("project_no",""))
    identity(findings,"项目名称",NAME,tender,replies)
    for slot in ["招标文件","投标函"]:
        if not active(case,slot):
            findings.append(("file-"+slot, "原件", slot, "待补材料", "当前项目尚未导入该类原件。", []))
    for r in reqs:
        linked = r.get("review") or {}
        material = next((m for m in commerce["materials"] if m["id"]==linked.get("material")),None)
        note = (linked.get("note") or "") + ((" · " + material["title"] + " · 有效期 " + (material.get("expiry") or "未登记")) if material else "")
        findings.append(("req-"+r["id"],r["kind"],r["evidence"]["quote"],"已比对" if r["status"] in NEUTRAL else r["status"],note or "可在资料与商务标中绑定材料并复核。",[r["evidence"]]))
    signs = [e for e in general.sources(db,case) if SIGN.search(e["quote"])]
    sign_note = "请在最终投递件逐处查看签字、盖章或平台验签结果。"
    if not signs:
        sign_note += " 当前文本未识别到签章要求，请对照原件。"
    findings.append(("sign", "形式审查", "签字与盖章", "人工核验", sign_note, signs))
    anonymous=[e for e in general.sources(db,case) if re.search(r"暗标|匿名评审|不得(?:出现|显示).*?(?:投标人|单位)(?:名称|标识)",e["quote"])]
    if anonymous:
        technical=current_lines(db,case,["技术标"])
        company=commerce["basis"].get("supplier","").strip()
        suspect=[e for e in technical if (len(company)>=3 and company in e["quote"]) or
                 re.search(r"(?:投标人名称|投标单位名称|投标单位|投标人)\s*[：:]\s*.{2,}",e["quote"])]
        note=("技术标有主体文字线索。" if suspect else "已解析文本未定位到已登记主体的名称。")
        if not technical:note="需导入技术标确认主体标识。"
        findings.append(("blind","暗标","匿名评审与技术标主体标识","人工核验",note+"请核对原文适用范围、页眉、图章、图片和文件属性。",anonymous+suspect))
    _, pricing = collect(db,case)
    for check in pricing["checks"]:
        pair = [check["left"],check["right"]]
        evidence = [item["evidence"] for side in pair for item in pricing["amounts"][side]]
        findings.append(("price-"+"-".join(pair),"原件报价"," 与 ".join(pair), "已比对" if check["state"] in GOOD else check["state"],check["state"]+(" · 差额 "+check["difference"]+" 元" if check["difference"] else ""),evidence))
    totals = commerce["check"]
    messages = totals["checks"]
    findings.append(("declared","商务报价","分项合计、大写与限价","待核对" if messages else "已比对","；".join(messages) if messages else "录入的商务报价通过金额校验。",[]))
    # Input values are retained as provenance even when a check is calculated from a form.
    details = f"分项合计 {totals['total']} 元，换算大写 {totals['upper']}。"
    if commerce["quote"].get("upper"):
        details += " 已填大写 "+commerce["quote"]["upper"]+"。"
    findings[-1] = (*findings[-1][:4],findings[-1][4]+" "+details,[])
    for change in case["changes"]:
        if change["status"]!="已确认":
            findings.append(("change-"+change["id"],"补遗","补遗处置待完成",change["status"],change["action"]+" · "+change["owner"],[change["evidence"]]))
    entries=rules(db,edition)
    full_replies=replies+current_lines(db,case,['资格附件'])
    apply_rules(findings,entries,general.sources(db,case),full_replies)
    decisions = {}
    for row_key, fingerprint, owner, result, note, stamp, rowid in db.execute(
            "SELECT item,fingerprint,owner,result,note,stamp,rowid FROM preflight_reviews WHERE case_id=? ORDER BY rowid",(case_id,)):
        decisions[row_key] = dict(fingerprint=fingerprint,owner=owner,result=result,note=note,time=stamp,revision=rowid)
    rows=[]
    for key,group,title,status,note,evidence in findings:
        basis = [status,note,[(e["file"],e.get("page"),e.get("cell"),e["quote"]) for e in evidence]]
        if key=="declared": basis.append(commerce["quote"])
        if key=="sign":
            basis.append([(s,(active(case,s) or {}).get("id")) for s in ("投标函","技术标","资格附件")])
        fingerprint=digest(basis)
        human=decisions.get(key)
        rows.append(dict(id=key,group=group,title=title,status=status,note=note,evidence=evidence,fingerprint=fingerprint,
                         human=human,human_status=("依据已变，待重核" if human and human["fingerprint"]!=fingerprint else human["result"] if human else "未复核")))
    return dict(edition=edition,case_id=case_id,name=case["name"],rows=rows,rules=entries)


class Pair(BaseModel):
    left: str=Field(min_length=1,max_length=64)
    other_case: str=Field(min_length=1,max_length=64)
    right: str=Field(min_length=1,max_length=64)


class Decision(BaseModel):
    item: str = Field(min_length=1,max_length=160)
    fingerprint: str = Field(min_length=64,max_length=64)
    revision: int = Field(ge=0)
    owner: str = Field(min_length=1,max_length=80)
    result: str = Field(pattern="^(已复核|退回修改)$")
    note: str = Field(min_length=1,max_length=1000)


def workbook(data, history):
    book=Workbook()
    overview=book.active;overview.title="交标前体检"
    text_cell(overview,["项目","分类","核验项","自动结果","说明","人工状态","复核人","处理意见"])
    evidence=book.create_sheet("原文证据")
    text_cell(evidence,["核验项","文件","文件版本","页码或单元格","原文或原值"])
    for row in data["rows"]:
        human=row["human"] or {}
        text_cell(overview,[data["name"],row["group"],row["title"],row["status"],row["note"],row["human_status"],human.get("owner",""),human.get("note","")])
        for ev in row["evidence"]:
            text_cell(evidence,[row["title"],ev["name"],ev["version"],ev.get("page") or ev["sheet"]+"!"+ev["cell"],ev["quote"]])
    audit=book.create_sheet("人工复核记录")
    text_cell(audit,["核验项","依据指纹","处理人","决定","意见","记录时间"])
    for line in history:text_cell(audit,list(line))
    for ws in book:
        ws.freeze_panes="A2";ws.auto_filter.ref=ws.dimensions
        for i in range(1,ws.max_column+1):
            ws.column_dimensions[get_column_letter(i)].width=42 if i in (3,5,8) else 24
    out=BytesIO();book.save(out);return out.getvalue()


def router(store):
    api=APIRouter(prefix="/api/preflight")
    with store.connect() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS preflight_reviews(
            case_id TEXT NOT NULL,item TEXT NOT NULL,title TEXT NOT NULL,fingerprint TEXT NOT NULL,
            owner TEXT NOT NULL,result TEXT NOT NULL,note TEXT NOT NULL,stamp TEXT NOT NULL)""")
        db.execute("CREATE INDEX IF NOT EXISTS preflight_scope ON preflight_reviews(case_id,item)")

        db.execute("""CREATE TABLE IF NOT EXISTS preflight_rules(
            id TEXT PRIMARY KEY,edition TEXT NOT NULL,title TEXT NOT NULL,trigger TEXT NOT NULL,keyword TEXT NOT NULL,
            mode TEXT NOT NULL,enabled INTEGER NOT NULL,UNIQUE(edition,title))""")

    @api.post("/{edition}/rules")
    def add_rule(edition:Edition,rule:Rule):
        title,keyword=rule.title.strip(),rule.keyword.strip()
        if not title or not keyword:raise HTTPException(422,"请填写规则名和检查用词")
        with store.connect() as db:
            inserted=db.execute("INSERT INTO preflight_rules VALUES(?,?,?,?,?,?,1) ON CONFLICT(edition,title) DO NOTHING",
                                (uuid4().hex,edition,title,rule.trigger.strip(),keyword,rule.mode)).rowcount
            if not inserted:raise HTTPException(409,"本版本已有同名规则")
        return {"ok":True}

    @api.put("/{edition}/rules/{rid}")
    def toggle_rule(edition:Edition,rid:str,change:Switch):
        with store.connect() as db:
            if not db.execute("UPDATE preflight_rules SET enabled=? WHERE id=? AND edition=?",(change.enabled,rid,edition)).rowcount:
                raise HTTPException(404,"当前版本没有该规则")
        return {"ok":True}

    @api.get("/{edition}/cases/{cid}")
    def inspect(edition:Edition,cid:str):
        with store.connect() as db:
            db.execute("BEGIN")
            return report(db,edition,cid)

    @api.post("/{edition}/cases/{cid}/review")
    def review(edition:Edition,cid:str,change:Decision):
        owner,note=change.owner.strip(),change.note.strip()
        if not owner or not note:raise HTTPException(422,"请填写复核人和意见")
        with store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            data=report(db,edition,cid)
            item=next((r for r in data["rows"] if r["id"]==change.item),None)
            if not item:raise HTTPException(409,"核验项已发生变化，请重新读取")
            if item["fingerprint"]!=change.fingerprint or (item["human"] or {}).get("revision",0)!=change.revision:
                raise HTTPException(409,"依据或复核记录已更新，请重新读取")
            db.execute("INSERT INTO preflight_reviews VALUES(?,?,?,?,?,?,?,?)",(cid,item["id"],item["title"],item["fingerprint"],owner,change.result,note,now()))
            return {"ok":True}

    @api.get("/{edition}/cases/{cid}/comparison-files")
    def files(edition:Edition,cid:str):
        with store.connect() as db:return similarity.documents(db,edition,cid)

    @api.post("/{edition}/cases/{cid}/compare")
    def compare(edition:Edition,cid:str,selection:Pair):
        with store.connect() as db:
            db.execute("BEGIN")
            return similarity.compare(db,edition,cid,selection.left,selection.other_case,selection.right)

    @api.get("/{edition}/cases/{cid}/export")
    def export(edition:Edition,cid:str):
        with store.connect() as db:
            db.execute("BEGIN")
            data=report(db,edition,cid)
            history=db.execute("SELECT title,fingerprint,owner,result,note,stamp FROM preflight_reviews WHERE case_id=? ORDER BY rowid",(cid,))
            raw=workbook(data,history)
        name=quote(data["name"]+"-交标前体检.xlsx")
        return Response(raw,media_type=XLSX,headers={"Content-Disposition":"attachment; filename*=UTF-8''"+name})
    return api
