from io import BytesIO

from docx import Document
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from tender.app import create_app
from tender.workbench import SAMPLE
from tender import radar_sources as sources


def test_general_evidence_and_annotated_draft(tmp_path):
    with TestClient(create_app(tmp_path)) as c:
        case=c.post("/api/review/cases",json={"name":"服务样本","edition":"general"}).json()
        root="/api/review/cases/"+case["id"]
        for slot,name in [("招标文件","通用采购要求.pdf"),("投标函","通用商务响应.pdf")]:
            result=c.post(root+"/files",data={"version":case["version"],"slot":slot},files={"file":(name,(SAMPLE/name).read_bytes())})
            assert result.status_code==200,result.text
            case=result.json()
        row=next(row for row in case["rows"] if row["title"]=="服务期限")
        assert row["state"]=="数值一致" and len(row["evidence"])>=2
        ev=row["evidence"][0]
        path=f"/api/evidence/{case['id']}/{ev['file']}/{ev['page']}"
        page=c.get(path).json()
        assert any(line["text"]==ev["quote"] and len(line["bbox"])==4 for line in page["lines"])
        assert c.get(path+"/image").content.startswith(b"\x89PNG\r\n\x1a\n")
        assert c.get(path.rsplit("/",1)[0]+"/9999").status_code==404
        other=c.post("/api/review/cases",json={"name":"另一个项目"}).json()
        assert c.get(path.replace(case["id"],other["id"])).status_code==404

        a="/api/assistant/cases/"+case["id"]
        refs=c.get(a,params={"q":"服务期限"}).json()["sources"]
        assert refs
        data={"case_version":case["version"],"revision":0,"ids":[refs[0]["id"]],"title":"服务承诺","body":"请结合项目核对。"}
        assert c.put(a,json=data).status_code==200
        assert c.put(a,json=data).status_code==409
        word=Document(BytesIO(c.get(a+"/word").content))
        assert refs[0]["quote"] in "\n".join(p.text for p in word.paragraphs)


def test_pursuit_decision_references_and_edition_scope(tmp_path,monkeypatch):
    body='<li><a href="./202611/t20261127_12345.htm">维修采购</a><em>2026-11-27</em><em>江苏</em><em>采购中心</em></li>'
    record=sources.listing("central","<ul>"+body+"</ul>")[0]
    monkeypatch.setattr(sources,"sync_channels",lambda _: [("central",[record],"")])
    clause="投标人须提供有效的营业执照。"
    monkeypatch.setattr(sources,"fetch",lambda _: "<p>申请人的资格要求</p><p>"+clause+"</p>")
    with TestClient(create_app(tmp_path)) as c:
        c.post("/api/radar/sync").raise_for_status()
        cid=c.post("/api/review/cases",json={"name":"校园采购","edition":"general"}).json()["id"]
        c.post("/api/general/cases/"+cid+"/materials",data={"supplier":"示范公司","kind":"资质证书","title":"营业执照","expiry":"2000-01-01"}).raise_for_status()
        c.post("/api/radar/notices/"+record["id"]+"/inspect").raise_for_status()
        path="/api/pursuit/general/"+record["id"]
        view=c.get(path,params={"supplier":"示范公司"}).json()
        assert view["rows"][0]["quote"]==clause
        assert view["rows"][0]["materials"][0]["status"]=="已过期"
        decision={"version":0,"supplier":"示范公司","choice":"暂缓","reason":"证件已过期","owner":"经办人"}
        assert c.post(path,json=decision).status_code==200
        assert c.post(path,json=decision).status_code==409
        assert c.get(path.replace("/general/","/engineering/"),params={"supplier":"示范公司"}).json()["history"]==[]
        book=load_workbook(BytesIO(c.get(path+"/export",params={"supplier":"示范公司"}).content))
        assert book["评估历史"]["B2"].value=="暂缓"


def test_subject_material_search_with_and_without_local_model(tmp_path,monkeypatch):
    from tender import local_assistant

    embedded=[]
    def simulated_model(path,data=None,timeout=4):
        if path=="tags":return {"models":[{"name":"test-embed","digest":"fixture-digest"}]}
        if path=="show":return {"capabilities":["embedding"],"model_info":{"general.parameter_count":12345}}
        assert path=="embed"
        embedded.extend(data["input"])
        return {"embeddings":[[1.0,0.0] if "执照" in text else [0.0,1.0] for text in data["input"]]}
    monkeypatch.setattr(local_assistant,"ollama",simulated_model)
    with TestClient(create_app(tmp_path)) as c:
        case=c.post("/api/review/cases",json={"name":"资料检索","edition":"general"}).json()
        root="/api/general/cases/"+case["id"]
        for company in ("甲公司","乙公司"):
            c.post(root+"/materials",data={"supplier":company,"kind":"资质证书","title":company+"营业执照","reference":"XYZ-290"}).raise_for_status()
        c.post(root+"/basis",json={"supplier":"甲公司","revision":0,"case_version":case["version"]}).raise_for_status()
        url="/api/material-search/"+case["id"]
        plain=c.post(url,json={"query":"XYZ-290"}).json()
        assert not embedded and [m["title"] for m in plain["items"]]==["甲公司营业执照"]
        query={"query":"有效执照","model":"test-embed"}
        result=c.post(url,json=query);assert result.status_code==200,result.text
        assert result.json()["items"][0]["methods"]==["编号或关键词","本机语义检索"]
        assert len(embedded)==2
        c.post(url,json=query).raise_for_status()
        assert len(embedded)==3
