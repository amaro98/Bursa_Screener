(() => {
  "use strict";

  const $ = (id) => document.getElementById(id);

  // ── Clock ────────────────────────────────────────────────
  function tickClock() {
    const now = new Date();
    const pad = (n) => String(n).padStart(2, "0");
    $("clock").textContent =
      `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}  ` +
      `${pad(now.getHours())}:${pad(now.getMinutes())}:${pad(now.getSeconds())}`;
  }
  tickClock();
  setInterval(tickClock, 1000);

  // ── State ────────────────────────────────────────────────
  let rows = [];          // last screened rows from server
  let total = 0;
  let sortCol = "Score";
  let sortRev = true;
  let evtSource = null;

  const RESULT_COLS = Array.from(document.querySelectorAll("#results-table thead th"))
    .map((th) => th.dataset.col);
  const NUMERIC_COLS = new Set(["Price", "SMA50", "SMA200", "ADR%", "5D%", "1M%", "3M%", "P/E", "Volume"]);

  // ── Tabs ─────────────────────────────────────────────────
  document.querySelectorAll(".tab").forEach((tab) => {
    tab.addEventListener("click", () => {
      document.querySelectorAll(".tab").forEach((t) => t.classList.remove("active"));
      document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
      tab.classList.add("active");
      $(`tab-${tab.dataset.tab}`).classList.add("active");
    });
  });

  // ── Log console ──────────────────────────────────────────
  function logWrite(msg, tag) {
    const el = $("log-console");
    const span = document.createElement("div");
    if (tag) span.className = `log-${tag}`;
    span.textContent = msg;
    el.appendChild(span);
    el.scrollTop = el.scrollHeight;
  }
  function logClear() {
    $("log-console").innerHTML = "";
  }

  // ── Criteria params ──────────────────────────────────────
  function parseFloatSafe(str, fallback) {
    const v = parseFloat(String(str).replace(/,/g, ""));
    return Number.isNaN(v) ? fallback : v;
  }

  function readParams() {
    return {
      min_price: parseFloatSafe($("p-minprice").value, 0.5),
      max_price: parseFloatSafe($("p-maxprice").value, 0),
      min_volume: parseFloatSafe($("p-minvol").value, 1000000),
      min_adr: parseFloatSafe($("p-minadr").value, 3.0),
      use_sma50: $("c-sma50").checked,
      use_sma200: $("c-sma200").checked,
      use_perf5d: $("c-perf5d").checked,
      use_perf1m: $("c-perf1m").checked,
      use_perf3m: $("c-perf3m").checked,
      use_pe: $("c-pe").checked,
      use_shariah: $("c-shariah").checked,
    };
  }

  $("btn-reset").addEventListener("click", () => {
    $("p-minprice").value = "0.50";
    $("p-maxprice").value = "0";
    $("p-minvol").value = "1,000,000";
    $("p-minadr").value = "3.0";
    ["c-sma50", "c-sma200", "c-perf5d", "c-perf1m", "c-perf3m", "c-pe", "c-shariah"].forEach(
      (id) => ($(id).checked = true)
    );
    if (rows.length) applyScreening();
  });

  $("btn-apply").addEventListener("click", applyScreening);

  async function applyScreening() {
    const res = await fetch("/api/screen", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(readParams()),
    });
    const data = await res.json();
    if (!res.ok) {
      logWrite(`  ✗  ${data.error}`, "fail");
      return;
    }
    rows = data.rows;
    total = data.total;
    logWrite("", "");
    logWrite(`  ⚙  Screening applied — ${data.passed} / ${data.total} counters pass`, "done");
    refreshView();
    document.querySelector('.tab[data-tab="results"]').click();
  }

  // ── View filter (pass / all) ─────────────────────────────
  document.querySelectorAll('input[name="view"]').forEach((r) =>
    r.addEventListener("change", refreshView)
  );

  function currentViewMode() {
    return document.querySelector('input[name="view"]:checked').value;
  }

  function visibleRows() {
    const mode = currentViewMode();
    return mode === "pass" ? rows.filter((r) => r._passed) : rows;
  }

  function refreshView() {
    const vis = sortRows(visibleRows());
    renderTable(vis);
    const npass = rows.filter((r) => r._passed).length;
    $("lbl-pass").textContent = `${npass} / ${rows.length} counters pass  —  showing ${vis.length}`;
  }

  function renderTable(vis) {
    const body = $("results-body");
    body.innerHTML = "";
    const fmt = (v) => (v === null || v === undefined ? "—" : v);
    for (const r of vis) {
      const tr = document.createElement("tr");
      tr.className = r._passed ? "pass" : "fail";
      tr.innerHTML = RESULT_COLS.map((c) => {
        let v = fmt(r[c]);
        if (c === "Volume" && typeof v === "number") v = v.toLocaleString();
        return `<td>${v}</td>`;
      }).join("");
      body.appendChild(tr);
    }
  }

  // ── Sorting ──────────────────────────────────────────────
  document.querySelectorAll("#results-table thead th").forEach((th) => {
    th.addEventListener("click", () => {
      const col = th.dataset.col;
      if (sortCol === col) sortRev = !sortRev;
      else {
        sortCol = col;
        sortRev = col !== "Name";
      }
      refreshView();
    });
  });

  function sortRows(list) {
    const col = sortCol;
    const rev = sortRev;
    const parseNum = (r) => {
      const raw = r[col];
      if (raw === null || raw === undefined) return null;
      if (col === "Score") {
        const n = parseFloat(String(raw).split("/")[0]);
        return Number.isNaN(n) ? null : n;
      }
      const n = parseFloat(String(raw).replace(/,/g, ""));
      return Number.isNaN(n) ? null : n;
    };
    const copy = list.slice();
    if (NUMERIC_COLS.has(col) || col === "Score") {
      const known = copy.filter((r) => parseNum(r) !== null);
      const unknown = copy.filter((r) => parseNum(r) === null);
      known.sort((a, b) => (parseNum(a) - parseNum(b)) * (rev ? -1 : 1));
      return known.concat(unknown);
    }
    copy.sort((a, b) => {
      const av = String(a[col] ?? "").toLowerCase();
      const bv = String(b[col] ?? "").toLowerCase();
      if (av < bv) return rev ? 1 : -1;
      if (av > bv) return rev ? -1 : 1;
      return 0;
    });
    return copy;
  }

  // ── Export ───────────────────────────────────────────────
  $("btn-csv").addEventListener("click", () => {
    window.location = `/api/export?format=csv&view=${currentViewMode()}`;
  });
  $("btn-xlsx").addEventListener("click", () => {
    window.location = `/api/export?format=xlsx&view=${currentViewMode()}`;
  });

  // ── Scan lifecycle ───────────────────────────────────────
  $("btn-run").addEventListener("click", startScan);
  $("btn-stop").addEventListener("click", stopScan);

  async function startScan() {
    const body = {
      limit: parseInt($("in-limit").value || "0", 10) || 0,
      search: $("in-search").value.trim(),
      threads: parseInt($("in-threads").value || "4", 10) || 4,
    };

    const res = await fetch("/api/scan/start", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const data = await res.json();
    if (!res.ok) {
      logWrite(`  ✗  ${data.error}`, "fail");
      return;
    }

    logClear();
    logWrite(`  Starting scan — ${data.count} tickers (${body.threads} threads)`, "info");
    logWrite("  " + "─".repeat(55), "dim");

    setRunningUI(true);
    $("prog-fill").style.width = "0%";
    $("lbl-status").textContent = "Running…";
    $("lbl-status").style.color = "var(--accent)";

    connectStream();
  }

  async function stopScan() {
    await fetch("/api/scan/stop", { method: "POST" });
    $("lbl-status").textContent = "Stopping…";
    $("lbl-status").style.color = "var(--red)";
  }

  function setRunningUI(running) {
    $("btn-run").disabled = running;
    $("btn-stop").disabled = !running;
    $("btn-apply").disabled = running || rows.length === 0;
    $("btn-csv").disabled = running || rows.length === 0;
    $("btn-xlsx").disabled = running || rows.length === 0;
  }

  function connectStream() {
    if (evtSource) evtSource.close();
    evtSource = new EventSource("/api/scan/stream");
    evtSource.onmessage = (e) => {
      const msg = JSON.parse(e.data);
      handleEvent(msg);
    };
    evtSource.onerror = () => {
      // browser auto-reconnects; nothing to do
    };
  }

  function handleEvent(msg) {
    switch (msg.type) {
      case "total":
        total = msg.total;
        break;
      case "progress": {
        const pct = total ? (msg.done / total) * 100 : 0;
        $("prog-fill").style.width = `${pct}%`;
        $("lbl-current").textContent = `  [${msg.done}/${total}]  ${msg.code}  ${msg.name.slice(0, 30)}`;
        const eta = msg.done ? (msg.elapsed / msg.done) * (total - msg.done) : 0;
        $("lbl-eta").textContent = `ETA  ${Math.floor(eta / 60)}m ${Math.floor(eta % 60)}s`;
        break;
      }
      case "log": {
        const prefix = msg.tag === "ok" ? "  ✓  " : "  ✗  ";
        logWrite(prefix + msg.text, msg.tag);
        break;
      }
      case "done":
        onScanDone(msg);
        break;
      case "stopped":
        logWrite("\n  " + "─".repeat(55), "dim");
        logWrite("  ■  Stopped by user.", "fail");
        logWrite(`  Fetched so far: ${msg.fetched}  |  Failed: ${msg.failed}`, "info");
        setRunningUI(false);
        if (evtSource) evtSource.close();
        break;
    }
  }

  function onScanDone(msg) {
    $("prog-fill").style.width = "100%";
    const elapsed = msg.elapsed;
    const elapsedStr = `${Math.floor(elapsed / 60)}m ${Math.floor(elapsed % 60)}s`;

    logWrite("\n  " + "─".repeat(55), "dim");
    logWrite("  ✓  SCAN DONE!", "done");
    logWrite(`  Fetched : ${msg.count} / ${total}`, "done");
    const failedList = msg.failed || [];
    logWrite(
      `  Failed  : ${failedList.length}` +
        (failedList.length ? `  (${failedList.slice(0, 5).join(", ")}${failedList.length > 5 ? "…" : ""})` : ""),
      failedList.length ? "fail" : "dim"
    );
    logWrite(`  Time    : ${elapsedStr}`, "info");

    rows = msg.rows;
    $("lbl-current").textContent = "  Scan complete!";
    $("lbl-eta").textContent = "";
    setRunningUI(false);
    refreshView();
    $("lbl-status").textContent =
      `Done — ${msg.count} counters scraped. Tweak criteria on the left, then APPLY SCREENING.`;
    $("lbl-status").style.color = "var(--green)";

    if (evtSource) evtSource.close();
  }
})();
