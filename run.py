from pathlib import Path
import argparse
import threading
import webbrowser
import tempfile
import os
import json
from urllib.request import urlopen
import uvicorn
from tender.app import create_app


class BrowserServer(uvicorn.Server):
    """Open the local page once Uvicorn has successfully bound its listener."""

    def __init__(self, config, page_url):
        super().__init__(config)
        self.page_url = page_url

    async def startup(self, sockets=None):
        await super().startup(sockets=sockets)
        if self.started and self.page_url:
            threading.Thread(target=webbrowser.open, args=(self.page_url,), daemon=True).start()


def running_workbench(base):
    try:
        with urlopen(base + "/api/health", timeout=1.5) as response:
            if response.getheader("Content-Type", "").split(";")[0] != "application/json":
                return False
            health = json.load(response)
            return isinstance(health, dict) and health.get("app") == "TenderReader" and health.get("ok") is True
    except (OSError, ValueError):
        return False


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="本地投标读标助手")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--workbench", action="store_true", help="打开标段复核工作台")
    options = parser.parse_args()
    if os.name=="nt" and str(Path(__file__).resolve()).isascii():
        scratch=Path(__file__).resolve().parent/"data"/"tmp"
        scratch.mkdir(parents=True,exist_ok=True)
        tempfile.tempdir=str(scratch)
    base = f"http://127.0.0.1:{options.port}"
    page_url = base + ("/review.html" if options.workbench else "/")
    if running_workbench(base):
        if not options.no_browser:
            webbrowser.open(page_url)
        raise SystemExit(0)
    config = uvicorn.Config(create_app(), host="127.0.0.1", port=options.port, log_level="info")
    BrowserServer(config, None if options.no_browser else page_url).run()
