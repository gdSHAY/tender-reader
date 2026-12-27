"""Bid discovery, saved views and handoff into the existing review workspace."""
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from io import BytesIO
from uuid import uuid4
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
from pydantic import BaseModel, Field

from .export import text_cell
from . import radar_sources as sources, radar_catalog as catalog
from .workbench import Edition, blank, get_case, insert_case, save, XLSX

class Filters(BaseModel):
    industry:str=Field("",max_length=24)
    places:str=Field("",max_length=9000)
    project:str=Field("",max_length=150)
    code:str=Field("",max_length=100)
    buyer:str=Field("",max_length=100)
    winner:str=Field("",max_length=100)
    category:str=Field("",max_length=100)
    qualification:str=Field("",max_length=180)
    contract_keyword:str=Field("",max_length=150)
    method:str=Field("",max_length=32)
    contract_type:str=Field("",pattern=r"^(|works|goods|services)$")
    sme:str=Field("",pattern=r"^(|yes|no)$")
    bond_keyword:str=Field("",max_length=80)
    joint:str=Field("",pattern=r"^(|yes|no|unknown)$")
    checked:str=Field("",pattern=r"^(|yes|no)$")
    attachment:str=Field("",pattern=r"^(|yes)$")
    price_basis:str=Field("budget",pattern=r"^(budget|ceiling|award)$")
    currency:str=Field("CNY",pattern=r"^[A-Z]{3}$")
    price_min:str=Field("",pattern=r"^(|\d{1,17}(\.\d{1,2})?)$")
    price_max:str=Field("",pattern=r"^(|\d{1,17}(\.\d{1,2})?)$")
    duration_min:str=Field("",pattern=r"^(|\d{1,5})$")
    duration_max:str=Field("",pattern=r"^(|\d{1,5})$")
    published_from:str=Field("",pattern=r"^(|20\d\d-\d\d-\d\d)$")
    published_to:str=Field("",pattern=r"^(|20\d\d-\d\d-\d\d)$")
    deadline_from:str=Field("",pattern=r"^(|20\d\d-\d\d-\d\d)$")
    deadline_to:str=Field("",pattern=r"^(|20\d\d-\d\d-\d\d)$")
    order:str=Field("latest",pattern=r"^(latest|deadline|price_asc|price_desc)$")

    q:str=Field("",max_length=150)
    source:str=Field("",max_length=45)
    source_ids:str=Field("",max_length=600)
    region:str=Field("",max_length=80)
    kind:str=Field("",max_length=16)
    scope:str=Field("all",pattern="^(all|star|case|due)$")

class Saved(BaseModel):
    name:str=Field(min_length=1,max_length=50)
    filters:Filters

class Star(BaseModel):
    starred:bool

class Note(BaseModel):
    note:str=Field(max_length=2000)

class LinkCase(BaseModel):
    case_id:str=Field("",max_length=40)

class PortalSelection(BaseModel):
    add:list[str]=Field(default_factory=list,max_length=200)
    remove:list[str]=Field(default_factory=list,max_length=200)

def saved_portals(db,edition):
    return [url for (url,) in db.execute(
        "SELECT url FROM radar_workspace_portals WHERE edition=? ORDER BY rowid",(edition,))]

class Complete(BaseModel):
    ids:list[str]=Field(min_length=1,max_length=12)

def meta_field(name):
    return "json_extract(meta,'$."+name+"')"

def order_by(filters):
    price=meta_field(filters.price_basis)
    comparable="CASE WHEN "+meta_field("currency")+"=? THEN "+price+" END"
    if filters.order in {"price_asc","price_desc"}:
        return (comparable+(" DESC" if filters.order=="price_desc" else " ASC")+" NULLS LAST,published DESC,id",[filters.currency])
    if filters.order=="deadline":
        return ("NULLIF("+meta_field("deadline")+",'') ASC NULLS LAST,published DESC,id",[])
    return ("published DESC,id",[])

def validate_ranges(filters):
    for low,high,is_numeric in ((filters.price_min,filters.price_max,True),(filters.duration_min,filters.duration_max,True),
                                (filters.published_from,filters.published_to,False),(filters.deadline_from,filters.deadline_to,False)):
        if low and high and (float(low)>float(high) if is_numeric else low>high):
            raise HTTPException(422,"范围起点应早于终点或小于上限")

def selected_sources(value):
    keys=list(dict.fromkeys(key.strip() for key in value.split(",") if key.strip()))
    if any(key not in sources.BID_SOURCES for key in keys):
        raise HTTPException(422,"来源不支持自动同步，请从来源清单选择")
    return keys

def query_parts(filters):
    validate_ranges(filters)
    terms=["is_bid_notice(source,kind,title)=1"];args=[]
    chosen=selected_sources(filters.source_ids)
    if chosen:
        terms.append("source IN ("+",".join("?" for _ in chosen)+")")
        args.extend(chosen)
    for field in (("region","kind") if chosen else ("source","region","kind")):
        val=getattr(filters,field)
        if val:
            terms.append(field+"=?");args.append(val)
    for token in filters.q.split():
        terms.append("instr(lower(title||' '||buyer||' '||region||' '||coalesce("+meta_field("project")+",'')||' '||coalesce("+meta_field("code")+",'')),lower(?))>0")
        args.append(token)
    if filters.scope=="star":terms.append("starred=1")
    if filters.scope=="case":terms.append("case_id<>''")
    if filters.scope=="due":
        t=datetime.now(sources.CST)
        terms.append("json_extract(details,'$.deadline') BETWEEN ? AND ?")
        args.extend([t.strftime("%Y-%m-%d %H:%M"),(t+timedelta(days=7)).strftime("%Y-%m-%d %H:%M")])
    if filters.places:terms.append("place_match(meta,?)=1");args.append(filters.places)
    if filters.industry:
        terms.append("EXISTS(SELECT 1 FROM json_each(meta,'$.industry') WHERE value=?)");args.append(filters.industry)
    for key,columns in (("project",("title",meta_field("project"))),("code",(meta_field("code"),)),("buyer",("buyer",)),("winner",(meta_field("winner"),)),
                        ("category",(meta_field("category"),)),("qualification",(meta_field("qualification"),)),("contract_keyword",(meta_field("contract"),)),("bond_keyword",(meta_field("bond"),))):
        keyword=getattr(filters,key)
        if keyword:
            terms.append("instr(lower("+"||' '||".join("coalesce("+c+",'')" for c in columns)+"),lower(?))>0")
            args.append(keyword)
    for key in ("method","contract_type","joint","attachment","sme"):
        value=getattr(filters,key)
        if value:
            terms.append(meta_field(key)+"=?");args.append("有附件" if key=="attachment" else "" if key=="joint" and value=="unknown" else value)
    if filters.checked:terms.append(meta_field("checked")+"=?");args.append(int(filters.checked=="yes"))
    if filters.price_min or filters.price_max:
        terms.append(meta_field("currency")+"=?");args.append(filters.currency)
    for low,high,column,numeric in ((filters.price_min,filters.price_max,meta_field(filters.price_basis),True),
                                    (filters.duration_min,filters.duration_max,meta_field("duration"),True),
                                    (filters.published_from,filters.published_to,"substr(published,1,10)",False),
                                    (filters.deadline_from,filters.deadline_to,"nullif(substr("+meta_field("deadline")+",1,10),'')",False)):
        if low:terms.append(column+">=?");args.append(float(low) if numeric else low)
        if high:terms.append(column+"<=?");args.append(float(high) if numeric else high)
    return (" WHERE "+" AND ".join(terms) if terms else ""),args

def rowdict(cursor):
    names=[c[0] for c in cursor.description]
    return [dict(zip(names,row)) for row in cursor]

# Public source metadata is shared; follow-up decisions belong to one edition.
DESK = """(SELECT n.id,n.source,n.url,n.title,n.region,n.buyer,n.kind,n.published,n.details,
           tender_index(n.title,n.buyer,n.region,n.kind,n.source,n.details) meta,
           coalesce(m.starred,0) starred,coalesce(m.note,'') note,coalesce(m.case_id,'') case_id
           FROM radar_notices n LEFT JOIN radar_workspace_marks m ON m.notice_id=n.id AND m.edition=?)"""

def register(db):
    catalog.register(db)
    db.create_function("is_bid_notice",3,sources.is_bid_notice,deterministic=True)

def notice(db,id,edition):
    register(db)
    records=rowdict(db.execute("SELECT * FROM "+DESK+" WHERE id=?",(edition,id)))
    if not records:raise HTTPException(404,"公告不存在")
    n=records[0];n["details"]=json.loads(n["details"]);n["meta"]=json.loads(n["meta"])
    return n

def sync_public(store, channel_ids=None):
    if not store.radar_sync_lock.acquire(blocking=False):raise HTTPException(409,"已有同步正在进行")
    try:
        results=sources.sync_channels(channel_ids or list(sources.BID_SOURCES))
        added=0; stamp=sources.now()
        with store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            for channel,rows,error in results:
                bid_rows=[r for r in rows if sources.is_bid_notice(r["source"],r["kind"],r["title"])]
                for r in bid_rows:
                    inserted=db.execute("""INSERT INTO radar_notices(id,source,url,title,region,buyer,kind,published)
                        VALUES(:id,:source,:url,:title,:region,:buyer,:kind,:published) ON CONFLICT(id) DO NOTHING""",r).rowcount
                    if r.get("details"):
                        if r["source"] in sources.overseas.PORTALS:
                            db.execute("UPDATE radar_notices SET details=? WHERE id=?",(r["details"],r["id"]))
                        else:
                            db.execute("UPDATE radar_notices SET details=json_patch(?,details) WHERE id=?",(r["details"],r["id"]))
                    added+=inserted
                    if not inserted:
                        db.execute("UPDATE radar_notices SET title=:title,region=:region,buyer=:buyer,published=:published WHERE id=:id",r)
                db.execute("""INSERT INTO radar_health VALUES(?,?,?,?,?) ON CONFLICT(source) DO UPDATE SET
                    checked=excluded.checked,success=coalesce(excluded.success,radar_health.success),
                    error=excluded.error,found=CASE WHEN excluded.error='' THEN excluded.found ELSE radar_health.found END""",
                    (channel,stamp,None if error else stamp,error,len(bid_rows)))
        return {"added":added,"success":sum(not e for _,_,e in results),"channels":len(results),"checked":stamp}
    finally:store.radar_sync_lock.release()


def radar_router(store):
    api=APIRouter(prefix="/api/radar")
    store.radar_sync_lock=threading.Lock()
    with store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE IF NOT EXISTS radar_notices(
            id TEXT PRIMARY KEY, source TEXT NOT NULL,url TEXT NOT NULL UNIQUE,title TEXT NOT NULL,
            region TEXT NOT NULL,buyer TEXT NOT NULL,kind TEXT NOT NULL,published TEXT NOT NULL,
            starred INTEGER NOT NULL DEFAULT 0,note TEXT NOT NULL DEFAULT '',case_id TEXT NOT NULL DEFAULT '',
            details TEXT NOT NULL DEFAULT '{}')""")
        db.execute("CREATE INDEX IF NOT EXISTS radar_date ON radar_notices(published DESC,id)")
        db.execute("CREATE TABLE IF NOT EXISTS radar_health(source TEXT PRIMARY KEY,checked TEXT,success TEXT,error TEXT,found INTEGER)")
        db.execute("CREATE TABLE IF NOT EXISTS radar_views(id TEXT PRIMARY KEY,name TEXT NOT NULL UNIQUE,filters TEXT NOT NULL)")
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='radar_workspace_marks'").fetchone():
            db.execute("""CREATE TABLE radar_workspace_marks(
                edition TEXT NOT NULL,notice_id TEXT NOT NULL,starred INTEGER NOT NULL DEFAULT 0,
                note TEXT NOT NULL DEFAULT '',case_id TEXT NOT NULL DEFAULT '',PRIMARY KEY(edition,notice_id))""")
            db.execute("""INSERT INTO radar_workspace_marks SELECT 'engineering',id,starred,note,case_id
                       FROM radar_notices WHERE starred<>0 OR note<>'' OR case_id<>''""")
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='radar_workspace_views'").fetchone():
            db.execute("""CREATE TABLE radar_workspace_views(id TEXT PRIMARY KEY,name TEXT NOT NULL,
                       filters TEXT NOT NULL,edition TEXT NOT NULL,UNIQUE(edition,name))""")
            db.execute("INSERT INTO radar_workspace_views SELECT id,name,filters,'engineering' FROM radar_views")
        db.execute("""CREATE TABLE IF NOT EXISTS radar_workspace_portals(
            edition TEXT NOT NULL,url TEXT NOT NULL,PRIMARY KEY(edition,url))""")

    @api.get("/catalog")
    def filters_catalog():
        return catalog.catalog()

    @api.get("/overview")
    def overview(edition:Edition="engineering"):
        with store.connect() as db:
            register(db)
            total,stars,linked=db.execute("SELECT count(*),coalesce(sum(starred),0),count(nullif(case_id,'')) FROM "+DESK+" WHERE is_bid_notice(source,kind,title)=1",(edition,)).fetchone()
            regions=[r[0] for r in db.execute("SELECT DISTINCT region FROM radar_notices WHERE region<>'' AND is_bid_notice(source,kind,title)=1 ORDER BY region")]
            health={r["source"]:r for r in rowdict(db.execute("SELECT * FROM radar_health"))}
            cached=dict(db.execute("SELECT source,count(*) FROM radar_notices WHERE is_bid_notice(source,kind,title)=1 GROUP BY source"))
            channels=[]
            for key in sources.BID_SOURCES:
                label,url,kind=sources.SOURCES[key]
                state={x:y for x,y in health.get(key,{}).items() if x!="source"}
                channels.append(dict(id=key,name=label,url=url,kind=kind,cached=cached.get(key,0),
                                     market="overseas" if key in sources.overseas.PORTALS else "domestic",**state))
            views=rowdict(db.execute("SELECT id,name,filters FROM radar_workspace_views WHERE edition=? ORDER BY rowid",(edition,)))
            for v in views:v["filters"]=json.loads(v["filters"])
            spots=[]
            for k in sources.BID_SOURCES:
                spots+=rowdict(db.execute("SELECT id,title,source,published FROM radar_notices WHERE source=? AND is_bid_notice(source,kind,title)=1 ORDER BY published DESC,id LIMIT 3",(k,)))
            return dict(total=total,stars=stars,linked=linked,regions=regions,channels=channels,views=views,spots=spots,portals=saved_portals(db,edition),
                        cases=db.execute("SELECT count(*) FROM review_cases WHERE edition=?",(edition,)).fetchone()[0],now=sources.now())

    @api.put("/portals")
    def save_portals(data:PortalSelection,edition:Edition="engineering"):
        add=set(data.add)
        if not add.issubset(catalog.portal_urls()):
            raise HTTPException(422,"请选择来源目录中的官网")
        with store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.executemany("DELETE FROM radar_workspace_portals WHERE edition=? AND url=?",
                           ((edition,url) for url in dict.fromkeys(data.remove)))
            db.executemany("INSERT OR IGNORE INTO radar_workspace_portals(edition,url) VALUES(?,?)",
                           ((edition,url) for url in dict.fromkeys(data.add)))
            return {"portals":saved_portals(db,edition)}

    @api.post("/sync")
    def sync(source_ids:str=Query("",max_length=600)):
        return sync_public(store,selected_sources(source_ids))

    def list_rows(db,f,page,size,edition):
        register(db)
        clause,args=query_parts(f)
        count=db.execute("SELECT count(*) FROM "+DESK+clause,[edition,*args]).fetchone()[0]
        page=min(page,max(1,(count+size-1)//size))
        order, order_args=order_by(f)
        rows=rowdict(db.execute("SELECT id,source,url,title,buyer,region,kind,published,starred,case_id,meta,"
                               "json_extract(details,'$.deadline') deadline FROM "+DESK+clause+
                               " ORDER BY "+order+" LIMIT ? OFFSET ?",[edition,*args,*order_args,size,(page-1)*size]))
        for n in rows:n["meta"]=json.loads(n["meta"])
        return dict(items=rows,total=count,page=page,size=size)
    @api.get("/notices")
    def notices(edition:Edition="engineering",filters:Filters=Depends(),page:int=Query(1,ge=1),size:int=Query(12,ge=1,le=100)):
        with store.connect() as db:return list_rows(db,filters,page,size,edition)

    @api.get("/notices/{id}")
    def get_notice(id:str,edition:Edition="engineering"):
        with store.connect() as db:return notice(db,id,edition)

    @api.post("/notices/{id}/inspect")
    def inspect(id:str,edition:Edition="engineering"):
        with store.connect() as db:n=notice(db,id,edition)
        if n["source"] in sources.overseas.PORTALS:return n
        try:d=sources.detail(sources.fetch(n["url"]), n["kind"])
        except Exception as exc:raise HTTPException(502,"来源详情暂时无法读取，已保留原缓存。") from exc
        with store.connect() as db:
            if n["source"]=="beijing-works":
                for field in ("code","method","contract_type"):
                    d[field]=d.get(field) or n["details"].get(field,"")
            db.execute("UPDATE radar_notices SET details=? WHERE id=?",(json.dumps(d,ensure_ascii=False),id))
            return notice(db,id,edition)

    @api.post("/details/complete")
    def complete(data:Complete,edition:Edition="engineering"):
        def refresh(ident):
            try:
                with store.connect() as db:n=notice(db,ident,edition)
                if n["details"].get("checked"):return "cached"
                inspect(ident,edition)
                return "updated"
            except HTTPException:return "unavailable"
        with ThreadPoolExecutor(max_workers=3) as pool:
            status=list(pool.map(refresh,dict.fromkeys(data.ids)))
        return {key:status.count(key) for key in ("cached","updated","unavailable")}

    @api.put("/notices/{id}/star")
    def star(id:str,data:Star,edition:Edition="engineering"):
        with store.connect() as db:
            notice(db,id,edition);db.execute("INSERT INTO radar_workspace_marks(edition,notice_id,starred) VALUES(?,?,?) ON CONFLICT(edition,notice_id) DO UPDATE SET starred=excluded.starred",(edition,id,data.starred));return notice(db,id,edition)

    @api.put("/notices/{id}/note")
    def note(id:str,data:Note,edition:Edition="engineering"):
        with store.connect() as db:
            notice(db,id,edition);db.execute("INSERT INTO radar_workspace_marks(edition,notice_id,note) VALUES(?,?,?) ON CONFLICT(edition,notice_id) DO UPDATE SET note=excluded.note",(edition,id,data.note));return notice(db,id,edition)

    @api.post("/notices/{id}/case")
    def convert(id:str,data:LinkCase,edition:Edition="engineering"):
        with store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            n=notice(db,id,edition)
            if n["case_id"]:
                if data.case_id and data.case_id!=n["case_id"]:raise HTTPException(409,"这条公告已关联其他标段")
                return {"case_id":n["case_id"]}
            if data.case_id:
                case=get_case(db,data.case_id)
                if case["edition"]!=edition:raise HTTPException(409,"请选择当前版本内的项目")
            else:
                case=blank(n["title"][:120],edition)
                insert_case(db,case)
            case.setdefault("radar_refs",[]).append({"id":id,"url":n["url"],"title":n["title"],"published":n["published"]})
            case["version"]+=1;save(db,case)
            db.execute("INSERT INTO radar_workspace_marks(edition,notice_id,case_id) VALUES(?,?,?) ON CONFLICT(edition,notice_id) DO UPDATE SET case_id=excluded.case_id",(edition,id,case["id"]))
            return {"case_id":case["id"]}

    @api.post("/views")
    def add_view(data:Saved,edition:Edition="engineering"):
        validate_ranges(data.filters)
        selected_sources(data.filters.source_ids)
        name=data.name.strip()
        if not name:raise HTTPException(400,"请给筛选方案命名")
        with store.connect() as db:
            db.execute("""INSERT INTO radar_workspace_views VALUES(?,?,?,?) ON CONFLICT(edition,name) DO UPDATE SET filters=excluded.filters""",
                       (uuid4().hex,name,data.filters.model_dump_json(),edition))
        return {"ok":True}

    @api.delete("/views/{id}")
    def remove(id:str,edition:Edition="engineering"):
        with store.connect() as db:db.execute("DELETE FROM radar_workspace_views WHERE id=? AND edition=?",(id,edition))
        return {"ok":True}

    @api.get("/export")
    def export(filters:Filters=Depends(),edition:Edition="engineering"):
        clause,args=query_parts(filters)
        order, order_args=order_by(filters)
        wb=Workbook();s=wb.active;s.title="公告清单"
        text_cell(s,["公告","类型","发布","地区","采购人","渠道","截止时间（北京时间）","关注","已关联标段","跟进备注","来源链接","项目编号","采购方式","预算","币种","最高限价","中标金额","履约要求","合同天数","省份/地区","城市","行业编号"])
        with store.connect() as db:
            register(db)
            for n in rowdict(db.execute("SELECT * FROM "+DESK+clause+" ORDER BY "+order,[edition,*args,*order_args])):
                m=json.loads(n["meta"])
                text_cell(s,[n["title"],n["kind"],n["published"],n["region"],n["buyer"],sources.SOURCES[n["source"]][0],
                             json.loads(n["details"]).get("deadline",""),"是" if n["starred"] else "否","是" if n["case_id"] else "否",n["note"],n["url"],m["code"],m["method"],m["budget"],m["currency"],m["ceiling"],m["award"],m["contract"],m["duration"],m["province"] or n["region"],m["city"],"、".join(m["industry"])])
                link=s.cell(s.max_row,11)
                link.hyperlink=n["url"]
                link.style="Hyperlink"
        for i,w in enumerate([60,12,20,14,38,20,26,10,16,40,75],1):s.column_dimensions[get_column_letter(i)].width=w
        for c in s[1]:c.font=Font(bold=True,color="FFFFFF");c.fill=PatternFill("solid",fgColor="173C3A")
        s.freeze_panes="A2";s.auto_filter.ref=s.dimensions
        out=BytesIO();wb.save(out)
        return Response(out.getvalue(),media_type=XLSX,headers={"Content-Disposition":'attachment; filename="bid-radar.xlsx"'})
    return api
