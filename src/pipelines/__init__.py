"""Flow B — five competing ΔVIX attribution methods.

Every module here is a standalone script with its own ``main()``:

    python src/pipelines/local_nd2.py --year 2023

The intended difference is ``run_decomposition`` / ``compute_factor_*``:

    local_nd1     hybrid moneyness swap, N(d1) delta buckets
    local_nd2     hybrid moneyness swap, N(d2) delta buckets
    cboe_single   CBOE whitepaper single representative strike
    cboe_bucket   CBOE whitepaper bucket recomputation
    variance      variance-space independent counterfactuals (no cascade)

Stages 1-4 (load → snapshot → VIX → 30-day skew) are duplicated code, but
they are NOT all identical. Verified by AST hash, docstrings stripped:

    identical everywhere   bs_iv, _bs_call, _bs_put, build_chain_df,
                           _is_zero_bid, compute_vix_variance,
                           find_nearest_expiries, fetch_snapshots_2026

    compute_forward        local_* return F only; cboe_*/variance return
                           (F, K_atmf). local_* therefore have no
                           K_atmf_near key and anchor F1/F2 at SPOT, not
                           at the model-free ATM strike.
    get_vol_at_strike      local_* use a natural CubicSpline; the other
                           three use nearest-listed-strike.
    build_30day_skew       variance.py still uses the old union +
                           nearest-strike matching with no MIN_MID floor;
                           the other four use exact intersection + floor.
    get_strikes_in_...     local_nd1 is N(d1); the other four are N(d2).
    compute_vix_for_snap.  differs only by the two extra K_atmf_* keys.
    _signed_delta          diverges, but is dead code in all five.

So F1 and F2 are NOT comparable across local_* and the rest: they use a
different anchor and a different interpolation rule. See README.md §7.

``spx_local_loader`` is the shared reader for ~/data/spx_eod.
All artefacts are written to src/output/ (see OUTPUT_DIR in each module).
"""
