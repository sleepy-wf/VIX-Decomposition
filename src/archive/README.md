# Archive — nothing here runs as part of the research

Kept rather than deleted because all of it is intentional work. Everything
is also recoverable from git history if you'd rather remove the folder.

## The strategy half (never run, no output ever produced)

| file | what it was for |
|---|---|
| `signals.py` | Flow A step 5 — three signal families (PSMR / Convexity Dominance at θ∈{.50,.60,.70} / Sticky-Strike Deviation), `+1 = short vol` |
| `portfolio.py` | Flow A step 6 — daily-rebalanced sim of the 5 strategies + equal-weight composite, 2bp cost on position changes |
| `performance.py` | Flow A step 7 — Sharpe / Sortino / Calmar, drawdown, VaR & CVaR-95, rolling Sharpe |

Status: **unmodified since the initial commit**, and `src/output/` has never
contained a single artefact from them.

To revive: they consume column names (`parallel_contribution`,
`convexity_contribution`, `model_total`) that **only**
`src/decomposition/vix_decomposition.py` emits — none of the five methods in
`src/pipelines/` produce them. So reviving means picking one attribution
method and standardising the output schema first. `main.py --step 5/6/7`
still imports them from here and will work once Flow A step 1 has data
(`config.RAW_DATA_DIR` currently points at a `SPX data/` folder that does
not exist; only the 2023 parquet cache keeps steps 2–4 alive).

## Superseded / one-off

| file | why it's here |
|---|---|
| `plot_vix_decomposition_csv.py` | early F1–F6 line chart from one CSV; superseded by `src/reporting/plot_decomposition_panels.py`, which does the same plus cross-method comparison |
| `diagnose_volmageddon_t1.py` | one-off debug: why the 2018-02-05 call wing truncates at K≈2840. It answered its question; the report is at `src/output/volmageddon_t1_call_wing_diag.txt` |
| `stage2_check.py` | ad-hoc residual diagnostics on `vix_decomposition_hybrid.csv` (was in `scripts/`) |

Paths in these were updated during the reorganisation so they still run, but
none of them is part of any pipeline.
