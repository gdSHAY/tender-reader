# Tender Reader

[简体中文](README.md)

A local bid-review workspace. Find opportunities, trace deadlines and disqualification clauses back to the source page, compare amended quantities and prepare response matrices. Engineering and general procurement have separate workflows.

## Try the fictional tender

Use Python 3.11 or 3.12 on Windows. Prefer an ASCII installation path. If both the package path and temp path contain non-ASCII characters, set TEMP and TMP to an ASCII folder for the session so the native Docling parser can load its resources. Otherwise the parser may fall back to pdfplumber.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe run.py --workbench --port 8767
```

Open <http://127.0.0.1:8767/review.html>. Try the engineering example under the help section and trace a cable tray quantity change to its cell. The general edition includes a fictional network maintenance tender. Run `run.py` alone to open the single-document view.

PDF processing runs locally. Notice discovery may use the network. Keep the service bound to loopback and verify each finding against the latest tender documents.

## Tests

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
```

The UI includes [GSAP](https://gsap.com/standard-license/) and [Lucide](static/icons/) with their original notices.