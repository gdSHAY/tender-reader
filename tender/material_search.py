"""Local company evidence retrieval by identifiers, Chinese bigrams and optional embeddings."""
from collections import Counter
import hashlib
import json
import math
import re
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import local_assistant as models
from .edition_general import pack


class Search(BaseModel):
    query: str = Field(min_length=1,max_length=600)
    model: str = Field("",max_length=180)


def normalized(text):
    return re.sub(r"\s+","",text.casefold())


def tokens(text):
    text=normalized(text)
    return Counter([text] if len(text)<2 else [text[i:i+2] for i in range(len(text)-1)])


def cosine(a,b):
    if len(a)!=len(b) or not a:return 0.0
    length=math.sqrt(sum(v*v for v in a)*sum(v*v for v in b))
    return sum(x*y for x,y in zip(a,b))/length if length else 0.0


def rank_text(query,items):
    q=normalized(query)
    keys=tokens(q)
    result={}
    for m in items:
        title,serial=normalized(m["title"]),normalized(m.get("reference",""))
        text=normalized(" ".join((title,serial,m["description"],m["kind"])))
        hits=sum((keys & tokens(text)).values())
        score=hits/max(1,sum(keys.values()))
        if serial and (serial==q or len(serial)>=2 and serial in q):
            score+=3
        if title and (q in title or title in q):score+=1
        if score:result[m["id"]]=score
    return result


def vectors(store,model,query,items):
    tags=models.ollama("tags").get("models",[])
    which=next((m for m in tags if m.get("name")==model),None)
    if not which or not which.get("digest") or which.get("remote_host") or which.get("remote_model"):
        raise HTTPException(422,"请选择具有本地权重的嵌入模型")
    meta=models.require_local_weights(model)
    if "embedding" not in meta.get("capabilities",[]):
        raise HTTPException(422,"此模型没有嵌入能力")
    def embed(batch):
        result=models.ollama("embed",{"model":model,"input":batch,"truncate":True},timeout=90)
        values=result.get("embeddings",[])
        if len(values)!=len(batch) or any(not row or not all(isinstance(n,(float,int)) and math.isfinite(n) for n in row) for row in values):
            raise HTTPException(502,"本机模型没有返回有效向量")
        return values
    q=embed([query])[0];dig=which["digest"];scores={}
    for offset in range(0,len(items),8):
        group=items[offset:offset+8];pending=[]
        with store.connect() as db:
            for m in group:
                text="\n".join((m["title"],m.get("reference",""),m["kind"],m["description"]))
                key=hashlib.sha256(text.encode()).hexdigest()
                cached=db.execute("SELECT vector FROM material_vectors WHERE model=? AND hash=?",(dig,key)).fetchone()
                if cached:scores[m["id"]]=cosine(q,json.loads(cached[0]))
                else:pending.append((key,m["id"],text))
        if pending:
            values=embed([x[2] for x in pending])
            with store.connect() as db:
                for (key,ident,_),vec in zip(pending,values):
                    scores[ident]=cosine(q,vec)
                    db.execute("INSERT OR IGNORE INTO material_vectors VALUES(?,?,?)",(dig,key,json.dumps(vec)))
    return scores


def router(store):
    api=APIRouter(prefix="/api/material-search")
    with store.connect() as db:
        db.execute("CREATE TABLE IF NOT EXISTS material_vectors(model TEXT,hash TEXT,vector TEXT NOT NULL,PRIMARY KEY(model,hash))")

    @api.post("/{cid}")
    def search(cid:str,data:Search):
        query=data.query.strip()
        if not query:raise HTTPException(422,"请输入证书编号、条款或方案关键词")
        with store.connect() as db:
            _,work=pack(db,cid)
            supplier=work["basis"].get("supplier","")
            if not supplier:raise HTTPException(422,"请先在商务标编制中保存投标主体")
            items=[json.loads(row[0]) for row in db.execute("SELECT body FROM general_materials WHERE json_extract(body,'$.supplier')=? ORDER BY id",(supplier,))]
        lex=rank_text(query,items);lists=[lex];semantic={}
        if data.model and items:
            semantic=vectors(store,data.model,query,items)
            lists.append({k:v for k,v in semantic.items() if v>0})
        fused=Counter()
        for values in lists:
            for i,ident in enumerate(sorted(values,key=lambda k:(-values[k],k))):
                fused[ident]+=1/(60+1+i)
        by_id={i["id"]:i for i in items};out=[]
        for ident,_ in fused.most_common(15):
            m=by_id[ident]
            method=["编号或关键词"] if ident in lex else []
            if semantic.get(ident,0)>0:method.append("本机语义检索")
            out.append({**{k:m.get(k,"") for k in ("id","title","reference","kind","revision","filename","expiry")},
                        "description":m["description"][:300],"methods":method})
        return {"supplier":supplier,"mode":"混合检索" if data.model else "关键词检索","items":out}
    return api
