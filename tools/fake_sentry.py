"""A stand-in for Sentry's ingest endpoint, for tests and offline checks. It stores spans and answers 200.

    python tools/fake_sentry.py --port 8098 --out scratch/spans.jsonl
    SENTRY_DSN=http://public@127.0.0.1:8098/1 python run.py --seeds 1

It proves what leaves this machine. It is not Sentry: no UI, no cost lookup, no ingestion limits.
"""
from __future__ import annotations

import argparse
import gzip
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def parse_envelope(raw: bytes) -> list:
    """Envelope bytes -> [(item header, payload bytes)]."""
    items, pos = [], raw.index(b"\n") + 1
    while pos < len(raw):
        end = raw.index(b"\n", pos)
        if end == pos:
            pos += 1
            continue
        header = json.loads(raw[pos:end])
        start = end + 1
        stop = start + header["length"] if "length" in header else (raw.find(b"\n", start) + 1 or len(raw) + 1) - 1
        items.append((header, raw[start:stop]))
        pos = stop + 1
    return items


def spans_in(items: list) -> list:
    """Streamed spans, with {"value": ..., "type": ...} attributes flattened to plain values."""
    out = []
    for header, payload in items:
        if header.get("type") != "span":
            continue
        for span in json.loads(payload)["items"]:
            span["attributes"] = {k: v["value"] for k, v in span.get("attributes", {}).items()}
            out.append(span)
    return out


class FakeSentry(ThreadingHTTPServer):
    def __init__(self, port: int = 0):
        super().__init__(("127.0.0.1", port), _Handler)
        self.raw: list[bytes] = []
        self.spans: list[dict] = []
        self.out = None

    @property
    def dsn(self) -> str:
        return f"http://public@127.0.0.1:{self.server_address[1]}/1"

    def start(self) -> "FakeSentry":
        threading.Thread(target=self.serve_forever, daemon=True).start()
        return self


class _Handler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        body = self.rfile.read(int(self.headers["Content-Length"]))
        if self.headers.get("Content-Encoding") == "gzip":
            body = gzip.decompress(body)
        self.server.raw.append(body)
        spans = spans_in(parse_envelope(body))
        self.server.spans.extend(spans)
        if self.server.out:
            with open(self.server.out, "a", encoding="utf-8") as f:
                f.writelines(json.dumps(s) + "\n" for s in spans)
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"{}")

    def log_message(self, *args) -> None:
        pass


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, default=8098)
    p.add_argument("--out", default="scratch/spans.jsonl")
    a = p.parse_args()
    server = FakeSentry(a.port)
    server.out = a.out
    print(f"listening, SENTRY_DSN={server.dsn}", flush=True)
    server.serve_forever()
