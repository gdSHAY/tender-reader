"""Local bid delivery, review assignments and saved notice subscriptions."""
import json
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from typing import Literal
from urllib.parse import quote
from uuid import uuid4

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import Response
from openpyxl import Workbook
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .export import text_cell
from .radar_sources import CST
from .workbench import XLSX, evidence_label, get_case, latest_review

Edition = Literal["engineering", "general"]
Stage = Literal["待评估", "准备中", "审核中", "待投递", "已投递", "已开标", "已归档"]
STAGES = list(Stage.__args__)
Deposit = Literal["无保证金", "待缴", "已缴", "已退"]
Result = Literal["待公布", "中标", "未中标", "流标", "放弃"]
Money = Decimal | None


class Fields(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Version(Fields):
    version: int = Field(ge=0)


class Profile(Version):
    stage: Stage = "待评估"
    owner: str = Field("", max_length=80)
    deposit: Deposit = "无保证金"
    deposit_amount: Money = Field(None, ge=0, max_digits=16, decimal_places=2)
    refund_by: date | None = None
    delivery: str = Field("", max_length=160)
    receipt_number: str = Field("", max_length=160)
    delivered: date | None = None
    outcome: Result = "待公布"
    winner: str = Field("", max_length=160)
    result_amount: Money = Field(None, ge=0, max_digits=16, decimal_places=2)
    note: str = Field("", max_length=2000)

    @model_validator(mode="after")
    def consistent(self):
        if self.deposit in ("待缴", "已缴", "已退") and not self.deposit_amount:
            raise ValueError("请填写正数保证金金额")
        if self.deposit == "无保证金" and (self.deposit_amount or self.refund_by):
            raise ValueError("已有保证金金额或退还日期，请选择保证金状态")
        if self.stage in ("已投递", "已开标") and not self.delivered:
            raise ValueError("请填写实际投递日期")
        if self.delivered and not self.delivery:
            raise ValueError("请填写投递渠道")
        if self.outcome == "待公布" and (self.winner or self.result_amount is not None):
            raise ValueError("登记中标人或中标金额前请选择结果")
        return self


class Task(Version):
    category: Literal["节点", "整改"]
    title: str = Field(min_length=1, max_length=180)
    owner: str = Field(min_length=1, max_length=80)
    due: date
    note: str = Field("", max_length=1000)
    row: str = Field("", max_length=100)


class Transition(Version):
    action: Literal["完成", "提交复检", "退回修改", "通过复检", "重新打开"]
    actor: str = Field(min_length=1, max_length=80)
    note: str = Field(min_length=1, max_length=1000)


class Subscription(Fields):
    name: str = Field(min_length=1, max_length=64)
    keywords: str = Field("", max_length=150)
    region: str = Field("", max_length=80)
    kind: Literal["", "招标", "更正"] = ""
    mode: Literal["全部词", "任一词"] = "全部词"
    enabled: bool = True

    @model_validator(mode="after")
    def useful(self):
        if not (self.keywords or self.region or self.kind):
            raise ValueError("请填写关键词、地区或公告类型")
        return self


def now():
    return datetime.now(CST).isoformat(timespec="seconds")


def clean(model):
    return model.model_dump(mode="json", exclude={"version"})


def default_state():
    return {"version": 0, "profile": clean(Profile(version=0)), "tasks": [], "receipts": [], "history": []}


def read_state(db, case_id):
    record = db.execute("SELECT body FROM ops_projects WHERE case_id=?", (case_id,)).fetchone()
    return json.loads(record[0]) if record else default_state()


def scoped_case(db, edition, case_id):
    case = get_case(db, case_id)
    if case.get("edition", "engineering") != edition:
        raise HTTPException(404, "本版本内未找到项目")
    return case


def basis(case, row_id):
    row = next((r for r in case["rows"] if r["id"] == row_id), None)
    if not row:
        raise HTTPException(409, "关联复核项已不存在，请重新选择")
    return {"id": row_id, "title": row["title"], "fingerprint": row["fingerprint"],
            "locations": [evidence_label(e) for e in row["evidence"]]}


def present(case, state):
    current = {r["id"]: r for r in case["rows"]}
    for task in state["tasks"]:
        base = task.get("basis")
        task["outdated"] = bool(base and current.get(base["id"], {}).get("fingerprint") != base["fingerprint"])
        task["display_status"] = "依据已换版" if task["outdated"] else task["status"]
    return {**state, "id": case["id"], "name": case["name"],
            "findings": [{"id": r["id"], "title": r["title"], "state": r["state"]} for r in case["rows"]]}


@contextmanager
def update(store, edition, case_id, version):
    with store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        case = scoped_case(db, edition, case_id)
        state = read_state(db, case_id)
        if state["version"] != version:
            raise HTTPException(409, "项目运营记录已更新，请刷新后重新核对")
        yield db, case, state
        state["version"] += 1
        db.execute("""INSERT INTO ops_projects(case_id,body) VALUES (?,?)
                      ON CONFLICT(case_id) DO UPDATE SET body=excluded.body""",
                   (case_id, json.dumps(state, ensure_ascii=False)))


def log(state, action, detail):
    state["history"].append({"time": now(), "action": action, "detail": detail})


def board(db, edition):
    projects, reminders = [], []
    today = datetime.now(CST).date()
    cutoff = (today + timedelta(days=7)).isoformat()
    amounts = Decimal(0)
    stages = dict.fromkeys(STAGES, 0)
    outcomes = {k: 0 for k in Result.__args__}
    query = """SELECT r.body, o.body FROM review_cases r LEFT JOIN ops_projects o ON o.case_id=r.id
               WHERE r.edition=? ORDER BY r.rowid DESC"""
    for raw_case, raw_state in db.execute(query, (edition,)):
        case = json.loads(raw_case)
        state = present(case, json.loads(raw_state) if raw_state else default_state())
        p = state["profile"]
        stages[p["stage"]] += 1
        outcomes[p["outcome"]] += 1
        if p["deposit"] == "已缴":
            amounts += Decimal(p["deposit_amount"] or "0")
        open_tasks = [t for t in state["tasks"] if t["outdated"] or t["status"] != "已完成"]
        ident = {"case_id": case["id"], "project": case["name"]}
        projects.append({**ident, **p, "open_tasks": len(open_tasks)})
        for task in open_tasks:
            if task["due"] <= cutoff:
                reminders.append({**ident, "title": task["title"], "due": task["due"], "owner": task["owner"]})
        if p["deposit"] == "已缴" and p["refund_by"] and p["refund_by"] <= cutoff:
            reminders.append({**ident, "title": "跟进保证金退还", "due": p["refund_by"], "owner": p["owner"]})
    completed = outcomes["中标"] + outcomes["未中标"]
    return {"projects": projects, "stages": stages, "outcomes": outcomes, "deposit_outstanding": str(amounts),
            "win_rate": round(100 * outcomes["中标"] / completed, 1) if completed else None,
            "reminders": sorted(reminders, key=lambda x: (x["due"], x["project"])), "today": today.isoformat()}


def subscription_rows(db, edition):
    return [{"id": ident, **json.loads(raw)} for ident, raw in db.execute(
        "SELECT id,body FROM ops_subscriptions WHERE edition=? ORDER BY rowid DESC", (edition,))]


def subscription_match_sql(rules,rowids=None):
    selections, args = [], []
    for rule in rules:
        if not rule["enabled"]:
            continue
        where = []
        parameters = [rule["id"], rule["name"]]
        words = list(dict.fromkeys(rule["keywords"].split()))
        if words:
            term = "instr(lower(n.title||' '||n.buyer||' '||n.region),lower(?))>0"
            joiner = " AND " if rule["mode"] == "全部词" else " OR "
            where.append("(" + joiner.join([term] * len(words)) + ")")
            parameters += words
        for name in ("region", "kind"):
            if rule[name]:
                where.append("n." + name + "=?")
                parameters.append(rule[name])
        if rowids is not None:
            where.append("n.rowid>? AND n.rowid<=?")
            parameters.extend(rowids)
        selections.append("SELECT ? rule_id,? rule,n.id,n.title,n.url,n.region,n.published FROM radar_notices n WHERE " + " AND ".join(where))
        args += parameters
    return " UNION ALL ".join(selections),args


def inbox(db, edition, offset=0):
    rules=subscription_rows(db,edition)
    matches,args=subscription_match_sql(rules)
    if not matches:
        return {"subscriptions":rules, "items":[], "total":0, "unread":0}
    sql = "WITH matches AS (" + matches + """)
           SELECT m.*,s.notice_id IS NOT NULL seen FROM matches m LEFT JOIN ops_seen s
           ON s.rule_id=m.rule_id AND s.notice_id=m.id"""
    total, unread = db.execute("SELECT count(*),coalesce(sum(1-seen),0) FROM (" + sql + ")", args).fetchone()
    cur = db.execute(sql + " ORDER BY seen,published DESC,id,rule_id LIMIT 24 OFFSET ?", (*args,offset))
    items = [dict(zip([c[0] for c in cur.description], row)) for row in cur]
    return {"subscriptions":rules, "items":items, "total":total, "unread":unread}


def router(store):
    api = APIRouter(prefix="/api/operations")
    with store.connect() as db:
        db.executescript("""
          CREATE TABLE IF NOT EXISTS ops_projects(case_id TEXT PRIMARY KEY,body TEXT NOT NULL);
          CREATE TABLE IF NOT EXISTS ops_subscriptions(id TEXT PRIMARY KEY,edition TEXT NOT NULL,body TEXT NOT NULL);
          CREATE INDEX IF NOT EXISTS ops_subscription_edition ON ops_subscriptions(edition);
          CREATE TABLE IF NOT EXISTS ops_seen(rule_id TEXT NOT NULL,notice_id TEXT NOT NULL,PRIMARY KEY(rule_id,notice_id));
          CREATE TABLE IF NOT EXISTS ops_files(id TEXT PRIMARY KEY,case_id TEXT NOT NULL,name TEXT NOT NULL,content BLOB NOT NULL);
        """)

    @api.get("/{edition}/overview")
    def overview(edition: Edition):
        with store.connect() as db:
            return board(db, edition)

    @api.get("/{edition}/inbox")
    def notifications(edition: Edition, offset: int = Query(0, ge=0)):
        with store.connect() as db:
            return inbox(db, edition, offset)

    @api.post("/{edition}/subscriptions")
    def subscribe(edition: Edition, data: Subscription):
        with store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            rules = subscription_rows(db, edition)
            if len(rules) >= 40:
                raise HTTPException(409, "每个版本最多保存 40 条订阅")
            if any(r["name"] == data.name for r in rules):
                raise HTTPException(409, "同名订阅已存在")
            ident = uuid4().hex
            db.execute("INSERT INTO ops_subscriptions VALUES(?,?,?)", (ident, edition, data.model_dump_json()))
        return {"id": ident}

    @api.put("/{edition}/subscriptions/{ident}")
    def edit_subscription(edition: Edition, ident: str, data: Subscription):
        with store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            old = db.execute("SELECT body FROM ops_subscriptions WHERE id=? AND edition=?", (ident,edition)).fetchone()
            if not old:
                raise HTTPException(404, "订阅不存在")
            if any(r["name"] == data.name and r["id"] != ident for r in subscription_rows(db,edition)):
                raise HTTPException(409, "同名订阅已存在")
            db.execute("UPDATE ops_subscriptions SET body=? WHERE id=?", (data.model_dump_json(),ident))
        return {"id":ident}

    @api.delete("/{edition}/subscriptions/{ident}")
    def unsubscribe(edition: Edition, ident: str):
        with store.connect() as db:
            if not db.execute("DELETE FROM ops_subscriptions WHERE id=? AND edition=?", (ident, edition)).rowcount:
                raise HTTPException(404, "订阅不存在")
            db.execute("DELETE FROM ops_seen WHERE rule_id=?", (ident,))
        return {"ok":True}

    @api.put("/{edition}/subscriptions/{ident}/read/{notice_id}")
    def mark_read(edition: Edition, ident: str, notice_id: str):
        with store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("SELECT 1 FROM ops_subscriptions WHERE id=? AND edition=?", (ident,edition)).fetchone():
                raise HTTPException(404, "订阅不存在")
            if not db.execute("SELECT 1 FROM radar_notices WHERE id=?", (notice_id,)).fetchone():
                raise HTTPException(404, "公告不存在")
            db.execute("INSERT OR IGNORE INTO ops_seen VALUES(?,?)", (ident,notice_id))
        return {"ok":True}

    @api.get("/{edition}/cases/{ident}")
    def case_operations(edition: Edition, ident: str):
        with store.connect() as db:
            return present(scoped_case(db, edition, ident), read_state(db, ident))

    @api.put("/{edition}/cases/{ident}/profile")
    def save_profile(edition: Edition, ident: str, data: Profile):
        with update(store,edition,ident,data.version) as (_,case,state):
            old, new = state["profile"], clean(data)
            if old["stage"]!=new["stage"] and new["stage"] in ("待投递","已投递"):
                unfinished=[t["title"] for t in present(case,state)["tasks"]
                            if t["category"]=="整改" and (t["outdated"] or t["status"]!="已完成")]
                unresolved=[r["title"] for r in case["rows"]
                            if latest_review(case,r)[0] in ("退回修改","待重核","待新版清单")]
                blockers=list(dict.fromkeys(unfinished+unresolved))
                if blockers:
                    raise HTTPException(409,"交标前需完成整改或重新核验："+"、".join(blockers[:5]))
            state["profile"] = new
            differences = [f"{PROFILE_LABELS[k]}：{old.get(k) or '—'} → {v if v is not None and v != '' else '—'}" for k,v in new.items() if old.get(k) != v]
            if differences:
                log(state,"更新项目登记", "；".join(differences))
        return {"version":state["version"]}

    @api.post("/{edition}/cases/{ident}/tasks")
    def add_task(edition: Edition, ident: str, data: Task):
        with update(store,edition,ident,data.version) as (_,case,state):
            item = clean(data)
            item.update(id=uuid4().hex, status="待处理", basis=basis(case,data.row) if data.row else None)
            state["tasks"].append(item)
            log(state, "登记"+data.category, f"{data.title} · {data.owner} · {data.due} · {data.note}")
        return {"id":item["id"], "version":state["version"]}

    @api.post("/{edition}/cases/{ident}/tasks/{task_id}")
    def move(edition: Edition, ident: str, task_id: str, data: Transition):
        with update(store,edition,ident,data.version) as (_,case,state):
            task = next((t for t in state["tasks"] if t["id"] == task_id), None)
            if not task:
                raise HTTPException(404,"任务不存在")
            transitions = {"待处理": {"完成":"已完成"} if task["category"]=="节点" else {"提交复检":"待复检"},
                           "待复检": {"通过复检":"已完成", "退回修改":"待处理"}, "已完成": {"重新打开":"待处理"}}
            old = task["status"]
            if task["row"]:
                current = next((r for r in case["rows"] if r["id"] == task["row"]),None)
                changed = not current or current["fingerprint"] != task["basis"]["fingerprint"]
                if changed and data.action == "通过复检":
                    raise HTTPException(409,"依据已换版，请先退回修改后重新提交复检")
                if changed and data.action in ("完成","提交复检"):
                    log(state,"保留换版前依据", json.dumps(task["basis"],ensure_ascii=False))
                    if current:
                        task["basis"] = basis(case,task["row"])
                    else:
                        # A removed finding can be acknowledged, with the original citation retained in history.
                        task["row"],task["basis"] = "",None
            target = transitions[old].get(data.action)
            if not target:
                raise HTTPException(409, "任务状态已变化或操作不适用")
            task["status"] = target
            log(state,data.action, f"{task['title']} · {data.actor} · {data.note}")
        return {"version":state["version"]}

    @api.post("/{edition}/cases/{ident}/receipts")
    def add_receipt(edition: Edition, ident: str, version: int = Form(ge=0), file: UploadFile = File()):
        name = Path((file.filename or "").replace("\\","/")).name[:180]
        with file.file:
            content = file.file.read(12 * 1024 * 1024 + 1)
        if not name or not content or len(content) > 12 * 1024 * 1024:
            raise HTTPException(400,"请选择非空回执文件，最大 12 MB")
        with update(store,edition,ident,version) as (db,case,state):
            fid = uuid4().hex
            db.execute("INSERT INTO ops_files VALUES(?,?,?,?)",(fid,ident,name,content))
            state["receipts"].append({"id":fid,"name":name,"size":len(content),"time":now()})
            log(state,"添加投递回执",name)
        return {"id":fid,"version":state["version"]}

    @api.get("/{edition}/cases/{ident}/receipts/{fid}")
    def download_receipt(edition: Edition, ident: str, fid: str):
        with store.connect() as db:
            scoped_case(db, edition, ident)
            record = db.execute("SELECT name,content FROM ops_files WHERE id=? AND case_id=?",(fid,ident)).fetchone()
            if not record:
                raise HTTPException(404,"本项目未找到回执")
        return Response(record[1], media_type="application/octet-stream",headers={"Content-Disposition":"attachment; filename*=UTF-8''"+quote(record[0],safe="")})

    @api.get("/{edition}/export")
    def report(edition: Edition):
        wb = Workbook()
        sheet = wb.active
        sheet.title = "投标台账"
        tasks = wb.create_sheet("节点和整改")
        changes = wb.create_sheet("操作历史")
        text_cell(sheet,["项目",*PROFILE_LABELS.values(),"待办数"])
        text_cell(tasks,["项目","类型","事项","负责人","期限","当前状态","备注","原始复核依据"])
        text_cell(changes,["项目","时间","操作","记录"])
        with store.connect() as db:
            db.execute("BEGIN")
            for p in board(db,edition)["projects"]:
                text_cell(sheet,[p["project"],*[p[k] for k in PROFILE_LABELS],p["open_tasks"]])
                case = scoped_case(db,edition,p["case_id"])
                detail = present(case,read_state(db,p["case_id"]))
                for t in detail["tasks"]:
                    locations = (t["basis"] or {}).get("locations",[])
                    text_cell(tasks,[case["name"],t["category"],t["title"],t["owner"],t["due"],t["display_status"],t["note"],"\n".join(locations)])
                for event in detail["history"]:
                    text_cell(changes,[case["name"],event["time"],event["action"],event["detail"]])
        for ws in wb:
            ws.freeze_panes="B2"
            ws.auto_filter.ref=ws.dimensions
        buf=BytesIO()
        wb.save(buf)
        return Response(buf.getvalue(),media_type=XLSX,headers={"Content-Disposition":"attachment; filename=bid-operations.xlsx"})

    return api


PROFILE_LABELS = dict(stage="阶段",owner="负责人",deposit="保证金状态",deposit_amount="保证金（元）",
                      refund_by="应退日期",delivery="投递渠道",receipt_number="回执编号",delivered="投递日期",
                      outcome="结果",winner="中标人",result_amount="中标金额（元）",note="复盘与备注")
