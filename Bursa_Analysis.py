"""
Bursa Malaysia Stock Screener — Complete Edition
================================================
Scrapes via yfinance, screens with adjustable criteria, shows a sortable
results list, exports to CSV / Excel.

Requires: yfinance, pandas  (openpyxl for Excel export)
Place this file in the same folder as bursa_tickers.py, then double-click to run.
"""

import threading
import time
import datetime
import queue
import sys
import os
import tkinter as tk
from tkinter import ttk, font, filedialog, messagebox
import pandas as pd

try:
    import openpyxl  # noqa: F401

    HAS_EXCEL = True
except Exception:
    HAS_EXCEL = False

from bursa_tickers import BURSA_TICKERS, search_bursa
from bursa_core import DEFAULT_PARAMS, screen_row, build_export_df, run_scan

# ── Colour palette (dark terminal aesthetic) ─────────────────────────────────
BG = "#0d1117"
BG2 = "#161b22"
BG3 = "#21262d"
ACCENT = "#f0b429"  # amber
ACCENT2 = "#58a6ff"  # blue
GREEN = "#3fb950"
RED = "#f85149"
TEXT = "#e6edf3"
TEXT_DIM = "#8b949e"
BORDER = "#30363d"


# ═════════════════════════════════════════════════════════════════════════════
# Worker — background scraping thread, posts updates via queue
# ═════════════════════════════════════════════════════════════════════════════


def worker(tickers, q, stop_event, max_workers=4):
    def on_event(kind, *args):
        if kind == "done":
            results, failed, elapsed, df = args
            # Save raw scrape CSV (everything fetched, unscreened)
            ts = datetime.datetime.now().strftime("%Y%m%d_%H%M")
            filename = f"bursa_raw_{ts}.csv"
            base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
            filepath = os.path.join(
                os.path.dirname(base) if getattr(sys, "frozen", False) else base,
                filename,
            )
            df.to_csv(filepath, index=False, encoding="utf-8-sig")
            q.put(("done", results, failed, elapsed, filepath, df))
        else:
            q.put((kind, *args))

    run_scan(tickers, on_event, stop_event, max_workers)


# ═════════════════════════════════════════════════════════════════════════════
# GUI
# ═════════════════════════════════════════════════════════════════════════════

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
COL_WIDTHS = {
    "Code": 70,
    "Name": 230,
    "Price": 75,
    "SMA50": 75,
    "SMA200": 75,
    "ADR%": 65,
    "5D%": 65,
    "1M%": 65,
    "3M%": 65,
    "P/E": 65,
    "Shariah": 70,
    "Volume": 100,
    "Score": 65,
    "Result": 70,
}
NUMERIC_COLS = {
    "Price",
    "SMA50",
    "SMA200",
    "ADR%",
    "5D%",
    "1M%",
    "3M%",
    "P/E",
    "Volume",
}


class BursaApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Bursa Screener — Complete Edition")
        self.configure(bg=BG)
        self.resizable(True, True)
        self.minsize(1060, 640)

        self._q = queue.Queue()
        self._stop = threading.Event()
        self._running = False
        self._total = 0
        self._results = []  # last scraped rows (raw)
        self._screened = {}  # code -> (passed, score, total, checks)
        self._sort_col = "Score"
        self._sort_rev = True

        self._build_ui()
        self.after(100, self._poll)

    # ── UI Layout ────────────────────────────────────────────────────────────
    def _build_ui(self):
        try:
            mono = font.Font(family="JetBrains Mono", size=10)
            head = font.Font(family="JetBrains Mono", size=13, weight="bold")
            small = font.Font(family="JetBrains Mono", size=9)
        except Exception:
            mono = font.Font(family="Courier", size=10)
            head = font.Font(family="Courier", size=13, weight="bold")
            small = font.Font(family="Courier", size=9)
        self._mono, self._head, self._small = mono, head, small

        # ── Header ───────────────────────────────────────────────────────────
        hdr = tk.Frame(self, bg=BG2, pady=12)
        hdr.pack(fill="x")
        tk.Label(hdr, text="BURSA SCREENER", bg=BG2, fg=ACCENT, font=head).pack(
            side="left", padx=20
        )
        tk.Label(hdr, text="complete edition", bg=BG2, fg=TEXT_DIM, font=small).pack(
            side="left"
        )
        self._lbl_time = tk.Label(hdr, text="", bg=BG2, fg=TEXT_DIM, font=mono)
        self._lbl_time.pack(side="right", padx=20)
        self._tick_clock()

        # ── Controls ─────────────────────────────────────────────────────────
        ctrl = tk.Frame(self, bg=BG, pady=8, padx=16)
        ctrl.pack(fill="x")

        self._entry_limit = self._labeled_entry(ctrl, "Limit (0=all):", "0", 0, 7)
        self._entry_search = self._labeled_entry(ctrl, "Search:", "", 2, 14)
        self._entry_threads = self._labeled_entry(ctrl, "Threads:", "4", 4, 4)

        self._btn_run = tk.Button(
            ctrl,
            text="  ▶  RUN  ",
            bg=ACCENT,
            fg="#0d1117",
            activebackground="#d4991f",
            activeforeground="#0d1117",
            relief="flat",
            font=head,
            cursor="hand2",
            command=self._start,
        )
        self._btn_run.grid(row=0, column=6, padx=(14, 8))

        self._btn_stop = tk.Button(
            ctrl,
            text="  ■  STOP  ",
            bg=BG3,
            fg=RED,
            activebackground=BG2,
            activeforeground=RED,
            relief="flat",
            font=head,
            cursor="hand2",
            state="disabled",
            command=self._stop_run,
        )
        self._btn_stop.grid(row=0, column=7)

        # ── Progress bar ─────────────────────────────────────────────────────
        prog_frame = tk.Frame(self, bg=BG, padx=16)
        prog_frame.pack(fill="x", pady=(2, 0))

        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure(
            "Bursa.Horizontal.TProgressbar",
            troughcolor=BG3,
            background=ACCENT,
            bordercolor=BG,
            lightcolor=ACCENT,
            darkcolor=ACCENT,
        )
        self._progressbar = ttk.Progressbar(
            prog_frame,
            style="Bursa.Horizontal.TProgressbar",
            orient="horizontal",
            mode="determinate",
            length=400,
        )
        self._progressbar.pack(fill="x", pady=4)

        # ── Status row ───────────────────────────────────────────────────────
        stat = tk.Frame(self, bg=BG, padx=16)
        stat.pack(fill="x")
        self._lbl_current = tk.Label(
            stat, text="Ready.", bg=BG, fg=ACCENT2, font=mono, anchor="w"
        )
        self._lbl_current.pack(side="left")
        self._lbl_eta = tk.Label(
            stat, text="", bg=BG, fg=TEXT_DIM, font=mono, anchor="e"
        )
        self._lbl_eta.pack(side="right")

        # ── Main area: criteria panel | notebook ─────────────────────────────
        main = tk.Frame(self, bg=BG, padx=16, pady=8)
        main.pack(fill="both", expand=True)

        self._build_criteria_panel(main)
        self._build_notebook(main)

        # ── Footer ───────────────────────────────────────────────────────────
        foot = tk.Frame(self, bg=BG2, pady=8)
        foot.pack(fill="x", side="bottom")
        self._lbl_status = tk.Label(foot, text="Idle", bg=BG2, fg=TEXT_DIM, font=mono)
        self._lbl_status.pack(side="left", padx=16)
        tk.Button(
            foot,
            text="✕  Close",
            bg=BG2,
            fg=TEXT_DIM,
            activebackground=BG3,
            activeforeground=RED,
            relief="flat",
            font=mono,
            cursor="hand2",
            command=self._on_close,
        ).pack(side="right", padx=16)

        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _labeled_entry(self, parent, label, default, col, width):
        tk.Label(parent, text=label, bg=BG, fg=TEXT_DIM, font=self._mono).grid(
            row=0, column=col, sticky="w"
        )
        e = tk.Entry(
            parent,
            width=width,
            bg=BG3,
            fg=TEXT,
            insertbackground=ACCENT,
            relief="flat",
            font=self._mono,
            highlightthickness=1,
            highlightbackground=BORDER,
            highlightcolor=ACCENT,
        )
        e.insert(0, default)
        e.grid(row=0, column=col + 1, padx=(6, 14), pady=2)
        return e

    # ── Criteria panel ───────────────────────────────────────────────────────
    def _build_criteria_panel(self, main):
        panel = tk.Frame(
            main,
            bg=BG2,
            padx=14,
            pady=12,
            highlightthickness=1,
            highlightbackground=BORDER,
        )
        panel.pack(side="left", fill="y", padx=(0, 10))

        mono, small = self._mono, self._small

        tk.Label(
            panel, text="SCREENING CRITERIA", bg=BG2, fg=ACCENT, font=self._head
        ).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 10))

        def crit_entry(label, default, row):
            tk.Label(panel, text=label, bg=BG2, fg=TEXT, font=mono, anchor="w").grid(
                row=row, column=0, sticky="w", pady=3
            )
            e = tk.Entry(
                panel,
                width=12,
                bg=BG3,
                fg=TEXT,
                insertbackground=ACCENT,
                relief="flat",
                font=mono,
                highlightthickness=1,
                highlightbackground=BORDER,
                highlightcolor=ACCENT,
                justify="right",
            )
            e.insert(0, default)
            e.grid(row=row, column=1, sticky="e", pady=3, padx=(8, 0))
            return e

        r = 1
        self._e_minprice = crit_entry("Min Price (RM)", "0.50", r)
        r += 1
        self._e_maxprice = crit_entry("Max Price (RM, 0=∞)", "0", r)
        r += 1
        self._e_minvol = crit_entry("Min Volume", "1,000,000", r)
        r += 1
        self._e_minadr = crit_entry("Min ADR %", "3.0", r)
        r += 1

        tk.Frame(panel, bg=BORDER, height=1).grid(
            row=r, column=0, columnspan=2, sticky="ew", pady=8
        )
        r += 1

        self._checks = {}
        for key, label in [
            ("use_sma50", "Price > SMA 50"),
            ("use_sma200", "Price > SMA 200"),
            ("use_perf5d", "Positive 5D perf"),
            ("use_perf1m", "Positive 1M perf"),
            ("use_perf3m", "Positive 3M perf"),
            ("use_pe", "P/E > 0"),
            ("use_shariah", "Shariah only *"),
        ]:
            var = tk.BooleanVar(value=DEFAULT_PARAMS[key])
            cb = tk.Checkbutton(
                panel,
                text=label,
                variable=var,
                bg=BG2,
                fg=TEXT,
                selectcolor=BG3,
                activebackground=BG2,
                activeforeground=ACCENT,
                font=mono,
                anchor="w",
                cursor="hand2",
                bd=0,
                highlightthickness=0,
            )
            cb.grid(row=r, column=0, columnspan=2, sticky="w", pady=2)
            self._checks[key] = var
            r += 1

        tk.Label(
            panel,
            text="* Shariah = keyword heuristic on\n   sector/industry. Verify with the\n   official SC list before trading.",
            bg=BG2,
            fg=TEXT_DIM,
            font=small,
            justify="left",
        ).grid(row=r, column=0, columnspan=2, sticky="w", pady=(4, 10))
        r += 1

        self._btn_apply = tk.Button(
            panel,
            text="  ⚙  APPLY SCREENING  ",
            bg=ACCENT2,
            fg="#0d1117",
            activebackground="#3d7bc7",
            activeforeground="#0d1117",
            relief="flat",
            font=mono,
            cursor="hand2",
            state="disabled",
            command=self._apply_screening,
        )
        self._btn_apply.grid(row=r, column=0, columnspan=2, sticky="ew", pady=(0, 6))
        r += 1

        tk.Button(
            panel,
            text="  ↺  Reset defaults  ",
            bg=BG3,
            fg=TEXT_DIM,
            activebackground=BG2,
            activeforeground=TEXT,
            relief="flat",
            font=mono,
            cursor="hand2",
            command=self._reset_defaults,
        ).grid(row=r, column=0, columnspan=2, sticky="ew")

    # ── Notebook: Results + Log ──────────────────────────────────────────────
    def _build_notebook(self, main):
        style = ttk.Style(self)
        style.configure("Bursa.TNotebook", background=BG, bordercolor=BORDER)
        style.configure(
            "Bursa.TNotebook.Tab",
            background=BG3,
            foreground=TEXT_DIM,
            padding=(14, 6),
            font=self._mono,
        )
        style.map(
            "Bursa.TNotebook.Tab",
            background=[("selected", BG2)],
            foreground=[("selected", ACCENT)],
        )

        self._nb = ttk.Notebook(main, style="Bursa.TNotebook")
        self._nb.pack(side="left", fill="both", expand=True)

        # ── Results tab ──────────────────────────────────────────────────────
        res_tab = tk.Frame(self._nb, bg=BG)
        self._nb.add(res_tab, text="  RESULTS  ")

        bar = tk.Frame(res_tab, bg=BG, pady=4)
        bar.pack(fill="x")

        self._lbl_pass = tk.Label(
            bar,
            text="No data yet — run a scan first.",
            bg=BG,
            fg=ACCENT,
            font=self._mono,
        )
        self._lbl_pass.pack(side="left", padx=(2, 16))

        self._view_var = tk.StringVar(value="pass")
        for val, label in [("pass", "Passes only"), ("all", "Show all")]:
            tk.Radiobutton(
                bar,
                text=label,
                variable=self._view_var,
                value=val,
                bg=BG,
                fg=TEXT,
                selectcolor=BG3,
                activebackground=BG,
                activeforeground=ACCENT,
                font=self._mono,
                cursor="hand2",
                bd=0,
                highlightthickness=0,
                command=self._refresh_view,
            ).pack(side="left", padx=6)

        self._btn_xlsx = tk.Button(
            bar,
            text="⬇ Excel",
            bg=BG3,
            fg=GREEN,
            activebackground=BG2,
            activeforeground=GREEN,
            relief="flat",
            font=self._mono,
            cursor="hand2",
            state="disabled",
            command=lambda: self._export("xlsx"),
        )
        self._btn_xlsx.pack(side="right", padx=4)
        self._btn_csv = tk.Button(
            bar,
            text="⬇ CSV",
            bg=BG3,
            fg=GREEN,
            activebackground=BG2,
            activeforeground=GREEN,
            relief="flat",
            font=self._mono,
            cursor="hand2",
            state="disabled",
            command=lambda: self._export("csv"),
        )
        self._btn_csv.pack(side="right", padx=4)

        tree_frame = tk.Frame(res_tab, bg=BORDER, padx=1, pady=1)
        tree_frame.pack(fill="both", expand=True)

        style.configure(
            "Bursa.Treeview",
            background=BG2,
            fieldbackground=BG2,
            foreground=TEXT,
            rowheight=22,
            bordercolor=BORDER,
            font=self._small,
        )
        style.configure(
            "Bursa.Treeview.Heading",
            background=BG3,
            foreground=ACCENT,
            font=self._small,
            relief="flat",
        )
        style.map(
            "Bursa.Treeview",
            background=[("selected", BG3)],
            foreground=[("selected", ACCENT)],
        )

        self._tree = ttk.Treeview(
            tree_frame, columns=RESULT_COLS, show="headings", style="Bursa.Treeview"
        )
        for c in RESULT_COLS:
            self._tree.heading(c, text=c, command=lambda col=c: self._sort_by(col))
            anchor = "w" if c in ("Code", "Name") else "e"
            self._tree.column(
                c, width=COL_WIDTHS[c], anchor=anchor, stretch=(c == "Name")
            )
        self._tree.tag_configure("pass", foreground=GREEN)
        self._tree.tag_configure("fail", foreground=TEXT_DIM)

        vsb = tk.Scrollbar(tree_frame, orient="vertical", command=self._tree.yview)
        hsb = tk.Scrollbar(tree_frame, orient="horizontal", command=self._tree.xview)
        self._tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        vsb.pack(side="right", fill="y")
        hsb.pack(side="bottom", fill="x")
        self._tree.pack(fill="both", expand=True)

        # ── Log tab ──────────────────────────────────────────────────────────
        log_tab = tk.Frame(self._nb, bg=BG)
        self._nb.add(log_tab, text="  LOG  ")

        txt_frame = tk.Frame(log_tab, bg=BORDER, padx=1, pady=1)
        txt_frame.pack(fill="both", expand=True, pady=(4, 0))

        self._log = tk.Text(
            txt_frame,
            bg=BG2,
            fg=TEXT,
            font=self._mono,
            relief="flat",
            state="disabled",
            wrap="none",
            selectbackground=BG3,
        )
        scroll_y = tk.Scrollbar(txt_frame, orient="vertical", command=self._log.yview)
        self._log.configure(yscrollcommand=scroll_y.set)
        scroll_y.pack(side="right", fill="y")
        self._log.pack(fill="both", expand=True)

        self._log.tag_config("ok", foreground=GREEN)
        self._log.tag_config("fail", foreground=RED)
        self._log.tag_config("info", foreground=ACCENT2)
        self._log.tag_config("done", foreground=ACCENT)
        self._log.tag_config("dim", foreground=TEXT_DIM)

    # ── Helpers ──────────────────────────────────────────────────────────────
    def _tick_clock(self):
        self._lbl_time.config(
            text=datetime.datetime.now().strftime("%Y-%m-%d  %H:%M:%S")
        )
        self.after(1000, self._tick_clock)

    def _log_write(self, msg, tag=""):
        self._log.configure(state="normal")
        self._log.insert("end", msg + "\n", tag)
        self._log.see("end")
        self._log.configure(state="disabled")

    def _log_clear(self):
        self._log.configure(state="normal")
        self._log.delete("1.0", "end")
        self._log.configure(state="disabled")

    @staticmethod
    def _parse_float(entry, default):
        try:
            return float(entry.get().replace(",", "").strip())
        except (ValueError, AttributeError):
            return default

    def _read_params(self):
        p = dict(DEFAULT_PARAMS)
        p["min_price"] = self._parse_float(self._e_minprice, 0.50)
        p["max_price"] = self._parse_float(self._e_maxprice, 0.0)
        p["min_volume"] = self._parse_float(self._e_minvol, 1_000_000)
        p["min_adr"] = self._parse_float(self._e_minadr, 3.0)
        for key, var in self._checks.items():
            p[key] = bool(var.get())
        return p

    def _reset_defaults(self):
        self._e_minprice.delete(0, "end")
        self._e_minprice.insert(0, "0.50")
        self._e_maxprice.delete(0, "end")
        self._e_maxprice.insert(0, "0")
        self._e_minvol.delete(0, "end")
        self._e_minvol.insert(0, "1,000,000")
        self._e_minadr.delete(0, "end")
        self._e_minadr.insert(0, "3.0")
        for key, var in self._checks.items():
            var.set(DEFAULT_PARAMS[key])
        if self._results:
            self._apply_screening()

    # ── Screening (instant, re-uses last scrape) ─────────────────────────────
    def _apply_screening(self):
        if not self._results:
            return
        p = self._read_params()
        self._screened = {}
        passed = 0
        for r in self._results:
            ok, score, total, checks = screen_row(r, p)
            self._screened[r["Code"]] = (ok, score, total, checks)
            passed += ok
        self._last_params = p
        self._log_write(
            f"\n  ⚙  Screening applied — {passed} / {len(self._results)} counters pass",
            "done",
        )
        self._log_write(
            f"     Price RM {p['min_price']:g}"
            + (f"–{p['max_price']:g}" if p["max_price"] > 0 else "+")
            + f"  |  Vol ≥ {int(p['min_volume']):,}"
            + f"  |  ADR ≥ {p['min_adr']:g}%"
            + "".join(
                f"  |  {lbl}"
                for lbl, on in [
                    ("SMA50", p["use_sma50"]),
                    ("SMA200", p["use_sma200"]),
                    ("5D+", p["use_perf5d"]),
                    ("1M+", p["use_perf1m"]),
                    ("3M+", p["use_perf3m"]),
                    ("PE>0", p["use_pe"]),
                    ("Shariah", p["use_shariah"]),
                ]
                if on
            ),
            "dim",
        )
        self._refresh_view()
        self._nb.select(0)

    def _visible_rows(self):
        rows = []
        for r in self._results:
            ok, score, total, checks = self._screened.get(r["Code"], (False, 0, 0, {}))
            if self._view_var.get() == "pass" and not ok:
                continue
            rows.append((r, ok, score, total))
        return rows

    def _refresh_view(self):
        self._tree.delete(*self._tree.get_children())
        rows = self._visible_rows()
        self._populate_tree(rows)
        total = len(self._screened)
        npass = sum(1 for v in self._screened.values() if v[0])
        self._lbl_pass.config(
            text=f"{npass} / {total} counters pass  —  showing {len(rows)}"
        )

    def _populate_tree(self, rows):
        def fmt(v, nd=3):
            return f"{v:.{nd}f}" if v is not None else "—"

        for r, ok, score, tot in rows:
            self._tree.insert(
                "",
                "end",
                iid=r["Code"],
                values=(
                    r["Code"],
                    str(r.get("Name", ""))[:32],
                    fmt(r.get("Price")),
                    fmt(r.get("SMA50")),
                    fmt(r.get("SMA200")),
                    fmt(r.get("ADR%"), 2),
                    fmt(r.get("Perf 5D%"), 2),
                    fmt(r.get("Perf 1M%"), 2),
                    fmt(r.get("Perf 3M%"), 2),
                    fmt(r.get("P/E"), 1),
                    "N" if r.get("Shariah") == "N" else "Y",
                    f"{r.get('Volume', 0):,}",
                    f"{score}/{tot}",
                    "PASS" if ok else "—",
                ),
                tags=("pass" if ok else "fail",),
            )
        self._apply_sort()

    # ── Sorting ──────────────────────────────────────────────────────────────
    def _sort_by(self, col):
        if self._sort_col == col:
            self._sort_rev = not self._sort_rev
        else:
            self._sort_col, self._sort_rev = col, (col != "Name")
        self._apply_sort()

    def _apply_sort(self):
        col, rev = self._sort_col, self._sort_rev
        items = list(self._tree.get_children(""))

        def parse(iid):
            try:
                return float(self._tree.set(iid, col).replace(",", "").split("/")[0])
            except ValueError:
                return None

        if col in NUMERIC_COLS or col == "Score":
            known = sorted(
                [i for i in items if parse(i) is not None],
                key=lambda i: parse(i),
                reverse=rev,
            )
            unknown = [i for i in items if parse(i) is None]
            order = known + unknown  # missing values always sink
        else:
            order = sorted(
                items, key=lambda i: str(self._tree.set(i, col)).lower(), reverse=rev
            )

        for pos, iid in enumerate(order):
            self._tree.move(iid, "", pos)

    # ── Export ───────────────────────────────────────────────────────────────
    def _export(self, kind):
        rows = [r for r, ok, s, t in self._visible_rows()]
        if not rows:
            return
        df = build_export_df(rows, self._screened)
        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M")
        base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
        initdir = os.path.dirname(base) if getattr(sys, "frozen", False) else base
        mode = "passes" if self._view_var.get() == "pass" else "all"

        if kind == "csv":
            path = filedialog.asksaveasfilename(
                parent=self,
                title="Export CSV",
                initialdir=initdir,
                initialfile=f"bursa_screened_{mode}_{ts}.csv",
                defaultextension=".csv",
                filetypes=[("CSV file", "*.csv")],
            )
            if not path:
                return
            df.to_csv(path, index=False, encoding="utf-8-sig")
        else:
            if not HAS_EXCEL:
                messagebox.showwarning(
                    "Excel export unavailable",
                    "openpyxl is not installed.\nRun:  pip install openpyxl",
                    parent=self,
                )
                return
            path = filedialog.asksaveasfilename(
                parent=self,
                title="Export Excel",
                initialdir=initdir,
                initialfile=f"bursa_screened_{mode}_{ts}.xlsx",
                defaultextension=".xlsx",
                filetypes=[("Excel workbook", "*.xlsx")],
            )
            if not path:
                return
            with pd.ExcelWriter(path, engine="openpyxl") as xw:
                df.to_excel(xw, index=False, sheet_name="Screened")
                crit = pd.DataFrame(
                    [
                        (k, (f"{v:g}" if isinstance(v, float) else v))
                        for k, v in self._last_params.items()
                    ],
                    columns=["Parameter", "Value"],
                )
                crit.to_excel(xw, index=False, sheet_name="Criteria")

        self._log_write(f"  ⬇  Exported {len(df)} rows → {path}", "done")
        self._lbl_status.config(text=f"Exported → {os.path.basename(path)}", fg=GREEN)

    # ── Start / Stop ─────────────────────────────────────────────────────────
    def _start(self):
        if self._running:
            return
        try:
            limit = int(self._entry_limit.get() or 0)
        except ValueError:
            limit = 0
        search = self._entry_search.get().strip()
        try:
            threads = max(1, min(8, int(self._entry_threads.get() or 4)))
        except ValueError:
            threads = 4

        tickers = search_bursa(search) if search else list(BURSA_TICKERS)
        if limit > 0:
            tickers = tickers[:limit]
        if not tickers:
            self._log_write("  ✗  No tickers matched.", "fail")
            return

        self._log_clear()
        self._log_write(
            f"  Starting scan — {len(tickers)} tickers ({threads} threads)", "info"
        )
        self._log_write(
            f"  {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}", "dim"
        )
        self._log_write("  " + "─" * 55, "dim")

        self._running = True
        self._stop.clear()
        self._progressbar["value"] = 0
        self._progressbar["maximum"] = len(tickers)
        self._btn_run.config(state="disabled")
        self._btn_stop.config(state="normal")
        self._btn_apply.config(state="disabled")
        self._btn_csv.config(state="disabled")
        self._btn_xlsx.config(state="disabled")
        self._lbl_status.config(text="Running…", fg=ACCENT)
        self._start_time = time.time()

        t = threading.Thread(
            target=worker, args=(tickers, self._q, self._stop, threads), daemon=True
        )
        t.start()

    def _stop_run(self):
        self._stop.set()
        self._lbl_status.config(text="Stopping…", fg=RED)

    # ── Queue polling ────────────────────────────────────────────────────────
    def _poll(self):
        try:
            while True:
                msg = self._q.get_nowait()
                kind = msg[0]

                if kind == "total":
                    self._total = msg[1]

                elif kind == "progress":
                    _, i, code, name = msg
                    self._progressbar["value"] = i
                    elapsed = time.time() - self._start_time
                    eta = (elapsed / i) * (self._total - i) if i else 0
                    self._lbl_current.config(
                        text=f"  [{i}/{self._total}]  {code}  {name[:30]}"
                    )
                    self._lbl_eta.config(
                        text=f"ETA  {int(eta // 60)}m {int(eta % 60)}s  "
                    )

                elif kind == "log":
                    _, tag, text = msg
                    prefix = "  ✓  " if tag == "ok" else "  ✗  "
                    self._log_write(prefix + text, tag)

                elif kind == "done":
                    _, results, failed, elapsed, filepath, df = msg
                    self._on_done(results, failed, elapsed, filepath, df)

                elif kind == "stopped":
                    _, fetched, fail_count, elapsed = msg
                    self._log_write("\n  " + "─" * 55, "dim")
                    self._log_write("  ■  Stopped by user.", "fail")
                    self._log_write(
                        f"  Fetched so far: {fetched}  |  Failed: {fail_count}", "info"
                    )
                    self._reset_controls()

        except queue.Empty:
            pass
        self.after(80, self._poll)

    def _on_done(self, results, failed, elapsed, filepath, df):
        self._progressbar["value"] = self._total
        elapsed_str = f"{int(elapsed // 60)}m {int(elapsed % 60)}s"

        self._log_write("\n  " + "─" * 55, "dim")
        self._log_write("  ✓  SCAN DONE!", "done")
        self._log_write(f"  Fetched : {len(results)} / {self._total}", "done")
        self._log_write(
            f"  Failed  : {len(failed)}"
            + (
                f"  ({', '.join(failed[:5])}{'…' if len(failed) > 5 else ''})"
                if failed
                else ""
            ),
            "fail" if failed else "dim",
        )
        self._log_write(f"  Time    : {elapsed_str}", "info")
        self._log_write(f"  Raw CSV : {filepath}", "info")

        self._results = results
        self._lbl_current.config(text="  Scan complete!")
        self._lbl_eta.config(text="")
        self._reset_controls()
        self._btn_apply.config(state="normal")
        self._btn_csv.config(state="normal")
        self._btn_xlsx.config(state="normal")
        self._apply_screening()
        self._lbl_status.config(
            text=f"Done — {len(results)} counters scraped. "
            f"Tweak criteria on the left, then APPLY SCREENING.",
            fg=GREEN,
        )

    def _reset_controls(self):
        self._running = False
        self._btn_run.config(state="normal")
        self._btn_stop.config(state="disabled")

    def _on_close(self):
        self._stop.set()
        self.destroy()


# ═════════════════════════════════════════════════════════════════════════════
if __name__ == "__main__":
    app = BursaApp()
    app.geometry("1240x720")
    app.mainloop()
