"""
Bursa Screener — web app
=========================
Flask backend that reuses bursa_core.py (same scraping/screening logic as
the Tkinter desktop app) and streams scan progress to the browser over
Server-Sent Events, so the web UI behaves the same as the desktop one.
"""

import io
import os
import sys
import json
import queue
import secrets
import threading
import datetime

from flask import (
    Flask,
    Response,
    jsonify,
    render_template,
    request,
    session,
    redirect,
    url_for,
    send_file,
)

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from bursa_core import DEFAULT_PARAMS, screen_row, build_export_df, run_scan  # noqa: E402
from bursa_tickers import BURSA_TICKERS, search_bursa  # noqa: E402

try:
    import openpyxl  # noqa: F401

    HAS_EXCEL = True
except Exception:
    HAS_EXCEL = False

APP_PASSWORD = os.environ.get("BURSA_APP_PASSWORD", "")

app = Flask(__name__)
app.secret_key = os.environ.get("BURSA_SECRET_KEY", secrets.token_hex(32))

RESULT_COLS = (
    "Code",
    "Name",
    "Price",
    "SMA50",
    "SMA200",
    "ADR%",
    "5D%",
    "1M%",
    "3M%",
    "P/E",
    "Shariah",
    "Volume",
    "Score",
    "Result",
)


# ═════════════════════════════════════════════════════════════════════════════
# Scan state — single global session (this is a personal, single-user tool).
# Deploy with a single worker process (see Procfile) so this stays consistent.
# ═════════════════════════════════════════════════════════════════════════════


class ScanManager:
    def __init__(self):
        self.lock = threading.Lock()
        self.running = False
        self.stop_event = threading.Event()
        self.results = []  # last scraped rows (raw)
        self.screened = {}  # code -> (passed, score, total, checks)
        self.last_params = dict(DEFAULT_PARAMS)
        self.event_log = []  # events for the in-flight/last scan (SSE replay)
        self.subscribers = []

    def reset_for_new_scan(self):
        with self.lock:
            self.event_log = []
            self.subscribers = list(self.subscribers)  # keep existing listeners

    def broadcast(self, event):
        with self.lock:
            self.event_log.append(event)
            subs = list(self.subscribers)
        for q in subs:
            q.put(event)

    def subscribe(self):
        q = queue.Queue()
        with self.lock:
            for e in self.event_log:
                q.put(e)
            self.subscribers.append(q)
        return q

    def unsubscribe(self, q):
        with self.lock:
            if q in self.subscribers:
                self.subscribers.remove(q)


manager = ScanManager()


def row_to_result(r, ok, score, total):
    def fmt(v, nd=3):
        return round(v, nd) if isinstance(v, (int, float)) else None

    return {
        "Code": r["Code"],
        "Name": str(r.get("Name", ""))[:60],
        "Price": fmt(r.get("Price")),
        "SMA50": fmt(r.get("SMA50")),
        "SMA200": fmt(r.get("SMA200")),
        "ADR%": fmt(r.get("ADR%"), 2),
        "5D%": fmt(r.get("Perf 5D%"), 2),
        "1M%": fmt(r.get("Perf 1M%"), 2),
        "3M%": fmt(r.get("Perf 3M%"), 2),
        "P/E": fmt(r.get("P/E"), 1),
        "Shariah": "N" if r.get("Shariah") == "N" else "Y",
        "Volume": r.get("Volume", 0),
        "Score": f"{score}/{total}",
        "Result": "PASS" if ok else "—",
        "_passed": bool(ok),
    }


def apply_screening_and_rows(params):
    manager.screened = {}
    passed = 0
    for r in manager.results:
        ok, score, total, checks = screen_row(r, params)
        manager.screened[r["Code"]] = (ok, score, total, checks)
        passed += ok
    manager.last_params = params
    rows = [
        row_to_result(r, *manager.screened[r["Code"]][:3]) for r in manager.results
    ]
    return rows, passed, len(manager.results)


# ═════════════════════════════════════════════════════════════════════════════
# Auth — a single shared password gate, since this app is meant to be
# reachable from the public internet but used by one person.
# ═════════════════════════════════════════════════════════════════════════════


@app.before_request
def require_login():
    if not APP_PASSWORD:
        return None  # no password configured — auth disabled (local/dev use)
    if request.path.startswith("/static") or request.path in ("/login", "/health"):
        return None
    if not session.get("authed"):
        return redirect(url_for("login"))
    return None


@app.route("/health")
def health():
    return "ok"


@app.route("/login", methods=["GET", "POST"])
def login():
    error = None
    if request.method == "POST":
        if secrets.compare_digest(request.form.get("password", ""), APP_PASSWORD):
            session["authed"] = True
            return redirect(url_for("index"))
        error = "Incorrect password."
    return render_template("login.html", error=error)


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


# ═════════════════════════════════════════════════════════════════════════════
# Pages
# ═════════════════════════════════════════════════════════════════════════════


@app.route("/")
def index():
    return render_template(
        "index.html", default_params=DEFAULT_PARAMS, result_cols=RESULT_COLS
    )


# ═════════════════════════════════════════════════════════════════════════════
# Scan API
# ═════════════════════════════════════════════════════════════════════════════


@app.route("/api/scan/start", methods=["POST"])
def scan_start():
    if manager.running:
        return jsonify({"error": "A scan is already running."}), 409

    body = request.get_json(force=True, silent=True) or {}
    try:
        limit = int(body.get("limit") or 0)
    except (TypeError, ValueError):
        limit = 0
    search = str(body.get("search") or "").strip()
    try:
        threads = max(1, min(8, int(body.get("threads") or 4)))
    except (TypeError, ValueError):
        threads = 4

    tickers = search_bursa(search) if search else list(BURSA_TICKERS)
    if limit > 0:
        tickers = tickers[:limit]
    if not tickers:
        return jsonify({"error": "No tickers matched."}), 400

    manager.reset_for_new_scan()
    manager.stop_event = threading.Event()
    manager.running = True
    start_time = [__import__("time").time()]

    def on_event(kind, *args):
        import time as _time

        if kind == "total":
            manager.broadcast({"type": "total", "total": args[0]})
        elif kind == "progress":
            done_count, code, name = args
            elapsed = _time.time() - start_time[0]
            manager.broadcast(
                {
                    "type": "progress",
                    "done": done_count,
                    "code": code,
                    "name": name,
                    "elapsed": elapsed,
                }
            )
        elif kind == "log":
            tag, text = args
            manager.broadcast({"type": "log", "tag": tag, "text": text})
        elif kind == "done":
            results, failed, elapsed, df = args
            manager.results = results
            rows, passed, total = apply_screening_and_rows(dict(DEFAULT_PARAMS))
            manager.running = False
            manager.broadcast(
                {
                    "type": "done",
                    "count": len(results),
                    "failed": failed,
                    "elapsed": elapsed,
                    "rows": rows,
                    "passed": passed,
                    "total": total,
                    "params": manager.last_params,
                }
            )
        elif kind == "stopped":
            fetched, fail_count, elapsed = args
            manager.running = False
            manager.broadcast(
                {
                    "type": "stopped",
                    "fetched": fetched,
                    "failed": fail_count,
                    "elapsed": elapsed,
                }
            )

    def run():
        run_scan(tickers, on_event, manager.stop_event, threads)

    threading.Thread(target=run, daemon=True).start()
    return jsonify({"ok": True, "count": len(tickers)})


@app.route("/api/scan/stop", methods=["POST"])
def scan_stop():
    manager.stop_event.set()
    return jsonify({"ok": True})


@app.route("/api/scan/stream")
def scan_stream():
    q = manager.subscribe()

    def gen():
        try:
            while True:
                try:
                    event = q.get(timeout=15)
                    yield f"data: {json.dumps(event)}\n\n"
                except queue.Empty:
                    yield ": keepalive\n\n"
        finally:
            manager.unsubscribe(q)

    return Response(gen(), mimetype="text/event-stream")


@app.route("/api/screen", methods=["POST"])
def api_screen():
    if not manager.results:
        return jsonify({"error": "No scan data yet — run a scan first."}), 400
    body = request.get_json(force=True, silent=True) or {}
    params = dict(DEFAULT_PARAMS)
    params["min_price"] = _to_float(body.get("min_price"), 0.50)
    params["max_price"] = _to_float(body.get("max_price"), 0.0)
    params["min_volume"] = _to_float(body.get("min_volume"), 1_000_000)
    params["min_adr"] = _to_float(body.get("min_adr"), 3.0)
    for key in (
        "use_sma50",
        "use_sma200",
        "use_perf5d",
        "use_perf1m",
        "use_perf3m",
        "use_pe",
        "use_shariah",
    ):
        params[key] = bool(body.get(key, DEFAULT_PARAMS[key]))

    rows, passed, total = apply_screening_and_rows(params)
    return jsonify({"rows": rows, "passed": passed, "total": total, "params": params})


def _to_float(x, default):
    try:
        return float(x)
    except (TypeError, ValueError):
        return default


@app.route("/api/export")
def api_export():
    if not manager.results:
        return jsonify({"error": "No scan data yet."}), 400
    fmt = request.args.get("format", "csv")
    view = request.args.get("view", "pass")

    rows = [
        r
        for r in manager.results
        if view != "pass" or manager.screened.get(r["Code"], (False,))[0]
    ]
    if not rows:
        return jsonify({"error": "Nothing to export for this view."}), 400

    df = build_export_df(rows, manager.screened)
    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M")

    if fmt == "xlsx":
        if not HAS_EXCEL:
            return jsonify({"error": "openpyxl is not installed on the server."}), 500
        buf = io.BytesIO()
        import pandas as pd

        with pd.ExcelWriter(buf, engine="openpyxl") as xw:
            df.to_excel(xw, index=False, sheet_name="Screened")
            crit = pd.DataFrame(
                [
                    (k, (f"{v:g}" if isinstance(v, float) else v))
                    for k, v in manager.last_params.items()
                ],
                columns=["Parameter", "Value"],
            )
            crit.to_excel(xw, index=False, sheet_name="Criteria")
        buf.seek(0)
        return send_file(
            buf,
            as_attachment=True,
            download_name=f"bursa_screened_{view}_{ts}.xlsx",
            mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
    else:
        buf = io.BytesIO()
        df.to_csv(buf, index=False, encoding="utf-8-sig")
        buf.seek(0)
        return send_file(
            buf,
            as_attachment=True,
            download_name=f"bursa_screened_{view}_{ts}.csv",
            mimetype="text/csv",
        )


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=True, threaded=True)
