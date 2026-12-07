#!/usr/bin/env python3
"""Sales dashboard for the Sep–Oct 2026 invoice export.

    python3 app.py                      # open the dashboard on http://localhost:8000
    python3 app.py path/to/other.csv    # use another export with the same columns
    python3 app.py --summary --lang id  # print the Telegram paragraph and exit

Python 3.9+, standard library only: no pip install needed.
"""
from __future__ import annotations

import argparse
import json
import sys
import threading
import webbrowser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import clean
import report
import summary

HERE = Path(__file__).resolve().parent
STATIC = HERE / "static"
DEFAULT_CSV = HERE / "data" / "sales.csv"


def full_report(ds, region=None) -> dict:
    rep = report.build(ds, region)
    rep["summary"] = {lang: summary.write(rep, lang) for lang in summary.LANGS}
    return rep


def make_handler(ds):
    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(STATIC), **kwargs)

        def do_GET(self):
            url = urlparse(self.path)
            if url.path != "/api/report":
                return super().do_GET()
            region = parse_qs(url.query).get("region", [""])[0] or None
            if region is not None and region not in ds.regions:
                return self._json({"error": f"Unknown region: {region}"}, status=400)
            return self._json(full_report(ds, region))

        def _json(self, payload, status=200):
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass  # keep the terminal quiet

    return Handler


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Sales dashboard for the invoice-line CSV export.")
    parser.add_argument("csv", nargs="?", default=str(DEFAULT_CSV), help="CSV file (default: data/sales.csv)")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--no-browser", action="store_true", help="don't open a browser tab")
    parser.add_argument("--summary", action="store_true", help="print the Telegram summary and exit")
    parser.add_argument("--lang", choices=summary.LANGS, default="en", help="summary language")
    parser.add_argument("--region", default=None, help="limit the summary to one region")
    args = parser.parse_args(argv)

    try:
        ds = clean.load_csv(args.csv)
    except (OSError, ValueError) as e:
        print(f"Could not load {args.csv}: {e}", file=sys.stderr)
        return 1

    if args.summary:
        if args.region and args.region not in ds.regions:
            print(f"Unknown region “{args.region}”. Choose one of: {', '.join(ds.regions)}", file=sys.stderr)
            return 1
        print(summary.write(report.build(ds, args.region), args.lang))
        return 0

    try:
        server = ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(ds))
    except OSError as e:
        print(f"Port {args.port} is busy ({e.strerror}). Try: python3 app.py --port 8001", file=sys.stderr)
        return 1

    url = f"http://localhost:{args.port}"
    print(f"Loaded {ds.raw_rows:,} rows from {ds.source}; {len(ds.lines):,} after cleaning.")
    print(f"Dashboard: {url}   (Ctrl+C to stop)")
    if not args.no_browser:
        threading.Timer(0.5, webbrowser.open, args=(url,)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
