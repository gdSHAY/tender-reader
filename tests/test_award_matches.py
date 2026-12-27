import json
from fastapi.testclient import TestClient
from tender import radar_sources
from tender.app import create_app


def test_official_sources_and_qualification_excerpts():
    for name in ("central-award","local-award","central-deal","local-deal"):
        sample="""<ul><li><a href="./202611/t20261127_12345678.htm">网络服务中标公告</a><em>2026-11-27</em><em>北京</em><em>学院</em></li></ul>"""
        record=radar_sources.listing(name,sample)[0]
        assert record["kind"]=="结果" and record["url"].startswith(radar_sources.SOURCES[name][1])
    p="投标人须具有有效的特种设备安装许可证。"
    html=f"<p>二、申请人的资格要求</p><p>{p}</p><p>本项目不接受联合体。</p><p>三、获取招标文件</p><p>代理机构地址为上海。</p><p>项目编号：ABC-011。</p>"
    data=radar_sources.detail(html)
    assert data["qualification_lines"]==[p,"本项目不接受联合体。"]
    assert data["code"]=="ABC-011" and radar_sources.detail(html,"结果")["qualification_lines"]==[]


def test_candidate_links_are_evidence_not_outcomes(tmp_path):
    app=create_app(tmp_path)
    with TestClient(app) as c:
        cid=c.post("/api/review/cases",json={"name":"校园网络运维服务","edition":"general"}).json()["id"]
        rc=c.get("/api/general/cases/"+cid).json()
        assert c.post("/api/general/cases/"+cid+"/basis",json={"case_version":rc["case_version"],"revision":rc["revision"],"project_no":"ZX-009","buyer":"甲采购中心"}).is_success
        with app.state.store.connect() as db:
            for i,(title,buyer,number) in enumerate([("第一包中标公告","甲采购中心","ZX-009"),("校园网络运维服务成交公告","甲采购中心",""),
                ("校园网络运维服务成交公告","乙采购中心",""),("校园网络运维服务成交公告","甲采购中心","ZX-009-2")]):
                db.execute("INSERT INTO radar_notices (id,source,url,title,region,buyer,kind,published,details) VALUES(?,?,?,?,?,?,?,?,?)",
                           (str(i),"central-award",f"https://www.ccgp.gov.cn/cggg/zygg/zbgg/202611/t20261127_{100+i}.htm",title,"北京",buyer,"结果","2026-11-27",json.dumps({"code":number})))
        base="/api/awards/general/cases/"+cid
        rows=c.get(base).json();assert rows["total_checked"]==4
        assert [r["id"] for r in rows["items"]]==["0","1"]
        assert rows["items"][0]["exact_code"] and "采购人一致" in rows["items"][1]["reason"]
        assert c.get(base.replace("/general/","/engineering/")).status_code==404
        assert c.get("/api/operations/general/cases/"+cid).json()["profile"]["outcome"]=="待公布"
