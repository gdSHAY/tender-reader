"""Bounded local matching for two selected respondent documents."""
from collections import Counter, defaultdict
from difflib import SequenceMatcher
import json
import unicodedata
from fastapi import HTTPException
from .responses import pdf_lines
from .workbench import active, get_case, parsed, scoped_file

ROLES={"投标函","技术标","资格附件"}
COMMON=("我方完全响应招标文件的各项要求","我单位完全响应招标文件的各项要求","投标人须知前附表",
        "法定代表人或其授权代表","法定代表人或授权代表","投标人须对提交的投标文件的真实性负责",
        "投标人应按照招标文件的要求编制投标文件","中华人民共和国政府采购法第二十二条","我单位承诺所提供的所有材料均真实有效")

def scoped(db,edition,cid):
    case=get_case(db,cid)
    if case["edition"]!=edition:raise HTTPException(404,"本版本未找到所选项目")
    return case

def documents(db,edition,cid):
    scoped(db,edition,cid)
    result=[]
    for raw, in db.execute("SELECT body FROM review_cases WHERE edition=? ORDER BY rowid DESC",(edition,)):
        c=json.loads(raw)
        for f in reversed(c["files"]):
            if f["slot"] in ROLES:
                result.append(dict(id=f["id"],case=c["id"],project=c["name"],name=f["name"],slot=f["slot"],version=f["version"]))
    return result

def chunks(db,case,file):
    rows=[];seen=set()
    for ev in pdf_lines(file,parsed(db,file)):
        chars=[];offsets=[]
        for i,ch in enumerate(ev["quote"]):
            for folded in unicodedata.normalize("NFKC",ch).casefold():
                if folded.isalnum():chars.append(folded);offsets.append(i)
        value="".join(chars)
        if len(value)<14:continue
        for start in range(0,max(1,len(value)-20),430):
            end=min(start+460,len(value));key=(ev["page"],value[start:end])
            if key in seen:continue
            if len(rows)>=1800:return rows,True
            seen.add(key)
            rows.append((value[start:end],offsets[start:end],ev,case["id"]))
            if end==len(value):break
    return rows,False

def evidence(part,start,size):
    _,offsets,ev,cid=part
    return {**ev,"case":cid,"quote":ev["quote"][offsets[start]:offsets[start+size-1]+1]}

def shingles(text):
    return {text[i:i+7] for i in range(len(text)-6)}

def compare(db,edition,cid,left_id,other_id,right_id):
    lcase=scoped(db,edition,cid);rcase=scoped(db,edition,other_id)
    lf=scoped_file(lcase,left_id);rf=scoped_file(rcase,right_id)
    if lf["slot"] not in ROLES or rf["slot"] not in ROLES:raise HTTPException(422,"请选择响应文件")
    if cid==other_id and left_id==right_id:raise HTTPException(422,"请选择两个不同的响应文件或版本")
    left,a_cut=chunks(db,lcase,lf);right,b_cut=chunks(db,rcase,rf)
    postings=defaultdict(list)
    for j,b in enumerate(right):
        for g in shingles(b[0]):postings[g].append(j)
    templates=[];limited=a_cut or b_cut
    for case in {c["id"]:c for c in [lcase,rcase]}.values():
        file=active(case,"招标文件")
        if file:
            series,cut=chunks(db,case,file);templates.extend(p[0] for p in series);limited|=cut
    template_text="\n".join(templates)
    rows=[];seen=set();pairs=0
    for a in left:
        ranks=Counter()
        for g in shingles(a[0]):
            bucket=postings.get(g,())
            if len(bucket)>50:limited=True;continue
            ranks.update(bucket)
        if len(ranks)>10:limited=True
        for j,count in ranks.most_common(10):
            if count<2:continue
            b=right[j]
            matcher=SequenceMatcher(None,a[0],b[0],autojunk=False)
            blocks=matcher.get_matching_blocks()
            hit=max(blocks,key=lambda x:x.size);pairs+=1
            if hit.size>=14:
                ratio=2*sum(k.size for k in blocks)/(len(a[0])+len(b[0]))
                if ratio>=.62 or hit.size>=24:
                    excerpt=a[0][hit.a:hit.a+hit.size];key=(a[2]["page"],b[2]["page"],excerpt)
                    if key not in seen:
                        seen.add(key)
                        group="待核片段"
                        if excerpt in template_text:group="招标原文重复"
                        elif any(excerpt in x or (x in excerpt and len(x)>.70*len(excerpt)) for x in COMMON):group="常见格式用语"
                        rows.append(dict(category=group,similarity=round(ratio*100),characters=hit.size,
                                left=evidence(a,hit.a,hit.size),right=evidence(b,hit.b,hit.size)))
            if len(rows)>=60 or pairs>=3500:limited=True;break
        if len(rows)>=60 or pairs>=3500:break
    rows.sort(key=lambda x:(x["category"]!="待核片段",-x["characters"],x["left"]["page"]))
    return dict(left=lf["name"],right=rf["name"],rows=rows,limited=limited,pairs_checked=pairs,left_segments=len(left),right_segments=len(right))
