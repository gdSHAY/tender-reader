from io import BytesIO
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from tender import workbench
from tender.app import create_app


def setup(tmp_path):
    app=create_app(tmp_path)
    return app.state.store,TestClient(app)


def add_pdf(store,cid,slot,lines):
    from hashlib import sha256
    body="\n".join(lines).encode()
    digest=sha256(body).hexdigest()
    pages=[{"number":1,"method":"text","warning":"","lines":[{"text":line} for line in lines]}]
    with store.connect() as db:
        case=workbench.get_case(db,cid)
        workbench.cache(db,digest,body,pages)
        workbench.attach(db,case,slot,slot+".pdf",digest,pages)
        case["version"]+=1
        workbench.save(db,case)


def test_preflight_source_review_export_and_invalidation(tmp_path):
    store,client=setup(tmp_path)
    with client as c:
        for edition in ("general","engineering"):
            cid=c.post("/api/review/cases",json={"name":"投标人测试","edition":edition}).json()["id"]
            base=f"/api/preflight/{edition}/cases/{cid}"
            wrong="general" if edition=="engineering" else "engineering"
            assert c.get(f"/api/preflight/{wrong}/cases/{cid}").status_code==404
            assert "待补材料" in [r["status"] for r in c.get(base).json()["rows"]]
            add_pdf(store,cid,"招标文件",["项目名称：本期服务。","招标编号：ABC-001。","投标函须加盖公章。","技术评分满分30分。"])
            add_pdf(store,cid,"投标函",["项目名称：上期服务。","项目编号：OLD-009。"])
            rows={r["id"]:r for r in c.get(base).json()["rows"]}
            row=rows["identity-项目编号"]
            assert row["status"]=="发现差异"
            assert len(row["evidence"])==2 and row["evidence"][1]["page"]==1
            assert rows["identity-项目名称"]["status"]=="发现差异"
            assert rows["sign"]["status"]=="人工核验" and rows["sign"]["evidence"]
            assert any(r["group"]=="评分" for r in rows.values())
            ack={"item":row["id"],"fingerprint":row["fingerprint"],"revision":0,"owner":"王工","result":"退回修改","note":"请复核投标函第1页编号"}
            assert c.post(base+"/review",json=ack).status_code==200
            assert c.post(base+"/review",json=ack).status_code==409
            add_pdf(store,cid,"投标函",["项目编号：ABC-001。","项目名称：本期服务。"])
            updated=next(r for r in c.get(base).json()["rows"] if r["id"]==row["id"])
            assert updated["status"]=="已比对" and updated["human_status"]=="依据已变，待重核"
            response=c.get(base+"/export");assert response.status_code==200
            book=load_workbook(BytesIO(response.content))
            assert book.sheetnames==["交标前体检","原文证据","人工复核记录"]
            assert book["人工复核记录"]["C2"].value=="王工"
            assert book["原文证据"].max_row>2

def test_custom_rule_uses_this_editions_trigger_and_original_response(tmp_path):
    store,client=setup(tmp_path)
    with client as c:
        a=c.post("/api/review/cases",json={"name":"A","edition":"general"}).json()["id"]
        b=c.post("/api/review/cases",json={"name":"B","edition":"engineering"}).json()["id"]
        assert c.post("/api/preflight/general/rules",json={"title":"禁用旧简称","trigger":"运维","mode":"禁用词","keyword":"旧业主"}).is_success
        base="/api/preflight/general/cases/"+a
        assert not any(r["group"]=="企业规则" for r in c.get(base).json()["rows"])
        add_pdf(store,a,"招标文件",["信息系统运维服务。"])
        add_pdf(store,a,"技术标",["为旧业主提供技术支持。"])
        result=c.get(base).json()
        row=next(r for r in result["rows"] if r["group"]=="企业规则")
        assert row["status"]=="发现差异" and len(row["evidence"])==2
        rid=result["rules"][0]["id"]
        assert c.get("/api/preflight/engineering/cases/"+b).json()["rules"]==[]
        assert c.put("/api/preflight/engineering/rules/"+rid,json={"enabled":False}).status_code==404
        assert c.put("/api/preflight/general/rules/"+rid,json={"enabled":False}).is_success
        assert not any(r["group"]=="企业规则" for r in c.get(base).json()["rows"])


def test_similarity_retains_actual_page_and_excludes_other_edition(tmp_path):
    store,client=setup(tmp_path)
    def case(name,edition):
        return client.post("/api/review/cases",json={"name":name,"edition":edition}).json()["id"]
    l=case("甲测试","engineering")
    r=case("乙测试","engineering")
    g=case("通用测试","general")
    common="我方完全响应招标文件的各项要求。"
    template="全部电缆桥架的表面处理均须采用耐腐蚀的热浸镀锌工艺。"
    shared="设备迁移每批次核对接线端清单和作业窗口，逐台填写复测和交接报告。"
    add_pdf(store,l,"招标文件",[template])
    for cid in [l,r,g]:
        add_pdf(store,cid,"技术标",[common,template,shared,("左侧实施说明" if cid==l else "右侧实施说明")])
    def offered(cid):
        return next(f["id"] for f in client.get("/api/review/cases/"+cid).json()["files"] if f["slot"]=="技术标")
    root="/api/preflight/engineering/cases/"+l
    items=client.get(root+"/comparison-files").json()
    assert {f["case"] for f in items}=={l,r}
    result=client.post(root+"/compare",json={"left":offered(l),"other_case":r,"right":offered(r)})
    assert result.status_code==200,result.text
    hits=result.json()["rows"]
    assert {x["category"] for x in hits}=={"待核片段","常见格式用语","招标原文重复"}
    hit=next(x for x in hits if x["category"]=="待核片段")
    assert hit["left"]["case"]==l and hit["right"]["case"]==r and hit["right"]["page"]==1
    assert hit["right"]["quote"] in shared
    assert client.post(root+"/compare",json={"left":offered(l),"other_case":g,"right":offered(g)}).status_code==404
