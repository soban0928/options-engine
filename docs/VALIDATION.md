# Validation plan

**Status:** all groups and experiments are implemented and pass. Section 6 says where the results are. Figures described as "scratch" come from prototype calculations used to choose tolerances.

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

These come from the same algorithm as the engine, so they are not independent proof. The validation report compares the engine with a finite-difference solution, which is.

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
- **Refusals:** an invalid probability, with the minimum N in the message, overflow, and a time step too small to represent.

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

**API** (`tests/test_api.py`)
- Prices, errors, intervals, Greeks, scenarios and smiles equal direct engine calls after unit conversion.
- Undefined values are `null` with a reason; engine warnings arrive word for word.
- NaN, infinity, text, `null` and out-of-range values are refused by field name. Published limits are the enforced ones.
- Malformed, oversized and badly formed CSV uploads are refused without a file path. Uploads create no file.
- The engine does not import the API, and no API code refers to the yfinance adapter.
- Scripts contain no exponentials, logarithms, roots, powers or outside addresses.

**Dashboard** (`tests/test_browser.py`, real Chrome against a local server)
- All seven views load at 1440, 1024, 768 and 390 px. The test fails on a console message, a failed or outside request, a blank chart, a page wider than the screen, cut-off text, or a stray `null` or `NaN`.
- Displayed prices, errors, Greeks, volatilities and profit or loss match the API reply.
- European methods are switched off for American options. Invalid inputs are marked and not sent.
- Warnings, undefined Greeks, a refused tree, a stopped server, and good and bad CSV files are each shown correctly.

- Reference lines are drawn at the exact value. The chart library rounds them to two decimals by default, which once put a benchmark of 0.0286 at 0.03.

Overlapping labels are not detected automatically. The [screenshots](screenshots/) were inspected by eye.

## 4. Experiments (M4)

| Experiment | Measures | Presentation |
|---|---|---|
| Tree convergence | Signed error against N, odd and even; at, in and out of the money | Log–log error, plus N × error |
| Monte Carlo convergence | Root-mean-square error over 200 independent seeds against n | Log–log, with an n^(−1/2) guide |
| Variance reduction | Plain and antithetic at equal n, by moneyness | Table of ratios |
| Cost and accuracy | Median run time of 25 repeats after a warm-up, against error | Table and scatter, with machine and versions |

One Monte Carlo run is a random path, so convergence is judged on root-mean-square error over many seeds.

The report also covers reference prices, Greeks, 500-step and 100,000-path results, interval coverage, American prices, implied volatility, smiles, quote filtering and scenarios.

**Fair wording.** For a European option in this model, the closed formula is both faster and more accurate than the tree and Monte Carlo. The numerical methods earn their place when no formula exists, such as American exercise for the tree. The project will not claim more than that.

## 5. What this validation cannot show

- That BSM prices match any market.
- That constant volatility, a continuous dividend yield or frictionless trading are realistic.
- That American prices are exact: no closed formula exists, so confidence comes from convergence, symmetry and limiting cases.
- That results are bit-identical on other machines or library versions.

## 6. Measured results

The results are generated, not copied by hand. This command takes about ten seconds and exits with an error if any check fails:

```bash
uv run optengine validate
```

It writes [validation/REPORT.md](validation/REPORT.md) for reading and `validation/report.json` for the dashboard. The report begins with the unfavourable findings.

- **Same seeds.** The M1 and M2 benchmark results are unchanged. On the same library versions a rerun gives the same numbers, apart from run times.
- **Two kinds of check.** Tests confirm that the code is correct. The report shows how accurate and how costly each method is, with sample sizes too large for every test run. The tests run the whole report with smaller samples and never check run times.
- **Denser tree check.** Over the step counts used in the tests, the largest `N × |error|` is 4.22 (B4, N = 123). The report's smaller set of step counts shows 3.14.

### Do the checks detect mistakes?

Deliberate bugs are introduced one at a time in a scratch copy: a wrong sign, a dropped dividend yield, a standard error that ignores pairing, and similar.

- **Tests:** 74 of 75 bugs so far were caught, one of them only after a missing test was added. The other did not change any result, because the check it removed was redundant; that check has been deleted from the code.
- **Report:** all nine bugs tried made the report fail. Two of them passed at first, which led to two stricter checks. One of those then exposed a real fault in the implied-volatility warning (MATHEMATICS section 8), now fixed.
- **API and dashboard:** 26 of 29 bugs were caught at first. Two misses were real gaps, now covered by tests. The third changes nothing, because the web framework also turns infinity into `null`.

This is evidence that the checks are sensitive, not proof that no bug remains.
