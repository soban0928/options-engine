# Validation plan

**Status:** groups A to H and J are implemented and pass. Section 6 gives measured engine results. Group I is planned. Figures described as "scratch" come from prototype calculations used to choose tolerances.

## 1. Principles

1. **Compare against something independent.** A formula copied into its own test proves nothing.
2. **Give every tolerance a reason:** rounding, truncation or sampling error.
3. **Separate numerics from model.** These tests show that BSM is solved correctly, not that BSM is true.
4. **Fixed seeds, wide statistical limits.** No test requires one particular confidence interval to contain the true price.
5. **Report failures and limits** alongside successes.

## 2. Reference values

| Case | S | K | T | r | q | σ | Call | Put |
|---|---|---|---|---|---|---|---|---|
| B1 at the money | 100 | 100 | 1 | 5% | 0 | 20% | 10.450583572186 | 5.573526022257 |
| B2 half a year, 10% rate | 42 | 40 | 0.5 | 10% | 0 | 20% | 4.759422392872 | 0.808599372900 |
| B3 with dividends | 100 | 105 | 0.75 | 4% | 2% | 25% | 7.049872663280 | 10.435459725567 |
| B4 q > r | 100 | 80 | 2 | 3% | 6% | 35% | 23.550338198680 | 10.199457213704 |
| B5 far out of the money | 100 | 130 | 0.25 | 1% | 0 | 15% | 0.000573724286 | 29.675979635956 |
| B6 negative rate | 100 | 100 | 1 | −1% | 0 | 20% | 7.513058243602 | 8.518074952019 |

**How they were obtained.** The closed formula in 50-digit decimal arithmetic with a series for N(x), checked against numerical integration of the discounted payoff over the normal density. The integration does not use the BSM formula. The two agreed to better than 10⁻¹⁴.

**American references** (CRR, average of N = 10,000 and 10,001):

| Contract | Price | European price |
|---|---|---|
| B1 put | 6.0904 | 5.5735 |
| B3 put | 10.6763 | 10.4355 |
| B4 call | 25.6223 | 23.5503 |
| S = K = 50, T = 5/12, r = 10%, q = 0, σ = 40%, put | 4.2842 | 4.0760 |

These come from the same algorithm as the engine, so they are not independent proof. Section 6 compares the engine with a finite-difference solution, which is.

## 3. Test groups

### A. Inputs and conventions (M1)
- Each invalid value (negative, NaN, infinite, zero spot, wrong enum) is rejected with its field name.
- T = 0 returns the payoff; σ = 0 returns the limits of MATHEMATICS section 5, including the interior-time American case worth 25.
- Prices approach those limits as T and σ shrink.

### B. BSM price (M1)
- Reference values within **10⁻¹⁰** absolute. The scratch double-precision error was at most 3.2 × 10⁻¹⁴.
- Agreement with numerical integration within 10⁻¹⁰.
- Homogeneity: scaling S and K by λ scales the price by λ.

### C. Arbitrage and shape (M1)
Over a seeded grid of contracts, including negative rates and yields:
- parity gap ≤ 10⁻¹² × max(S, K);
- prices inside the bounds, with the same slack;
- monotone in S, K, σ, r and q in the directions of MATHEMATICS section 5, and convex in K;
- **no** general test that European prices rise with T, because that is false. Two counterexamples are tested instead: a deep in-the-money put, and a deep in-the-money call with a high dividend yield.

### D. Greeks (M1)
- Central finite differences of the price, within **10⁻⁵** absolute on B1 to B6. Relative step 10⁻⁴ for Delta, absolute 10⁻⁴ for Vega, Theta and Rho, relative 10⁻³ for Gamma. The worst scratch error was 2 × 10⁻⁶.
- Step size matters: on B3, reducing Gamma's relative step from 10⁻⁴ to 10⁻⁶ raised its relative error from 10⁻⁸ to 10⁻⁴, because rounding error grows like ε/h².
- The pricing equation residual is near zero, and `Delta_call − Delta_put = e^(−qT)`.
- Signs, reporting units and the refusal at T = 0 or σ = 0.

### E. Binomial tree (M2)
- **European convergence:** on B1 to B6, `N × |error| ≤ 5` for representative N from 50 to 2,000, odd and even. The scratch maximum was 4.22 (B4, N = 123). The bound applies to these cases only.
- **Order:** the fitted slope of log error against log N on B1, even N only, lies between −1.1 and −0.9.
- **No test that error falls at every step.** It does not.
- **Second implementation:** a plain recursive tree written in the test agrees for N ≤ 25, European and American.
- **Independent algorithm:** `tests/finite_difference.py` solves the pricing equation on a grid with early exercise. It shares no code or method with the tree. Six American contracts agree within 0.5 cents at N = 2,000 and 1 cent at N = 500, including negative rates and yields.
- **Hand calculation:** a two-step American put, with every node written out in the test.
- **American properties:** value ≥ European tree value and ≥ immediate exercise; equal to European for a call with q = 0, r ≥ 0; strictly greater for the B1 put, the B4 call and the B6 call.
- **American symmetry:** `Call(S, K, r, q) = Put(K, S, q, r)`, within 10⁻⁹ for S and K near 100. The scratch difference was below 10⁻¹².
- **Refusals:** an invalid probability, with the minimum N in the message, and overflow.

### F. Monte Carlo (M2)
- **Agreement:** `|estimate − BSM| ≤ 4 SE` for fixed seeds. A correct estimator exceeds this about once in 16,000 draws, and a fixed seed makes the outcome repeatable for given library versions.
- **Drift check:** the discounted mean of S_T matches `S e^(−qT)` within 4 SE. This catches a missing −σ²/2.
- **Coverage:** 2,000 independent 95% intervals with n = 10,000 cover the price between 93% and 97% of the time. The sampling error of the coverage is about 0.5 points; the scratch runs gave 95.3% (plain) and 94.6% (antithetic).
- **Honest standard error:** the spread of 1,000 estimates matches the mean reported SE within 10%, for both methods.
- **Variance reduction:** a ratio above 1.5 on B1. No test claims a gain far out of the money.
- **Reproducibility:** same seed, same result; different seed, different result. No stored random values.
- **Rare payoffs:** S = 100, K = 200 raises the warning and returns no interval.
- **Heavy tails:** at a total volatility of 3 the call warning appears, and coverage really is below 85%.

### G. Implied volatility (M3)
- **Round trip:** σ recovered within 10⁻⁸ where vega ≥ 1.
- Where vega is smaller, test the **repriced value** instead. Any error above 0.1 points must carry a warning.
- The grid covers 5,400 combinations of moneyness, expiry, volatility, rate, yield and type.
- Every status in MATHEMATICS section 8 has a test, including prices exactly on and just outside a bound.
- Prices rounded to the cent recover σ within the reported uncertainty, on 400 random contracts and on three where the slope alone would hide errors above 4 points.
- Brent agrees with a simple bisection written in the test.

### H. Scenarios (M3)
- Zero shock gives zero profit or loss. Long and short positions are exact opposites.
- Attribution terms plus the residual equal the full revaluation.
- With small spot shocks alone, halving the shock cuts the residual by about eight, because the leading omitted term is third order.
- Shocks giving negative volatility or time are rejected.

### J. Market data and smiles (M3)
All tests use synthetic tables and make no network call; the suite blocks sockets, so an accidental request fails. The download function is replaced by a fake that returns those tables or raises an error.
- **Every rejection reason** has a row that triggers it, and the counts add up to the input size.
- Midpoints are exact; the last price is never used; missing volume stays missing.
- **Known smile recovered.** Prices generated from a chosen volatility for each strike, then rounded to a cent, return that smile within the reported price sensitivity.
- The parity forward recovers the forward used to generate the prices.
- AM and PM roots at one expiry stay separate, with different times to expiry.
- SPY results carry the approximation label. SPX requests never return SPY data, or the reverse.
- Network failure, rate limit, empty chain, missing columns and an unknown expiry each give their own error.
- The yfinance adapter refuses to start without the permission statement. There is no live test, so its behaviour against Yahoo is **unverified**.
- The forward resists two bad quotes in eleven, and refuses too few pairs, inconsistent pairs, a badly wrong rate and mixed settlements.
- The synthetic SPY chain has American prices, so the upward bias of the European approximation is measured, not assumed.

### I. API and dashboard (M5)
- API results equal direct engine calls after unit conversion. Limits and error messages are tested.
- No NaN or infinity in any response.
- Scripts contain none of the forbidden mathematical calls and no external URLs.
- A documented manual browser check at three widths, offline, with no console errors.

## 4. Experiments (M4)

| Experiment | Measures | Presentation |
|---|---|---|
| Tree convergence | Signed error against N, odd and even; at, in and out of the money | Log–log error, plus N × error |
| Monte Carlo convergence | Root-mean-square error over 200 independent seeds against n | Log–log, with an n^(−1/2) guide |
| Variance reduction | Plain and antithetic at equal n, by moneyness | Table of ratios |
| Cost and accuracy | Median run time of at least 7 repeats after a warm-up, against error | Table and scatter, with machine and versions |

One Monte Carlo run is a random path, so convergence is judged on root-mean-square error over many seeds. A scratch run on B1 gave:

| n | Plain | Antithetic |
|---|---|---|
| 1,000 | 0.469 | 0.315 |
| 4,000 | 0.224 | 0.151 |
| 16,000 | 0.109 | 0.084 |
| 64,000 | 0.056 | 0.041 |
| 256,000 | 0.029 | 0.020 |

**Fair wording.** For a European option in this model, the closed formula is both faster and more accurate than the tree and Monte Carlo. The numerical methods earn their place when no formula exists, such as American exercise for the tree. The project will not claim more than that.

## 5. What this validation cannot show

- That BSM prices match any market.
- That constant volatility, a continuous dividend yield or frictionless trading are realistic.
- That American prices are exact: no closed formula exists, so confidence comes from convergence, symmetry and limiting cases.
- That results are bit-identical on other machines or library versions.

## 6. Measured results (M1 and M2)

Measured on 2026-12-22 with Python 3.12.16, NumPy 2.5.5 and SciPy 1.18.1 on an Apple silicon laptop. Monte Carlo uses the seed 20261222. M4 will regenerate these tables with one command.

### Prices: 500-step tree and 100,000-path Monte Carlo

| Case | BSM | Tree, N = 500 | Tree error | Monte Carlo, plain ± SE | Antithetic ± SE |
|---|---|---|---|---|---|
| B1 call | 10.450584 | 10.446585 | −0.003998 | 10.3663 ± 0.0463 | 10.4060 ± 0.0326 |
| B1 put | 5.573526 | 5.569528 | −0.003998 | 5.6108 ± 0.0274 | 5.5486 ± 0.0209 |
| B2 call | 4.759422 | 4.759342 | −0.000080 | 4.7298 ± 0.0156 | 4.7485 ± 0.0077 |
| B2 put | 0.808599 | 0.808519 | −0.000080 | 0.8146 ± 0.0058 | 0.8018 ± 0.0051 |
| B3 call | 7.049873 | 7.053959 | +0.004086 | 6.9740 ± 0.0410 | 7.0034 ± 0.0345 |
| B3 put | 10.435460 | 10.439546 | +0.004086 | 10.4899 ± 0.0385 | 10.4117 ± 0.0208 |
| B4 call | 23.550338 | 23.544165 | −0.006173 | 23.3254 ± 0.1214 | 23.4042 ± 0.0960 |
| B4 put | 10.199457 | 10.193284 | −0.006173 | 10.2624 ± 0.0455 | 10.1627 ± 0.0319 |
| B5 call | 0.000574 | 0.000555 | −0.000019 | 0.00047 ± 0.00014 (warned: 23 positive payoffs) | 0.00039 ± 0.00015 |
| B5 put | 29.675980 | 29.675961 | −0.000019 | 29.7201 ± 0.0237 | 29.6785 ± 0.0017 |
| B6 call | 7.513058 | 7.509052 | −0.004007 | 7.4385 ± 0.0403 | 7.4686 ± 0.0326 |
| B6 put | 8.518075 | 8.514068 | −0.004007 | 8.5652 ± 0.0341 | 8.4933 ± 0.0208 |

- BSM differs from the 50-digit reference by at most 5 × 10⁻¹³, which is the rounding of the printed reference.
- Every Monte Carlo price is within 1.9 standard errors. All rows reuse the same draws, so their errors move together: this seed happens to give low spots. It was fixed in the specification before any run and has not been changed.

### Greeks

B1 and B3 raw values. The last row is the largest difference from central finite differences over all six cases, calls and puts.

| | Delta | Gamma | Vega | Theta | Rho |
|---|---|---|---|---|---|
| B1 call | 0.636831 | 0.018762 | 37.524035 | −6.414028 | 53.232482 |
| B1 put | −0.363169 | 0.018762 | 37.524035 | −1.657880 | −41.890461 |
| B3 call | 0.473771 | 0.018131 | 33.996154 | −6.331573 | 30.245417 |
| B3 put | −0.511341 | 0.018131 | 33.996154 | −4.225925 | −46.177169 |
| Largest difference | 2 × 10⁻⁸ | 4 × 10⁻⁸ | 5 × 10⁻⁷ | 1 × 10⁻⁸ | 2 × 10⁻⁶ |

### European tree convergence, B1 call

| N | Error | N × error | | N | Error | N × error |
|---|---|---|---|---|---|---|
| 50 | −0.039892 | −1.99 | | 51 | +0.034435 | +1.76 |
| 100 | −0.019972 | −2.00 | | 101 | +0.017371 | +1.75 |
| 500 | −0.003998 | −2.00 | | 501 | +0.003499 | +1.75 |
| 1,000 | −0.001999 | −2.00 | | 1,001 | +0.001751 | +1.75 |
| 2,000 | −0.001000 | −2.00 | | 2,001 | +0.000876 | +1.75 |

The fitted order over N = 50 to 1,600 is −0.999 for even N and −1.001 for odd N. The largest `N × |error|` over all six cases at the tested N is 4.22 (B4, N = 123).

### American prices against an independent method

| Contract | European | Tree, N = 500 | Tree, N = 2,000 | Finite differences |
|---|---|---|---|---|
| B1 put | 5.5735 | 6.0888 | 6.0900 | 6.0893 |
| B3 put | 10.4355 | 10.6804 | 10.6758 | 10.6753 |
| B4 call | 23.5503 | 25.6200 | 25.6220 | 25.6200 |
| B6 call, r = −1%, no dividend | 7.5131 | 7.5657 | 7.5678 | 7.5679 |
| Put, K = 110, T = 2, r = −2%, q = −5%, σ = 25% | 17.8499 | 18.2270 | 18.2294 | 18.2285 |
| Put, S = K = 50, T = 5/12, r = 10%, σ = 40% | 4.0760 | 4.2830 | 4.2839 | 4.2836 |

The finite-difference values carry their own grid error of up to about 0.2 cents.

### Monte Carlo uncertainty, B1 call

| Paths | RMS error, plain | RMS error, antithetic |
|---|---|---|
| 1,000 | 0.453 | 0.338 |
| 4,000 | 0.237 | 0.149 |
| 16,000 | 0.116 | 0.081 |
| 64,000 | 0.059 | 0.042 |
| 100,000 | 0.046 | 0.035 |

Each figure uses 200 seeds, so it carries about 5% sampling error. Coverage of nominal 95% intervals over 2,000 seeds at 10,000 paths: 94.8% plain, 94.3% antithetic (sampling error about 0.5 points).

Variance ratio at equal payoff evaluations, call with S = 100, T = 1, r = 5%, σ = 20%:

| Strike | 60 | 80 | 100 | 120 | 150 |
|---|---|---|---|---|---|
| Plain / antithetic | 24.1 | 8.7 | 2.0 | 1.2 | 1.0 |

### Run time

Median of 15 repeats after a warm-up, with nothing else running from this project.

| Calculation | Time |
|---|---|
| BSM price | 0.0015 ms |
| Tree, 500 steps, European / American | 0.78 / 1.00 ms |
| Monte Carlo, 100,000 paths, plain / antithetic | 1.11 / 0.90 ms |

For this contract the 500-step tree takes about as long as 100,000 paths and is roughly ten times more accurate. The formula is faster and more accurate than both.

### Do the tests detect mistakes?

36 deliberate bugs were introduced one at a time in a scratch copy: a wrong sign, a dropped dividend yield, no exercise check at the root, a standard error that ignores pairing, and similar. The tests caught all 36. This is evidence that the tests are sensitive, not proof that no bug remains.
