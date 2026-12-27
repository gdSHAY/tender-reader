"""Tender-response comparison. Evidence always quotes one physical PDF line."""
import re
from hashlib import sha256

DAYS = re.compile(r"(\d+)\s*(个?工作日|个?日历天|个?日历日|天|日)(?!期)")
TERM = re.compile(r"工期(?!间)|施工期限|完工期限")
FILES = re.compile(r"营业执照|安全生产许可证|资质证书|资格承诺书|品牌型号承诺书|授权委托书|业绩证明|投标保证金凭证")
DUTY = re.compile(r"须|应当|应提供|应提交|需提供|需提交|必须|应附|必附|要求提供")
EXEMPT = re.compile(r"无须|无需|不需|不要求|可不|不必")

def key(*values):
    return sha256("\0".join(str(v) for v in values).encode()).hexdigest()[:24]

def pdf_lines(file, pages):
    for page in pages:
        for line in page["lines"]:
            quote = line["text"]
            yield {"file": file["id"], "name": file["name"], "slot": file["slot"],
                   "version": file["version"], "page": page["number"], "quote": quote, "method": page["method"]}

def finding(module, identity, title, state, info, evidence, signature=None):
    fingerprint = signature if signature is not None else [
        (e.get("file"), e.get("page"), e.get("quote")) for e in evidence]
    return {"id": module+"-"+key(identity), "module": module, "title": title,
            "state": state, "info": info, "evidence": evidence,
            "fingerprint": key(state, info, fingerprint)}

def duration(quote):
    quote = re.sub(r"\d{1,4}\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*日?|\d{1,2}\s*月\s*\d{1,2}\s*日", "", quote)
    matches = list(DAYS.finditer(quote))
    if len(matches) != 1:
        return None
    n, unit = matches[0].groups()
    return int(n), unit.replace("个", "").replace("日历日", "日历天")

def response_checks(requirements, replies, override=None):
    result = []
    terms = [e for e in requirements if TERM.search(e["quote"]) and DAYS.search(e["quote"])]
    if override:
        terms = [override]
    responses = [e for e in replies if TERM.search(e["quote"]) and DAYS.search(e["quote"])]
    if terms or responses:
        sources = terms + responses
        normalized = [duration(e["quote"]) for e in sources]
        req_values=[duration(e["quote"]) for e in terms if e["method"]!="ocr"]
        bid_values=[duration(e["quote"]) for e in responses if e["method"]!="ocr"]
        explicit_conflict=any(a and b and a[1]==b[1] and a[0]!=b[0] for a in req_values for b in bid_values)
        if not terms or not responses:
            state, info = "未找到", "缺招标工期或响应工期证据，请检查原件。"
        elif explicit_conflict:
            state, info = "数值不一致", "同一计时单位下发现不同的招标与响应数值，请核对原页、适用范围和起算条件。"
        elif (None in normalized or len({x[1] for x in normalized if x}) != 1
              or any(e["method"] == "ocr" for e in sources)):
            state, info = "需核对", "计时口径、多个期限或 OCR 需由商务人员确认。"
        elif len(set(normalized)) > 1:
            state, info = "数值不一致", "要求与承诺或不同响应件之间存在数值差异，请检查起算条件。"
        else:
            state, info = "数值一致", "天数与单位一致，起算条件及最终响应仍需人工核对。"
        result.append(finding("05","term","工期承诺",state,info,sources))
    wanted = {}
    for ev in requirements:
        line = ev["quote"]
        if DUTY.search(line) and not EXEMPT.search(line):
            for name in set(FILES.findall(line)):
                wanted.setdefault(name, []).append(ev)
    for name, evidence in sorted(wanted.items()):
        hits = [e for e in replies if name in e["quote"]]
        info = "已找到文字候选，主体、有效期、正文和签章需检查原页。" if hits else "在已导入响应件中未定位该材料。"
        result.append(finding("05",name,name,"需核对" if hits else "未找到",info,evidence+hits))
    return result

# Service and supply bids use several independent clocks within one project.
SERVICE_TIMES = {
    "服务期限": re.compile(r"服务期限|服务期(?:限|为|[：:])"),
    "交货期限": re.compile(r"交货(?:期|期限|时间)|交付(?:期|期限|时间)"),
    "质保期限": re.compile(r"质保期|保修期|免费维护期"),
    "响应时限": re.compile(r"(?:故障|服务|售后|现场)?响应(?:时限|时间)"),
}
SERVICE_VALUE = re.compile(r"(\d+(?:\.\d+)?)\s*(工作日|日历天|日历日|小时|分钟|个月|月|年|天|日)")


def service_checks(requirements, replies):
    rows=[]
    for title,term in SERVICE_TIMES.items():
        def matches(lines):
            found=[]
            for ev in lines:
                for clause in re.split(r"[。；;\n]",ev["quote"]):
                    label=term.search(clause)
                    if label:
                        values=SERVICE_VALUE.findall(clause[label.end():])
                        finding_value=values[0] if len(values)==1 else None
                        found.append((ev,finding_value))
                        break
            return found
        left=matches(requirements)
        if not left:continue
        right=matches(replies)
        sources=[ev for ev,_ in left+right]
        numbers=[value for _,value in left+right]
        if not right:
            state,info="未找到","已定位采购要求，请补充或核对投标响应。"
        elif None in numbers or len(set(numbers))!=1 or any(ev["method"]=="ocr" for ev in sources):
            state,info="需核对","请比较原文的时间数量和单位、起算条件、上限或下限。"
        else:
            state,info="数值一致","该项时间数量和单位一致，起算条件及限定语仍须核对。"
        rows.append(finding("05","general-"+title,title,state,info,sources))
    return rows
