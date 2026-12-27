from io import BytesIO

from fastapi.testclient import TestClient
from openpyxl import load_workbook
from tender.app import create_app
from tender import radar_sources as src


def listed(source="central"):
    body = "<ul>" + "".join(
        f'<li><a href="./202611/t20261127_{i}.htm">机电安装{i}%</a>'
        '<em>2026-11-27 08:00</em><em>江苏</em><em>公共采购中心</em></li>'
        for i in (12345, 12346)
    ) + "</ul>"
    return src.listing(source, body)


def test_radar_sources_keep_different_lots_and_deadline_evidence():
    rows = listed()
    assert len({r["id"] for r in rows}) == 2
    assert rows == listed()
    school = src.listing("just", '<table><tr><td><a class="newsTitle" href="/2026/1127/c15a20/page.htm">2026-01-01 校园改造</a></td><td>2026-11-27</td></tr></table>')
    assert school[0]["published"] == "2026-11-27"
    explicit = "<p>提交投标文件截止时间：2026年12月5日 09:00（北京时间）</p>"
    prose = "<p>投标人应于2026年12月5日9点00分（北京时间）前递交投标文件。</p>"
    assert src.detail(prose, "更正")["deadline"] == ""
    assert src.detail("<p>原提交投标文件截止时间：2026年12月5日9点00分</p>")["deadline"] == ""
    assert src.detail(prose)["deadline"] == "2026-12-05 09:00"
    assert src.detail(prose.replace("递交投标文件", "获取招标文件"))["deadline"] == ""
    assert src.detail(prose + explicit.replace("12月5日", "12月6日"))["deadline"] == ""
    data = src.detail(explicit + "<p>开标时间：2026年12月6日 08:00</p>")
    assert data["deadline"] == "2026-12-05 09:00" and "09:00" in data["deadline_evidence"]
    assert src.detail("<p>开标时间：2026年12月6日 08:00</p>")["deadline"] == ""
    assert src.detail(explicit + "<p>投标截止时间：2026年12月7日 09:00</p>")["deadline"] == ""


def test_deadline_and_following_budget_keep_their_own_evidence():
    deadline = "提交投标文件截止时间：2026年12月5日 09:00"
    budget = "采购预算：300 万元"
    for lines in ((deadline,budget),(budget,deadline)):
        data = src.detail("<div>" + "".join("<p>"+line+"</p>" for line in lines) + "</div>")
        assert data["deadline"] == "2026-12-05 09:00"
        assert data["deadline_evidence"] == deadline
        assert data["field_evidence"]["budget"] == budget


def test_follow_search_export_link_and_cache(tmp_path, monkeypatch):
    rows = listed()
    def sync(_):
        return [("central", rows, ""), ("local", [], "来源暂不可用")]
    monkeypatch.setattr(src, "sync_channels", sync)
    monkeypatch.setattr(src, "fetch", lambda _: '<table><tr><td>预算金额</td><td>100 万元</td></tr></table>')
    radar = "/api/radar"
    with TestClient(create_app(tmp_path)) as c:
        assert c.post(radar + "/sync").json()["added"] == 2
        assert c.post(radar + "/sync").json()["added"] == 0
        n = radar + "/notices/" + rows[0]["id"]
        assert c.put(n + "/star", json={"starred": True}).json()["starred"] == 1
        assert c.put(n + "/note", json={"note": "=跟进样例"}).status_code == 200
        assert c.post(n + "/inspect").json()["details"]["budget"] == "100 万元"
        assert c.get(radar + "/notices", params={"q": "% 江苏", "scope": "star", "region": "江苏"}).json()["total"] == 1
        assert c.get(radar + "/notices", params={"q": "_"}).json()["total"] == 0
        assert c.get(radar + "/notices", params={"page": 500, "size": 1}).json()["page"] == 2
        assert c.get(radar + "/notices", params={"scope": "invalid"}).status_code == 422
        assert c.get(radar + "/export", params={"q": "x" * 151}).status_code == 422
        sheet = load_workbook(BytesIO(c.get(radar + "/export?scope=star").content)).active
        assert sheet.max_row == 2 and sheet["K2"].value == rows[0]["url"] and sheet["J2"].data_type == "s"
        assert sheet["K2"].hyperlink.target == rows[0]["url"]
        v = {"name": "关注江苏", "filters": {"region": "江苏", "scope": "star"}}
        assert c.post(radar + "/views", json=v).status_code == 200
        case = c.post(n + "/case", json={}).json()["case_id"]
        assert c.post(n + "/case", json={}).json()["case_id"] == case
        other = radar + "/notices/" + rows[1]["id"] + "/case"
        assert c.post(other, json={"case_id": "no-case"}).status_code == 404
        assert c.post(other, json={"case_id": case}).json()["case_id"] == case
        assert c.post(n + "/case", json={"case_id": "different"}).status_code == 409
        review = c.get("/api/review/cases/" + case).json()
        assert len(review["radar_refs"]) == 2 and review["name"] == rows[0]["title"]
        monkeypatch.setattr(src, "sync_channels", lambda _: [("central", [], "断网")])
        assert c.post(radar + "/sync").json()["success"] == 0
    with TestClient(create_app(tmp_path)) as c:
        info = c.get(radar + "/overview").json()
        assert (info["total"], info["stars"], info["linked"], info["cases"]) == (2, 1, 2, 1)
        channel = next(row for row in info["channels"] if row["id"] == "central")
        assert channel["found"] == 2 and channel["success"] and channel["error"] == "断网"
        assert c.get(n).json()["note"] == "=跟进样例"
        assert info["views"][0]["filters"]["region"] == "江苏"
        assert c.delete(radar + "/views/" + info["views"][0]["id"]).status_code == 200
        assert c.get(radar + "/overview").json()["views"] == []
