# src/ — what runs with what

Two independent bodies of code. They share no modules, use different data
paths, and answer different questions. Reading them as one codebase is the
main source of confusion.

```
                          ~/Downloads/spx*.7z
                                  │  scripts/extract_data.py  (manual, once)
                                  ▼
                          ~/data/spx_eod/**/spx_eod_YYYYMM.txt
                                  │
       ┌──────────────────────────┴────────────────────────┐
       │                                                   │
   FLOW A  (main.py)                                   FLOW B  (standalone)
   src/decomposition/                                  src/pipelines/
       │  data_ingestion    ──> data/processed/*.parquet    │  spx_local_loader
       │  iv_surface                                        │  fetch_snapshots_2026
       │  vix_reconstruction                                │  compute_vix_for_snapshot
       │  vix_decomposition                                 │  build_30day_skew
       │      ΔVIX = F1..F6 + higher_order  (exact)         │  run_decomposition  ← differs
       ▼                                                    ▼
   src/archive/ (steps 5-7, dormant)              src/output/*.csv, *.png, *.txt
       │                                                    │
       └────────────────────► src/output/ ◄─────────────────┘
                                  │
                          src/reporting/plot_decomposition_panels.py
                          src/event_studies/ (two-day case studies)
```

## Flow B — `src/pipelines/` (this is what produced the pitch results)

Five methods. Stages 1–4 are **duplicated code** in all five files; only
`run_decomposition` / `compute_factor_*` differs.

```
python src/pipelines/local_nd2.py --year 2023
```

| module | was | method | mean\|F3..F6\| | resid std |
|---|---|---|---|---|
| `local_nd1.py` | `vix_pipeline_local.py` | hybrid moneyness swap, **N(d1)** buckets | — | — |
| `local_nd2.py` | `vix_pipeline_local_nd2.py` | same, **N(d2)** buckets | 0.039 / 0.021 / 0.101 / 0.022 | 0.310 |
| `cboe_single.py` | `vix_pipeline_CBOE_nd2.py` | CBOE single representative strike | 0.001 / 0.003 / 0.004 / 0.005 | 0.362 |
| `cboe_bucket.py` | `vix_pipeline_CBOE_bucket_nd2.py` | CBOE bucket recomputation | 0.038 / 0.023 / 0.072 / 0.023 | 0.345 |
| `variance.py` | `vix_pipeline_variance.py` | variance-space independent counterfactuals | 0.046 / 0.026 / 0.117 / 0.030 | 0.293 |

(2023, 248 days. F1≈0.49 and F2≈0.43 in every method — the ATM level move
dominates; the wings are an order of magnitude smaller.)

`local_nd1` vs `local_nd2` differ by **76 lines out of 1,331** — only which
delta convention (N(d1) vs N(d2)) sorts strikes into buckets.

`cboe_single` returns exactly `0.000` for F5 on 36% of days and F6 on 43% —
it bails when the 10Δ strike is missing from the same-side skew dict rather
than interpolating. `cboe_bucket` never does. Prefer `cboe_bucket`.

## Flow A — `src/decomposition/`

```
python main.py --step 4
```

CBOE-weighted OLS projection of ΔIV onto a piecewise polynomial. Closes
exactly. Steps 1–4 are live; steps 5–7 are in `src/archive/`.

## Known issues carried over unchanged

These were **not** fixed during the reorganisation, because fixing them
changes published numbers:

- **`spx_local_loader.fetch_rfr` hard-codes a `2023-01-01 → 2023-04-01`
  ^IRX download window.** Any date outside it falls through to the nearest
  available point, so:
  - Apr–Dec 2023 (≈9 months of the *main* run) all use the 2023-03-31 rate
    of 4.585%, understating r by up to **71bp** (Dec: 4.585% vs 5.230%).
  - The 2018 / 2020 event studies use the 2023-01-03 rate, off by
    **+280bp** (Volmageddon) to **+407bp** (Covid).

  Measured impact on computed VIX — small, because r enters only via the
  forward and the e^{rT} discount factor:

  | day | rate error | ΔVIX_computed |
  |---|---|---|
  | 2023-12-20 | +64bp | +0.004 pts (on VIX 13.7) |
  | 2018-02-05 | +280bp | −0.037 pts (on VIX 32.7) |
  | 2020-03-16 | +407bp | −0.130 pts (on VIX 77.5) |

  So this is a hygiene bug, not a results bug: 0.004 pts is ~1% of the
  2023 residual std (0.31) and ~3% of the mean error (−0.133). Fixing it
  would still change every published number, which is why it was left
  alone here. `^IRX` is also a 13-week *discount* rate, not a 30-day
  bond-equivalent yield — a second-order mismatch of the same size.
- `F2` means three different things: the far-expiry **forward price** in
  `compute_vix_for_snapshot`, the **parallel-shift factor** in
  `run_decomposition`, and `F2_parallel_shift` in the CSVs.
- RFR does a decimal → percent → decimal round trip between
  `fetch_rfr`, `fetch_snapshots_2026` and `main()`.
- `fetch_snapshots_2026` is named for a year the data doesn't cover, and its
  `payload` dict shape is a leftover from a Supabase API this used to call.
- The ~900 shared lines in `src/pipelines/` exist in five copies, so a fix to
  the variance integral has to be made five times.
