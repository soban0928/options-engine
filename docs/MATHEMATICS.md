# Mathematics and conventions

**Status:** approved. This document is the reference for every formula in the code.

## 1. Model assumptions

Under Black–Scholes–Merton:

1. The spot follows geometric Brownian motion with constant volatility σ.
2. The risk-free rate r and dividend yield q are constant and known.
3. Trading is continuous, with no transaction costs, taxes or limits on short selling.
4. Borrowing and lending happen at the same rate r.
5. There is no arbitrage, and prices have no jumps.

Real markets violate all of these to some degree. In particular, implied volatility varies with strike and expiry, which contradicts constant σ. The three pricing methods here share these assumptions, so **agreement between them validates the numerics, not the model**.

## 2. Notation, units and discounting

- **Time.** T is in years, with `T = calendar days / 365`. Trading-day (252) conventions are not used.
- **Rates.** r and q are continuously compounded annual decimals. The discount factor is `DF = e^(−rT)`.
- **Volatility.** σ is the annualised standard deviation of log returns, so the standard deviation over T is `w = σ√T`.
- **Dividends.** q is a continuous proportional yield. Holding one share and reinvesting dividends gives `e^(qT)` shares at T.
- **Forward.** `F = S e^((r−q)T)`.
- **Sign.** `φ = +1` for a call and `−1` for a put. The payoff is `max(φ(S_T − K), 0)`.
- `N(x)` is the standard normal distribution function and `n(x)` its density.

### Risk-neutral pricing

An option can be replicated by trading the underlying and cash, so its price cannot depend on the underlying's real expected return. Pricing therefore uses the measure ℚ, under which every traded asset earns r in total. A dividend yield supplies q of that, so the price itself drifts at r − q:

```
dS = (r − q) S dt + σ S dW^ℚ
S_T = S exp((r − q − σ²/2) T + σ√T Z),   Z ~ N(0, 1)
V_0 = e^(−rT) E^ℚ[payoff(S_T)]           (European)
V_0 = sup_τ E^ℚ[e^(−rτ) payoff(S_τ)]     (American, over exercise times τ ≤ T)
```

The −σ²/2 term makes `E^ℚ[S_T] = F`. Omitting it is a classic error, and one validation test targets it. ℚ is a pricing device, not a forecast: `N(d₂)` is the probability of a call finishing in the money under ℚ, not in the real world.

## 3. BSM price

For T > 0 and σ > 0:

```
d₁ = [ln(S/K) + (r − q + σ²/2) T] / (σ√T)
d₂ = d₁ − σ√T
V  = φ [ S e^(−qT) N(φ d₁) − K e^(−rT) N(φ d₂) ]
```

The code computes both around their midpoint, `d₁,₂ = ln(F/K)/w ± w/2` with `w = σ√T`, which is the same quantity with less rounding.

Tail probabilities are computed as `N(−x)`, never `1 − N(x)`. At x = 9 the second form returns exactly 0 in double precision; the correct value is about 1.1 × 10⁻¹⁹.

## 4. Greeks

Raw values are derivatives in engine units. The API returns both raw and reporting values, so the frontend converts nothing.

| Greek | Definition | Formula | Reporting unit |
|---|---|---|---|
| Delta | ∂V/∂S | `φ e^(−qT) N(φ d₁)` | currency per 1 currency unit of spot |
| Gamma | ∂²V/∂S² | `e^(−qT) n(d₁) / (S σ√T)` | change in Delta per 1 currency unit of spot |
| Vega | ∂V/∂σ | `S e^(−qT) n(d₁) √T` | per 1 volatility point: raw × 0.01 |
| Theta | −∂V/∂T | `−S e^(−qT) n(d₁) σ/(2√T) − φ r K e^(−rT) N(φ d₂) + φ q S e^(−qT) N(φ d₁)` | per calendar day: raw / 365 |
| Rho | ∂V/∂r, with q fixed | `φ K T e^(−rT) N(φ d₂)` | per 1 percentage point: raw × 0.01 |

- **Theta's sign.** Theta is the change as calendar time passes, hence the minus sign. It is usually negative, but **not always**: with S = 100, K = 150, T = 1, r = 8%, q = 0 and σ = 20%, a European put has Theta of about +9.37 per year.
- **Consistency check.** The Greeks must satisfy the pricing equation `Θ + ½σ²S²Γ + (r − q)SΔ − rV = 0`.
- **Degenerate inputs.** At T = 0 or σ = 0 the price is still defined, but some Greeks are infinite or undefined at the kink. The engine refuses to compute any Greek there and gives the reason (D4).

## 5. Limits, parity and bounds

**Expiry (T = 0).** The price is the payoff `max(φ(S − K), 0)`, for both styles.

**Zero volatility, European.** S_T = F with certainty, so `V = max(φ(S e^(−qT) − K e^(−rT)), 0)`.

**Zero volatility, American.** The holder picks the best exercise time on a known path: `V = max over t in [0, T] of max(φ(S e^(−qt) − K e^(−rt)), 0)`. The best time may be strictly inside the interval, so checking only t = 0 and t = T is wrong. The one interior candidate is

```
t* = ln(rK / (qS)) / (r − q),   used only if it is defined and 0 < t* < T
```

Example: a call with S = K = 100, r = 8%, q = 4%, T = 30 is worth 0 at t = 0, about 21.05 at T, and exactly 25 at t* ≈ 17.33.

**Put–call parity** holds for European options with the same K and T: `C − P = S e^(−qT) − K e^(−rT)`. For American options it is only an inequality. With r, q ≥ 0: `S e^(−qT) − K ≤ C − P ≤ S − K e^(−rT)`.

**No-arbitrage bounds:**

| Option | Lower | Upper |
|---|---|---|
| European call | `max(S e^(−qT) − K e^(−rT), 0)` | `S e^(−qT)` |
| European put | `max(K e^(−rT) − S e^(−qT), 0)` | `K e^(−rT)` |
| American call | American zero-volatility value above | `S max(1, e^(−qT))` |
| American put | American zero-volatility value above | `K max(1, e^(−rT))` |

The `max(1, ·)` factors matter only for negative q or r.

**Why the American lower bound holds at any volatility.** The holder may commit to exercising at a fixed time t. By Jensen's inequality that is worth at least the payoff on the average path, which is the zero-volatility value for that t. The best such t gives the bound. An American price is also never below the European price.

**Early exercise.** An American call has no early-exercise value when **q ≤ 0 and r ≥ 0**. The familiar statement "never exercise early without dividends" silently assumes r ≥ 0. With r = −1%, q = 0, S = K = 100, T = 1, σ = 20%, the American call is worth about 7.568 and the European 7.513. By symmetry, an American put has none when r ≤ 0 and q ≥ 0.

**Monotonicity.** Other inputs fixed, and strict away from limits:

| Input rises | Call | Put | Caveat |
|---|---|---|---|
| Spot | up | down | |
| Strike | down | up | |
| Volatility | up | up | |
| Rate | up | down | q held fixed |
| Dividend yield | down | up | |
| Expiry, American | never down | never down | |
| Expiry, European | **either way** | **either way** | With r ≥ 0 and q ≤ 0 a call never falls |

## 6. Binomial tree (Cox–Ross–Rubinstein)

With `Δt = T/N`:

```
u = e^(σ√Δt),  d = 1/u,  p = (e^((r−q)Δt) − d) / (u − d)
European node:  V = e^(−rΔt) [p V_up + (1 − p) V_down]
American node:  V = max(exercise value now, the same continuation value)
```

The American maximum applies at every node before expiry, including the root. The exercise value uses the spot at that node and that time.

**Probability validity.** No-arbitrage in the tree needs `d < e^((r−q)Δt) < u`, which gives 0 < p < 1 and is equivalent to

```
N > (r − q)² T / σ²
```

Low volatility with a large carry breaks this. For σ = 1%, r = 10%, q = 0, T = 1, a 50-step tree has p ≈ 1.21, and more than 100 steps are needed. The engine **raises an error stating the minimum N**. It never clamps p, because that would price a different model.

**Overflow.** The highest terminal spot is `S e^(σ√(TN))`. With σ = 5, T = 30 and N = 5,000 the exponent is about 1,936, beyond the double-precision limit near 709. The engine refuses when `ln(S) + σ√(TN) > 700`.

**Underflow.** For an extremely small expiry, such as 10⁻³²⁰ days, `T/N` or `σ√(T/N)` rounds to exactly zero. Then `u = d = 1` and the probability is zero divided by zero, so the engine refuses. Expiry of exactly zero is different: it has an exact answer, the payoff.

**Zero volatility** makes u = d, so p is undefined. The tree function returns the closed limits of section 5. At very low but positive volatility, an American tree can exercise only at its own time steps, so it can fall below the exact lower bound; the gap closes as N grows. The gap is usually small because the probability check already refuses most low-volatility trees, but with very few steps it can be large: one case with N = 1 fell short by 2.2 on a spot of 100. `price_with_warnings` returns the price as computed together with a warning.

**Convergence.** The European error is of order 1/N but not smooth: it oscillates with N because the strike moves relative to the terminal nodes. At the money with S = K = 100, T = 1, r = 5%, σ = 20%, the error is about −2.0/N for even N and +1.75/N for odd N. A fitted order therefore uses even and odd N separately, or an error envelope.

**Cost.** Time is O(N²) and memory O(N).

## 7. Monte Carlo

European payoffs depend only on S_T, so the exact solution of section 2 is sampled in **one step**. There is no time-discretisation error; the only error is statistical.

**Plain estimator.** For discounted payoffs X₁ … X_n: the estimate is the mean X̄, with standard error `SE = s/√n`, where s is the sample standard deviation with divisor n − 1.

**Confidence interval.** `X̄ ± z SE`, with z = 1.96 at 95%. It relies on the central limit theorem. It is a statement about the procedure: about 95% of such intervals contain the model price. It says nothing about error in the model.

**Antithetic variates.** Draw m = n/2 normals and evaluate the payoff at Z and −Z. The independent observations are the **pair averages** `Y_i = (X(Z_i) + X(−Z_i))/2`:

```
estimate = mean(Y),   SE = sd(Y)/√m
variance ratio (plain / antithetic, equal n) = 1/(1 + ρ),   ρ = corr(X(Z), X(−Z))
```

- Treating all n values as independent is wrong. In our check it reported 0.0147 instead of 0.0104.
- For calls and puts the payoff is monotone in Z, so ρ ≤ 0 and antithetic variates cannot increase variance at equal n. The gain varies greatly: about 24 times deep in the money, 2 times at the money, and none far out of the money.
- Comparisons always use **equal payoff evaluations n**, so antithetic sampling gets no hidden extra work.

**Rare payoffs.** With S = 100, K = 200, T = 0.25 and σ = 20%, the true price is about 5 × 10⁻¹², but 100,000 paths all pay zero. The naive result is 0 with a zero-width interval, which looks perfect and is meaningless. The engine warns when fewer than 100 payoffs are positive. If all sampled payoffs are identical while σ > 0 and T > 0, it returns no standard error and no interval.

**Very high total volatility.** A call payoff is unbounded, and its variance comes mainly from draws near `Z = 2w`, where `w = σ√T`. If the sample rarely reaches that far, the standard error itself is too small. The engine warns for calls when fewer than 100 draws are expected beyond 2w. In a test with w = 3 and 10,000 paths, fewer than 85% of nominal 95% intervals contained the price. Puts are bounded and unaffected.

**Overflow.** The variance squares the payoffs, so the engine refuses payoffs above 10¹⁴⁰.

**Certain outcomes.** At T = 0 or σ = 0 the exact value is returned with zero error and zero paths, and the result says so.

**Reproducibility.** The generator is NumPy's `Generator(PCG64)` with an explicit seed, returned in every result. The same seed, inputs and library versions give the same numbers. NumPy does not promise identical streams across versions, and Python 3.11 and 3.12 currently resolve to different NumPy releases (2.4.6 and 2.5.5).

**Convergence.** The error is of order n^(−1/2): four times the work halves it.

## 8. Implied volatility

Given a European price, find σ with `BSM(σ) = price`. The BSM price is continuous and strictly increasing in σ for T > 0. It runs from the lower bound (σ → 0) to the upper bound (σ → ∞), so a **unique solution exists exactly when lower bound < price < upper bound**.

**Method.**

1. Check T > 0 and the bounds.
2. Convert an in-the-money price to its out-of-the-money counterpart by parity, to avoid subtracting nearly equal numbers inside the solver.
3. Run Brent's method (`scipy.optimize.brentq`) on the fixed bracket σ ∈ [10⁻⁴, 5]. Brent keeps a sign change bracketed, so it cannot diverge as Newton's method can when vega is small.

| Status | Meaning |
|---|---|
| `converged` | A solution was found; check the warning below |
| `expired` | T = 0, so the price carries no volatility information |
| `below_lower_bound` | Arbitrage violation, or a stale or rounded price |
| `at_lower_bound` | Time value ≤ 10⁻¹² max(S, K): consistent with zero or any small volatility |
| `at_or_above_upper_bound` | No finite solution |
| `outside_search_range` | A solution exists, but not in the supported domain [0.01%, 500%] |

The bracket is a **supported numerical domain, not a mathematical bound**. Any σ > 0 is a valid model input, and a price can correspond to a σ outside the bracket. The solver then says so rather than returning an endpoint.

**Conditioning.** An error δ in the price moves the answer by about `δ / vega`. The caller supplies δ: half a cent by default, half the bid–ask spread for market quotes. The solver also solves at the price plus δ and minus δ, reports the larger move, and warns when it exceeds one volatility point. If the price minus δ reaches the lower bound, zero volatility fits too, and the range extends to 0. Because the price rises with σ, the reported figure bounds the error caused by any price change up to δ. For half a cent:

| Contract (true σ) | Vega | Effect of half a cent |
|---|---|---|
| S = K = 100, T = 1 (20%) | 37.5 | 0.013 points |
| K = 130, T = 0.25, r = 1%, q = 0 (15%) | 0.056 | 15 points: zero volatility also fits |
| K = 50, T = 0.1 (20%) | 3 × 10⁻²⁶ | not identifiable |

**Why not use `δ / vega` alone?** Vega changes quickly at low volatility, so its value at the solution can mislead. For S = 100, K = 50, T = 3, r = −2%, q = 6%, a call with a true σ of 2% rounds to 30.44 and solves to 8.9%. There `δ / vega` is 0.8 points, below the warning limit, while the real error is 6.9 points. The first M3 version had this fault; the M4 experiments found it.

In the last case of the table, a naive solver on the raw call price returned 0.01%, its lower bracket, with no error. The bounds check exists for this.

**Limits of the test.** Recovering σ from a BSM price proves that the solver works. It says nothing about whether BSM describes a market.

## 9. Scenarios and attribution

A scenario changes the inputs from (S, σ, r, T) to (S(1 + s), σ + v, r + g, T − h):

- s is a relative spot move, v an absolute volatility shift, g an absolute rate shift, and h elapsed years. q stays fixed.
- A shock giving σ < 0 or T < 0 is rejected.
- From a base with T = 0 or σ = 0 the full revaluation is returned without attribution, because the Greeks are undefined.

```
Full P&L       = quantity × [V(shocked) − V(base)]
Greek estimate = quantity × [Delta dS + ½ Gamma dS² + Vega v + Theta h + Rho g],   dS = s S
Residual       = Full P&L − Greek estimate
```

The residual contains the omitted cross and higher-order terms. For the at-the-money call of section 6 with five days elapsed:

| Shock | Full | Greek estimate | Residual |
|---|---|---|---|
| Spot −10%, volatility +10 points | −1.89 | −1.77 | −0.12 |
| Spot −20%, volatility +20 points | −2.97 | −1.57 | −1.41 |

The approximation fails exactly where risk matters most, so full revaluation is the primary result.

Scenarios are hypothetical and have **no probabilities attached**. The output is not Value at Risk. American scenarios use the same N for base and shocked values.
