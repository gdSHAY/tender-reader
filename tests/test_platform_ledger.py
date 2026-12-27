from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from io import BytesIO

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from tender.app import create_app
from tender.radar_sources import CST


def account(**fields):
    return dict({"supplier":"测试工程有限公司","platform":"公共资源平台","cert":"单位证书","holder":"测试经办人"},**fields)


def test_expiry_export_and_scope(tmp_path):
    base="/api/platform-ledger"
    with TestClient(create_app(tmp_path)) as c:
        today=datetime.now(CST).date()
        fixtures=[(-1,"已过期"),(0,"即将到期"),(30,"即将到期"),(31,"有效")]
        for delta,_ in fixtures:
            data=account(expiry=(today+timedelta(days=delta)).isoformat(),account="="+str(delta))
            assert c.post(base+"/engineering",json=data).status_code==201
        assert c.post(base+"/engineering",json=account()).status_code==201
        assert c.post(base+"/engineering",json=account(cert="未办理",holder="")).status_code==201
        listing=c.get(base+"/engineering").json()
        assert (listing["today"],listing["reminder_days"])==(today.isoformat(),30)
        rows=listing["items"]
        assert [(r["days"],r["status"]) for r in rows if r["days"] is not None]==fixtures
        assert {r["status"] for r in rows if r["days"] is None}=={"待核到期日","未办理"}
        assert not c.get(base+"/general").json()["items"]
        ident=rows[0]["id"]
        assert c.put(base+"/general/"+ident,json=account(revision=1)).status_code==404
        assert c.put(base+"/general/"+ident+"/archive",json={"revision":1,"archived":True}).status_code==404
        for field in ("password","pin","private_key"):
            assert c.post(base+"/engineering",json=account(**{field:"dummy"})).status_code==422
        assert c.post(base+"/engineering",json=account(url="https://user:fake@example.org")).status_code==422
        assert c.post(base+"/engineering",json=account(url="javascript:alert(1)")).status_code==422
        assert c.post(base+"/engineering",json=account(cert="未办理")).status_code==422
        assert c.get(base+"/invalid").status_code==422
        sheet=load_workbook(BytesIO(c.get(base+"/engineering/export").content)).active
        assert (sheet.max_row,sheet["E2"].value,sheet["E2"].data_type,sheet["J2"].value)==(7,"=-1","s",-1)
        assert load_workbook(BytesIO(c.get(base+"/general/export").content)).active.max_row==1


def test_conflicting_edit_archive_and_restore(tmp_path):
    base="/api/platform-ledger/general"
    with TestClient(create_app(tmp_path)) as c:
        ident=c.post(base,json=account()).json()["id"]
        path=base+"/"+ident
        def change(holder):
            return c.put(path,json=account(revision=1,holder=holder)).status_code
        with ThreadPoolExecutor(max_workers=2) as workers:
            assert sorted(workers.map(change,["张工","陈工"]))==[200,409]
        assert c.put(path+"/archive",json={"revision":1,"archived":True}).status_code==409
        assert c.put(path+"/archive",json={"revision":2,"archived":True}).json()["revision"]==3
        assert c.put(path,json=account(revision=3,holder="王工")).status_code==409
        assert c.get(base).json()["items"][0]["status"]=="已归档"
        assert c.put(path+"/archive",json={"revision":3,"archived":False}).json()["revision"]==4
    with TestClient(create_app(tmp_path)) as c:
        final=c.get(base).json()["items"][0]
        assert final["revision"]==4 and not final["archived"] and final["holder"] in {"张工","陈工"}
