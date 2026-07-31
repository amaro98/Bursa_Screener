# Bursa Screener

Stock screener applicable for Bursa Malaysia counters that automatically consolidates counters data. Built on top of `yfinance`, it pulls key financial metrics and exports everything into '.csv'
<img width="910" height="670" alt="image" src="https://github.com/user-attachments/assets/8515c727-4307-468d-a298-3a431a671e29" />

---

## Features

- **Complete Bursa coverage** — includes `bursa_tickers.py`, a curated list of all equity counters listed on Bursa Malaysia
- **Key metrics** — OHLC, SMA 20/50/200, ADR%, EPS, P/E ratio
- **Performance tracking** — 5D, 1M, 3M price performance
- **Shariah screening** — heuristic-based Shariah compliance check
- **Auto CSV export** — timestamped output sorted by market cap

---

## Usage

### Desktop (Tkinter)

```bash
python Bursa_Analysis.py
```

### Web app

Same interface (dark terminal look, live-updating scan, sortable results,
CSV/Excel export), running in a browser so it's reachable from any device.

```bash
pip install -r requirements.txt
python webapp/app.py          # http://localhost:5000
```

To protect it before exposing it to the internet, set a shared password:

```bash
export BURSA_APP_PASSWORD="choose-a-password"
export BURSA_SECRET_KEY="$(python -c 'import secrets; print(secrets.token_hex(32))')"
python webapp/app.py
```

Without `BURSA_APP_PASSWORD` set, the app has no login gate — fine for
`localhost`, not for a public deployment.

#### Deploying (e.g. Render)

The repo includes a `Procfile` and `render.yaml`:

1. Push this repo to GitHub.
2. On [Render](https://render.com), New → Blueprint, point it at the repo
   (it picks up `render.yaml` automatically).
3. Set the `BURSA_APP_PASSWORD` env var when prompted (required — the
   blueprint leaves it blank on purpose so it isn't committed to git).
4. Deploy. You'll get a `https://<name>.onrender.com` URL reachable from
   any device.

Runs as a single worker process (`gunicorn -w 1 --threads 8`) since scan
state lives in memory for one user — don't scale this to multiple
workers/dynos without adding shared storage (e.g. Redis) for scan state.

---

## Requirements

```bash
pip install -r requirements.txt
```

---

## Output

Generates a timestamped CSV file, e.g. `bursa_screener_20260601_1045.csv`, with the following columns:

`Code` · `Name` · `Sector` · `Open` · `High` · `Low` · `Close` · `SMA20` · `SMA50` · `SMA200` · `Shariah` · `ADR%` · `Perf 5D%` · `Perf 1M%` · `Perf 3M%` · `EPS` · `P/E` · `Volume` · `Mkt Cap`

---

## Disclaimer

1. I use this screener on top of fundamental and technical analysis (Volume-Price Analysis) to further scrutinize the counters list. What I do usually is copy the '.csv' file created by the program and paste it into my sheets that pre-set with conditional formatting and filters
2. Shariah compliancy tag are purely heuristic, recommended to manually scrutinize
3. There are few counters might be unavailable in yfinace and will be dropped from the .csv
