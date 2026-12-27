"""Find potential published awards for a bidder's current project without setting its outcome."""
import json
import re
import unicodedata

from fastapi import APIRouter, HTTPException

from . import edition_general as general
from . import radar_sources as sources
from .responses import pdf_lines
from .workbench import Edition, active, get_case, parsed

SUFFIX = re.compile(r"(?:的?公开招标公告|的?招标公告|的?采购公告|竞争性磋商公告|竞争性谈判公告|询价公告|(?:公开招标)?中标[（(]成交[）)](?:结果)?公告|(?:中标|成交|采购)(?:结果)?公(?:告|示)|采购结果公示)$")
BUYER = re.compile(r"^(?:采购人(?:名称)?|采购单位)\s*[:：]\s*")
NAME = re.compile(r"^(?:[一二三四五六七八九十\d]+[、.．]\s*)?(?:采购项目名称|招标项目名称|项目名称|工程名称)\s*[：:]\s*([^。；;，,]{2,180})")


def normalize(text):
    return re.sub(r"[\s\-—－_（）()【】\[\]《》“”\"、，,：:。.]","",unicodedata.normalize("NFKC",text or "")).casefold()


def clean_name(text):
    plain=unicodedata.normalize("NFKC",text or "").strip()
    plain=re.sub(r"[（(]\s*(?:项目编号|采购编号|招标编号)\s*[:：].*?[）)]","",plain).strip()
    text=normalize(SUFFIX.sub("",plain))
    return text if len(text)>=6 else ""


def clean_code(text):
    # Keep the separators and package suffix in project codes.
    return re.sub(r"\s+","",unicodedata.normalize("NFKC",text or "")).replace("－","-").replace("—","-").upper()


def buyer(text):
    return normalize(BUYER.sub("",text or ""))


def codes_for(title, details):
    result={clean_code(c) for c in sources.CODE.findall(title)}
    if details.get("code"):
        result.add(clean_code(details["code"]))
    return result-{""}


def case_keys(db,case):
    _,pack=general.pack(db,case["id"])
    form=pack.get("basis",{})
    codes={clean_code(form.get("project_no",""))}
    names={clean_name(case["name"])}
    buyers={buyer(form.get("buyer",""))}
    for link in case.get("radar_refs",[]):
        row=db.execute("SELECT title,buyer,details FROM radar_notices WHERE id=? AND kind!='结果'",(link.get("id",""),)).fetchone()
        if row:
            title,unit,raw=row
            data=json.loads(raw)
            codes.update(codes_for(title,data));names.update([clean_name(title),clean_name(data.get("project_name",""))]);buyers.add(buyer(unit))
    original=active(case,"招标文件")
    if original:
        for ev in pdf_lines(original,parsed(db,original)):
            if ev["method"]=="ocr":
                continue
            codes.update(codes_for(ev["quote"],{}))
            match=NAME.match(ev["quote"])
            if match:
                names.add(clean_name(match[1]))
    return codes-{""},names-{""},buyers-{""}


def matches(db,edition,cid):
    case=get_case(db,cid)
    if case["edition"]!=edition:
        raise HTTPException(404,"本版本没有该投标项目")
    codes,names,buyers=case_keys(db,case)
    candidates=[]
    total=0
    for nid,title,url,source,unit,published,raw in db.execute(
            "SELECT id,title,url,source,buyer,published,details FROM radar_notices WHERE kind='结果' ORDER BY published DESC,id"):
        total+=1
        data=json.loads(raw)
        ids=codes_for(title,data)
        exact=sorted(codes & ids)
        named=bool(names & {clean_name(title),clean_name(data.get("project_name",""))})
        same_buyer=bool(buyer(unit) and buyer(unit) in buyers)
        if codes and ids and not exact:
            continue
        if not exact and not (named and same_buyer):
            continue
        reason=["项目编号相同："+", ".join(exact)] if exact else []
        if named:reason.append("项目名称匹配")
        if same_buyer:reason.append("采购人一致")
        if exact and buyers and buyer(unit) and not same_buyer:reason.append("采购人名称存在差异，须核原文")
        candidates.append({"id":nid,"title":title,"url":url,"source":sources.SOURCES[source][0],"buyer":unit,
                           "published":published,"reason":reason,"exact_code":bool(exact),"checked":data.get("checked","")})
    candidates.sort(key=lambda item:not item["exact_code"])
    return {"name":case["name"],"total_checked":total,"items":candidates,"has_buyer":bool(buyers),"has_code":bool(codes)}


def router(store):
    api=APIRouter(prefix="/api/awards")

    @api.get("/{edition}/cases/{cid}")
    def search(edition:Edition,cid:str):
        with store.connect() as db:
            db.execute("BEGIN")
            return matches(db,edition,cid)
    return api
