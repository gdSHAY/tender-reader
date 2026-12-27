from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import os
import uuid

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .extract import CATEGORIES, evidence, extract, item
from .export import workbook
from .parser import parse_pdf, render
from .store import Store
from .radar_automation import RadarAutomation
from .radar import radar_router
from . import edition_engineering, edition_general, edition_operations, local_assistant, preflight, pursuit, platform_ledger, award_matches, evidence_pages, material_search
from .workbench import Edition, router as review_router, SAMPLE as REVIEW_SAMPLES

ROOT = Path(__file__).resolve().parent.parent


class Edit(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    version: int
    value: str = Field(min_length=1, max_length=20000)
    notes: str = Field(default="", max_length=10000)
    done: bool = False
    reviewed: bool = False


class Add(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    version: int
    category: str
    label: str = Field(min_length=1, max_length=200)
    page: int
    quote: str = Field(min_length=1, max_length=10000)


def create_app(data_root=None):
    store = Store(data_root or os.environ.get("TENDER_DATA_DIR", ROOT / "data"))
    auto = RadarAutomation(store)
    pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="pdf-parser")

    @asynccontextmanager
    async def lifespan(app):
        store.recover()
        auto.start()
        try:
            yield
        finally:
            auto.stop()
            pool.shutdown(wait=True)

    app = FastAPI(title="投标读标助手", lifespan=lifespan)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])
    app.state.store = store

    @app.middleware("http")
    async def localhost_only(request: Request, call_next):
        origin = request.headers.get("origin")
        if origin and origin not in {"http://" + request.headers.get("host", "")}:
            return Response("禁止跨站请求", status_code=403)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        return response

    def get_doc(doc_id, ready=False):
        doc = store.get(doc_id)
        if not doc:
            raise HTTPException(404, "文件不存在")
        if ready and doc["state"] != "ready":
            raise HTTPException(409, "文件尚未解析完成")
        return doc

    def path_for(doc):
        return store.root / (doc["id"] + ".pdf")

    def process(doc_id):
        doc = get_doc(doc_id)
        doc["state"] = "processing"
        store.put(doc, parsing=True)
        try:
            pages = parse_pdf(path_for(doc))
            doc.update(pages=pages, page_count=len(pages), items=extract(pages), state="ready",
                       warnings=[f"第{p['number']}页：{p['warning']}" for p in pages if p["warning"]])
        except Exception as exc:
            doc.update(state="error", error=f"解析失败：{type(exc).__name__}。请检查是否为有效、未加密的 PDF。")
        store.put(doc)

    @app.get("/api/health")
    def health():
        return {"app": "TenderReader", "ok": True, "version": "0.1.0", "local_only": True}

    @app.get("/api/documents")
    def documents(edition:Edition|None=None):
        return store.summaries(edition)

    async def ingest(upload,edition):
        if not (upload.filename or "").lower().endswith(".pdf"):
            raise HTTPException(400, "仅支持 PDF 文件")
        content = await upload.read(50 * 1024 * 1024 + 1)
        await upload.close()
        if len(content) > 50 * 1024 * 1024:
            raise HTTPException(413, "PDF 不得超过 50 MB")
        if not content.startswith(b"%PDF-"):
            raise HTTPException(400, "不是有效 PDF 文件")
        doc_id = uuid.uuid4().hex
        doc = {"id": doc_id, "edition":edition,"name": Path(upload.filename.replace("\\", "/")).name,
               "created": datetime.now(timezone.utc).isoformat(), "sha256": sha256(content).hexdigest(),
               "state": "queued", "page_count": 0, "pages": [], "items": [], "warnings": [],
               "error": "", "version": 0}
        path_for(doc).write_bytes(content)
        store.put(doc, parsing=True)
        pool.submit(process, doc_id)
        return doc

    @app.post("/api/documents", status_code=202)
    async def upload(file: UploadFile = File(...),edition:Edition="engineering"):
        return await ingest(file,edition)

    @app.post("/api/demo", status_code=202)
    async def demo(edition:Edition="engineering"):
        sample = ROOT / "samples" / "fictional-tender.pdf" if edition=="engineering" else REVIEW_SAMPLES/"通用采购要求.pdf"
        if not sample.exists():
            raise HTTPException(404, "验收样本不存在")
        return await ingest(UploadFile(filename="虚构脱敏招标验收样本.pdf" if edition=="engineering" else sample.name, file=BytesIO(sample.read_bytes())),edition)

    @app.get("/api/documents/{doc_id}")
    def document(doc_id: str):
        return get_doc(doc_id)

    @app.get("/api/documents/{doc_id}/pdf")
    def pdf(doc_id: str):
        doc = get_doc(doc_id)
        return FileResponse(path_for(doc), media_type="application/pdf", filename=doc["name"], content_disposition_type="inline")

    @app.get("/api/documents/{doc_id}/pages/{page_number}/image")
    def image(doc_id: str, page_number: int):
        doc = get_doc(doc_id, ready=True)
        if not 1 <= page_number <= doc["page_count"]:
            raise HTTPException(404, "页码不存在")
        image = render(path_for(doc), page_number)
        buffer = BytesIO()
        image.save(buffer, format="PNG")
        return Response(buffer.getvalue(), media_type="image/png")

    def save_edit(doc, version):
        doc["version"] = version + 1
        if not store.put_if_version(doc, version):
            raise HTTPException(409, "清单已被其他窗口更新，请刷新后再保存")
        return doc

    @app.patch("/api/documents/{doc_id}/items/{item_id}")
    def edit(doc_id: str, item_id: str, change: Edit):
        doc = get_doc(doc_id, ready=True)
        if doc["version"] != change.version:
            raise HTTPException(409, "清单已被其他窗口更新，请刷新后再保存")
        finding = next((i for i in doc["items"] if i["id"] == item_id), None)
        if finding is None:
            raise HTTPException(404, "条目不存在")
        if change.reviewed and not finding["evidence"]:
            raise HTTPException(400, "缺少原文证据；请使用新增摘录关联原文后核对")
        finding.update(value=change.value, notes=change.notes, done=change.done, reviewed=change.reviewed,
                       edited=change.value != finding["auto_value"])
        finding["status"] = "人工已核对" if change.reviewed else ("需核对" if finding["edited"] else finding["auto_status"])
        return save_edit(doc, change.version)

    @app.post("/api/documents/{doc_id}/items")
    def add(doc_id: str, change: Add):
        doc = get_doc(doc_id, ready=True)
        if doc["version"] != change.version:
            raise HTTPException(409, "清单已更新，请刷新后再保存")
        if change.category not in CATEGORIES or not 1 <= change.page <= doc["page_count"]:
            raise HTTPException(400, "类别或页码无效")
        page = doc["pages"][change.page-1]
        start = page["text"].find(change.quote)
        if start < 0:
            raise HTTPException(400, "原文必须与该页解析文本完全一致，请从右侧原文复制")
        finding = item(change.category, change.label, change.quote,
                       [evidence(page, start, start+len(change.quote))], "需核对", "人工新增摘录，请核对页面。")
        finding["edited"] = True
        doc["items"].append(finding)
        return save_edit(doc, change.version)

    @app.get("/api/documents/{doc_id}/export")
    def export(doc_id: str):
        doc = get_doc(doc_id, ready=True)
        return Response(workbook(doc), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": 'attachment; filename="tender-review.xlsx"'})

    app.include_router(review_router(store))
    app.include_router(radar_router(store))
    app.include_router(auto.router())
    for module in (edition_engineering,edition_general,edition_operations,local_assistant,preflight,pursuit,platform_ledger,award_matches,evidence_pages,material_search):
        app.include_router(module.router(store))
    app.mount("/review-samples", StaticFiles(directory=REVIEW_SAMPLES), name="review-samples")
    app.mount("/", StaticFiles(directory=ROOT / "static", html=True), name="ui")
    return app
