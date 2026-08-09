# Event studies — low value, kept for reference

Four two-day case studies: Volmageddon (2018-02-02→05), Feb-2020 onset
(02-21→24), Covid crash (03-13→16), SVB / Credit Suisse (2023-03-15→16).

## Why this is labelled low-value

1. **n = 1 per event.** Each script attributes a *single* day-pair. The
   full-year pipeline runs in `src/pipelines/` do the same attribution on
   248 days of 2023 and support actual distributional claims. Anything an
   event study says, a year-long run says with error bars.

2. **Only one method is wired in.** `_core.py` imports `local_nd2` and
   nothing else. The `event_*_CBOE_*.png` and `event_*_variance_*.png`
   files in `src/output/` were produced by hand-editing that import line
   and were never reproducible from the tree. If you want a method
   comparison per event, the import at the top of `_core.py` needs to
   become a CLI argument first.

3. **The risk-free rate is wrong for three of the four events.**
   `spx_local_loader.fetch_rfr` downloads `^IRX` over a hard-coded
   `2023-01-01 → 2023-04-01` window, then falls through to the nearest
   available point for anything outside it. So the 2018 and 2020 events
   are priced with the 2023-01-03 T-bill rate of 4.255% — an error of
   +280bp for Volmageddon and +407bp for Covid.

   Measured effect on computed VIX: **−0.037 pts** on 2018-02-05 (VIX
   32.7) and **−0.130 pts** on 2020-03-16 (VIX 77.5). Small against a
   ΔVIX of +20 and +25 respectively, but the same order of magnitude as
   the F3–F6 wing factors those charts are trying to show — so don't
   quote a wing factor to three decimals off these runs.

   **This was left as-is during the reorganisation on purpose** — fixing
   it changes published numbers, which is a decision, not a refactor.
   (The same bug affects Apr–Dec of the main 2023 run, where it is worth
   ~0.004 VIX-pts and genuinely negligible. See `src/README.md`.)

## What still works

```
python src/event_studies/run_all.py        # all four, chronological
python src/event_studies/volmageddon.py    # one event
python src/event_studies/ols_decomp.py     # all four under Flow A instead
```

Outputs land in `src/output/event_<slug>_*`.

## Layout

| file | role |
|---|---|
| `_core.py` | the engine: load 2 days → VIX → skew → decompose → CSV + charts |
| `plots.py` | shared skew / decomposition panel styling |
| `volmageddon.py`, `feb2020.py`, `covid.py`, `svb.py` | config only — dates + reference VIX closes |
| `run_all.py` | runs the four in order, prints a summary table |
| `ols_decomp.py` | the same four events attributed with Flow A (`src/decomposition`) |
