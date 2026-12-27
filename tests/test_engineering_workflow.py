import json
import threading
import time
from io import BytesIO

from docx import Document
from fastapi.testclient import TestClient
import pytest

from tender import local_assistant
from tender.app import create_app


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path)) as c:
        yield c


def setup(client):
    case=client.post("/api/review/cases",json={"name":"虚构进度演练","edition":"engineering"}).json()
    root="/api/engineering/cases/"+case["id"]
    empty=client.get(root).json()
    state=change(client,root,"/outline",empty,{"titles":"施工准备\n机电安装"}).json()
    return root,state


def change(client,root,route,view,payload):
    return client.post(root+route,json={"revision":view["revision"],"caseVersion":view["caseVersion"],**payload})


def await_job(client,path):
    for _ in range(100):
        result=client.get(path).json()
        if result["status"]!="running":
            return result
        time.sleep(.02)
    pytest.fail("local fixture worker timed out")


def test_batch_review_adoption_preferences_and_stale_chapter(client,monkeypatch):
    root,state=setup(client)
    other,_=setup(client)
    state=change(client,root,"/preferences",state,{"text":"各章先说明施工前提。"}).json()
    calls=[]
    def fake(model,system,prompt):
        data=json.loads(prompt)
        calls.append(data)
        return "编制预览："+data["章节"]
    monkeypatch.setattr(local_assistant,"generate_local",fake)
    reply=change(client,root,"/batches",state,{"model":"fixture"})
    assert reply.status_code==202,reply.text
    jid=reply.json()["id"]
    batch=root+"/batches/"+jid
    result=await_job(client,batch)
    chapters=[ch["id"] for ch in state["chapters"]]
    assert [i["status"] for i in result["items"]]==["preview","preview"]
    assert all(v["写作偏好"]=="各章先说明施工前提。" for v in calls)
    assert all(not c["body"] for c in client.get(root).json()["chapters"])
    assert client.get(other+"/batches/"+jid).status_code==404
    assert client.get(batch+"/preview/"+chapters[0]).json()["body"]=="编制预览：施工准备"
    first=change(client,root,"/batches/"+jid+"/adopt/"+chapters[0],state,{})
    assert first.status_code==200,first.text
    state=first.json()
    assert state["chapters"][0]["body"]=="编制预览：施工准备" and state["chapters"][0]["status"]=="草稿"
    assert change(client,root,"/batches/"+jid+"/adopt/"+chapters[0],state,{}).status_code==409
    state=change(client,root,"/chapters/"+chapters[1],state,{"title":"机电安装","body":"手动修订的章节","plan":"接线后联调"}).json()
    assert change(client,root,"/batches/"+jid+"/adopt/"+chapters[1],state,{}).status_code==409
    state=change(client,root,"/preferences",state,{"text":""}).json()
    assert not state["preferences"]
    result=change(client,root,"/chapters/"+chapters[1]+"/rewrite",state,{"model":"fixture","intent":"保留用词"})
    assert result.status_code==200 and calls[-1]["写作偏好"]==""
    assert client.get(root).json()["chapters"][1]["body"]=="手动修订的章节"


def test_stop_prevents_inflight_adoption_and_new_chapter(client,monkeypatch):
    root,state=setup(client)
    entered=threading.Event()
    release=threading.Event()
    finished=threading.Event()
    prompts=[]
    def block(*args):
        prompts.append(args)
        entered.set()
        release.wait(6)
        finished.set()
        return "in-flight result"
    monkeypatch.setattr(local_assistant,"generate_local",block)
    try:
        job=change(client,root,"/batches",state,{"model":"fixture"}).json()
        path=root+"/batches/"+job["id"]
        assert entered.wait(5)
        assert change(client,root,"/batches",state,{"model":"fixture"}).status_code==409
        stopped=client.post(path+"/stop").json()
        assert stopped["status"]=="stopped"
        assert [it["status"] for it in stopped["items"]]==["stopped","stopped"]
        assert client.get(path+"/preview/"+state["chapters"][0]["id"]).status_code==404
    finally:
        release.set()
        assert finished.wait(3)
    assert len(prompts)==1


def test_schedule_evidence_word_and_date_validation(client):
    root,state=setup(client)
    state=change(client,root,"/facts",state,{"title":"计划竣工","text":"计划竣工日期为 2026年12月8日。"}).json()
    state=change(client,root,"/facts",state,{"title":"计划工期","text":"计划工期 90 日历天。"}).json()
    suggested=state["schedule_candidates"]
    assert [s["start"] for s in suggested]==["2026-12-08",""]
    fact_id=suggested[0]["fact"]
    row={"title":"设备联调","start":"2026-12-08","finish":"2026-12-06","fact":fact_id,"owner":"项目工程师"}
    assert change(client,root,"/schedule",state,{"rows":[row]}).status_code==422
    row["finish"]="2026-12-09"
    state=change(client,root,"/schedule",state,{"rows":[row],"reviewer":"项目经理"}).json()
    assert state["schedule"]["current"]
    raw=client.get(root+"/export/docx")
    assert raw.status_code==200
    word=Document(BytesIO(raw.content))
    assert [c.text for c in word.tables[0].rows[1].cells]==["设备联调","2026-12-08","2026-12-09","项目工程师","计划竣工日期为 2026年12月8日。"]
    assert any("项目经理" in p.text for p in word.paragraphs)
    assert change(client,root,"/schedule",state,{"rows":[dict(row,fact="other-case")]}).status_code==404
