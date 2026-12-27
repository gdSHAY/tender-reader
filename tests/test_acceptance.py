import json
from io import BytesIO
from pathlib import Path
import time
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from tender.app import create_app
from tender.extract import extract
from tender.parser import assemble, parse_pdf, render
from tender.store import Store

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def pages():
    return parse_pdf(ROOT / "samples/fictional-tender.pdf")


def test_annotated_sample_values_and_source_pages(pages):
    expected = json.loads((ROOT / "samples/expected.json").read_text(encoding="utf-8"))
    results = extract(pages)
    by_label = {item["label"]: item for item in results}
    assert pages[0]["method"] == "docling-parse", "Primary Docling adapter must actually run"
    assert "pdfplumber-table" in pages[2]["method"]
    for label, annotation in expected["fields"].items():
        finding = by_label[label]
        assert finding["status"] == annotation["status"], label
        assert sorted(set(ev["page"] for ev in finding["evidence"])) == annotation["pages"], label
        if "value" in annotation:
            assert finding["value"] == annotation["value"], label
        for value in annotation.get("values", []):
            assert value in finding["value"], label
    for clause in expected["clauses"]:
        assert any(f["category"] == clause["category"] and clause["contains"] in f["value"]
                   and any(e["page"] == clause["page"] for e in f["evidence"]) for f in results), clause
    assert not any("非真实采购文件" in f["value"] for f in results), "Footer is not a clause"
    for finding in results:
        if finding["auto_status"] != "未找到":
            assert finding["evidence"]
        for ev in finding["evidence"]:
            page = pages[ev["page"]-1]
            assert page["text"][ev["start"]:ev["end"]] == ev["quote"]
            assert ev["boxes"]
            for x0, y0, x1, y1 in ev["boxes"]:
                assert 0 <= x0 < x1 <= page["width"]+1
                assert 0 <= y0 < y1 <= page["height"]+1


def test_scan_ocr_is_local_and_requires_review():
    pages = parse_pdf(ROOT / "samples/fictional-scan.pdf")
    assert pages[0]["method"] == "ocr"
    assert "营业执照" in pages[0]["text"]
    findings = [f for f in extract(pages) if f["evidence"]]
    assert findings
    assert all(f["status"] == "需核对" for f in findings)
    for finding in findings:
        ev = finding["evidence"][0]
        assert pages[0]["text"][ev["start"]:ev["end"]] == ev["quote"]


def test_failure_never_turns_into_fabricated_information():
    pages = [assemble(1, 600, 800, [], "ocr", "OCR失败")]
    results = extract(pages)
    assert all(f["value"] == "未找到" and not f["evidence"] for f in results)
    assert any("解析不完整" in f["reason"] for f in results)


def test_repeated_date_is_not_conflict_and_wrapped_value_is_found():
    p = assemble(1, 600, 800, [
        ("投标截止时间：", [10,10,100,20]),
        ("2026年10月20日09:00", [10,30,200,40]),
        ("投标截止时间：2026年10月20日09:00", [10,50,250,60]),
    ], "docling-parse")
    finding = next(i for i in extract([p]) if i["label"] == "投标截止时间")
    assert finding["status"] == "已提取"
    assert len(finding["evidence"]) == 2


def test_consortium_contradiction_retains_both():
    p = assemble(1, 600, 800, [("1. 本项目接受联合体投标。",[10,10,240,20]),
                              ("2. 本项目不接受联合体投标。",[10,30,240,40])], "docling-parse")
    findings = [f for f in extract([p]) if f["category"] == "资格条件" and "联合体" in f["value"]]
    assert len(findings) == 2
    assert all(f["status"] == "需核对" for f in findings)


def test_score_conflict_and_invalid_dates():
    p = assemble(1, 600, 800, [("三、评分标准",[10,10,240,20]),
                              ("技术方案 | 50分 | 按可行性评分，最高50分。",[10,30,500,40]),
                              ("技术方案 | 60分 | 按可行性评分，最高60分。",[10,50,500,60]),
                              ("开标时间：2026年02月31日09:00",[10,70,500,80])], "docling-parse")
    findings = extract([p])
    scores = [f for f in findings if f["category"] == "评分标准" and "技术方案" in f["value"]]
    assert len(scores) == 2
    assert all(f["status"] == "需核对" for f in scores)
    assert next(f for f in findings if f["label"] == "开标时间")["status"] == "需核对"


def await_ready(client, doc_id):
    for _ in range(300):
        doc = client.get(f"/api/documents/{doc_id}").json()
        if doc["state"] in {"ready", "error"}:
            assert doc["state"] == "ready", doc
            return doc
        time.sleep(.05)
    pytest.fail("Parsing timeout")


def test_upload_edit_persist_locate_and_export(tmp_path):
    app = create_app(tmp_path)
    with TestClient(app) as client:
        assert client.get("/api/health").json()["ok"]
        assert client.post("/api/documents", files={"file":("bad.pdf",b"not a pdf")}).status_code == 400
        assert client.post("/api/demo", headers={"Origin":"https://other.example"}).status_code == 403
        response = client.post("/api/documents",files={"file":("验收.pdf",(ROOT/"samples/fictional-tender.pdf").read_bytes(),"application/pdf")})
        assert response.status_code == 202
        doc = await_ready(client, response.json()["id"])
        item = next(i for i in doc["items"] if i["label"] == "投标截止时间")
        original_sources = item["evidence"]
        assert client.get(f"/api/documents/{doc['id']}/pages/5/image").content.startswith(b"\x89PNG")
        assert client.get(f"/api/documents/{doc['id']}/pages/6/image").status_code == 404
        assert client.get(f"/api/documents/{doc['id']}/pdf").content.startswith(b"%PDF-")
        change = {"version": doc["version"], "value":"2026年10月22日09:00（人工确认）", "notes":"=1+1", "done":True,"reviewed":True}
        response = client.patch(f"/api/documents/{doc['id']}/items/{item['id']}",json=change)
        assert response.status_code == 200
        doc = response.json()
        updated = next(i for i in doc["items"] if i["id"] == item["id"])
        assert updated["done"] and updated["edited"] and updated["reviewed"]
        assert updated["evidence"] == original_sources
        assert updated["auto_status"] == "需核对"
        # Concurrent/stale edits cannot silently overwrite work.
        assert client.patch(f"/api/documents/{doc['id']}/items/{item['id']}",json=change).status_code == 409
        # Arbitrary quote is never accepted as PDF evidence.
        addition={"version":doc["version"],"category":"资格条件","label":"人工摘录","page":2,"quote":"不存在的原文"}
        assert client.post(f"/api/documents/{doc['id']}/items",json=addition).status_code == 400
        addition["quote"] = "本项目不接受联合体投标。"
        response = client.post(f"/api/documents/{doc['id']}/items",json=addition)
        assert response.status_code == 200
        doc = response.json()
        export = client.get(f"/api/documents/{doc['id']}/export")
        assert export.status_code == 200
        wb = load_workbook(BytesIO(export.content),data_only=False)
        assert wb.sheetnames == ["读标清单","原文证据","文件说明"]
        rows = list(wb["读标清单"].iter_rows(min_row=2))
        row = next(r for r in rows if r[0].value == item["id"])
        assert row[3].value == change["value"]
        assert row[5].value == "需核对" and row[6].value == "人工已核对"
        assert row[7].value == "是"
        assert row[10].value == "=1+1" and row[10].data_type == "s"
        assert "1" in row[11].value and "5" in row[11].value
        assert "2026年10月20日" in row[12].value and "2026年10月22日" in row[12].value
        assert len(rows) == len(doc["items"])
    # New store and new app process preserve both human changes and original evidence.
    with TestClient(create_app(tmp_path)) as reopened:
        restored = reopened.get(f"/api/documents/{doc['id']}").json()
        restored_item = next(i for i in restored["items"] if i["id"] == item["id"])
        assert restored_item == updated


def test_interrupted_job_is_visible(tmp_path):
    store = Store(tmp_path)
    store.put({"id":"interrupt","state":"processing"})
    store.recover()
    assert store.get("interrupt")["state"] == "error"
    assert "中断" in store.get("interrupt")["error"]


def test_two_services_recover_only_abandoned_parse_jobs(tmp_path):
    first, second = Store(tmp_path), Store(tmp_path)
    for ident in ("queued", "processing"):
        first.put({"id": ident, "state": ident}, parsing=True)
    second.recover()
    assert first.get("queued")["state"] == "queued"
    assert first.get("processing")["state"] == "processing"
    with first.connect() as conn:
        conn.execute("UPDATE document_parse_jobs SET started=0 WHERE document_id='processing'")
    second.recover()
    assert first.get("processing")["state"] == "error"
    assert first.get("queued")["state"] == "queued"


def test_two_services_cannot_overwrite_the_same_document_revision(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    first, second = create_app(tmp_path), create_app(tmp_path)
    barrier = Barrier(2)
    original_save = Store.put_if_version

    def save_together(store, doc, version):
        barrier.wait(timeout=10)
        return original_save(store, doc, version)

    monkeypatch.setattr(Store, "put_if_version", save_together)
    with TestClient(first) as one, TestClient(second) as two, ThreadPoolExecutor(2) as pool:
        new = one.post("/api/demo").json()
        doc = await_ready(one, new["id"])
        item = next(i for i in doc["items"] if i["evidence"])
        url = f"/api/documents/{doc['id']}/items/{item['id']}"
        tasks = [pool.submit(client.patch, url, json={"version": doc["version"], "value": value})
                 for client, value in [(one, "第一次复核"), (two, "第二次复核")]]
        responses = [task.result() for task in tasks]
        assert sorted(response.status_code for response in responses) == [200, 409]
        saved = next(response.json() for response in responses if response.status_code == 200)
        assert one.get(f"/api/documents/{doc['id']}").json() == saved
        assert saved["version"] == doc["version"] + 1


def test_docling_failure_falls_back_explicitly():
    with patch("tender.parser._docling", side_effect=RuntimeError("broken parser")):
        pages = parse_pdf(ROOT / "samples/fictional-tender.pdf")
    assert all(p["method"].startswith("pdfplumber") for p in pages)
    assert "Docling" in pages[0]["warning"]
    assert "TEST-2026-001" in pages[0]["text"]
