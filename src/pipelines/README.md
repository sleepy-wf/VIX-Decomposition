# `src/pipelines/` — five ways to answer "why did VIX move today?"

This folder contains five standalone scripts. They all do the *same* first
four stages of work, and then disagree — deliberately — about the last one.
This document explains every stage, in order, with the actual code
behaviour rather than the idealised methodology.

**Audience note.** This is written for someone with a physics background and
no options background. Wherever a finance convention has a physics analogue,
the analogue is given. No prior knowledge of VIX is assumed.

---

## 0. The problem, stated physically

The VIX index is a single number, published daily, that summarises the
market's forecast of how volatile the S&P 500 will be over the next 30 days.
It is computed from the prices of hundreds of SPX options at once.

Yesterday VIX was 17.2. Today it is 18.4. **Which part of the options surface
moved, and by how much?**

This is an attribution problem. You have a scalar functional

$$\text{VIX} = \mathcal{V}[\Sigma]$$

of a two-dimensional field $\Sigma(K, T)$ — implied volatility as a function
of strike $K$ and maturity $T$ — and you want to decompose

$$\Delta \text{VIX} = \mathcal{V}[\Sigma_{t_1}] - \mathcal{V}[\Sigma_{t_0}]
   \;\approx\; \sum_{k=1}^{6} F_k$$

into six interpretable channels. The functional derivative
$\delta\mathcal{V}/\delta\Sigma$ is not available in closed form, so every
method here works by **finite-difference perturbation**: take the unperturbed
state (yesterday's option chain), apply *one* perturbation, push it back
through the full nonlinear $\mathcal{V}$, and read off the response.

The five scripts differ in three choices:

1. **What counts as one perturbation** (one strike? a band of strikes? the
   whole surface?)
2. **What frame the perturbation is defined in** (fixed strike $K$? fixed
   moneyness $K/S$? fixed variance $\sigma^2$? fixed vol $\sigma$?)
3. **Whether perturbations are applied sequentially with subtraction
   (cascade / Gram–Schmidt-like) or independently in parallel.**

Everything else in this document follows from those three choices.

---

## 1. Running them

```bash
python src/pipelines/local_nd2.py --year 2023      # default year is 2023
python src/pipelines/cboe_bucket.py --year 0       # 0 = every year on disk
python src/pipelines/variance.py --year 2023
```

Each script is self-contained: it loads data, computes VIX for every day,
runs the decomposition on every consecutive day-pair, prints a table, and
writes CSV + PNG + TXT to `src/output/`. There is no shared driver.

Requires `~/data/spx_eod/**/spx_eod_YYYYMM.txt` (see `scripts/extract_data.py`)
and network access for `^IRX`, `^VIX` (yfinance) and CBOE's `VIX_History.csv`.

| module | method | main output CSV |
|---|---|---|
| `local_nd1.py` | hybrid moneyness swap, **N(d1)** buckets | `vix_decomposition_local_N(d1).csv` |
| `local_nd2.py` | hybrid moneyness swap, **N(d2)** buckets | `vix_decomposition_local_nd2.csv` |
| `cboe_single.py` | CBOE whitepaper, one representative strike | `vix_decomposition_CBOE_nd2.csv` |
| `cboe_bucket.py` | CBOE whitepaper, whole-bucket recomputation | `vix_decomposition_CBOE_bucket_nd2.csv` |
| `variance.py` | variance-space parallel counterfactuals | `vix_decomposition_variance.csv` |

`spx_local_loader.py` is the shared disk reader. `--hybrid-smoothing` only has
an effect in `local_nd1` / `local_nd2`; the other three accept and ignore it.

---

# Part I — the shared machinery

Stages 0–5 below are (almost) identical across all five files. Section 7
lists exactly where "almost" bites.

## Stage 0 — raw data → daily snapshots

`fetch_snapshots_2026()` — **byte-identical in all five files.**

Reads every `spx_eod_*.txt` under `~/data/spx_eod/`, optionally filters to one
calendar year, then for each quote date builds:

- `spot` = `UNDERLYING_LAST` (the S&P 500 level at the close)
- `optionchain[expiry] = [{strike, cbid, cask, pbid, pask}, ...]` for every
  expiry strictly after the quote date
- `rfr` = risk-free rate from `^IRX`
- `VIX.spot` = actual VIX from `^VIX`

`bid` and `ask` are the best buy and sell quotes for that contract. `c` = call
(right to buy at $K$), `p` = put (right to sell at $K$).

> **Unit round-trip.** `spx_local_loader.fetch_rfr` returns a *decimal*
> (0.0458). `fetch_snapshots_2026` multiplies by 100 to store a *percent*.
> `main()` divides by 100 to get a decimal again. Harmless, but confusing.

> **Known data bug (deliberately unfixed).** `fetch_rfr` hard-codes the
> download window `2023-01-01 → 2023-04-01`. Every date outside that window
> silently falls back to the nearest available rate. See the top-level
> [`src/README.md`](../README.md) for the measured impact (≤0.13 VIX pts, so
> hygiene rather than results).

## Stage 1 — quotes → mid prices

`build_chain_df()` — **identical in all five.**

```python
cmid = (cbid + cask) / 2   if cbid > 0 and cask > 0   else NaN
pmid = (pbid + pask) / 2   if pbid > 0 and pask > 0   else NaN
```

The `bid > 0` guard matters. A zero bid means *nobody will buy this at any
price* — the contract is so far out of the money that it is worthless. Its
"price" carries no information about volatility, so it is poisoned to `NaN`
rather than treated as a measurement. This is the analogue of discarding a
detector channel that is below threshold.

## Stage 2 — the forward price $F$ and the anchor strike $K_{\text{atmf}}$

`compute_forward()`

The VIX formula is written in terms of the **forward** price of the index —
what the market says the S&P will be worth at expiry — not today's spot. You
cannot look this up; you infer it from the options themselves via **put-call
parity**, an arbitrage identity that holds regardless of any model:

$$C(K) - P(K) = e^{-rT}\,(F - K)$$

Rearranged, $F = K + e^{rT}\,(C(K) - P(K))$. This is exact for any $K$, but
bid-ask noise is smallest where $C$ and $P$ are closest in value, so the code
picks the strike that minimises $|C - P|$:

```python
K_atmf = argmin_K |cmid(K) - pmid(K)|            # "at-the-money forward"
F      = K_atmf + exp(r*T) * (cmid - pmid)       # evaluated at that strike
```

$K_{\text{atmf}}$ is not just an intermediate — it is the **anchor strike**
that three of the five pipelines use as the reference point for $F_1$ and
$F_2$. It is also (up to the "largest listed strike $\le F$" rounding in
Stage 3) the same $K_0$ the VIX formula uses internally.

> `local_nd1` / `local_nd2` return only `F` from this function and *discard*
> $K_{\text{atmf}}$ — they anchor $F_1$/$F_2$ at the **spot** $S$ instead.
> This is a real methodological difference, see §5.A.

## Stage 3 — the VIX variance integral

`compute_vix_variance()` — **identical in all five.** This is the heart of
everything.

### The physics

Options let you measure a moment of the risk-neutral probability density
without ever estimating that density. Breeden–Litzenberger says the second
strike-derivative of the call price *is* the discounted density:

$$\frac{\partial^2 C}{\partial K^2} = e^{-rT} \, q(K)$$

so any European payoff $g(S_T)$ can be replicated by a strike-continuum of
options. Applying this to the **log contract** $g(S_T) = -2\ln(S_T/F)$, whose
risk-neutral expectation is exactly the expected total variance, gives

$$\sigma^2 T \;=\; \mathbb{E}^{\mathbb{Q}}\!\left[-2\ln\frac{S_T}{F}\right]
   \;=\; 2\int_0^\infty \frac{Q(K)}{K^2}\,\mathrm{d}K$$

where $Q(K)$ is the price of the **out-of-the-money** option at $K$. The
$1/K^2$ weight is not a modelling choice — it falls straight out of the
log-contract replication. This is why VIX is called *model-free*: no
Black–Scholes assumption enters. Think of it as measuring $\langle$variance$\rangle$
by integrating the observed spectrum against a fixed known kernel.

### The code

$$\sigma^2 = \frac{2}{T}\sum_i \frac{\Delta K_i}{K_i^2}\,e^{rT}\,Q(K_i)
   \;-\; \frac{1}{T}\left(\frac{F}{K_0}-1\right)^2$$

Step by step:

1. **$K_0$ = the largest listed strike $\le F$.** The pivot between the put
   half and the call half.
2. **Pick $Q(K)$, the out-of-the-money side:**
   - $K < K_0$ → `pmid` (puts are OTM below the forward)
   - $K > K_0$ → `cmid`
   - $K = K_0$ → $(\texttt{cmid} + \texttt{pmid})/2$

   You always use the OTM option because it is pure time value; the ITM
   option's price is dominated by its intrinsic value, which carries no
   volatility information and would swamp the signal.
3. **$\Delta K_i$** = trapezoid spacing: forward difference at the two ends,
   centred difference $(K_{i+1} - K_{i-1})/2$ in the interior. This is just
   the quadrature weight for the discretised $\int \mathrm{d}K$.
4. **$e^{rT}$** un-discounts the observed prices to forward measure.
5. **$-(F/K_0 - 1)^2/T$** is the correction for the fact that $K_0$ is a
   listed strike and therefore not exactly $F$. It is second order in the
   mismatch.
6. **Clamp:** `max(total_var, 0.0)`.
7. Strikes with $Q \le 0$ (i.e. the `NaN`-poisoned zero-bid ones) are simply
   omitted from the sum.

### ⚠ The zero-bid rule does not actually truncate

CBOE's spec says: walk outward from $K_0$; when you hit two consecutive
zero-bid strikes, **stop, and discard everything beyond**. The code
([`cboe_bucket.py:200-212`](cboe_bucket.py#L200-L212), same in all five)
initialises `valid = [True] * len(raw)` and then does:

```python
for i in range(idx_atm - 1, -1, -1):
    if _is_zero_bid(raw[i], 'put') and _is_zero_bid(raw[i + 1], 'put'):
        valid[i] = False
        break            # <-- everything further OTM was never visited
    valid[i] = True
```

Because the array starts all-`True` and the loop `break`s, only the *single*
strike `i` is dropped. Strikes further out keep `valid = True`. Verified
directly: with a synthetic chain where strikes 93 and 94 have zero put bids,
strikes 90, 91 and 92 still enter `contrib_dict`.

The direct effect is small — those strikes have `pmid = NaN → Q = 0` and
contribute nothing to the sum — but they **do** change the $\Delta K$
quadrature weights of their neighbours and move the outermost surviving
strike, so the integral is not identical to a true truncation. This is shared
by all five pipelines, so it does not affect *comparisons between them*.

## Stage 4 — two expiries → one constant-maturity number

`find_nearest_expiries()` picks the two listed expiries that straddle 30 days
(`dte_near ≤ 30 < dte_far`), with fallbacks if no straddle exists. Time is
measured in **calendar days / 365**.

Each expiry gives its own $\sigma^2$ from Stage 3. VIX is then a linear
interpolation in **total variance** $T\sigma^2$ (not in $\sigma$, and not in
$\sigma^2$) — because total variance is the quantity that is additive in time
under the model-free construction:

$$\sigma^2_{30} = \frac{T_1\sigma_1^2\,(T_2 - T_{30}) + T_2\sigma_2^2\,(T_{30} - T_1)}
                       {T_{30}\,(T_2 - T_1)}, \qquad
  \text{VIX} = 100\sqrt{\sigma^2_{30}}$$

with $T_{30} = 30/365$.

## Stage 5 — the 30-day skew $\sigma_{30}(K)$

`build_30day_skew()`

Stage 4 gives one number per day. The decomposition needs the *shape*: a
smile, $\sigma_{30}(K)$, the implied volatility at every strike interpolated
to a constant 30-day horizon.

Implied volatility is defined by inversion: given a market price, find the
$\sigma$ that makes Black–Scholes reproduce it. `bs_iv()` does this with
Brent's method on $[10^{-6}, 5.0]$, returning 0.0 on failure. Note that IV is
being used here purely as a **change of coordinates** — a monotone relabelling
of price — not as a claim that Black–Scholes is true.

For each strike present in **both** expiry chains:

1. Classify: $K < K_{\text{atm,near}}$ → put side, else call side.
2. Reject if the relevant-side bid is zero on *either* expiry.
3. Reject if `mid ≤ MIN_MID = 0.05`. SPX end-of-day quotes round to $0.05,
   so a mid sitting on the floor is quantisation noise; `bs_iv` is nearly
   flat there and would return garbage. (This is a signal-to-noise cut.)
4. Invert to $\sigma_{\text{near}}(K)$, $\sigma_{\text{far}}(K)$ against
   $F_{\text{near}}$, $F_{\text{far}}$.
5. Interpolate in total variance, same weights as Stage 4:
   $\text{Var}_{30}(K) = w_1\sigma_{\text{near}}^2 T_{\text{near}} + w_2\sigma_{\text{far}}^2 T_{\text{far}}$
6. Convert back: $\sigma_{30}(K) = 100\sqrt{\text{Var}_{30}(K) / T_{30}}$

Returns two dicts, `put_skew_30d` and `call_skew_30d`, split at
$K_{\text{atm,near}}$. Most pipelines immediately re-merge them with
`{**put, **call}` — the split is a historical artefact.

> **Strike matching is by exact intersection**, no nearest-strike fallback. An
> earlier version used the union with nearest-strike substitution, which let a
> deep-OTM strike borrow an IV from a completely different strike and produced
> a spurious flat ~96% plateau in the wings. **`variance.py` still carries the
> old union + nearest-strike version** — see §7.

## Stage 6 — delta buckets: how strikes get sorted into $F_3 \ldots F_6$

`get_strikes_in_delta_bucket()`

The six factors carve the smile into regions. The natural coordinate is not
$K$ (which is in index points and drifts with the market) but **delta** — a
dimensionless, self-normalising measure of how far out in the tail a strike
is. It is roughly "the probability this option expires in the money", so it is
the options analogue of a $z$-score.

Two conventions exist:

| | formula | interpretation |
|---|---|---|
| **N(d1)** | $\Delta_{\text{call}} = N(d_1)$ | Black–Scholes hedge ratio $\partial V/\partial S$ |
| **N(d2)** | $\Delta_{\text{call}} = N(d_2)$ | risk-neutral probability of finishing ITM |

with $d_1 = \dfrac{\ln(S/K) + \tfrac12\sigma^2 T}{\sigma\sqrt{T}}$ and
$d_2 = d_1 - \sigma\sqrt{T}$.

Since $d_2 < d_1$ always, $N(d_2) < N(d_1)$ — by $\sigma\sqrt{T}\,N'(d_1)$ to
first order. So **for the same numerical bucket bound, N(d2) selects strikes
further out of the money than N(d1)**. The bucket boundaries (±0.15, ±0.45)
keep their numbers; only what they threshold changes. This is the *entire*
difference between `local_nd1` and `local_nd2`.

Puts get the sign convention $\Delta_{\text{put}} = N(d_\cdot) - 1 \in (-1, 0)$,
so $\Delta \to 0^-$ deep OTM and $\to -1$ deep ITM, with ATM near $-0.5$.

**The four buckets** (identical bounds in every pipeline):

| factor | side | signed delta range | plain reading |
|---|---|---|---|
| $F_3$ put shoulder | put | `[-0.45, -0.15)` | 15Δ–45Δ puts |
| $F_4$ call shoulder | call | `(+0.15, +0.45]` | 15Δ–45Δ calls |
| $F_5$ put wing | put | `[-0.15, -0.01)` | 1Δ–15Δ puts (crash tail) |
| $F_6$ call wing | call | `(+0.01, +0.15]` | 1Δ–15Δ calls (melt-up tail) |

Boundaries are half-open (`lower_excl` / `upper_excl` flags) so shoulder and
wing never double-count a strike.

**Strikes no bucket ever touches:** $|\Delta| \in (0.45, 0.5)$ — the near-ATM
band between the money and the 45Δ strike — and $|\Delta| < 0.01$, the extreme
tail. Whatever those strikes contributed to $\Delta$VIX lands in the residual.

> **Inconsistency to be aware of.** `get_strikes_in_delta_bucket` calls
> `bs_iv(price, spot, K, T, rfr, ...)` — passing **spot** where the function
> expects the **forward**. `build_30day_skew` passes the true forward. So the
> IV used for *bucketing* is slightly different from the IV used for the
> *smile*. With $r \approx 4.6\%$ and $T \approx 1/12$ the forward is ~0.4%
> above spot, which shifts a strike's delta by well under one bucket width —
> but it is an inconsistency, and it is present in all five files. There is
> also a `sigma_iv = 20.0` hard-coded fallback when the solver fails.

---

# Part II — what the six factors mean

Before the methods, the physical picture. The smile is a curve $\sigma(K)$.
It can move in a small number of qualitatively distinct ways:

```
   σ(K)
    │                                        F1: spot moved, curve did NOT.
    │  ╲                                         You now read the same fixed
    │   ╲                                        curve at a new point.
    │    ╲___                                F2: the whole curve translates
    │        ╲___                                up or down (level).
    │            ╲______                     F3/F4: the slope in the 15–45Δ
    │                                            shoulders changes (skew).
    └──────────────────────────── K          F5/F6: the far tails bend
      puts        ATM       calls                 independently (convexity).
      (F5)(F3)          (F4)(F6)
```

- **$F_1$ sticky strike.** The index moved from $S_0$ to $S_1$; the surface
  itself did not change at all. But VIX is anchored near the money, and "the
  money" has moved, so you are now sampling a different part of the *same*
  fixed curve. Because the smile slopes downward in $K$, a market selloff
  slides the ATM point up the steep put side and VIX rises with no genuine
  change in risk pricing. This is a pure kinematic effect — the reference
  frame moved, not the field.
- **$F_2$ parallel shift.** The whole curve translates. Everything got more
  or less expensive by the same amount: a genuine change in the level of
  priced risk.
- **$F_3$ / $F_4$ shoulder (skew gradient).** The 15–45Δ region tilts
  relative to the level. Downside protection re-pricing relative to upside.
- **$F_5$ / $F_6$ wing (convexity).** The 1–15Δ tails bend independently of
  the shoulders. This is tail-risk / crash-insurance demand.

**The cascade.** $F_2$ through $F_6$ overlap: a parallel shift raises the
shoulder too, and a shoulder move drags the wing. Four of the five pipelines
handle this by **sequential subtraction**, structurally identical to
Gram–Schmidt orthogonalisation:

```
F3 measures (shoulder move) − F2
F4 measures (shoulder move) − F2
F5 measures (wing move)     − F2 − F3     ← same side only
F6 measures (wing move)     − F2 − F4     ← same side only
```

The asymmetry is deliberate and load-bearing: the put wing subtracts the
**put** shoulder, never the call shoulder.

> **The known unit sin.** In `local_*`, `cboe_single` and `cboe_bucket`,
> $F_1$ and $F_2$ are in **vol points** (a difference of two $\sigma$ values
> at one strike), while $F_3$–$F_6$ are in **VIX points** (a recomputed index
> difference). The cascade subtracts them from each other anyway. This is
> CBOE's own convention — the whitepaper's worked example does
> $3.43 - 2.77 = 0.66$ mixing exactly these two units. It is a linearisation
> that is good when VIX ≈ ATM IV (calm days) and degrades on large moves. The
> residual $\sum F_k - \Delta\text{VIX}$ absorbs the mismatch.
> `variance.py` is the only pipeline that avoids this entirely.

---

# Part III — the five methods, step by step

All five share the same skeleton for $F_3$–$F_6$:

```
take t0's option chain
  → overwrite some option prices with a counterfactual
  → push the modified chain back through Stage 3 + Stage 4
  → F_k = VIX(modified t0) − VIX(t0)
```

The differences are entirely in *which prices get overwritten and with what*.

---

## 5.A `local_nd1.py` / `local_nd2.py` — hybrid moneyness swap

### $F_1$, $F_2$ — anchored at **spot**

```python
skew_old_full = {**put_old, **call_old}          # merge both sides
F1 = σ_t0(S_new) − σ_t0(S_old)                   # old curve, two points
F2 = σ_t1(S_new) − σ_t0(S_new)                   # two curves, one point
```

Reads use `get_vol_at_strike`, which in these two files is a **natural cubic
spline** through the whole smile, clamped to edge values outside the strike
range. `F1 + F2 = σ_t1(S_new) − σ_t0(S_old)`, the total ATM vol change — the
split is exact by construction.

### $F_3$–$F_6$ — `compute_factor_hybrid`

The distinguishing idea: **swap in t1's volatility at matched moneyness, not
matched strike.**

**Step A — build t1's smile as a function of moneyness.**

```python
t1_full_skew = {**put_new_skew, **call_new_skew}
m_t1  = [K / S_new for K in sorted_K]            # moneyness axis
iv_t1 = [t1_full_skew[K] for K in sorted_K]
if smoothing_sigma > 0:
    iv_t1 = gaussian_filter1d(iv_t1, smoothing_sigma)   # --hybrid-smoothing
t1_iv_spline = CubicSpline(m_t1, iv_t1, bc_type="natural")
```

Moneyness $m = K/S$ is the dimensionless coordinate. Rescaling to $m$ is what
makes t0's and t1's smiles comparable when the index has moved — the same
reason you plot in units of a correlation length rather than in metres.

**Step B — select the bucket on t0's near chain.**

```python
bucket_strikes = get_strikes_in_delta_bucket(prev["chain1_df"], S_old, T1, r, ...)
```

Note **t0** — `cboe_bucket` and `variance` select on **t1** instead. Selecting
on t0 means the strikes being modified are guaranteed to exist in the chain
being modified, so no synthetic rows are ever needed.

**Step C/D — overwrite the mids in both t0 chains.**

```python
for K in bucket_strikes:
    m_target = K / S_new                  # t0's strike, read at t1's moneyness
    if m_target < m_lo or m_target > m_hi:
        continue                          # refuse to extrapolate the spline
    iv_new = t1_iv_spline(m_target) − f2_subtract
    if iv_new <= 0: continue
    new_price = bs_price(F_old, K, T1, iv_new/100, r)     # t0's F and T
    df_hybrid.loc[df_hybrid["strike"] == K, mid_col] = new_price
```

Read that carefully: the strike $K$ comes from **t0**, but is divided by
**$S_{\text{new}}$**. So each t0 strike is asked "what is your moneyness in
t1's frame?" and given t1's IV at that moneyness. Everything else — forward
$F_{\text{old}}$, maturity $T_1$, rate $r$ — stays at t0. Only the volatility
field is transplanted.

Only the relevant side is patched (`pmid` for puts, `cmid` for calls). The
identical loop runs on the far chain with $F_{\text{far,old}}, T_2$.

**Step E — recompute and difference.** Stage 3 + Stage 4 on the patched
chains, return $\text{VIX}_{\text{hybrid}} - \text{VIX}_{t_0}$.

**Cascade:** `f2_subtract` = $F_2$ for $F_3$/$F_4$, $F_2 + F_3$ for $F_5$,
$F_2 + F_4$ for $F_6$.

### `local_nd1` vs `local_nd2`

**76 lines out of 1,331**, and functionally just two things: the
`norm.cdf(d1)` → `norm.cdf(d2)` swap in `get_strikes_in_delta_bucket`, and
output filenames. Everything else is byte-identical. It is a pure A/B test of
the delta convention. `local_nd2` also prints an N(d2)-vs-N(d1) comparison
block at the end if the N(d1) CSV is on disk.

Effect: $\text{mean}|F_3|$ drops from 0.166 to 0.039 and the residual std from
0.557 to 0.309 — N(d2)'s more-OTM bucket placement is markedly better behaved.

---

## 5.B `cboe_single.py` — one representative strike

A literal reproduction of the *worked example* in CBOE's Aug 2025 whitepaper
(the Yen-Carry Unwind walkthrough, pp. 13/18/20/22).

### $F_1$, $F_2$ — anchored at $K_{\text{atmf}}$, nearest-strike reads

```python
F1 = σ_t0(K_atmf_new) − σ_t0(K_atmf_old)
F2 = σ_t1(K_atmf_new) − σ_t0(K_atmf_new)
```

Two changes from `local_*`: the anchor is the **model-free ATM strike**
$K_{\text{atmf}}$ (the same $K_0$ the VIX formula uses internally) rather than
spot, and `get_vol_at_strike` is **nearest-listed-strike**, not a spline. The
nearest-strike convention matches the whitepaper's p18, which quotes 5,185 as
the ATM strike when spot was 5,186 — no interpolation.

### $F_3$–$F_6$ — `compute_factor_single_strike`

1. **Find one strike.** `get_strike_at_delta` scans **t1's** near chain for the
   strike whose N(d2)-delta is closest to the target: $-0.30$ ($F_3$),
   $+0.30$ ($F_4$), $-0.10$ ($F_5$), $+0.10$ ($F_6$).
2. **t1's IV there.** Looked up in the **same-side** dict only. **If $K_{\text{rep}}$
   is not a key, return 0.0 immediately** — this is the failure mode below.
3. **t0's IV there,** same-side dict, with linear interpolation
   (`_interp_iv_at_strike`) if the strike isn't listed. Returns 0.0 if
   $K_{\text{rep}}$ is outside t0's strike span entirely.
4. **The excess:** `excess = (σ_t1 − σ_t0) − control`, then
   `σ_eff = σ_t0 + excess`.
5. **Patch exactly one strike** in t0's near and far chains — the relevant
   side only. If the strike is missing, append a synthetic row with a positive
   sentinel bid/ask on that side and a zero bid on the other.
6. **Recompute VIX**, return the difference.

### Why this one underperforms

Moving a single strike's price barely perturbs a sum over hundreds of strikes,
so $F_3$–$F_6$ come out an order of magnitude too small:
$\text{mean}|F_3| = 0.001$ against 0.038 for `cboe_bucket`.

Worse, the hard bail in step 2 fires constantly. Measured over 2023:
**$F_5$ is exactly 0.000 on 35.5% of days and $F_6$ on 43.1%.** The 10Δ strike
found on t1's chain frequently isn't a key in the same-side 30-day skew dict
(it was filtered out by the zero-bid or `MIN_MID` cuts, or it sits on the
other side of $K_{\text{atm}}$). `cboe_bucket` interpolates on the merged dict
in the same situation and never returns a hard zero.

CBOE's own *prose* describes the bucket method; the single-strike version is
only what their illustration walks through. **Prefer `cboe_bucket`.**

---

## 5.C `cboe_bucket.py` — whole-bucket recomputation

CBOE's prose method: *"re-computation of the VIX Index after adjusting prices
for all puts along the 15–45 delta strike range."*

$F_1$/$F_2$ are **identical** to `cboe_single` — same $K_{\text{atmf}}$ anchor,
same nearest-strike reads. Everything up through `_interp_iv_at_strike` is
byte-identical between the two files. The whole difference is
`compute_factor_bucket`:

**Step 1–2 — the scalar excess, still measured at one strike.**

```python
K_rep = get_strike_at_delta(curr["chain1_df"], ..., target_delta, side)
excess_scalar = (σ_t1(K_rep) − σ_t0(K_rep)) − control_subtract
```

Same $K_{\text{rep}}$ as `cboe_single`, but both $\sigma$ reads now use the
**merged put ∪ call dict** with `_interp_iv_at_strike` fallback on each — so
the hard bail is gone. Under put-call parity the IV at a strike is the same
whichever side you read it from, so merging is legitimate and stops strikes
being dropped just because they crossed $K_{\text{atm}}$ between t0 and t1.

**Step 3 — select the whole bucket, on t1's chain.**

```python
bucket = get_strikes_in_delta_bucket(curr["chain1_df"], ..., delta_lo, delta_hi, ...)
```

**Step 4 — apply the *same* scalar to every strike in the bucket.**

```python
for K in sorted(bucket):
    σ_t0_K   = combined_old.get(K) or _interp_iv_at_strike(combined_old, K)
    σ_eff_K  = σ_t0_K + excess_scalar          # uniform lift, K-independent
    new_put_near  = _bs_put( F_old,     K, T1, σ_eff_K/100, r)
    new_call_near = _bs_call(F_old,     K, T1, σ_eff_K/100, r)
    new_put_far   = _bs_put( F_far_old, K, T2, σ_eff_K/100, r)
    new_call_far  = _bs_call(F_far_old, K, T2, σ_eff_K/100, r)
```

The bucket keeps its **shape** (each strike starts from its own $\sigma_{t_0}(K)$)
and is translated bodily by a single scalar. It is not a full surface swap.

**Step 5 — patch BOTH sides.** Unlike every other pipeline, `pmid` *and*
`cmid` are written at each strike. The reason is mechanical: the bucket is
selected on **t1's** chain but applied to **t0's**, and if the index moved,
a strike that was a t1 put can be on the call side of t0's $K_0$. Patching
both sides under put-call parity guarantees Stage 3 sees the patch whichever
side it reads. Missing strikes get a synthetic row with positive sentinel
bids on both sides (the "accordion" case — t0's chain truncated where t1's
didn't).

**Step 6 —** recompute, difference. Same cascade as everywhere else.

---

## 5.D `variance.py` — variance-space parallel counterfactuals

The most methodologically self-consistent of the five, and the one that
departs furthest from CBOE. Four deliberate changes:

| | other four | `variance.py` |
|---|---|---|
| **Additive primitive** | vol $\sigma$ | variance $\sigma^2$ |
| **Units** | $F_1, F_2$ vol-pts; $F_3$–$F_6$ VIX-pts | **all six in VIX-pts** |
| **Structure** | cascade (sequential, order-dependent) | **parallel, independent** |
| **$F_1$ frame** | read a spline/dict at a shifted point | full chain reprice at $F_{\text{new}}$ |

**Why variance space.** Total variance is what is additive — in time (Stages 4
and 5 both interpolate $T\sigma^2$) and across independent sources. A vol-point
shift is *not* a uniform variance shift, since
$(\sigma + \Delta\sigma)^2 - \sigma^2 = 2\sigma\Delta\sigma + \Delta\sigma^2$
depends on $\sigma$ and therefore on strike. Bumping $\sigma^2$ by a constant
is the shift that is actually uniform in the VIX integral's own measure.

**$F_1$ — `reprice_at_new_forward`.** For every strike and both sides: imply
$\sigma_K$ from t0's mid under $F_{\text{old}}$, then BS-reprice at
$F_{t_1}$ holding $\sigma_K$ **exactly fixed**. This is Derman's sticky-strike
in its literal form: the field $\Sigma(K)$ is unchanged, only the forward
moves. Recompute VIX under $F_{t_1}$; $F_1 = \text{VIX}_{F_1} - \text{VIX}_{t_0}$.

**The level scalar.**

```python
K_atmf_new    = curr["K_atmf_near"]
delta_var_atm = (σ_t1(K_atmf_new)/100)² − (σ_t0(K_atmf_new)/100)²
```

Annualised, decimal-vol-squared. This one scalar controls $F_2$ *and* is the
control term for all of $F_3$–$F_6$.

**$F_2$ — `apply_uniform_variance_bump`.** For every strike, both sides:
imply IV → $\sigma^2 T$ → add $\Delta\sigma^2_{\text{atm}} \cdot T$ → back to
IV → reprice. Recompute VIX, difference. At $K_{\text{atmf}}$ this exactly
reproduces the ATM vol change; away from it, high-vol strikes get a *smaller*
vol-point bump than low-vol ones. That is the intended behaviour, not a
deviation from "parallel".

**$F_3$–$F_6$ — `compute_factor_bucket_variance`.** Same skeleton as
`cboe_bucket` (bucket on t1, patch both sides on t0, synthetic accordion
rows), but the replacement vol is:

```python
σ_eff(K) = sqrt( σ_t1(K)² − Δσ²_atm )          # level-controlled t1 variance
```

Two differences from `cboe_bucket`:

- The bucket takes **t1's actual shape**, not t0's shape lifted by a scalar.
  Each strike gets its own $\sigma_{t_1}(K)$.
- The control is subtracted **in variance space**, and it is the same
  $\Delta\sigma^2_{\text{atm}}$ for all four factors. **There is no cascade** —
  $F_5$ does not subtract $F_3$.

**The honest residual.** With parallel counterfactuals,
$\sum F_k \ne \Delta\text{VIX}$ by construction. The residual genuinely
contains (a) interaction terms between the six perturbations, (b) the
untouched near-ATM band $|\Delta| \in (0.45, 0.5)$, and (c) any strike no
bucket claimed. Nothing is telescoped into $F_6$ to force a close. This is
the difference between quoting a first-order perturbative result with its
error term and quoting one that has been made to sum correctly by
construction.

Empirically it also has the **smallest residual std of the five** (0.293).

> **Docstring error in the file.** `variance.py`'s module docstring says the
> untouched region is "belly bucket `[-0.15, +0.15]`". Its own bucket bounds
> cover $|\Delta| \in [0.01, 0.45]$, so the untouched band is actually
> $|\Delta| \in (0.45, 0.5)$ near the money, plus $|\Delta| < 0.01$ in the
> extreme tail. The code is right; the comment is wrong.

---

# 6. Measured results

2023, 248 day-pairs. Computed directly from the CSVs in `src/output/`.
Factor columns are $\text{mean}|F_k|$ in VIX points; residual is
$\sum_k F_k - \Delta\text{VIX}_{\text{actual}}$.

| pipeline | $\lvert F_1\rvert$ | $\lvert F_2\rvert$ | $\lvert F_3\rvert$ | $\lvert F_4\rvert$ | $\lvert F_5\rvert$ | $\lvert F_6\rvert$ | mean resid | **std resid** | max\|resid\| |
|---|---|---|---|---|---|---|---|---|---|
| `local_nd1`   | 0.498 | 0.436 | 0.166 | 0.094 | 0.115 | 0.020 | −0.040 | 0.557 | 2.073 |
| `local_nd2`   | 0.498 | 0.436 | 0.039 | 0.021 | 0.101 | 0.022 | +0.014 | 0.309 | 1.215 |
| `cboe_single` | 0.486 | 0.432 | 0.001 | 0.003 | 0.004 | 0.005 | −0.009 | 0.362 | 1.425 |
| `cboe_bucket` | 0.486 | 0.432 | 0.038 | 0.023 | 0.072 | 0.023 | −0.003 | 0.344 | 1.378 |
| `variance`    | 0.535 | 0.428 | 0.046 | 0.026 | 0.117 | 0.030 | +0.013 | **0.293** | 1.252 |

Reading it:

- **$F_1$ and $F_2$ dominate in every method** (≈0.49 and ≈0.43). Day-to-day
  VIX changes are overwhelmingly the ATM level plus the spot-slide kinematic
  effect. The skew and convexity terms are an order of magnitude smaller.
  Everything in Part III is a fight over ~10% of the signal.
- **`cboe_single` is degenerate.** $F_3$–$F_6$ ≈ 0.001–0.005, essentially
  noise, because one strike cannot move an integral over hundreds. Plus the
  35.5% / 43.1% hard-zero rate on $F_5$/$F_6$.
- **N(d1) → N(d2) is a large improvement** for the hybrid method: residual std
  0.557 → 0.309.
- **`variance` has the tightest residual** despite being the only method that
  makes no attempt to force closure — a good sign that its structure is
  capturing real variation rather than absorbing error.
- $F_5$ (put wing / crash tail) is consistently the largest of the four skew
  terms in every well-behaved pipeline. That is the SPX story: the downside
  tail is where the action is.

---

# 7. Where the "shared" code is not actually shared

`__init__.py` says the five files "share stages 1–4 as duplicated code and
differ ONLY in `run_decomposition` / `compute_factor_*`". **That is not
true.** Below is a verified comparison — every top-level function was parsed,
had its docstring stripped, and its AST hashed, so this reflects real
behavioural differences and not comment drift.

| function | `local_nd1` | `local_nd2` | `cboe_single` | `cboe_bucket` | `variance` |
|---|:--:|:--:|:--:|:--:|:--:|
| `_bs_call` / `_bs_put` / `bs_iv` | ● | ● | ● | ● | ● |
| `build_chain_df` | ● | ● | ● | ● | ● |
| `_is_zero_bid` | ● | ● | ● | ● | ● |
| **`compute_vix_variance`** | ● | ● | ● | ● | ● |
| `find_nearest_expiries` | ● | ● | ● | ● | ● |
| `fetch_snapshots_2026` | ● | ● | ● | ● | ● |
| `fetch_cboe_vix_historical` | ● | ● | ● | ● | ● |
| **`compute_forward`** | A | A | B | B | B |
| **`get_strikes_in_delta_bucket`** | A | B | B | B | B |
| **`compute_vix_for_snapshot`** | A | A | B | B | B |
| **`build_30day_skew`** | A | A | A | A | **B** |
| **`get_vol_at_strike`** | A | A | B | B | B |
| `_signed_delta` *(dead code)* | A | B | B | B | A |
| **`run_decomposition`** | A | A | B | C | D |

Same letter = identical implementation. What each divergence means:

- **`compute_forward`** — A returns `F` only; B returns `(F, K_atmf)`. This is
  why `local_*` have no `K_atmf_near` in their snapshot dict and must anchor
  $F_1$/$F_2$ at **spot** instead of the model-free ATM strike. A genuine
  methodological difference, not a refactor.
- **`get_strikes_in_delta_bucket`** — A is N(d1), B is N(d2). Only `local_nd1`
  is A.
- **`compute_vix_for_snapshot`** — A vs B is purely the two extra
  `K_atmf_near` / `K_atmf_far` keys, following from `compute_forward`.
- **`build_30day_skew`** ⚠ — **`variance.py` carries the older version**:
  union of near+far strikes with **nearest-strike substitution**, and no
  `MIN_MID = 0.05` bid-floor cut. The other four use the exact intersection
  with the floor cut. The union+nearest convention is the one that produced
  the spurious ~96% deep-OTM IV plateau documented in the other four files'
  docstrings. `variance.py` still posts the best residual std anyway, but its
  smile is built on a looser rule than its peers — worth knowing before
  reading too much into a head-to-head.
- **`get_vol_at_strike`** — A is a natural `CubicSpline` through the smile with
  edge clamping; B is nearest-listed-strike, no interpolation. This directly
  changes $F_1$ and $F_2$ in `local_*` versus the other three.
- **`_signed_delta`** — diverges (A = N(d1), B = N(d2)), but it is **dead code
  in all five files**: the only reference to it anywhere is its own
  definition. Harmless; delete it.

So the honest statement is: **stages 1 and 3–4 are genuinely shared; stage 2,
stage 5, and the $F_1$/$F_2$ read convention are not.** When comparing
`local_*` against the others, remember you are also comparing a spline read
at spot against a nearest-strike read at $K_{\text{atmf}}$ — not just the
$F_3$–$F_6$ construction.

---

# 8. Gotchas worth internalising

1. **`F2` means three different things.** The far-expiry **forward price**
   (`compute_vix_for_snapshot` returns it under the key `"F2"`), the
   **parallel-shift factor** in `run_decomposition`, and `F2_parallel_shift`
   in the CSVs. In `compute_factor_*`, `prev["F2"]` is always the *forward
   price*. Nothing is wrong, but it reads like a bug every time.
2. **`fetch_snapshots_2026`** is named for a year the data does not cover, and
   its nested `payload` dict shape is a fossil of a Supabase API this used to
   call. It reads local files now.
3. **The `--hybrid-smoothing` flag** only affects `local_nd1` / `local_nd2`
   (it smooths t1's moneyness-IV curve before splining). The other three parse
   it and discard it.
4. **The RFR window bug** (§Stage 0) — see [`src/README.md`](../README.md).
5. **~900 lines exist in five copies.** A fix to the variance integral has to
   be made five times. The zero-bid truncation issue in §Stage 3 is a live
   example: it is currently wrong in all five identically.
6. **The zero-bid truncation does not truncate** (§Stage 3). Verified, shared
   by all five, so it cancels in cross-method comparisons but not against
   CBOE's published VIX.
7. **`prev` and `curr`** are the two snapshot dicts for consecutive trading
   days: `prev` = $t_0$ (yesterday), `curr` = $t_1$ (today). Every
   counterfactual is built by modifying `prev`'s chains and never `curr`'s.
