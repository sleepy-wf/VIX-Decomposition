"""Flow A — the OLS-projection decomposition pipeline.

Driven by ``main.py --step 1..4`` at the repo root, in this order:

    data_ingestion      raw .txt → long-format DataFrame → parquet cache
    iv_surface          per-day cubic-spline IV surface (IVSurface objects)
    vix_reconstruction  CBOE variance formula on raw mids → synthetic VIX
    vix_decomposition   CBOE-weighted OLS projection → F1..F6 + higher_order

Unlike the methods in ``src/pipelines``, this decomposition closes exactly:
F1+F2+F3+F4+F5+F6+higher_order == ΔVIX.

These modules read settings from the top-level ``config.py``.
"""
