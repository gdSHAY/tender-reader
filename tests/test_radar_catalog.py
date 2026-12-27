from fastapi.testclient import TestClient

from tender.app import create_app
from tender.radar import catalog, sources


def test_combining_geography_profession_money_and_contract(tmp_path, monkeypatch):
    chinese = sources.listing("central", """<ul><li><a href="./202611/t20261128_7771.htm">苏州市公建改造提升项目公开招标公告</a>
       <em>2026-11-28 09:00</em><em>江苏省</em><em>苏州市建设中心</em></li></ul>""")[0]
    details = """<div><p>采购预算：300 万元</p><p>最高限价：280 万元</p>
       <p>项目编号：SZ-264991</p><p>合同履行期限：180 日历天</p>
       <p>本项目不接受联合体。</p><p>申请人的资格要求</p><p>投标人须提供有效的营业执照。</p>
       <p>投标截止时间：2027年1月15日 14:00</p></div>"""
    over = sources.overseas.parse_uk({"releases":[{"id":"121-2026","tag":["tender"],"date":"2026-11-28T08:00:00Z",
        "buyer":{"name":"Public Facilities"},"tender":{"title":"Library building construction",
        "mainProcurementCategory":"works","value":{"amount":500000,"currency":"GBP"},
        "tenderPeriod":{"endDate":"2027-01-15T10:00:00Z"}}}]},sources.CST,sources.now())[0]
    monkeypatch.setattr(sources,"sync_channels",lambda _: [("central",[chinese],""),("uk",[over],"")])
    monkeypatch.setattr(sources,"fetch",lambda _:details)
    with TestClient(create_app(tmp_path)) as client:
        base="/api/radar"
        client.post(base+"/sync").raise_for_status()
        assert client.get(base+"/catalog").json()["china"][-1]["id"]=="台湾"
        assert client.post(base+"/details/complete",json={"ids":[chinese["id"],over["id"]]}).json()=={"updated":1,"cached":1,"unavailable":0}
        params={"places":"city:"+catalog.locality_code("江苏","苏州市"),"industry":"construction","currency":"CNY","price_basis":"ceiling",
                "price_min":"2700000","price_max":"2900000","duration_min":"180","duration_max":"180",
                "deadline_to":"2027-01-15","joint":"no","qualification":"营业执照","code":"SZ-264991"}
        response=client.get(base+"/notices",params=params)
        assert response.status_code==200,response.text
        result=response.json()["items"];assert [r["id"] for r in result]==[chinese["id"]]
        assert result[0]["meta"]["budget"]==3000000
        assert result[0]["meta"]["city"]=="苏州市"
        assert client.get(base+"/export",params=params).content.startswith(b"PK")
        for f in ({"places":"market:domestic","currency":"GBP","price_min":"1"},{"places":"country:FR"},{"deadline_from":"2027-01-16"}):
            assert client.get(base+"/notices",params=f).json()["total"]==0
        f={"places":"province:江苏|country:GB"}
        assert client.get(base+"/notices",params=f).json()["total"]==2
        assert client.get(base+"/notices",params={"places":"group:欧洲","price_min":"499999","currency":"GBP"}).json()["items"][0]["id"]==over["id"]
        assert client.get(base+"/notices",params={"price_min":"200","price_max":"100"}).status_code==422
        view={"name":"设施项目","filters":params}
        client.post(base+"/views",json=view).raise_for_status()
        assert client.get(base+"/overview").json()["views"][0]["filters"]["places"]==params["places"]


def test_city_filter_uses_explicit_region_before_buyer_location():
    for region,province,city in [
        ("江苏省苏州市", "江苏", "苏州市"), ("北京市朝阳区", "北京", "朝阳区"),
        ("香港特別行政區九龍", "香港", "九龙"), ("澳門特別行政區氹仔", "澳门", "氹仔"),
        ("臺灣省臺北市", "台湾", "台北市"), ("广东省 深圳市 南山区", "广东", "深圳市"),
    ]:
        meta=catalog.position(region, "招标公告", "南京市代理机构", {}, "local")
        assert meta["province"] == province and meta["city"] == city
        assert catalog.place_match(meta, "city:" + catalog.locality_code(province,city)) == 1
    ambiguous=catalog.position("江苏省南京市、苏州市", "招标公告", "南京市代理机构", {}, "local")
    assert ambiguous["province"] == "江苏" and ambiguous["city"] == ""


def test_classifiers_remain_conservative():
    assert catalog.cny("€50000欧元") is None
    assert catalog.cny("100万元（含税）") == 1000000
    assert catalog.cny("100至200万元") is None
    found=sources.detail("<p>合同期限：一年</p><p>投标截止时间：2027年1月15日 09:00</p>")
    assert found["contract"]=="一年"
    import json
    meta=json.loads(catalog.index_notice("维护","不完整","江苏","招标","local",json.dumps(found)))
    assert meta["duration"] is None
    assert catalog.place_match(meta,"city:江苏/南京市")==0


def test_only_radar_bids_and_legacy_references(tmp_path,monkeypatch):
    tender=sources.listing("central", """<ul><li><a href="./202611/t20261128_8881.htm">大厦装修公开招标公告</a>
       <em>2026-11-28 09:00</em><em>北京</em><em>采购人</em></li></ul>""")[0]
    consult={**tender,"id":"old-consult","url":tender["url"].replace("8881","8882"),"source":"local-consult","title":"装修项目竞争性磋商公告"}
    update={**tender,"id":"old-update","url":tender["url"].replace("8881","8883"),"source":"central-update","kind":"更正","title":"大厦装修更正公告"}
    called=[]
    def fetch(keys):
        called.extend(keys)
        return [("central",[tender,consult,update],"")]
    monkeypatch.setattr(sources,"sync_channels",fetch)
    app=create_app(tmp_path)
    with TestClient(app) as client:
        base="/api/radar"
        with app.state.store.connect() as db:
            db.execute("""INSERT INTO radar_notices(id,source,url,title,region,buyer,kind,published)
                VALUES(:id,:source,:url,:title,:region,:buyer,:kind,:published)""",update)
        assert client.post(base+"/sync").json()["added"]==1
        assert called==list(sources.BID_SOURCES) and "central-update" not in called
        assert client.get(base+"/notices").json()["total"]==1
        assert client.get(base+"/notices",params={"kind":"更正"}).json()["total"]==0
        assert client.get(base+"/overview").json()["total"]==1
        assert client.get(base+"/notices/old-update").is_success
        assert client.get(base+"/notices/old-consult").status_code==404

def test_domestic_recent_pages_and_works_notice_type():
    visited=[]
    def get(url):
        visited.append(url)
        return """<div><ul><li><a href="/jyxxggjtbyqs/20261128/111.html">【朝阳区】[S110000A001042000001] 市政工程施工招标公告</a><span>2026-11-28</span></li>
        <li><a href="/jyxxggjtbyqs/20261128/112.html">【通州区】某建筑施工资格预审公告</a><span>2026-11-28</span></li></ul></div>"""
    key,rows,error=sources.fetch_channel("beijing-works",get)
    assert key=="beijing-works" and not error
    assert len(visited)==5 and visited[1].endswith("index_2.html")
    assert len(rows)==1 and rows[0]["title"].endswith("招标公告")
    assert len(sources.bid_pages("local"))==5
    assert sources.bid_pages("local")[-1].endswith("index_4.htm")
    assert not sources.is_bid_notice("just","招标","设备采购中标公告")


def test_municipal_and_architectural_titles_with_no_literal_label():
    import json
    for title in ("某镇基础设施修缮工程施工招标公告","某大学学生宿舍楼项目（施工图设计）招标公告"):
        fields=json.loads(catalog.index_notice(title,"","北京","招标","beijing-works","{}"))
        assert "construction" in fields["industry"]


def test_select_multiple_radar_sources_for_filter_export_and_sync(tmp_path,monkeypatch):
    from io import BytesIO
    from openpyxl import load_workbook

    html='<ul><li><a href="./202611/t20261129_601.htm">图书采购公开招标公告</a><em>2026-11-29</em><em>北京</em><em>采购人</em></li></ul>'
    central=sources.listing("central",html)[0]
    local=sources.listing("local",html.replace("601.htm","602.htm"))[0]
    third={**central,"id":"just-sample","source":"just","url":"https://zbb.just.edu.cn/2026/1129/c45a55/page.htm"}
    rows={"central":central,"local":local,"just":third}
    requested=[]

    def fake_sync(keys):
        requested.append(keys)
        return [(key,[rows[key]] if key in rows else [],"") for key in keys]

    monkeypatch.setattr(sources,"sync_channels",fake_sync)
    with TestClient(create_app(tmp_path)) as client:
        base="/api/radar"
        selected={"source_ids":"central,local,central"}
        assert client.post(base+"/sync",params=selected).json()["added"]==2
        assert requested==[["central","local"]]
        assert client.post(base+"/sync").json()["added"]==1
        assert len(requested[-1])==len(sources.BID_SOURCES)
        response=client.get(base+"/notices",params=selected)
        assert {n["source"] for n in response.json()["items"]}=={"central","local"}
        assert client.get(base+"/notices",params={"source":"just"}).json()["total"]==1
        assert client.get(base+"/notices",params={**selected,"region":"江苏"}).json()["total"]==0
        assert client.post(base+"/sync",params={"source_ids":"central,unknown"}).status_code==422
        assert client.get(base+"/notices",params={"source_ids":"unknown"}).status_code==422
        exported=client.get(base+"/export",params=selected)
        assert load_workbook(BytesIO(exported.content)).active.max_row==3
        view={"name":"中央及地方","filters":selected}
        client.post(base+"/views",json=view).raise_for_status()
        info=client.get(base+"/overview").json()
        assert info["views"][0]["filters"]["source_ids"]==selected["source_ids"]
        assert next(c for c in info["channels"] if c["id"]=="just")["cached"]==1


def test_saved_official_portals_are_persistent_and_separate_from_sync(tmp_path):
    site="https://www.ggzy.gov.cn/deal/dealList.html?HEADER_DEAL_TYPE=01"
    second="https://www.ccgp.gov.cn/"
    base="/api/radar"
    with TestClient(create_app(tmp_path)) as client:
        assert client.put(base+"/portals",json={"add":[site,site]}).json()["portals"]==[site]
        assert client.get(base+"/overview?edition=general").json()["portals"]==[]
        assert client.put(base+"/portals",json={"add":[second]}).json()["portals"]==[site,second]
        assert client.put(base+"/portals",json={"add":["https://example.com/"]}).status_code==422
        assert client.get(base+"/notices",params={"source_ids":"central"}).status_code==200
    with TestClient(create_app(tmp_path)) as client:
        assert client.get(base+"/overview").json()["portals"]==[site,second]
        assert client.put(base+"/portals",json={"remove":[site]}).json()["portals"]==[second]
