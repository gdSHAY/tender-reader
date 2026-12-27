"""Offline, deterministic tests; no robot or public source connection is used."""
import hashlib
import json
import threading

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from tender import edition_operations, radar, radar_automation as auto, workbench
from tender.store import Store

URL="https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=00000000-0000-4000-8000-000000000000"
SOURCE="https://www.ccgp.gov.cn/cggg/zygg/gkzb/202611/t20261127_"


@pytest.fixture
def env(tmp_path,monkeypatch):
    store=Store(tmp_path)
    app=FastAPI()
    app.include_router(workbench.router(store))
    app.include_router(radar.radar_router(store))
    app.include_router(edition_operations.router(store))
    worker=auto.RadarAutomation(store)
    app.include_router(worker.router())
    def forbidden(*args,**kwargs):
        raise AssertionError("test attempted external connection")
    monkeypatch.setattr(auto.http.client,"HTTPSConnection",forbidden)
    monkeypatch.setattr(radar.sources,"sync_channels",forbidden)
    with TestClient(app) as client:
        yield client,worker,store


def insert(store,ident,title,region="江苏"):
    url=SOURCE+str(ident)+".htm"
    with store.connect() as db:
        db.execute("""INSERT INTO radar_notices(id,source,url,title,region,buyer,kind,published)
                      VALUES(?, 'central',?,?,?,'公共事业中心','招标','2026-11-28')""",
                   (str(ident),url,title,region))
    return url


def test_opt_in_schedule_and_sync_lock(env,monkeypatch):
    c,w,store=env
    path="/api/radar/automation/general"
    assert c.get(path).json()["schedule"]["enabled"]==0
    w.tick()
    req={"enabled":True,"minutes":15,"revision":0}
    assert c.put(path+"/schedule",json=req).status_code==200
    assert c.put(path+"/schedule",json=req).status_code==409
    another=auto.RadarAutomation(store)
    assert another.info("engineering")["schedule"]["enabled"]==1
    def due():
        with store.connect() as db:
            db.execute("UPDATE radar_auto_schedule SET next_run=0")
    # With a manual sync in flight, the timer shares the existing lock.
    due()
    store.radar_sync_lock.acquire()
    try:another.tick()
    finally:store.radar_sync_lock.release()
    assert "合并" in w.info("general")["schedule"]["status"]
    entered=threading.Event()
    finish=threading.Event()
    calls=[]
    def fake_sync(keys):
        calls.append(True)
        entered.set()
        assert finish.wait(5)
        return [("central",[],"模拟来源不可用")]
    monkeypatch.setattr(radar.sources,"sync_channels",fake_sync)
    due()
    t=threading.Thread(target=w.tick)
    t.start()
    try:
        assert entered.wait(5)
        w.tick()
        another.tick()
        assert c.post("/api/radar/sync").status_code==409
    finally:
        finish.set();t.join(5)
    assert calls==[True] and "保留" in w.info("general")["schedule"]["status"]
    settings=c.put(path+"/schedule",json={**req,"revision":1,"enabled":False}).json()
    assert not settings["schedule"]["next_run"]


def test_subscription_delivery_scopes_credentials_and_restart(env,monkeypatch):
    c,w,store=env
    sent=[]
    def transport(hook,secret,title,url):
        assert hook==URL and not secret
        sent.append((title,url))
        return "已送达"
    monkeypatch.setattr(auto,"send_notice",transport)
    # Keep the repository tests portable while representing OS account protection.
    vault={}
    def lock(s):
        if not s:return b""
        token=hashlib.sha256(s.encode()).digest()
        vault[token]=s
        return token
    monkeypatch.setattr(auto,"protect",lock)
    monkeypatch.setattr(auto,"unprotect",lambda b:vault[b] if b else "")
    insert(store,1,"校园旧公告")
    for edition in ["general","engineering"]:
        sub="/api/operations/"+edition+"/subscriptions"
        assert c.post(sub,json={"name":"校园","keywords":"校园","region":"江苏"}).status_code==200
        assert c.post(sub,json={"name":"采购","keywords":"采购"}).status_code==200
        path="/api/radar/automation/"+edition+"/channel"
        body={"enabled":True,"revision":0,"webhook":URL}
        assert c.put(path,json={**body,"webhook":"https://example.invalid/secret"}).status_code==422
        updated=c.put(path,json=body)
        assert updated.status_code==200 and URL not in updated.text
    good=insert(store,2,"校园采购公开公告")
    insert(store,3,"校园运维公告","浙江")
    with store.connect() as db:
        db.execute("UPDATE radar_notices SET note='不应发送个人跟进',case_id='private project' WHERE id='2'")
        assert URL.encode() not in db.execute("SELECT hook FROM radar_auto_channels WHERE edition='general'").fetchone()[0]
    w.tick()
    auto.RadarAutomation(store).tick()
    assert sent==[("校园采购公开公告",good)]
    # An ambiguous network response is never blindly retried on restart.
    def timeout(*args):
        sent.append(args[2:])
        raise TimeoutError
    monkeypatch.setattr(auto,"send_notice",timeout)
    newer=insert(store,4,"校园采购新公告")
    w.tick()
    auto.RadarAutomation(store).tick()
    assert sent[-1]==("校园采购新公告",newer) and len(sent)==2
    assert "待核" in w.info("engineering")["channel"]["status"]
    for edition in ("general","engineering"):
        res=c.put("/api/radar/automation/"+edition+"/channel",json={"enabled":False,"revision":1,"clear":True})
        assert res.status_code==200 and not res.json()["channel"]["configured"]
    insert(store,5,"校园采购后续")
    w.tick()
    assert len(sent)==2


@pytest.mark.parametrize(("hook","brand"),[(URL,"企业微信"),("https://oapi.dingtalk.com/robot/send?access_token="+"0"*64,"钉钉"),
    ("https://open.feishu.cn/open-apis/bot/v2/hook/00000000-0000-4000-8000-000000000000","飞书")])
def test_robot_payload_and_official_urls(monkeypatch,hook,brand):
    posted=[]
    class Fake:
        def __init__(self,host,timeout): self.host=host
        def request(self,method,path,body,headers):posted.append((self.host,path,json.loads(body)))
        def getresponse(self):return self
        status=200
        def read(self,n):return b'{"errcode":0,"code":0}'
        def close(self):pass
    monkeypatch.setattr(auto.http.client,"HTTPSConnection",Fake)
    assert auto.provider(hook)==brand
    assert auto.send_notice(hook,"mock-signing" if brand!="企业微信" else "","公开标题",SOURCE+"2.htm")=="已送达"
    data=posted[0][2]
    assert (data.get("content") or data["text"])["text" if brand=="飞书" else "content"]=="公开标题\n"+SOURCE+"2.htm"
    if brand=="钉钉":assert "sign=" in posted[0][1]
    if brand=="飞书":assert data.get("sign")
    with pytest.raises(ValueError):
        auto.send_notice(hook,"","本地文件","http://127.0.0.1/private")
    assert len(posted)==1
