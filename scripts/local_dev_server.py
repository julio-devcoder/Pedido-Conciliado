#!/usr/bin/env python3
"""Local HTTP bridge that invokes the exact AWS Lambda handlers (handlers.api & handlers.webhook)."""
from __future__ import annotations

import os
import sys
import urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault("DEMO_MODE", "true")

from handlers.api import handle_api_request
from handlers.runtime import get_runtime
from handlers.webhook import handle_webhook_request


class LambdaBridgeHandler(BaseHTTPRequestHandler):
    def _dispatch(self, method: str) -> None:
        parsed = urllib.parse.urlsplit(self.path)
        length = int(self.headers.get("Content-Length", "0"))
        raw_body = self.rfile.read(length).decode("utf-8") if length > 0 else ""
        query = {k: v[0] for k, v in urllib.parse.parse_qs(parsed.query).items()}
        headers = {k.lower(): v for k, v in self.headers.items()}

        event = {
            "rawPath": parsed.path,
            "queryStringParameters": query,
            "headers": headers,
            "body": raw_body,
            "isBase64Encoded": False,
            "requestContext": {
                "http": {"method": method, "sourceIp": self.client_address[0]},
            },
        }
        rt = get_runtime()
        if parsed.path.startswith("/webhooks/"):
            resp = handle_webhook_request(event, rt)
        else:
            resp = handle_api_request(event, rt)

        self.send_response(int(resp["statusCode"]))
        for k, v in (resp.get("headers") or {}).items():
            self.send_header(k, v)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type, Idempotency-Key")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.end_headers()
        self.wfile.write((resp.get("body") or "").encode("utf-8"))

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type, Idempotency-Key")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.end_headers()

    def do_GET(self) -> None:
        self._dispatch("GET")

    def do_POST(self) -> None:
        self._dispatch("POST")


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8000"))
    server = HTTPServer(("127.0.0.1", port), LambdaBridgeHandler)
    print(f"Pey Connect local Lambda bridge running on http://127.0.0.1:{port} (DEMO_MODE={os.environ.get('DEMO_MODE')})")
    server.serve_forever()
