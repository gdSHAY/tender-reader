"""Shared geography, industry and filter metadata for the tender radar."""
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path
import json
import re
import zlib

GEO=json.loads(Path(__file__).with_name("radar_geography.json").read_text(encoding="utf-8"))
DOMESTIC={"HK":"香港","MO":"澳门","TW":"台湾"}
COUNTRIES={c["id"]:c for group in GEO["overseas"] for c in group["children"]}
COUNTRY_GROUP={c["id"]:group["id"] for group in GEO["overseas"] for c in group["children"]}
ALPHA3={c["alpha3"]:c["id"] for c in COUNTRIES.values()}
PROVINCES={x["id"]:x for x in GEO["china"]}

def locality_code(province,city):
    return format(zlib.crc32((province+"/"+city).encode()),"08x")

for p in GEO["china"]:
    for city in p["children"]:
        city["code"]=locality_code(p["id"],city["id"])

MONEY=re.compile(r"(?<![\d.])([\d,，]+(?:\.\d+)?)\s*(亿元|万元|元)")
DAYS=re.compile(r"(?<![\d.])(\d{1,5})\s*(?:个)?(日历天|自然日|天|日)(?![期内前后\d])")
METHODS=("公开招标","竞争性磋商","竞争性谈判","询价","单一来源","邀请招标","框架协议","资格预审","国际公开招标","限制性招标","直接采购")
# Codes are CPV divisions, supplied only when the source publishes CPV.
INDUSTRIES=[
 ("construction","建筑与市政","folder-open","土建、装饰、市政、公建改造、给排水工程",r"建筑|房建|土建|市政|改造提升|装修|装饰|给排水|道路工程|管网|综合治理工程|供水站|棚户区改造|老旧小区改造|施工总承包|新建工程|改扩建工程|基础设施(?:提升|修缮)|配套设施提升工程|宿舍楼|办公楼|安置房|园林工程|校区.{0,50}施工图设计|construction|civil engineering|building works","45"),
 ("transport","交通与物流","map-pin","公路、轨道、港航、航空、车辆与物流服务",r"公路|铁路|轨道|桥梁|交通|港口|码头|机场|物流|roadway|railway|transport|shipping","34 60 63"),
 ("energy","能源与机电","activity","供配电、照明、暖通、光伏、新能源与机电设备",r"能源|光伏|储能|变电|供电|配电|机电|暖通|冷源|外电源|照明|电梯|electric|solar|energy|hvac","09 31 65"),
 ("digital","信息化与通信","database","软件系统、网络、安全、数字化与通信设备",r"信息化|网络|软件|数字化|数据中心|人工智能|系统集成|信息系统|服务器|电脑|计算机|信创|software|cyber|network|telecom","30 32 48 72"),
 ("health","医疗与医药","activity","医疗设备、检验试剂、药品及卫生服务",r"医疗|医药|医院|试剂|药品|疾控|卫生|medical|pharma|healthcare|hospital","33 85"),
 ("education","教育与文体","file-search","教学设备、教材、图书、场馆和文化服务",r"教学|教材|学校|幼儿园|高校|教育|图书|体育|文旅|文化|school|education|museum|library|sports","22 80 92"),
 ("environment","环保与水利","refresh-cw","污水、环卫、水环境、河道治理和监测",r"污水|水利|河道|水库|环卫|垃圾|环保|水环境|生态|environment|water treatment|waste|sewer","41 90"),
 ("industry","工业与物资","layers","制造设备、仪表耗材、五金、家具和一般货物",r"工业|制造|仪器|仪表|家具|办公用品|耗材|五金|机床|设备采购|equipment|instrument|machinery|furniture","38 39 42 43 44"),
 ("agriculture","农业与食品","inbox","农林牧渔、种苗、农资、食品与食材配送",r"农业|农林|畜牧|水产|种苗|农资|食品|食材|粮油|agricultur|food|fisher","03 15 16"),
 ("services","物业与运营","folder-open","物业、保洁、安保、餐饮、运营及后勤服务",r"物业|保洁|安保|保安|后勤|餐饮|运营服务|清洁|catering|cleaning|property management|security services","55 79 98"),
 ("consulting","咨询与专业服务","list-filter","勘察设计、监理、审计、评估及咨询",r"咨询|勘察|测绘|设计服务|施工图设计|监理|审计|评估|consult|audit|survey|architectural","66 71 73 75"),
 ("other","其他及待分类","link","尚未命中上述专业的公告，适合按采购品目继续查找",r"^$",""),
]
INDUSTRY_IDS={row[0] for row in INDUSTRIES}
INDUSTRY_RULES=[(key,re.compile(pattern,re.I),cpv.split()) for key,_,_,_,pattern,cpv in INDUSTRIES[:-1]]
JOINT={"yes":"接受联合体","no":"不接受联合体"}

def portal_urls():
    parts=[GEO["shared"]]
    for category in ("china","overseas"):
        for branch in GEO[category]:
            parts.append(branch.get("portals",[]))
            parts.extend(child.get("portals",[]) for child in branch["children"])
    return {url for items in parts for _,url in items}

def catalog():
    return {**GEO,"industries":[dict(id=k,name=n,icon=i,description=d) for k,n,i,d,_,_ in INDUSTRIES],
            "methods":list(METHODS),"currencies":["CNY","GBP","EUR","USD","HKD","MOP","TWD","SGD","AUD","CAD","JPY"]}

def first_date(value):
    match=re.search(r"(20\d{2})\s*[-./年]\s*(\d{1,2})\s*[-./月]\s*(\d{1,2})",str(value or ""))
    if match:
        try:return date(*map(int,match.groups())).isoformat()
        except ValueError:pass
    return ""

def cny(value):
    if re.search(r"\d\s*[-—~至]\s*\d|美元|港元|港币|澳門元|澳門幣|新台币|欧元|英镑|USD|GBP|EUR|HKD",value,re.I):return None
    matches=MONEY.findall(value)
    if len(matches)!=1:return None
    number,unit=matches[0]
    try:return round(float(number.replace(",","").replace("，",""))*{"亿元":1e8,"万元":1e4,"元":1}[unit],2)
    except ValueError:return None

REGION_CHARACTERS = str.maketrans("臺灣門別區島龍環園義縣雲東蘭蓮連馬", "台湾门别区岛龙环园义县云东兰莲连马")

def position(region,title,buyer,info,source):
    raw=region.strip()
    codes=list(dict.fromkeys(c for c in info.get("countries",[]) if c in COUNTRIES))
    if codes:return {"market":"overseas","country":codes,"group":list(dict.fromkeys(COUNTRY_GROUP[c] for c in codes)),"province":"","city":""}
    if source in {"ted","uk","boamp"}:return {"market":"overseas","country":[],"group":[],"province":"","city":""}
    raw=raw.translate(REGION_CHARACTERS)
    province=next((pid for pid,p in PROVINCES.items() if raw in (pid,p["name"]) or raw.startswith(pid+" ") or raw.startswith(p["name"])), "")
    if not province:
        # Match an explicit city in the source region. Never infer province from a short city name.
        found=[pid for pid,p in PROVINCES.items() if any(c["id"]==raw for c in p["children"])]
        if len(found)==1:province=found[0]
    city=""
    if province:
        children=[c["id"] for c in PROVINCES[province]["children"]]
        named=[c for c in children if c in raw]
        if not named:
            named=[c for c in children if c in title or c in buyer]
        if len(named)==1:city=named[0]
    return {"market":"domestic","province":province,"city":city,"country":[],"group":[]}

def place_match(geo,choices):
    for key in choices.split("|"):
        kind,_,value=key.partition(":")
        if kind=="market" and value==geo["market"]:return 1
        if kind=="province" and value==geo["province"]:return 1
        if kind=="city" and geo["city"] and value in (geo["province"]+"/"+geo["city"],locality_code(geo["province"],geo["city"])):return 1
        if kind=="group" and value in geo["group"]:return 1
        if kind=="country" and value in geo["country"]:return 1
    return 0

@lru_cache(maxsize=16384)
def index_notice(title,buyer,region,kind,source,details):
    d=json.loads(details or "{}")
    geo=position(region,title,buyer,d,source)
    typed=[k for k in d.get("industry_ids",[]) if k in {v[0] for v in INDUSTRIES}]
    searchable=" ".join((title,d.get("category",""),d.get("project_name","")))
    cpvs=[str(c)[:2] for c in d.get("cpv",[])]
    professions=list(dict.fromkeys(typed+[key for key,rx,codes in INDUSTRY_RULES if rx.search(searchable) or any(c in codes for c in cpvs)]))
    method=d.get("method","") or next((m for m in METHODS if m in title), "")
    if not method and source in {"central","local"}:method="公开招标"
    if not method and source.rsplit("-",1)[-1] in {"consult","talk","quote","single"}:
        method={"consult":"竞争性磋商","talk":"竞争性谈判","quote":"询价","single":"单一来源"}[source.rsplit("-",1)[-1]]
    ct=d.get("contract_type","")
    if not ct:
        category=d.get("category","")
        if category.startswith("工程") or re.search(r"施工|建设工程|安装工程",title):ct="works"
        elif category.startswith("货物") or re.search(r"供货|设备采购|物资采购",title):ct="goods"
        elif category.startswith("服务") or "服务" in title:ct="services"
    value={}
    for key in ("budget","ceiling","award"):
        val=d.get(key+"_value")
        value[key]=val if isinstance(val,(float,int)) else cny(str(d.get(key,"")))
    contract=d.get("contract","")
    duration=d.get("contract_days")
    if not isinstance(duration,int):
        day_matches=DAYS.findall(contract)
        duration=int(day_matches[0][0]) if len(day_matches)==1 and not re.search(r"工作日|开工|签订后.*[至到]|\d\s*[-—~至]\s*\d",contract) else None
    return json.dumps({**geo,"industry":professions or ["other"],"method":method,"contract_type":ct,
        "budget":value["budget"],"ceiling":value["ceiling"],"award":value["award"],"currency":d.get("currency") or ("CNY" if geo["market"]=="domestic" and not any(c in str(d.get("budget","")) for c in ("港元","澳门元","新台币")) and geo["province"] not in DOMESTIC.values() else ""),
        "deadline":d.get("deadline",""),"contract":contract,"duration":duration,"buyer":buyer,"project":d.get("project_name",""),
        "code":d.get("code",""),"category":d.get("category",""),"qualification":" ".join(d.get("qualification_lines",[])),
        "joint":d.get("joint",""),"sme":d.get("sme",""),"bond":d.get("bond",""),"winner":d.get("winner",""),"checked":bool(d.get("checked")),"attachment":d.get("attachment","")},ensure_ascii=False)

def register(db):
    db.create_function("tender_index",6,index_notice,deterministic=True)
    db.create_function("place_match",2,lambda value,choices: place_match(json.loads(value),choices),deterministic=True)
