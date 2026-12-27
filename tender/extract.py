"""Conservative extraction: every machine value is literal, never generated."""
import re
import uuid
from datetime import datetime

CATEGORIES = ["项目基本信息", "关键日期", "资格条件", "评分标准", "否决投标条款"]
FIELDS = [
    (CATEGORIES[0], "项目名称", r"项目名称|采购项目名称|工程名称"),
    (CATEGORIES[0], "项目编号", r"项目编号|招标编号|采购编号|采购项目编号"),
    (CATEGORIES[0], "招标人", r"招标人|采购人|采购单位"),
    (CATEGORIES[0], "招标代理机构", r"招标代理机构|采购代理机构|代理机构"),
    (CATEGORIES[0], "预算金额", r"预算金额|采购预算|项目预算"),
    (CATEGORIES[0], "最高限价", r"最高限价|最高投标限价|控制价"),
    (CATEGORIES[0], "项目地点", r"项目地点|建设地点|实施地点|交货地点"),
    (CATEGORIES[0], "工期或服务期", r"工期|服务期|履约期限|合同履行期限|交货期"),
    (CATEGORIES[1], "文件获取时间", r"(?:招标|采购)?文件获取时间|获取(?:招标|采购)?文件时间|文件领取时间"),
    (CATEGORIES[1], "投标截止时间", r"投标截止时间|投标文件递交截止时间|提交投标文件截止时间|递交投标文件截止时间"),
    (CATEGORIES[1], "开标时间", r"开标时间"),
    (CATEGORIES[1], "答疑或提问截止时间", r"答疑截止时间|提问截止时间|澄清提问截止时间"),
    (CATEGORIES[1], "保证金截止时间", r"保证金(?:缴纳|到账|递交)?截止时间"),
]
DATE_RE = re.compile(r"\d{4}\s*(?:年|[-/.])\s*\d{1,2}\s*(?:月|[-/.])\s*\d{1,2}\s*日?(?:\s*\d{1,2}\s*(?:[:：]|时)\s*\d{1,2}\s*分?)?")
HEADINGS = {
    CATEGORIES[2]: r"资格(?:条件|要求|审查)|投标人资格|申请人.*资格|合格投标人",
    CATEGORIES[3]: r"评分(?:标准|办法|细则)|评标办法|评审标准|综合评分",
    CATEGORIES[4]: r"否决投标|废标条款|无效投标|投标无效|符合性审查",
}
KEYWORDS = {
    CATEGORIES[2]: r"营业执照|资质|资格|联合体|安全生产许可|失信|信用中国|财务|纳税|社会保障|业绩要求|项目负责人",
    CATEGORIES[3]: r"(?:得|满|加|扣|最高|计)\s*\d+(?:\.\d+)?\s*分|\d+(?:\.\d+)?\s*分|评分|分值|权重|评标基准价",
    CATEGORIES[4]: r"否决|废标|无效投标|投标无效|不予受理|拒绝.*投标|拒收|不得.*投标|不通过|无效标",
}


def compact(text):
    return re.sub(r"\s+", "", text)


def date_key(text):
    parts = [int(n) for n in re.findall(r"\d+", text)]
    # Normalize formatting only; the displayed value remains the literal source token.
    datetime(*parts[:3], hour=parts[3] if len(parts) > 3 else 0, minute=parts[4] if len(parts) > 4 else 0)
    return tuple(parts)


def evidence(page, start, end):
    boxes = [line["bbox"] for line in page["lines"] if line["start"] < end and line["end"] > start]
    return {"page": page["number"], "quote": page["text"][start:end], "start": start,
            "end": end, "boxes": boxes, "method": page["method"]}


def item(category, label, value, sources, status="已提取", reason=""):
    return {"id": uuid.uuid4().hex, "category": category, "label": label,
            "auto_value": value, "value": value, "auto_status": status, "status": status,
            "reason": reason, "evidence": sources, "done": False, "edited": False,
            "notes": "", "reviewed": False}


def extract(pages):
    findings = []
    labels = "|".join(pattern for _, _, pattern in FIELDS)
    for category, label, pattern in FIELDS:
        candidates = []
        for page in pages:
            lines = page["lines"]
            for i, line in enumerate(lines):
                text = line["text"]
                # Permit numbered table rows and label-only cells; require a full label boundary.
                match = re.search(r"(?:^|[\s|；;\d.、()（）])(?:" + pattern + r")(?:\s*[:：|]\s*|\s+|$)", text)
                if not match:
                    continue
                tail = text[match.end():].strip()
                end = line["end"]
                # Continue wrapped values, stopping before another label, heading or numbered clause.
                for next_line in lines[i+1:i+4]:
                    if re.search(r"(?:" + labels + r")[\s:：|]", next_line["text"]):
                        break
                    if re.match(r"^(?:第.+[章节]|[一二三四五六七八九十]+[、.．]|\d+[、.．]|[（(]\d+)", next_line["text"]):
                        break
                    if any(re.search(p, next_line["text"]) and len(next_line["text"]) < 32 for p in HEADINGS.values()):
                        break
                    if tail and (category != CATEGORIES[1] or DATE_RE.search(tail)):
                        break
                    tail += ("\n" if tail else "") + next_line["text"]
                    end = next_line["end"]
                if not tail or compact(tail) in {"/", "-", "无", "详见", "未提供"}:
                    continue
                ev = evidence(page, line["start"], end)
                # Date values are literal date tokens; ranges preserve every endpoint.
                dates = DATE_RE.findall(tail) if category == CATEGORIES[1] else []
                value = " 至 ".join(dates) if dates else tail
                key = compact(value)
                if dates:
                    try:
                        key = tuple(date_key(d) for d in dates)
                    except ValueError:
                        key = compact(value)
                candidates.append((key, value, ev))
        if not candidates:
            reason = "未在可识别文本中找到该字段；不代表原文件没有该信息。"
            if any(p.get("warning") for p in pages):
                reason += "部分页面解析不完整，请核对原文。"
            findings.append(item(category, label, "未找到", [], "未找到", reason))
            continue
        distinct = list(dict.fromkeys(c[0] for c in candidates))
        uncertain = any(c[2]["method"] == "ocr" for c in candidates)
        if category == CATEGORIES[1] and any(not DATE_RE.search(c[1]) for c in candidates):
            uncertain = True
        if category == CATEGORIES[1]:
            for _, value, _ in candidates:
                try:
                    for date in DATE_RE.findall(value):
                        date_key(date)
                except ValueError:
                    uncertain = True
        status = "需核对" if len(distinct) > 1 or uncertain else "已提取"
        reason = "发现不同候选值，保留所有原文，未自动判断优先级。" if len(distinct) > 1 else ("OCR 或时间表述需要人工核对。" if uncertain else "")
        values = list(dict.fromkeys(c[1] for c in candidates))
        findings.append(item(category, label, "\n / \n".join(values), [c[2] for c in candidates], status, reason))

    active = None
    collected = {c: [] for c in HEADINGS}
    for page in pages:
        lines = page["lines"]
        i = 0
        while i < len(lines):
            line = lines[i]
            text = line["text"]
            # Page furniture must not become a qualification or scoring clause.
            if line["bbox"][1] > page["height"] * 0.94 or re.fullmatch(r"\s*(?:第\s*)?\d+\s*(?:页|/\s*\d+)?\s*", text):
                i += 1
                continue
            heading = next((c for c, p in HEADINGS.items() if len(text) < 45 and re.search(p, text)
                            and not re.search(r"[:：。；]|\d+\s*分", text)), None)
            if heading:
                active = heading
                i += 1
                continue
            if re.match(r"^第.+[章节]|^[一二三四五六七八九十]+[、.．]", text) and len(text) < 40:
                active = None
            end = line["end"]
            j = i + 1
            # Keep wrapped clauses as one quote. Do not join independent numbered rows.
            while j < len(lines) and not re.search(r"[。；;]$", text) and len(text) < 1200:
                nxt = lines[j]["text"]
                if lines[j]["bbox"][1] > page["height"] * 0.94:
                    break
                if re.match(r"^(?:第.+[章节]|[一二三四五六七八九十]+[、.．]|\d+[、.．]|[（(]\d+)", nxt):
                    break
                if any(re.search(p, nxt) and len(nxt) < 45 for p in HEADINGS.values()):
                    break
                if re.search(r"(?:" + labels + r")[\s:：|]", nxt):
                    break
                if re.search(r"\d+\s*分", text):
                    break
                text += "\n" + nxt
                end = lines[j]["end"]
                j += 1
            for category, keywords in KEYWORDS.items():
                if re.search(keywords, text) or (active == category and len(compact(text)) > 8):
                    if re.fullmatch(r"[\d\s第页/]+", text):
                        continue
                    collected[category].append(evidence(page, line["start"], end))
            i = j
    for category, sources in collected.items():
        seen = set()
        for source in sources:
            key = (source["page"], source["start"], source["end"])
            if key in seen:
                continue
            seen.add(key)
            status = "需核对" if source["method"] == "ocr" else "已提取"
            findings.append(item(category, f"{category} {len(seen):02d}", source["quote"], [source], status,
                                 "OCR 识别，请对照页面核对。" if status == "需核对" else ""))
        if not sources:
            findings.append(item(category, category, "未找到", [], "未找到", "未在可识别文本中找到相关条款，请检查全文。"))
    # Literal contradictory statements about consortium participation must both be flagged.
    consortium = [f for f in findings if f["category"] == CATEGORIES[2] and "联合体" in f["auto_value"]]
    negative = [f for f in consortium if re.search(r"不接受|不得|禁止|不允许", f["auto_value"])]
    positive = [f for f in consortium if re.search(r"(?<!不)接受|(?<!不)允许|可以", f["auto_value"]) and f not in negative]
    if negative and positive:
        for finding in negative + positive:
            finding.update(auto_status="需核对", status="需核对", reason="联合体要求存在相反表述，请核对全部相关原文。")
    # Detect different maximum scores for the same clearly labeled table metric.
    score_groups = {}
    for finding in findings:
        if finding["category"] != CATEGORIES[3]:
            continue
        match = re.search(r"(?:^|\n)([^|\n]{1,40})\s*\|\s*(\d+(?:\.\d+)?)\s*分\s*\|", finding["auto_value"])
        if match:
            metric = compact(match[1])
            score_groups.setdefault(metric, []).append((match[2], finding))
    for group in score_groups.values():
        if len({score for score, _ in group}) > 1:
            for _, finding in group:
                finding.update(auto_status="需核对", status="需核对", reason="同名评分项出现不同分值，请核对相关原文。")
    # Evidence integrity is a hard gate, including OCR where page text is the OCR transcript.
    page_map = {p["number"]: p for p in pages}
    for finding in findings:
        for ev in finding["evidence"]:
            assert page_map[ev["page"]]["text"][ev["start"]:ev["end"]] == ev["quote"]
    return findings
