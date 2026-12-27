"""Compare verified notice clauses with a bidder's materials and retain the decision."""
import json
import re
from datetime import date
from io import BytesIO
from urllib.parse import quote as urlquote

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response
from openpyxl import Workbook
from pydantic import BaseModel, Field
from typing import Literal

from .export import text_cell
from .radar import notice
from .workbench import Edition, XLSX, now


class Decision(BaseModel):
    version: int = Field(ge=0)
    supplier: str = Field(min_length=1,max_length=180)
    choice: Literal["继续评估","拟投","暂缓","放弃"]
    owner: str = Field(min_length=1,max_length=80)
    reason: str = Field(min_length=1,max_length=1000)


def norm(value):
    return re.sub(r"\s+", "", value).casefold()


def assessment(db, edition, nid, supplier):
    item=notice(db,nid,edition)
    meta=item["details"]
    cutoff=meta.get("deadline","")[:10] or date.today().isoformat()
    materials=[json.loads(x[0]) for x in db.execute(
        "SELECT body FROM general_materials WHERE json_extract(body,'$.supplier')=? ORDER BY id",(supplier,))]
    findings=[]
    for line in meta.get("qualification_lines",[]):
        if not isinstance(line,str) or not line.strip():continue
        body=norm(line)
        matches=[]
        for m in materials:
            if not any(len(norm(s))>=2 and norm(s) in body for s in (m["title"],m.get("reference",""))):continue
            expiry=m.get("expiry","")
            status="已过期" if expiry and expiry<cutoff else "有效期内" if expiry else "有效期待核"
            matches.append({"id":m["id"],"revision":m["revision"],"title":m["title"],"expiry":expiry,"status":status,"file":bool(m.get("filename"))})
        findings.append({"quote":line,"materials":matches})
    history=[json.loads(x[0]) for x in db.execute(
        "SELECT body FROM pursuit_decisions WHERE edition=? AND notice_id=? AND supplier=? ORDER BY version DESC",(edition,nid,supplier))]
    last=history[0] if history else {}
    return {"title":item["title"],"url":item["url"],"suppliers":[r[0] for r in db.execute(
        "SELECT DISTINCT json_extract(body,'$.supplier') FROM general_materials ORDER BY 1")],
        "cutoff":cutoff,"rows":findings,"checked":meta.get("checked",""),"decision":last,
        "changed":bool(last and (last["rows"]!=findings or last["cutoff"]!=cutoff)),
        "history":[{k:d[k] for k in ("version","choice","owner","reason","time")} for d in history]}


def router(store):
    api=APIRouter(prefix="/api/pursuit")
    with store.connect() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS pursuit_decisions(edition TEXT,notice_id TEXT,supplier TEXT,
                   version INTEGER,body TEXT NOT NULL,PRIMARY KEY(edition,notice_id,supplier,version))""")

    @api.get("/{edition}/{nid}")
    def get(edition:Edition,nid:str,supplier:str=Query("",max_length=180)):
        with store.connect() as db:return assessment(db,edition,nid,supplier.strip())

    @api.post("/{edition}/{nid}")
    def save(edition:Edition,nid:str,data:Decision):
        supplier=data.supplier.strip()
        if not all((supplier,data.owner.strip(),data.reason.strip())):raise HTTPException(422,"请填写投标主体、负责人和依据")
        with store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            view=assessment(db,edition,nid,supplier)
            if view["decision"].get("version",0)!=data.version:raise HTTPException(409,"评估单已更新，请重新载入")
            record={"supplier":supplier,"owner":data.owner.strip(),"reason":data.reason.strip(),"choice":data.choice,
                    "version":data.version+1,"time":now(),"rows":view["rows"],"cutoff":view["cutoff"]}
            db.execute("INSERT INTO pursuit_decisions VALUES(?,?,?,?,?)",
                       (edition,nid,supplier,record["version"],json.dumps(record,ensure_ascii=False)))
        return record

    @api.get("/{edition}/{nid}/export")
    def export(edition:Edition,nid:str,supplier:str=Query("",max_length=180)):
        v=get(edition,nid,supplier);d=v["decision"]
        book=Workbook();sheet=book.active;sheet.title="机会评估"
        for row in (["公告名称",v["title"]],["官方原文",v["url"]],["主体",supplier],["负责人",d.get("owner","")],
                    ["评估决定",d.get("choice","待评估")],["依据",d.get("reason","")],["依据已变", "是，需重核" if v["changed"] else "否"],
                    ["比对日期",d.get("cutoff",v["cutoff"])],["资格原文","候选材料","材料版本","有效期","状态"]):
            text_cell(sheet,row)
        for r in d.get("rows",v["rows"]):
            if not r["materials"]:text_cell(sheet,[r["quote"],"未定位材料"])
            for m in r["materials"]:text_cell(sheet,[r["quote"],m["title"],m["revision"],m["expiry"],m["status"]])
        log=book.create_sheet("评估历史");text_cell(log,["版本","决定","负责人","依据","时间"])
        for h in v["history"]:text_cell(log,[h[k] for k in ("version","choice","owner","reason","time")])
        for s in book:
            s.freeze_panes="A2"
            for col in "ABCDE":s.column_dimensions[col].width=38
        buf=BytesIO();book.save(buf)
        return Response(buf.getvalue(),media_type=XLSX,
                        headers={"Content-Disposition":"attachment; filename*=UTF-8''"+urlquote("机会评估.xlsx")})
    return api
