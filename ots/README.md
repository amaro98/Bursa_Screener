# Sales Gas Compressor — Operator Training Simulator (OTS)

A single-file, browser-based DCS-style operator training simulator for a gas
processing plant sales gas compression unit: **two parallel 50% GT-driven
centrifugal compressors** (single-stage barrel casing, 7 impellers, tandem dry
gas seals), matching a plant where one machine covers ~350–480 t/h and two in
parallel reach ~650 t/h.

**Run it:** open `ots/index.html` in any modern browser. No server, no
dependencies. Everything (mimic, physics, trends) is inline.

## What it teaches

- **Start-up sequence** — permissives (lube oil, seal gas, line-up, ASV full
  open, casing pressurization), GT crank & purge, ignition, warm-up,
  acceleration to minimum governor, loading until the discharge check valve
  opens and the anti-surge valve closes.
- **Recycle / anti-surge operation** — the UIC holds the operating point right
  of the control line (surge flow × 1 + margin); fast-open / slow-close valve
  action; why the machine starts and stops on full recycle.
- **Load changes** — a master flow controller (FIC-4100) load-shares both
  machines; turndown below ~350 t/h per machine opens the recycle valves.
- **Shutdown** — normal stop (unload → ASV open → fuel off → coast to
  settle-out pressure) vs trip (instant fuel cut, ASV slam-open, lockout).
- **Trip & restart** — first-out cause logging, lockout timer, reset, hot
  restart from settle-out pressure (purge never skipped).
- **Curve behaviour** — live compressor map with speed lines, surge line,
  control line and system (pipeline) curve; sliders for suction P/T, gas MW,
  pipeline pressure and surge margin show how the operating point moves.
- **Ways to trip it** — surge via manual ASV + turndown, lube oil loss, seal
  gas loss, suction valve closure, overspeed, scrubber slug, GT power/EGT
  limits on a hot day (instructor panel injects malfunctions).

## Model basis

Consolidated from standard gas-processing references — Bahadori,
*Natural Gas Processing* (compression chapter) and GPSA *Engineering Data
Book* Section 13:

- Polytropic head `Hp = Z·R·T1/MW · n/(n−1) · [(P2/P1)^((n−1)/n) − 1]`,
  with `(n−1)/n = (k−1)/(k·ηp)`
- Discharge temperature `T2 = T1·(P2/P1)^((n−1)/n)`; gas power `ṁ·Hp/ηp`
- Fan-law speed lines (`Q ∝ N`, `H ∝ N²`), surge line `H ∝ Q²`, curve
  peak left of the surge line (finite slope at surge)
- Suction density `ρ1 = P1·MW/(Z·R·T1)` links t/h to actual m³/h
- GT ambient derate ≈ 0.6 %/°C above 15 °C, EGT limiting

Nominal design: MW 18.2, k 1.28, Z 0.92, 40 → 69 bara, ≈80 kJ/kg polytropic
head (≈11 kJ/kg per impeller × 7 wheels), 480 t/h ≈ 13.5 MW gas power against
a 15.5 MW (ISO) gas turbine.

The `HELP / SOP` button in the simulator contains the full operating
procedures, theory notes and guided training exercises.

*Training simulator only — simplified dynamics, not for engineering design.*
