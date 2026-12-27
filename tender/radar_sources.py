"""Public notice adapters. Fetch only listed government and university sources."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import re
from urllib.parse import urljoin, urlsplit
from urllib.request import Request, urlopen
from lxml import html

from . import radar_foreign as overseas

CST = timezone(timedelta(hours=8))
SOURCES = {
    "central": ("中央公开招标", "https://www.ccgp.gov.cn/cggg/zygg/gkzb/", "招标"),
    "local": ("地方公开招标", "https://www.ccgp.gov.cn/cggg/dfgg/gkzb/", "招标"),
    "central-update": ("中央更正公告", "https://www.ccgp.gov.cn/cggg/zygg/gzgg/", "更正"),
    "local-update": ("地方更正公告", "https://www.ccgp.gov.cn/cggg/dfgg/gzgg/", "更正"),
    "central-award": ("中央中标公告", "https://www.ccgp.gov.cn/cggg/zygg/zbgg/", "结果"),
    "local-award": ("地方中标公告", "https://www.ccgp.gov.cn/cggg/dfgg/zbgg/", "结果"),
    "central-deal": ("中央成交公告", "https://www.ccgp.gov.cn/cggg/zygg/cjgg/", "结果"),
    "local-deal": ("地方成交公告", "https://www.ccgp.gov.cn/cggg/dfgg/cjgg/", "结果"),
    "just": ("江苏科技大学", "https://zbb.just.edu.cn/zbgg/list.htm", "招标"),
    "beijing-works": ("北京工程建设招标", "https://ggzyfw.beijing.gov.cn/jyxxggjtbyqs/index.html", "招标"),
}
for section,prefix,title in (("zygg","central","中央"),("dfgg","local","地方")):
    for suffix,label,path,kind in (
            ("consult","竞争性磋商","jzxcs","招标"),("talk","竞争性谈判","jzxtpgg","招标"),
            ("quote","询价公告","xjgg","招标"),):
        SOURCES[prefix+"-"+suffix]=(title+label,"https://www.ccgp.gov.cn/cggg/"+section+"/"+path+"/",kind)
SOURCES.update(overseas.PORTALS)
BID_SOURCES=("central","local","just","beijing-works",*overseas.PORTALS)
BID_PAGES=5
NON_BID=re.compile(r"(?:更正|变更|答疑|澄清|延期|补充|中标(?:结果)?|成交(?:结果)?|流标|废标|终止|采购意向|资格预审)(?:公告|公示|通知)?(?:[（(][^）)]{0,35}[）)])?\s*[。.]?$")

def is_bid_notice(source, kind, title):
    return kind=="招标" and source in BID_SOURCES and not NON_BID.search(title)

DATE = re.compile(r"20\d{2}-\d{2}-\d{2}(?:\s+\d{2}:\d{2})?")
STAMP = re.compile(r"(20\d{2})\s*[年./-]\s*(\d{1,2})\s*[月./-]\s*(\d{1,2})\s*日?\s*(\d{1,2})\s*[:时点：]\s*(\d{1,2})")
DEADLINE_LABEL = re.compile(r"(?:提交投标文件截止时间|投标(?:文件递交)?截止时间|(?:响应|投标)文件(?:提交|递交)(?:的)?截止时间)")
SUBMISSION_AFTER_DATE = re.compile(r"\s*(?:分)?\s*(?:[（(]北京时间[）)])?\s*(?:之|以)?前\s*(?:递交|提交|上传)\s*(?:电子)?(?:投标|响应)文件")

def now():
    return datetime.now(CST).isoformat(timespec="seconds")

def plain(el):
    return " ".join(el.text_content().split())

def fetch(url):
    req = Request(url, headers={"User-Agent": "TenderReader/1.0", "Accept": "text/html"})
    with urlopen(req, timeout=10) as response:
        if urlsplit(response.url).hostname != urlsplit(url).hostname:
            raise ValueError("来源跳转到其他站点")
        data=response.read(3_000_001)
        if len(data)>3_000_000:raise ValueError("公告页面过大")
        for enc in ("utf-8-sig",response.headers.get_content_charset() or "gb18030","gb18030"):
            try:return data.decode(enc)
            except (UnicodeError,LookupError):pass
    raise ValueError("公告页面编码无法识别")

def beijing_works(body):
    from json import dumps

    label,base,kind=SOURCES["beijing-works"]
    records={}
    for a in html.fromstring(body).xpath("//a[@href]"):
        address=urlsplit(urljoin(base,a.get("href")))
        if address.scheme!="https" or address.hostname!=urlsplit(base).hostname:
            continue
        if not re.fullmatch(r"/jyxxggjtbyqs/20\d{6}/\d+\.html",address.path):
            continue
        title=plain(a)
        stamp=DATE.search(plain(a.getparent()))
        if not stamp or "招标公告" not in title or not is_bid_notice("beijing-works",kind,title):
            continue
        code=re.search(r"\[(S\d+A\d+)\]",title)
        url=address._replace(query="",fragment="").geturl()
        ident=sha256(url.encode()).hexdigest()[:24]
        details=dumps({"code":code[1] if code else "","contract_type":"works","method":"公开招标"},ensure_ascii=False)
        records[ident]=dict(id=ident,source="beijing-works",url=url,title=title[:500],region="北京",buyer="",
                            kind=kind,published=stamp.group(),details=details)
    return list(records.values())

def listing(source, body):
    if source=="beijing-works":return beijing_works(body)
    label,base,kind=SOURCES[source]
    doc=html.fromstring(body)
    is_school=source=="just"
    links=doc.xpath('//a[contains(@class,"newsTitle") and @href]') if is_school else doc.xpath('//li/a[@href]')
    result={}
    for a in links:
        u=urljoin(base,a.get("href"));p=urlsplit(u)
        if p.scheme!="https" or p.hostname!=urlsplit(base).hostname:continue
        expected=r"/20\d{2}/\d{4}/c\d+a\d+/page\.htm$" if is_school else r"/\d{6}/t\d{8}_\d+\.htm$"
        if not re.search(expected,p.path):continue
        title=" ".join((a.get("title") or plain(a)).split())
        if not title:continue
        if is_school:
            row=a.xpath("ancestor::tr[1]")
            dates=row[0].xpath(".//*[contains(@class,'DotDate')]") if row else []
            raw_date=plain(dates[0]) if dates else " ".join(row[0].xpath("./td[last()]//text()")) if row else ""
            region,buyer="江苏","江苏科技大学"
        else:
            fields=[plain(e) for e in a.getparent().xpath("./em")]
            if len(fields)<3:continue
            raw_date,region,buyer=fields[:3]
        date=DATE.search(raw_date)
        if not date:continue
        url=p._replace(query="",fragment="").geturl()
        nid=sha256(url.encode()).hexdigest()[:24]
        result[nid]={"id":nid,"source":source,"url":url,"title":title[:500],"region":region[:80],
                     "buyer":buyer[:250],"kind":kind,"published":date.group().strip()}
    if not result:raise ValueError("未识别到公告；保留上次缓存")
    return list(result.values())

FIELD_ALIASES={"最高限价":"ceiling","预算金额":"budget","投标保证金":"bond","响应保证金":"bond","合同履行期限":"contract","合同期限":"contract","履约期限":"contract",
               "采购方式":"method","中标金额":"award","成交金额":"award","中标供应商名称":"winner","成交供应商名称":"winner",
               "中标（成交）供应商名称":"winner","采购品目":"category","采购预算":"budget","项目预算":"budget"}
FIELD_PATTERN=re.compile(r"^\s*(?:[一二三四五六七八九十\d]+[、.．]\s*)?("+"|".join(FIELD_ALIASES)+r")[^：:]{0,14}[：:]\s*(.{1,370})$")
JOINT_NO=re.compile(r"(?:不接受|不允许|不支持|不得以).{0,8}联合体|接受联合体[：:]?\s*否")
JOINT_YES=re.compile(r"(?:接受|允许|支持).{0,4}联合体|接受联合体[：:]?\s*是")
CODE = re.compile(r"(?:项目编号|采购编号|招标编号|项目招标编号)\s*[：:]\s*([\w][\w./﹣\-－—]{2,90})")
QUAL_HEADING = re.compile(r"^(?:[一二三四五六七八九十]+[、.．]\s*)?(?:申请人|投标人|供应商)(?:具备)?的?资格(?:要求|条件)")
NEXT_HEADING = re.compile(r"^[一二三四五六七八九十]+[、.．]\s*\S")
QUAL_NEED = re.compile(r"(?:须|必须|应具备|应持有|具备|具有|取得|持有|应提供|需提供|须提供|满足|符合|限(?:定|于)|专门面向|不得|不接受|不允许)")
QUAL_NOUN = re.compile(r"资格|资质|证书|许可|执照|业绩|合同|负责人|项目经理|建造师|人员|工程师|信用|政府采购法|中小企业|联合体|供应商|投标人|法人|经营|能力|年限|财务|纳税|社保")


def qualification_lines(doc):
    lines, seen = [], set()
    in_section = False
    for el in doc.xpath("//p|//li[not(.//p)]|//td[not(.//p or .//table)]|//div[not(div or table or p or ul or ol)]"):
        line = plain(el)
        if not line or line in seen:
            continue
        seen.add(line)
        heading = QUAL_HEADING.search(line)
        if heading:
            in_section = True
        elif NEXT_HEADING.search(line):
            in_section = False
        if len(line) > 4000 or not QUAL_NOUN.search(line):
            continue
        if QUAL_NEED.search(line) and (in_section or re.search(r"申请人|供应商|投标人|资质|持有|建造师|项目负责人|联合体",line)):
            lines.append(line)
            if len(lines)==30:
                break
    return lines

def detail(body, kind="招标"):
    doc=html.fromstring(body)
    data={}
    for tr in doc.xpath("//tr"):
        cells=tr.xpath("./td")
        if len(cells)>=2:
            key=plain(cells[0]).strip("：: ")
            if key in {"预算金额","品目","采购项目名称","项目编号"}:
                val=plain(cells[1])
                if 0<len(val)<370:data.setdefault(key,val)
    fields={}
    evidence={}
    for tr in doc.xpath("//tr"):
        cells=tr.xpath("./td")
        if len(cells)>=2:
            key=next((v for k,v in FIELD_ALIASES.items() if plain(cells[0]).strip("：: ").split("（")[0]==k),None)
            value=plain(cells[1])
            if key and 0<len(value)<371 and key not in fields:
                fields[key]=value
                evidence[key]=plain(tr)
    candidates={}
    codes=set()
    joint=set()
    for elem in doc.xpath("//p|//td|//div[not(div or table or p)]"):
        txt=plain(elem)
        if len(txt)>460:continue
        codes.update(CODE.findall(txt))
        field=FIELD_PATTERN.match(txt)
        if field:
            key=FIELD_ALIASES[field[1]]
            if key not in fields:
                fields[key]=field[2]
                evidence[key]=txt
        if JOINT_NO.search(txt):joint.add("no")
        elif JOINT_YES.search(txt):joint.add("yes")
        matches=[]
        for label in DEADLINE_LABEL.finditer(txt):
            tail=txt[label.end():].lstrip("：: 、")
            date=STAMP.match(tail)
            if date and not re.search(r"(?:原|原定|原公告的?|原招标文件的?)\s*$",txt[:label.start()]):
                end=len(txt)-len(tail)+date.end()
                matches.append((date,txt[label.start():end]))
        for date in STAMP.finditer(txt):
            clause=SUBMISSION_AFTER_DATE.match(txt,date.end())
            if clause:
                matches.append((date,txt[date.start():clause.end()]))
        for date,deadline_quote in matches:
            try:
                timestamp=datetime(*map(int,date.groups()),tzinfo=CST).strftime("%Y-%m-%d %H:%M")
                candidates[timestamp]=deadline_quote
            except ValueError:
                continue
    attachments=any(re.search(r"附件|下载(?:招标|采购|磋商|谈判|询价)文件|\.(?:pdf|docx?|xlsx?|zip)(?:[?#]|$)",plain(a)+" "+(a.get("href") or ""),re.I)
                    for a in doc.xpath("//a[@href]") if not (a.get("href","")).lower().startswith(("javascript:","mailto:")))
    if attachments:fields["attachment"]="有附件"
    sme=[line for line in qualification_lines(doc) if "中小企业" in line or "小微企业" in line] if kind!="结果" else []
    if sme:
        listed={("no" if re.search(r"非专门面向|不专门面向|不限定",x) else "yes")
                for x in sme if re.search(r"专门面向|专门预留|不限定",x)}
        if len(listed)==1:fields["sme"]=next(iter(listed))
    return {**fields,"budget":data.get("预算金额","") or fields.get("budget",""),"category":data.get("品目","") or fields.get("category",""),"joint":next(iter(joint)) if len(joint)==1 else "",
            "field_evidence":evidence,"project_name":data.get("采购项目名称",""),
            "code":data.get("项目编号","") or (next(iter(codes)) if len(codes)==1 else ""),
            "qualification_lines":qualification_lines(doc) if kind!="结果" else [],
            "deadline":next(iter(candidates)) if len(candidates)==1 and kind=="招标" else "",
            "deadline_evidence":" / ".join(candidates.values())[:550],"checked":now()}

def bid_pages(source):
    url=SOURCES[source][1]
    if source in ("central","local"):
        return [url]+[url+f"index_{i}.htm" for i in range(1,BID_PAGES)]
    if source=="beijing-works":
        root=url.rsplit("/",1)[0]
        return [url]+[root+f"/index_{i}.html" for i in range(2,BID_PAGES+1)]
    return [url]

def fetch_channel(source, getter=fetch):
    try:
        if source in overseas.PORTALS:return source,overseas.fetch_feed(source,CST,now()),""
        records={}
        for page_number,url in enumerate(bid_pages(source)):
            try:
                rows=listing(source,getter(url))
            except Exception:
                if page_number==0:raise
                break
            records.update((record["id"],record) for record in rows)
        return source,list(records.values()),""
    except Exception as exc:return source,[],str(exc)[:160]

def sync_channels(keys):
    with ThreadPoolExecutor(max_workers=3) as pool:
        return list(pool.map(fetch_channel,keys))
