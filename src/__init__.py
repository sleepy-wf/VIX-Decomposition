"""
VIX Decomposition Research
==========================
Two independent bodies of code live here. They share no modules and answer
different questions.

src/decomposition/   "Flow A" — one decomposition, done exactly.
                     Driven by main.py --step 1..4. Reads config.py and the
                     parquet cache under data/processed/.
                     ΔVIX = F1+..+F6 + higher_order, closes to zero residual.

src/pipelines/       "Flow B" — five competing decompositions, compared.
                     Standalone scripts, e.g.
                         python src/pipelines/local_nd2.py --year 2023
                     Read raw .txt from ~/data/spx_eod via spx_local_loader.
                     This is what produced the pitch results.

src/reporting/       Cross-method comparison charts built from the CSVs that
                     Flow A and Flow B write into src/output/.

src/event_studies/   Four two-day case studies (Volmageddon, Feb-2020, Covid,
                     SVB). Superseded by the full-year runs — see that
                     folder's README before spending time here.

src/archive/         Never-run or superseded code, kept for reference only.
                     Nothing in the live tree imports it except main.py
                     steps 5-7. See src/archive/README.md.

src/output/          All generated CSVs, PNGs and .txt reports.
                     Untracked in git — regenerate by re-running a pipeline.
"""
