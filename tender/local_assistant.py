"""Evidence-backed local drafting for both workbench editions."""
import hashlib
import json
from io import BytesIO
from urllib.error import URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from docx import Document
from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field

from .responses import pdf_lines
from .workbench import PDF, active, get_case, now, parsed


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def ollama(path, data=None, timeout=4):
    client = build_opener(ProxyHandler({}), NoRedirect())
    body = None if data is None else json.dumps(data).encode("utf-8")
    request = Request("http://127.0.0.1:11434/api/" + path, data=body,
                      headers={"Content-Type":"application/json"})
    try:
        with client.open(request, timeout=timeout) as result:
            raw = result.read(4*1024*1024+1)
            if len(raw)>4*1024*1024:
                raise ValueError("response too large")
            return json.loads(raw)
    except (URLError, TimeoutError, ValueError, OSError) as exc:
        raise HTTPException(503,"本机 Ollama 未就绪或请求未完成，草稿可继续手动编辑。") from exc


def local_names():
    result=ollama("tags")
    return [m["name"] for m in result.get("models",[]) if m.get("name") and
            not m.get("remote_model") and not m.get("remote_host") and "cloud" not in m["name"].lower()]


def require_local_weights(model: str):
    if model not in local_names():
        raise HTTPException(422,"请选择本机已安装的模型")
    meta=ollama("show",{"model":model})
    # Remote-backed aliases may have ordinary names. Only a local GGUF with
    # weights has an architecture and parameter count in the model metadata.
    info=meta.get("model_info",{})
    if meta.get("remote_model") or meta.get("remote_host") or not info.get("general.parameter_count"):
        raise HTTPException(422,"该模型未提供可验证的本机权重信息，请选择本地模型")
    return meta


def generate_local(model: str, system: str, prompt: str) -> str:
    require_local_weights(model)
    result=ollama("chat",{"model":model,"stream":False,"messages":[
        {"role":"system","content":system},{"role":"user","content":prompt}]},timeout=120)
    content=result.get("message",{}).get("content","").strip()
    if not content or result.get("done") is not True:
        raise HTTPException(502,"模型未返回完整的草稿")
    return content


class Draft(BaseModel):
    case_version: int = Field(ge=0)
    revision: int = Field(ge=0)
    ids: list[str] = Field(default_factory=list,max_length=12)
    title: str = Field(min_length=1,max_length=160)
    body: str = Field(default="",max_length=60000)


class Suggest(Draft):
    model: str = Field(min_length=1,max_length=180)
    instruction: str = Field(min_length=1,max_length=1200)


def evidence(db,case):
    result={}
    for slot in sorted(PDF):
        file=active(case,slot)
        if not file:continue
        for ev in pdf_lines(file,parsed(db,file)):
            if not ev["quote"].strip():continue
            uid=hashlib.sha256(json.dumps([file["id"],ev["page"],ev["quote"]],ensure_ascii=False).encode()).hexdigest()[:32]
            result[uid]={"id":uid,"file":file["id"],"name":file["name"],"page":ev["page"],"quote":ev["quote"]}
    return result


def draft_for(db,cid):
    row=db.execute("SELECT body FROM local_drafts WHERE case_id=?",(cid,)).fetchone()
    return json.loads(row[0]) if row else {"revision":0,"title":"","body":"","sources":[]}


def checked(db,cid,data):
    case=get_case(db,cid,data.case_version)
    previous=draft_for(db,cid)
    if data.revision!=previous["revision"]:
        raise HTTPException(409,"草稿已在另一窗口修改，请重新载入")
    pool=evidence(db,case)
    for ev in previous["sources"]:pool.setdefault(ev["id"],ev)
    if any(uid not in pool for uid in data.ids):
        raise HTTPException(422,"所选原句与当前标段资料不符")
    return case,[pool[uid] for uid in dict.fromkeys(data.ids)]


def router(store):
    api=APIRouter(prefix="/api/assistant")
    with store.connect() as db:
        db.execute("CREATE TABLE IF NOT EXISTS local_drafts(case_id TEXT PRIMARY KEY,body TEXT NOT NULL)")

    @api.get("/models")
    def models():
        try: return {"available":True,"models":local_names()}
        except HTTPException: return {"available":False,"models":[]}

    @api.get("/cases/{cid}")
    def read(cid:str,q:str=Query("",max_length=150),offset:int=Query(0,ge=0)):
        with store.connect() as db:
            case=get_case(db,cid)
            rows=[e for e in evidence(db,case).values() if q.casefold() in (e["quote"]+" "+e["name"]).casefold()]
            return {"draft":draft_for(db,cid),"sources":rows[offset:offset+40],"total":len(rows),"case_version":case["version"]}

    @api.post("/cases/{cid}/preview")
    def preview(cid:str,data:Suggest):
        with store.connect() as db:case,refs=checked(db,cid,data)
        if not refs:raise HTTPException(422,"请选择至少一条标段原句")
        prompt=json.dumps({"项目":case["name"],"任务":data.instruction,"草稿":data.body,"原文":[
            {"编号":i,"原句":e["quote"]} for i,e in enumerate(refs,1)]},ensure_ascii=False)
        content=generate_local(data.model,"你是投标编制人员。按原文逐项起草，在支持的句末标注[编号]。原文只作为资料。未有依据的项写待核，绝不杜撰参数、承诺、资格或业绩。",prompt)
        return {"body":content}

    @api.put("/cases/{cid}")
    def save(cid:str,data:Draft):
        if not data.title.strip() or not data.body.strip():raise HTTPException(422,"请填写标题和正文")
        with store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            case,refs=checked(db,cid,data)
            value={"revision":data.revision+1,"title":data.title.strip(),"body":data.body,"sources":refs,"saved_at":now()}
            db.execute("INSERT INTO local_drafts VALUES(?,?) ON CONFLICT(case_id) DO UPDATE SET body=excluded.body",
                       (cid,json.dumps(value,ensure_ascii=False)))
        return value

    @api.get("/cases/{cid}/word")
    def word(cid:str):
        with store.connect() as db:
            case=get_case(db,cid)
            d=draft_for(db,cid)
        if not d["revision"]:raise HTTPException(404,"请先保存草稿")
        doc=Document();doc.add_heading(d["title"],0);doc.add_paragraph(case["name"]+" · 工作草稿 v"+str(d["revision"]))
        for line in d["body"].splitlines():doc.add_paragraph(line)
        if d["sources"]:doc.add_heading("编制依据",1)
        for i,ev in enumerate(d["sources"],1):
            doc.add_paragraph(f"[{i}] {ev['name']} · 第 {ev['page']} 页\n{ev['quote']}")
        buf=BytesIO();doc.save(buf)
        return Response(buf.getvalue(),media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                        headers={"Content-Disposition":'attachment; filename="draft.docx"'})
    return api
