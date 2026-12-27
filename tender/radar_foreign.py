"""Public overseas adapters using the publishers' documented APIs."""
from datetime import datetime, timedelta
from hashlib import sha256
from io import BytesIO
import gzip
import json
import re
from urllib.request import Request, urlopen

from .radar_catalog import ALPHA3, COUNTRIES, first_date

UK_ENDPOINT="https://www.find-tender.service.gov.uk/api/1.0/ocdsReleasePackages?limit=75"
BOAMP_ENDPOINT="https://boamp-datadila.opendatasoft.com/api/explore/v2.1/catalog/datasets/boamp/records?limit=50&order_by=dateparution%20DESC&select=idweb,objet,dateparution,datelimitereponse,nomacheteur,titulaire,type_procedure,nature,etat,descripteur_libelle,type_marche"
TED_ENDPOINT="https://api.ted.europa.eu/v3/notices/search"
FIELDS=["publication-number","publication-date","notice-title","buyer-name","place-of-performance-country-lot",
        "deadline-receipt-tender-date-lot","main-classification-proc","notice-type","buyer-country","estimated-value-proc","estimated-value-cur-proc","form-type"]
PORTALS={"uk":("英国 Find a Tender","https://www.find-tender.service.gov.uk/Search","海外"),
         "ted":("欧盟 TED","https://ted.europa.eu/en/","海外"),
         "boamp":("法国 BOAMP","https://www.boamp.fr/","海外")}

def json_request(url,payload=None):
    request=Request(url,data=json.dumps(payload).encode() if payload else None,
                    headers={"User-Agent":"TenderReader/1.0","Content-Type":"application/json","Accept":"application/json"})
    with urlopen(request,timeout=15) as res:
        if res.url.split("/")[2]!=url.split("/")[2]:raise ValueError("官方接口意外跳转")
        data=res.read(8_000_001)
    if data.startswith(b"\x1f\x8b") and len(data)<=8_000_000:
        with gzip.GzipFile(fileobj=BytesIO(data)) as stream:
            data=stream.read(8_000_001)
    if len(data)>8_000_000:raise ValueError("来源响应超过大小上限")
    return json.loads(data)

def text(value):
    if isinstance(value,dict):
        for code in ("eng","ENG","en"):
            if value.get(code):return text(value[code])
        return next((s for entry in value.values() if (s:=text(entry))),"")
    if isinstance(value,list):return " / ".join(dict.fromkeys(s for v in value if (s:=text(v))))[:450]
    return str(value).strip() if value is not None else ""

def unique(value):
    if isinstance(value,list):
        keys={text(e) for e in value if text(e)}
        return next(iter(keys)) if len(keys)==1 else ""
    return text(value)

def amount(value):
    try:
        v=float(value)
        return v if 0<=v<1e19 else None
    except (ValueError,TypeError):return None

def time_to_cst(s,cst):
    try:
        t=datetime.fromisoformat(s)
        return t.astimezone(cst).strftime("%Y-%m-%d %H:%M") if t.tzinfo else ""
    except (ValueError,TypeError):return ""

def row(source,url,kind,stamp,title,buyer,detail):
    if not title or not stamp:return None
    countries=detail.get("countries",[])
    names="、".join(COUNTRIES[c]["name"] for c in countries)
    return dict(id=sha256(url.encode()).hexdigest()[:24],source=source,url=url,title=title[:500],region=names[:80],
                buyer=buyer[:250],kind=kind,published=stamp,details=json.dumps(detail,ensure_ascii=False))

def parse_uk(payload,cst,checked):
    items=[]
    for v in payload.get("releases",[]):
        code=v.get("id","")
        if not re.fullmatch(r"\d{1,8}-20\d{2}",code):continue
        t=v.get("tender") or {}
        tags=v.get("tag",[])
        if "tender" in tags or "tenderUpdate" in tags or "tenderAmendment" in tags:
            kind="招标" if "tender" in tags else "更正"
        elif any(tag in tags for tag in ("award","awardUpdate","contract","contractUpdate")):kind="结果"
        else:continue
        value=t.get("value") or {}
        cpv=[x.get("classification",{}).get("id") for x in t.get("items",[]) if x.get("classification",{}).get("scheme")=="CPV"]
        deadline=time_to_cst((t.get("tenderPeriod") or {}).get("endDate"),cst) if kind=="招标" else ""
        mode={"open":"公开招标","selective":"邀请招标","limited":"限制性招标","direct":"直接采购"}.get(t.get("procurementMethod"),"")
        contract=t.get("contractPeriod") or {}
        raw_days=contract.get("durationInDays")
        if not isinstance(raw_days,int) or raw_days<0:raw_days=None
        contract_text=str(raw_days)+"天" if raw_days is not None else " 至 ".join(x for key in ("startDate","endDate") if (x:=first_date(contract.get(key))))
        budget=amount(value.get("amount"))
        currency=text(value.get("currency"))
        award_values=[a.get("value") or {} for a in v.get("awards",[]) if a.get("status") in ("active","complete") and a.get("value")]
        award_amount=amount(award_values[0].get("amount")) if len(award_values)==1 else None
        if kind=="结果" and award_amount is not None:currency=text(award_values[0].get("currency"))
        d={"code":text(t.get("id") or code),"countries":["GB"],"checked":checked,"category":text(t.get("mainProcurementCategory")),
           "contract_type":str(t.get("mainProcurementCategory","")),"budget_value":budget if kind!="结果" else None,
           "award_value":award_amount,"currency":currency,"budget":f"{budget:,.2f} {currency}" if budget is not None and currency and kind!="结果" else "",
           "method":mode,"deadline":deadline,"deadline_evidence":text((t.get("tenderPeriod") or {}).get("endDate")) if deadline else "",
           "cpv":[x for x in cpv if x],"contract":contract_text,"contract_days":raw_days,
           "attachment":"有附件" if t.get("documents") else "",
           "winner":" / ".join(dict.fromkeys(text(s.get("name")) for a in v.get("awards",[]) for s in a.get("suppliers",[]) if s.get("name")))}
        record=row("uk","https://www.find-tender.service.gov.uk/Notice/"+code,kind,time_to_cst(v.get("date"),cst),
                   text(t.get("title")),text((v.get("buyer") or {}).get("name")),d)
        if record:items.append(record)
    return items

def parse_ted(payload,checked):
    items=[]
    for v in payload.get("notices",[]):
        code=v.get("publication-number","")
        if not re.fullmatch(r"\d{1,8}-20\d{2}",code):continue
        form=v.get("form-type")
        kind={"competition":"招标","result":"结果","change":"更正","planning":"采购意向"}.get(form)
        if not kind:continue
        def codes(field):
            values=v.get(field) or []
            return values if isinstance(values,list) else [values]
        countries=list(dict.fromkeys(ALPHA3[c] for c in codes("place-of-performance-country-lot") if c in ALPHA3))
        stamp=first_date(v.get("publication-date"))
        deadline=first_date(unique(v.get("deadline-receipt-tender-date-lot"))) if kind=="招标" else ""
        budget=amount(unique(v.get("estimated-value-proc"))) if kind=="招标" else None
        cur=unique(v.get("estimated-value-cur-proc"))
        d={"code":code,"countries":countries,"checked":checked,
           "budget_value":budget,"budget":f"{budget:,.2f} {cur}" if budget is not None and cur else "","currency":cur,
           "deadline":deadline,"deadline_evidence":unique(v.get("deadline-receipt-tender-date-lot")) if deadline else "",
           "cpv":codes("main-classification-proc")}
        record=row("ted","https://ted.europa.eu/en/notice/-/detail/"+code,kind,stamp,text(v.get("notice-title")),text(v.get("buyer-name")),d)
        if record:items.append(record)
    return items

def parse_boamp(payload,cst,checked):
    items=[]
    for notice in payload.get("results",[]):
        code=notice.get("idweb") or ""
        if not re.fullmatch(r"\d{2}-\d{1,9}",code):continue
        nature=notice.get("nature")
        kind={"APPEL_OFFRE":"招标","ATTRIBUTION":"结果","PREINFORMATION":"采购意向"}.get(nature)
        if notice.get("etat")=="RECTIFICATIF":kind="更正"
        if not kind:continue
        types=notice.get("type_marche") or []
        contract={"TRAVAUX":"works","FOURNITURES":"goods","SERVICES":"services"}.get(unique(types),"")
        cutoff=time_to_cst(notice.get("datelimitereponse"),cst) if kind=="招标" else ""
        d={"code":code,"countries":["FR"],"checked":checked,"deadline":cutoff,
           "deadline_evidence":text(notice.get("datelimitereponse")) if cutoff else "",
           "category":text(notice.get("descripteur_libelle")),"contract_type":contract,
           "method":{"OUVERT":"公开招标","RESTREINT":"限制性招标"}.get(notice.get("type_procedure"),""),
           "winner":text(notice.get("titulaire"))}
        item=row("boamp","https://www.boamp.fr/pages/avis/?q=idweb:"+code,kind,first_date(notice.get("dateparution")),
                 text(notice.get("objet")),text(notice.get("nomacheteur")),d)
        if item:items.append(item)
    return items

def fetch_feed(source,cst,checked):
    if source=="uk":return parse_uk(json_request(UK_ENDPOINT),cst,checked)
    if source=="boamp":return parse_boamp(json_request(BOAMP_ENDPOINT),cst,checked)
    lower=(datetime.now(cst)-timedelta(days=7)).strftime("%Y%m%d")
    args={"query":"publication-date >= "+lower+" SORT BY publication-date DESC", "fields":FIELDS,
          "limit":50,"page":1,"scope":"ALL","checkQuerySyntax":False}
    return parse_ted(json_request(TED_ENDPOINT,args),checked)
