"""Reuse Docling native parsing, pdfplumber and offline RapidOCR."""
from pathlib import Path
import threading
import re
import tempfile
import shutil
from io import BytesIO

import pdfplumber
import pypdfium2 as pdfium

PDF_LOCK = threading.RLock()  # PDFium is not thread-safe, including rendering.
_ocr = None
_docling_resources = None


def assemble(number, width, height, raw_lines, method, warning=""):
    lines = []
    text = ""
    for content, box in raw_lines:
        content = content.strip()
        if not content:
            continue
        start = len(text)
        text += content + "\n"
        lines.append({"text": content, "start": start, "end": len(text)-1,
                      "bbox": [round(float(v), 2) for v in box]})
    return {"number": number, "width": width, "height": height, "text": text,
            "lines": lines, "method": method, "warning": warning}


def _docling(path):
    global _docling_resources
    import docling_parse
    from docling_parse.pdf_parser import DoclingPdfParser, ContentConfig, ContentLevel
    # Upstream C++ constructs std::filesystem::path from UTF-8 __file__ on Windows.
    # In a Chinese installation path it misreads packaged glyph resources (#115).
    # Clone ONLY resources to an ASCII temporary path; never patch installed files.
    # The native constructor reads package.__file__ once to locate these resources.
    package_file = docling_parse.__file__
    if not package_file.isascii():
        if _docling_resources is None:
            _docling_resources = tempfile.TemporaryDirectory(prefix="tender-docling-")
            temporary = Path(_docling_resources.name)
            if not str(temporary).isascii():
                raise RuntimeError("Docling 需要 ASCII 临时目录；将使用 pdfplumber")
            shutil.copytree(Path(package_file).parent / "pdf_resources", temporary / "pdf_resources")
            (temporary / "__init__.py").touch()
        docling_parse.__file__ = str(Path(_docling_resources.name) / "__init__.py")
    try:
        parser = DoclingPdfParser(loglevel="fatal")
    finally:
        docling_parse.__file__ = package_file
    doc = parser.load(path_or_stream=BytesIO(path.read_bytes()), content_config=ContentConfig(
        char_cells_content_level=ContentLevel.SKIP,
        word_cells_content_level=ContentLevel.SKIP,
        line_cells_content_level=ContentLevel.COMPUTE_AND_MATERIALIZE,
        shapes_content_level=ContentLevel.SKIP, bitmaps_content_level=ContentLevel.SKIP))
    results = {}
    try:
        for number, page in doc.iterate_pages():
            height = page.dimension.height
            width = page.dimension.width
            cells = []
            for cell in page.textline_cells:
                box = cell.rect.to_bounding_box().to_top_left_origin(page_height=height)
                cells.append((cell.text, [box.l, box.t, box.r, box.b]))
            cells.sort(key=lambda v: (round(v[1][1]/3), v[1][0]))
            # Native table cells on one visual row become a single source line.
            rows = []
            for content, box in cells:
                if rows and abs(rows[-1][1][1] - box[1]) < 3:
                    previous, old = rows[-1]
                    rows[-1] = (previous + " | " + content,
                                [min(old[0], box[0]), min(old[1], box[1]), max(old[2], box[2]), max(old[3], box[3])])
                else:
                    rows.append((content, box))
            results[number] = assemble(number, width, height, rows, "docling-parse")
    finally:
        doc.unload()
    return results


def render(path, page_number, scale=1.4):
    with PDF_LOCK:
        with pdfium.PdfDocument(path if isinstance(path,bytes) else str(path)) as doc:
            if not 1 <= page_number <= len(doc):
                raise ValueError("页码超出范围")
            page = doc[page_number-1]
            try:
                bitmap = page.render(scale=scale)
                try:
                    return bitmap.to_pil().copy()
                finally:
                    bitmap.close()
            finally:
                page.close()


def parse_pdf(path: Path, use_ocr=True):
    global _ocr
    with PDF_LOCK:
        with pdfium.PdfDocument(str(path)) as check:
            if not 1 <= len(check) <= 500:
                raise ValueError("仅支持 1–500 页 PDF")
        native_error = ""
        try:
            native = _docling(path)
        except Exception as exc:
            native = {}
            native_error = f"Docling 原生解析不可用，已使用 pdfplumber：{type(exc).__name__}"
        pages = []
        with pdfplumber.open(path) as pdf:
            for number, page in enumerate(pdf.pages, 1):
                parsed = native.get(number)
                # Prefer Docling; use pdfplumber for empty/broken text layers only.
                if parsed is None or not parsed["text"].strip() or "\ufffd" in parsed["text"]:
                    raw = [(ln["text"], [ln["x0"], ln["top"], ln["x1"], ln["bottom"]])
                           for ln in page.extract_text_lines()]
                    parsed = assemble(number, float(page.width), float(page.height), raw, "pdfplumber", native_error)
                # Use pdfplumber's mature ruled-table recognition to keep complete rows,
                # including multi-line cells, together instead of flattening columns.
                tables = page.find_tables()
                if tables:
                    rows = [(ln["text"], ln["bbox"]) for ln in parsed["lines"]
                            if not any(t.bbox[1] <= (ln["bbox"][1]+ln["bbox"][3])/2 <= t.bbox[3]
                                       and t.bbox[0] <= (ln["bbox"][0]+ln["bbox"][2])/2 <= t.bbox[2] for t in tables)]
                    for table in tables:
                        for row, cells in zip(table.rows, table.extract()):
                            rows.append((" | ".join(value or "" for value in cells), list(row.bbox)))
                    rows.sort(key=lambda row: (row[1][1], row[1][0]))
                    parsed = assemble(number, float(page.width), float(page.height), rows,
                                      parsed["method"] + " + pdfplumber-table", parsed["warning"])
                # A page may have a small header but a scanned body. Image-heavy sparse pages need OCR.
                image_area = sum(max(0, im["x1"]-im["x0"])*max(0, im["bottom"]-im["top"]) for im in page.images)
                sparse_scan = image_area > float(page.width)*float(page.height)*0.45 and len(re.sub(r"\s", "", parsed["text"])) < 250
                if not parsed["text"].strip() or sparse_scan:
                    if use_ocr:
                        try:
                            if _ocr is None:
                                from rapidocr_onnxruntime import RapidOCR
                                _ocr = RapidOCR()
                            import numpy as np
                            image = render(path, number, scale=2)
                            result, _ = _ocr(np.array(image))
                            rows = []
                            for polygon, content, score in result or []:
                                xs = [p[0]/2 for p in polygon]
                                ys = [p[1]/2 for p in polygon]
                                rows.append((content, [min(xs), min(ys), max(xs), max(ys)]))
                            parsed = assemble(number, float(page.width), float(page.height), rows, "ocr",
                                              "本页使用 OCR，识别文字及条款需对照页面核对。")
                        except Exception as exc:
                            parsed["warning"] = f"本页文字层不足，OCR 失败（{type(exc).__name__}），请人工检查。"
                    else:
                        parsed["warning"] = "本页文字层不足；OCR 未启用，请人工检查。"
                if not parsed["text"].strip():
                    parsed["warning"] = parsed["warning"] or "本页未识别到文字，请人工检查页面。"
                pages.append(parsed)
        return pages
