"""End-to-end tests for the local bidder workflows and their edition boundaries."""
from io import BytesIO
from zipfile import ZipFile

from docx import Document
from fastapi.testclient import TestClient
from openpyxl import load_workbook
import pytest

from tender.app import create_app
from tender.workbench import SAMPLE


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path)) as http:
        yield http


def ok(resp):
    assert resp.status_code == 200, resp.text[:500]
    return resp.json()


def create(client, edition, name="虚构采购项目"):
    return ok(client.post("/api/review/cases", json={"name":name,"edition":edition}))


def upload(client, case, slot, filename, binary=None):
    raw = (SAMPLE / filename).read_bytes() if binary is None else binary
    return ok(client.post(f"/api/review/cases/{case['id']}/files",
                          data={"version":case["version"],"slot":slot}, files={"file":(filename,raw)}))


def revise(client, root, route, view, fields):
    version = "case_version" if "case_version" in view else "caseVersion"
    return client.post(root+route, json={"revision":view["revision"],version:view[version],**fields})


def word_text(raw):
    return "\n".join(p.text for p in Document(BytesIO(raw)).paragraphs)


def test_commercial_requirements_evidence_qualification_and_delivery(client):
    case = upload(client,create(client,"general"),"招标文件","通用采购要求.pdf")
    root = "/api/general/cases/"+case["id"]
    view = ok(client.get(root))
    assert any(r["kind"]=="评分" for r in view["requirements"])
    req = next(r for r in view["requirements"] if "营业执照" in r["evidence"]["quote"])
    assert req["evidence"]["page"]==1
    assert view["ceiling_candidates"][0]["value"]=="120000"
    rows = [{"name":"驻场服务","unit":"月","quantity":12,"price":"9000"},
            {"name":"季度巡检报告","unit":"项","quantity":4,"price":"2000"}]
    basis = {"supplier":"模拟运维公司","project_no":"FW-2026-013","buyer":"校园采购组","benchmark":"2026-11-27"}
    prior = view
    view = ok(revise(client,root,"/basis",view,basis))
    assert revise(client,root,"/basis",prior,basis).status_code==409
    wrong = {"file":req["evidence"]["file"],"page":1,"quote":"一条虚构不存在的要求","kind":"评分"}
    assert revise(client,root,"/requirements",view,wrong).status_code==422
    form = {"supplier":basis["supplier"],"kind":"资质证书","title":"营业执照","expiry":"2027-12-31"}
    certificate = (SAMPLE/"通用商务响应.pdf").read_bytes()
    view = ok(client.post(root+"/materials",data=form,files={"file":("证书.pdf",certificate)}))
    mat = view["materials"][0]
    assert client.get("/api/general/materials/"+mat["id"]+"/file").content == certificate
    assert mat["id"] in next(r for r in view["requirements"] if r["id"]==req["id"])["candidates"]
    review = {"material":mat["id"],"owner":"商务","note":"核对电子原件","decision":"已核对"}
    view=ok(revise(client,root,"/requirements/"+req["id"]+"/review",view,review))
    quote = {"lines":rows,"ceiling":115000,"letter":118000,"upper":"错写的金额"}
    view=ok(revise(client,root,"/quote",view,quote))
    assert view["check"]["total"]=="116000.00"
    assert len(view["check"]["checks"])==3
    quote.update(ceiling=120000,letter=116000,upper="壹拾壹万陆仟元整")
    view=ok(revise(client,root,"/quote",view,quote))
    assert view["check"]["checks"]==[]
    raw=client.get(root+"/export/zip")
    assert raw.status_code==200
    with ZipFile(BytesIO(raw.content)) as z:
        assert "模拟运维公司" in word_text(z.read("商务标审核稿.docx"))
        assert z.read(next(n for n in z.namelist() if n.startswith("已核对材料/")))==certificate
        assert load_workbook(BytesIO(z.read("准备清单与报价复核.xlsx"))).sheetnames==["材料准备及评分响应","报价复核","逐次核验记录"]
    # Replacing an endorsed certificate invalidates its endorsement and excludes the old file from handoff.
    replacement=(SAMPLE/"通用澄清.pdf").read_bytes()
    ok(client.post(root+"/materials",data={**form,"mid":mat["id"],"revision":mat["revision"],"expiry":"2025-12-31"},
                   files={"file":("更新后的证明.pdf",replacement)}))
    lib="/api/general/materials/"+mat["id"]
    assert client.get(lib+"/file").content==replacement
    assert client.get(lib+"/file?revision=1").content==certificate
    assert [m["revision"] for m in ok(client.get(lib+"/revisions"))]==[2,1]
    view=ok(client.get(root))
    assert next(r for r in view["requirements"] if r["id"]==req["id"])["status"]=="材料已变，待重核"
    assert revise(client,root,"/requirements/"+req["id"]+"/review",view,review).status_code==422
    with ZipFile(BytesIO(client.get(root+"/export/zip").content)) as z:
        assert not any(n.startswith("已核对材料/") for n in z.namelist())
    with ZipFile(BytesIO(client.get(root+"/export/archive").content)) as audit:
        assert audit.read(next(n for n in audit.namelist() if n.startswith("历史证明/")))==certificate
        assert audit.read(next(n for n in audit.namelist() if n.startswith("招标依据/")))==(SAMPLE/"通用采购要求.pdf").read_bytes()
        assert "历史证明/" in audit.read("归档清单.txt").decode("utf-8-sig")
        log=load_workbook(BytesIO(audit.read("逐次核验记录.xlsx")))["逐次核验记录"]
        assert log["H2"].value==req["evidence"]["quote"] and str(log["K2"].value)=="1"
    # A later manual review appends to the timeline and keeps the former reviewer and revision.
    view=ok(revise(client,root,"/requirements/"+req["id"]+"/review",view,
                   {"decision":"退回修改","material":"","owner":"终审","note":"需要续期后的原件"}))
    assert [h["owner"] for h in view["review_history"]]==["商务","终审"]


def test_engineering_chapter_evidence_approval_and_price_sources(client):
    case=upload(client,create(client,"engineering","虚构机电工程"),"招标文件","招标要求.pdf")
    root="/api/engineering/cases/"+case["id"]
    view=ok(client.get(root))
    ev=view["suggestions"][0]["evidence"]
    view=ok(revise(client,root,"/facts",view,{"title":"工期","file":ev["file"],"page":ev["page"],"text":ev["quote"]}))
    view=ok(revise(client,root,"/materials",view,{"title":"线路安装","text":"完成绝缘核验后交接。","shared":False}))
    material=view["materials"][0]
    other=create(client,"engineering","另一工程")
    other_root="/api/engineering/cases/"+other["id"]
    other_view=ok(client.get(other_root))
    assert other_view["library"]==[]
    assert revise(client,other_root,"/reuse",other_view,{"sourceCase":case["id"],"material":material["id"]}).status_code==404
    view=ok(revise(client,root,"/outline",view,{"titles":"设备安装"}))
    chapter=view["chapters"][0]
    chpath="/chapters/"+chapter["id"]
    assert client.get(root+"/export/docx?final=true").status_code==409
    fields={"title":"设备安装","plan":"按图复核线路","body":"","fact_ids":[view["facts"][0]["id"]],
            "material_ids":[material["id"]],"owner":"技术负责人","action":"组装草稿"}
    view=ok(revise(client,root,chpath,view,fields))
    assert material["text"] in view["chapters"][0]["body"]
    fields.update(body=view["chapters"][0]["body"],action="复核通过")
    view=ok(revise(client,root,chpath,view,fields))
    final=client.get(root+"/export/docx?final=true")
    assert final.status_code==200 and ev["quote"] in word_text(final.content)
    case=upload(client,case,"补遗","补充通知.pdf")
    assert ok(client.get(root))["chapters"][0]["status"]=="待重核"
    assert client.get(root+"/export/docx?final=true").status_code==409
    assert "待重核" in word_text(client.get(root+"/export/docx").content)
    # Cross-file prices use an actual PDF quotation and a total from the uploaded workbook.
    case=upload(client,case,"招标文件","通用采购要求.pdf")
    case=upload(client,case,"投标函","通用商务响应.pdf")
    book=load_workbook(SAMPLE/"通用分项报价.xlsx")
    book.active.append(["","", "合计", "", "", "", 119000])
    binary=BytesIO();book.save(binary)
    upload(client,case,"报价清单","含汇总报价.xlsx",binary.getvalue())
    view=ok(client.get(root))
    diff=next(r for r in view["pricing"]["checks"] if r["left"]=="投标函" and r["right"]=="报价清单")
    assert diff["state"]=="金额不一致" and float(diff["difference"])==-3000
    raw=client.get(root+"/export/prices")
    assert raw.status_code==200 and "金额证据" in load_workbook(BytesIO(raw.content)).sheetnames
    general=create(client,"general")
    assert client.get("/api/engineering/cases/"+general["id"]).status_code==404


def test_operations_workflow_handoff_receipt_and_subscription_scope(client):
    eng=create(client,"engineering","工程甲");gen=create(client,"general","采购乙")
    ops="/api/operations/general"
    project=ops+"/cases/"+gen["id"]
    assert client.get(ops+"/cases/"+eng["id"]).status_code==404
    assert [p["case_id"] for p in ok(client.get(ops+"/overview"))["projects"]]==[gen["id"]]
    created=ok(client.post(project+"/tasks",json={"version":0,"category":"整改","title":"修正总价",
               "owner":"商务人员","due":"2026-11-01"}))
    path=project+"/tasks/"+created["id"]
    assert client.put(project+"/profile",json={"version":1,"stage":"待投递"}).status_code==409
    assert client.post(path,json={"version":0,"action":"提交复检","actor":"商务人员","note":"改好"}).status_code==409
    ok(client.post(path,json={"version":1,"action":"提交复检","actor":"商务人员","note":"已修改"}))
    ok(client.post(path,json={"version":2,"action":"通过复检","actor":"复核员","note":"核验一致"}))
    data={"version":3,"stage":"已投递","delivered":"2026-11-27","delivery":"交易平台",
          "deposit":"已缴","deposit_amount":"2000.00","refund_by":"2026-11-28"}
    ok(client.put(project+"/profile",json=data))
    assert float(ok(client.get(ops+"/overview"))["deposit_outstanding"])==2000
    receipt=ok(client.post(project+"/receipts",data={"version":4},files={"file":("回执.txt",b"receipt #1")}))
    assert client.get(project+"/receipts/"+receipt["id"]).content==b"receipt #1"
    assert client.get("/api/operations/engineering/cases/"+eng["id"]+"/receipts/"+receipt["id"]).status_code==404
    sheet=load_workbook(BytesIO(client.get(ops+"/export").content))
    assert sheet.sheetnames==["投标台账","节点和整改","操作历史"]
    assert sheet["节点和整改"]["F2"].value=="已完成"
    with client.app.state.store.connect() as db:
        db.execute("""INSERT INTO radar_notices(id,source,url,title,region,buyer,kind,published)
                      VALUES('sample','central','https://example.org/notice','校园采购','江苏','采购处','招标','2026-11-15')""")
    rule=ok(client.post(ops+"/subscriptions",json={"name":"校园公告","keywords":"校园","region":"江苏"}))
    assert ok(client.get(ops+"/inbox"))["unread"]==1
    ok(client.put(ops+"/subscriptions/"+rule["id"]+"/read/sample"))
    assert ok(client.get(ops+"/inbox"))["unread"]==0
    assert ok(client.get("/api/operations/engineering/inbox"))["items"]==[]
