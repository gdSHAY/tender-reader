"""Trading platform registrations and CA expiry reminders, scoped to a workspace edition."""
from datetime import date, datetime
from io import BytesIO
import json
from typing import Literal
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from openpyxl import Workbook
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .export import text_cell
from .radar_sources import CST
from .workbench import Edition, XLSX


class Account(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    supplier: str = Field(min_length=1, max_length=180)
    platform: str = Field(min_length=1, max_length=180)
    url: str = Field(default="", max_length=512)
    account: str = Field(default="", max_length=100)
    registration: Literal["已注册", "申请中", "未注册"] = "已注册"
    cert: Literal["未办理", "单位证书", "法定代表人证书", "经办人证书", "其他"] = "未办理"
    holder: str = Field(default="", max_length=100)
    expiry: date | None = None

    @model_validator(mode="after")
    def check_fields(self):
        if self.url:
            parts = urlsplit(self.url)
            if parts.scheme not in {"http","https"} or not parts.hostname or parts.username is not None or parts.password is not None:
                raise ValueError("请输入不含登录凭据的平台 HTTP(S) 地址")
        if self.cert == "未办理" and (self.holder or self.expiry):
            raise ValueError("登记证书持有人或到期日时，请选择证书类型")
        return self


class Change(Account):
    revision: int = Field(ge=1)


class Archive(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(ge=1)
    archived: bool


def unpack(row, today):
    ident, revision, archived, payload = row
    item = json.loads(payload)
    days = (date.fromisoformat(item["expiry"]) - today).days if item.get("expiry") else None
    if archived:
        status = "已归档"
    elif days is not None:
        status = "已过期" if days < 0 else "即将到期" if days <= 30 else "有效"
    else:
        status = "未办理" if item["cert"] == "未办理" else "待核到期日"
    return dict(item,id=ident,revision=revision,archived=bool(archived),days=days,status=status)


def listing(db,edition):
    today = datetime.now(CST).date()
    rows = db.execute("SELECT id,revision,archived,body FROM platform_ledger WHERE edition=?", (edition,))
    items = [unpack(row,today) for row in rows]
    items.sort(key=lambda i:(i["archived"],i["expiry"] or "9999",i["supplier"],i["platform"],i["id"]))
    return {"items":items,"today":today.isoformat(),"reminder_days":30}


def router(store):
    api = APIRouter(prefix="/api/platform-ledger")
    with store.connect() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS platform_ledger(
                    id TEXT PRIMARY KEY,edition TEXT NOT NULL,revision INTEGER NOT NULL,
                    archived INTEGER NOT NULL DEFAULT 0,body TEXT NOT NULL)""")
        db.execute("CREATE INDEX IF NOT EXISTS platform_ledger_edition ON platform_ledger(edition)")

    @api.get("/{edition}")
    def accounts(edition:Edition):
        with store.connect() as db:
            return listing(db,edition)

    @api.post("/{edition}",status_code=201)
    def create(edition:Edition, data:Account):
        ident = uuid4().hex
        with store.connect() as db:
            db.execute("INSERT INTO platform_ledger(id,edition,revision,body) VALUES(?,?,1,?)",
                       (ident,edition,data.model_dump_json()))
        return {"id":ident,"revision":1}

    def change(edition,ident,revision, *, body=None, archived=None):
        with store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row=db.execute("SELECT revision,archived FROM platform_ledger WHERE id=? AND edition=?",(ident,edition)).fetchone()
            if not row:
                raise HTTPException(404,"本版无该平台登记")
            if row[0]!=revision:
                raise HTTPException(409,"平台台账已更新，请刷新后重试")
            if body is not None:
                if row[1]:
                    raise HTTPException(409,"请先恢复已归档的登记，再编辑")
                db.execute("UPDATE platform_ledger SET body=?,revision=revision+1 WHERE id=?",(body,ident))
            else:
                if bool(row[1])==archived:
                    return {"id":ident,"revision":revision}
                db.execute("UPDATE platform_ledger SET archived=?,revision=revision+1 WHERE id=?",(archived,ident))
        return {"id":ident,"revision":revision+1}

    @api.put("/{edition}/{ident}")
    def edit(edition:Edition,ident:str,data:Change):
        return change(edition,ident,data.revision,body=data.model_dump_json(exclude={"revision"}))

    @api.put("/{edition}/{ident}/archive")
    def archive(edition:Edition,ident:str,data:Archive):
        return change(edition,ident,data.revision,archived=data.archived)

    @api.get("/{edition}/export")
    def export(edition:Edition):
        wb=Workbook()
        sheet=wb.active
        sheet.title="平台与CA台账"
        text_cell(sheet,["投标主体","交易平台","网址","注册情况","账号标识","CA 类型","证书持有人","有效期至","状态","剩余天数","修订"])
        with store.connect() as db:
            for item in listing(db,edition)["items"]:
                text_cell(sheet,[item[k] for k in ("supplier","platform","url","registration","account","cert","holder","expiry","status","days","revision")])
        for col,width in zip("ABCDEFGHIJK",[25,28,46,14,24,19,20,16,16,14,10]):
            sheet.column_dimensions[col].width=width
        sheet.freeze_panes="C2"
        sheet.auto_filter.ref=sheet.dimensions
        out=BytesIO()
        wb.save(out)
        return Response(out.getvalue(),media_type=XLSX,
                        headers={"Content-Disposition":'attachment; filename="platform-ca-'+edition+'.xlsx"'})
    return api
