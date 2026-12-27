from io import BytesIO
from openpyxl import load_workbook
from fastapi.testclient import TestClient
from tender.app import create_app
from tender.workbench import SAMPLE


def test_three_modules_through_api(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        case = client.post("/api/review/cases", json={"name": "机电标段"}).json()
        base = "/api/review/cases/" + case["id"]

        def upload(role, name):
            result = client.post(base + "/files", data={"version": case["version"], "slot": role},
                                 files={"file": (name, (SAMPLE / name).read_bytes())})
            assert result.status_code == 200, result.text
            return result.json()

        def action(route, **fields):
            result = client.post(base + "/" + route, json={"version": case["version"], "owner": "商务", **fields})
            assert result.status_code == 200, result.text
            return result.json()

        for role, name in [("招标文件","招标要求.pdf"),("投标函","响应函.pdf"),("技术标","技术响应.pdf"),
                           ("招标清单","原清单.xlsx"),("报价清单","报价清单.xlsx")]:
            case = upload(role, name)
        term = next(r for r in case["rows"] if r["title"] == "工期承诺")
        assert term["state"] == "数值不一致" and len(term["evidence"]) == 3
        assert all(e["page"] == 1 for e in term["evidence"])
        assert next(r for r in case["rows"] if r["title"] == "品牌型号承诺书")["state"] == "未找到"
        quantities = [r for r in case["rows"] if r["module"] == "15"]
        assert [r["state"] for r in quantities] == ["一致","一致","有差异"]
        assert [e["cell"] for e in quantities[-1]["evidence"]] == ["F4","F4"]
        for row in quantities + [term]:
            case = action("rows/"+row["id"], note="核对演练")
        case = upload("投标函","响应函修订.pdf")
        fixed = next(r for r in case["rows"] if r["id"] == term["id"])
        assert (fixed["state"],fixed["review_state"]) == ("数值一致","待重核")
        case = upload("补遗","补充通知.pdf")
        notice = case["files"][-1]["id"]
        lines = client.get(base+"/files/"+notice+"/lines").json()
        quote = next(e for e in lines if "作废" in e["quote"])
        directive = {"file":notice,"page":1,"quote":quote["quote"],"action":"替换清单"}
        case = action("changes", **directive)
        assert case["waiting"]
        version = case["version"]
        case = action("changes", **directive)
        assert case["version"] == version
        assert client.post(base+"/rows/"+quantities[0]["id"],json={"version":version,"owner":"商务"}).status_code == 409
        case = upload("招标清单","新版清单.xlsx")
        assert not case["waiting"] and len(case["changes"][0]["affected"]) == 1
        assert len(case["changes"][0]["reopened"]) == 1
        assert [r["review_state"] for r in case["rows"] if r["module"] == "15"] == ["已核对","已核对","待重核"]
        close_path="changes/"+case["changes"][0]["id"]+"/close"
        assert client.post(base+"/"+close_path,json={"version":case["version"],"owner":"商务","note":"提前关闭"}).status_code==409
        case=action("rows/"+quantities[-1]["id"],note="已复算新版差额")
        case=action(close_path,note="已核对变更")
        version = case["version"]
        case = upload("招标清单","新版清单.xlsx")
        assert case["version"] == version
        assert client.post(base+"/rows/"+term["id"],json={"version":0,"owner":"旧窗口"}).status_code == 409
        for module in ("05","06","15"):
            book = load_workbook(BytesIO(client.get(base+"/export/"+module).content))
            assert len(book.sheetnames) >= 3 and book.active.max_row > 1
        other = client.post("/api/review/cases",json={"name":"其他标段"}).json()
        assert client.get("/api/review/cases/"+other["id"]+"/files/"+notice).status_code == 404
    with TestClient(create_app(tmp_path)) as client:
        assert client.get(base).json()["version"] == version


def test_template_mapping_pairing_and_original_evidence(tmp_path):
    from openpyxl import Workbook
    from json import dumps
    def sheet(heads,values):
        wb=Workbook();tab=wb.active;tab.title="原表"
        tab.append(["版次"]);tab.append(heads);tab.append(values)
        out=BytesIO();wb.save(out);return out.getvalue()
    a=sheet(["项目编码","项目名称","单位","数量"],["001","桥架","米",8])
    b=sheet(["货号","品名","口径","数目"],["X01","桥架","米",8])
    with TestClient(create_app(tmp_path)) as c:
        case=c.post("/api/review/cases",json={"name":"映射标段"}).json()
        path="/api/review/cases/"+case["id"]
        preview=c.post(path+"/preview",files={"file":("B.xlsx",b)})
        assert preview.json()["sheets"][0]["rows"][1][0]=="货号"
        conf={"原表":{"header":2,"columns":{"编码":1,"名称":2,"单位":3,"工程量":4}}}
        for blob,role,options in ((a,"招标清单",{}),(b,"报价清单",{"mapping":dumps(conf)})):
            r=c.post(path+"/files",files={"file":("样本.xlsx",blob)},data={"version":case["version"],"slot":role,**options})
            assert r.status_code==200,r.text
            case=r.json()
        assert {r["state"] for r in case["rows"]}=={"多行","缺行"}
        assert c.get(path+"/pair-options").json()["base"][0]["row"]==3
        case=c.post(path+"/pairs",json={"version":case["version"],"owner":"造价",
                    "base":{"sheet":"原表","row":3},"offer":{"sheet":"原表","row":3}}).json()
        assert len(case["rows"])==1 and "001 → X01" in case["rows"][0]["info"]
        assert case["rows"][0]["evidence"][0]["cell"]=="A3"
        case=c.delete(path+"/pairs/"+case["pairs"][0]["id"],params={"version":case["version"]}).json()
        assert len(case["rows"])==2


def test_worksheet_warning_and_leading_zero():
    from openpyxl import Workbook
    from tender.boq import read_boq
    wb=Workbook();s=wb.active
    s.append(["分部","项目编码","项目名称","计量单位","工程量"])
    s.append(["管道",1,"风管","米",2]);s["B2"].number_format="000"
    s.append([None,2,"水管","米",3]);s.merge_cells("A2:A3")
    wb.create_sheet("说明").append(["无数据"])
    out=BytesIO();wb.save(out)
    parsed=read_boq(out.getvalue());assert parsed["warnings"]
    assert parsed["rows"][0]["values"]["编码"]=="001"
    assert parsed["rows"][1]["values"]["分部"]=="管道"


def test_total_and_blank_unit_prices_in_new_baseline():
    from openpyxl import Workbook
    from tender.boq import read_boq, compare
    ref={"id":"f","slot":"报价清单","name":"表.xlsx","version":1}
    def sample(quantity,blank=False):
        wb=Workbook();ws=wb.active
        ws.append(["编码","名称","单位","工程量","单价","合价"])
        ws.append(["01","管","米",quantity,None if blank else 3,None if blank else 3*quantity])
        ws.append(["","总计","","","",None if blank else 99])
        out=BytesIO();wb.save(out);return read_boq(out.getvalue())
    base=sample(2,True)
    assert [r["state"] for r in compare((ref,base),(ref,base),baseline=True)]==["一致"]
    rows=compare((ref,base),(ref,sample(2)))
    assert rows[-1]["state"]=="有差异" and rows[-1]["evidence"][0]["cell"]=="F3"
