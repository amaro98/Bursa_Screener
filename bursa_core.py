"""
Bursa Malaysia Stock Screener — shared core logic
==================================================
Scraping, screening and export helpers used by both the desktop (Tkinter)
app and the web app, so the two interfaces stay in sync.
"""

import time
import datetime
import pandas as pd
import yfinance as yf

# ── Default screening criteria (user-adjustable) ─────────────────────────────
DEFAULT_PARAMS = {
    "min_price": 0.50,  # RM — raise/lower with risk appetite
    "max_price": 0.0,  # RM — 0 = no upper limit
    "min_volume": 1_000_000,  # latest-day volume
    "min_adr": 3.0,  # ADR % (20-day)
    "use_sma50": True,  # Price > SMA 50
    "use_sma200": True,  # Price > SMA 200
    "use_perf5d": True,  # positive 5D performance
    "use_perf1m": True,  # positive 1M performance
    "use_perf3m": True,  # positive 3M performance
    "use_pe": True,  # P/E > 0
    "use_shariah": True,  # exclude counters flagged non-Shariah
}


# ═════════════════════════════════════════════════════════════════════════════
# Data helpers
# ═════════════════════════════════════════════════════════════════════════════


def check_shariah(info):
    """Keyword heuristic on sector/industry. 'N' = flagged non-Shariah.
    NOTE: this is only a rough filter — always verify against the official
    SC Malaysia Shariah-compliant securities list before trading."""
    non_shariah = [
        "gambling",
        "casino",
        "brewery",
        "distillery",
        "tobacco",
        "alcohol",
        "liquor",
        "wine",
        "beer",
        "betting",
    ]
    industry = (info.get("industry") or "").lower()
    sector = (info.get("sector") or "").lower()
    for kw in non_shariah:
        if kw in industry or kw in sector:
            return "N"
    return ""


def compute_sma(hist, period):
    if hist is None or len(hist) < period:
        return None
    return round(hist["Close"].rolling(window=period).mean().iloc[-1], 4)


def compute_adr(hist, days=20):
    if hist is None or len(hist) < days:
        return None
    recent = hist.tail(days)
    return round(((recent["High"] - recent["Low"]) / recent["Low"] * 100).mean(), 2)


def compute_performance(hist, days):
    if hist is None or len(hist) < days:
        return None
    cur, past = hist["Close"].iloc[-1], hist["Close"].iloc[-days]
    return round(((cur - past) / past) * 100, 2) if past else None


def _to_float(x):
    try:
        f = float(x)
        return f if f == f else None  # NaN check
    except (TypeError, ValueError):
        return None


def fetch_one(code, name, retries=2):
    symbol = f"{code}.KL"
    for attempt in range(retries):
        try:
            stock = yf.Ticker(symbol)
            hist = stock.history(period="1y")
            if hist.empty:
                return None
            latest = hist.iloc[-1]
            info = stock.info or {}
            c = round(latest.get("Close", 0), 4)
            return {
                "Code": code,
                "Name": info.get("shortName", name),
                "Sector": info.get("sector", ""),
                "Open": round(latest.get("Open", 0), 4),
                "High": round(latest.get("High", 0), 4),
                "Low": round(latest.get("Low", 0), 4),
                "Close": c,
                "SMA20": compute_sma(hist, 20),
                "SMA50": compute_sma(hist, 50),
                "SMA200": compute_sma(hist, 200),
                "Shariah": check_shariah(info),
                "Price": c,
                "ADR%": compute_adr(hist, 20),
                "Perf 5D%": compute_performance(hist, 5),
                "Perf 1M%": compute_performance(hist, 20),
                "Perf 3M%": compute_performance(hist, 60),
                "EPS": info.get("trailingEps", ""),
                "P/E": _to_float(info.get("trailingPE", info.get("forwardPE"))),
                "Volume": int(latest.get("Volume", 0)),
                "Mkt Cap": info.get("marketCap", ""),
            }
        except Exception:
            if attempt < retries - 1:
                time.sleep(2)
    return None


# ═════════════════════════════════════════════════════════════════════════════
# Screening engine
# ═════════════════════════════════════════════════════════════════════════════


def screen_row(row, p):
    """Evaluate one scraped row against parameter dict p.
    Returns (passed: bool, score: int, total: int, checks: dict)."""
    checks = {}
    price = row.get("Price")
    sma50, sma200 = row.get("SMA50"), row.get("SMA200")
    adr = row.get("ADR%")
    pe = row.get("P/E")
    vol = row.get("Volume")

    checks["Price OK"] = (
        price is not None
        and price >= p["min_price"]
        and (p["max_price"] <= 0 or price <= p["max_price"])
    )
    checks["Vol OK"] = vol is not None and vol >= p["min_volume"]
    checks["ADR OK"] = adr is not None and adr >= p["min_adr"]

    if p["use_sma50"]:
        checks[">SMA50"] = sma50 is not None and price is not None and price > sma50
    if p["use_sma200"]:
        checks[">SMA200"] = sma200 is not None and price is not None and price > sma200
    if p["use_perf5d"]:
        checks["5D+"] = row.get("Perf 5D%") is not None and row["Perf 5D%"] > 0
    if p["use_perf1m"]:
        checks["1M+"] = row.get("Perf 1M%") is not None and row["Perf 1M%"] > 0
    if p["use_perf3m"]:
        checks["3M+"] = row.get("Perf 3M%") is not None and row["Perf 3M%"] > 0
    if p["use_pe"]:
        checks["PE>0"] = pe is not None and pe > 0
    if p["use_shariah"]:
        checks["Shariah OK"] = row.get("Shariah") != "N"

    score = sum(1 for v in checks.values() if v)
    return all(checks.values()), score, len(checks), checks


def build_export_df(rows, screened):
    """Build the export DataFrame for the given rows.
    screened: dict code -> (passed, score, total, checks)."""
    out = []
    for r in rows:
        passed, score, total, checks = screened.get(r["Code"], (False, 0, 0, {}))
        out.append(
            {
                "Code": r.get("Code"),
                "Name": r.get("Name"),
                "Sector": r.get("Sector"),
                "Price": r.get("Price"),
                "SMA20": r.get("SMA20"),
                "SMA50": r.get("SMA50"),
                "SMA200": r.get("SMA200"),
                "ADR%": r.get("ADR%"),
                "Perf 5D%": r.get("Perf 5D%"),
                "Perf 1M%": r.get("Perf 1M%"),
                "Perf 3M%": r.get("Perf 3M%"),
                "P/E": r.get("P/E"),
                "EPS": r.get("EPS"),
                "Shariah": "N" if r.get("Shariah") == "N" else "Y",
                "Volume": r.get("Volume"),
                "Mkt Cap": r.get("Mkt Cap"),
                **{k: ("Y" if v else "N") for k, v in checks.items()},
                "Score": f"{score}/{total}",
                "Result": "PASS" if passed else "FAIL",
            }
        )
    return pd.DataFrame(out)


# ═════════════════════════════════════════════════════════════════════════════
# Scan runner — shared background-scrape loop.
# `on_event(kind, *args)` is called for every lifecycle event so each UI
# (Tkinter queue, Flask/SSE, …) can render it however it likes.
# ═════════════════════════════════════════════════════════════════════════════


def run_scan(tickers, on_event, stop_event, max_workers=4):
    from concurrent.futures import ThreadPoolExecutor, as_completed

    total = len(tickers)
    results = []
    failed = []
    start = time.time()

    on_event("total", total)
    done_count = 0

    with ThreadPoolExecutor(max_workers=max(1, max_workers)) as ex:
        futures = {}
        for code, name in tickers:
            if stop_event.is_set():
                break
            futures[ex.submit(fetch_one, code, name)] = (code, name)
            time.sleep(0.05)  # gentle pacing to be kind to Yahoo

        for fut in as_completed(futures):
            if stop_event.is_set():
                break
            code, name = futures[fut]
            try:
                data = fut.result()
            except Exception:
                data = None

            done_count += 1
            on_event("progress", done_count, code, name)

            if data:
                results.append(data)
                on_event("log", "ok", f"{code}  {name[:30]}  →  RM {data['Close']}")
            else:
                failed.append(code)
                on_event("log", "fail", f"{code}  {name[:30]}  →  no data")

    if stop_event.is_set():
        on_event("stopped", len(results), len(failed), time.time() - start)
        return None

    df = pd.DataFrame(results)
    if not df.empty:
        df["Mkt Cap"] = pd.to_numeric(df["Mkt Cap"], errors="coerce")
        df = df.sort_values("Mkt Cap", ascending=False, na_position="last")

    elapsed = time.time() - start
    on_event("done", results, failed, elapsed, df)
    return results
