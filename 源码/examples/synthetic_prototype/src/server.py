"""Local web server with config and simulation APIs.

Usage:
    py -m src.server
Then open:
    http://127.0.0.1:8000/web/index.html
"""

from __future__ import annotations

import argparse
import json
import mimetypes
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from .config import load_config, save_config
from .run_pipeline import run_pipeline

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "data" / "simulation_config.json"


class MineRequestHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def send_json(self, status: int, payload: dict) -> None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def read_json_body(self) -> dict:
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length) if length else b"{}"
        return json.loads(raw.decode("utf-8"))

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/config":
            self.send_json(200, load_config(CONFIG_PATH))
            return
        if parsed.path == "/":
            self.path = "/web/index.html"
        super().do_GET()

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        try:
            if parsed.path == "/api/config":
                config = self.read_json_body()
                save_config(config, CONFIG_PATH)
                self.send_json(200, {"ok": True, "config": load_config(CONFIG_PATH)})
                return
            if parsed.path == "/api/run":
                config = self.read_json_body()
                if config:
                    save_config(config, CONFIG_PATH)
                result = run_pipeline(CONFIG_PATH, ROOT / "data", "both")
                self.send_json(200, {
                    "ok": True,
                    "config": result["config"],
                    "kpi": {policy: data["kpi"] for policy, data in result["results"].items()},
                })
                return
            self.send_json(404, {"ok": False, "error": "unknown endpoint"})
        except Exception as exc:
            self.send_json(500, {"ok": False, "error": str(exc)})


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    mimetypes.add_type("application/javascript", ".js")
    server = ThreadingHTTPServer(("127.0.0.1", args.port), MineRequestHandler)
    print(f"open http://127.0.0.1:{args.port}/web/index.html")
    server.serve_forever()


if __name__ == "__main__":
    main()

