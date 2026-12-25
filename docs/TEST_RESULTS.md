# Test results

Run on 2026-12-25, Linux x86-64, Python 3.13, 4 CPUs.

| Suite | Result |
|---|---|
| `pytest tests` | 177 passed |
| `node e2e/run.cjs` | 20 of 20 passed |
| TypeScript check and build | Clean; script 87 kB compressed |
| `npm audit`, `pip-audit` | No known vulnerabilities |
| `start.sh` from a fresh clone | Answering 14 s after launch |
| Docker | Image built and ran read-only, unprivileged, without capabilities. The build here needed this sandbox's proxy certificate added to a temporary copy of the Dockerfile |
| macOS, Safari | Started with `start.sh` by the user on a MacBook Air with version 0.1.0; live Binance quote shown. No automated run |
| `start.bat`, GitHub Actions | **Not run**: no such machine here |

## What the tests check
- **Against published or independent results**: bonds, day counts, swaps, CDS and options against QuantLib; a textbook option example; higher Greeks by finite difference; Gordon growth and residual income identities; closed-form portfolio weights.
- **Recomputed from raw series another way**: correlation, beta, seasonality, realised volatility, currency ranking, GDP shares.
- **Backtest honesty**: truncating the data never changes an earlier signal, for all eight strategies; costs always reduce results; the holdout stays locked.
- **Failure**: outage, stale copy, rate limit, spent quota, missing key, malformed input, hostile feed, code typed into the screener.
- **Security**: see `SECURITY.md`.

## Live fundamentals check
`python ../scripts/check_fundamentals.py` from `backend/`. 25 large US companies.
- 149 of 150 latest-year fields agree within 0.5% with a second compilation. That compilation also starts from SEC filings, so this tests our reading of them, not the filings. The exception is Oracle net income, where the other source includes minority interests.
- Of 375 fiscal years, quarterly revenue adds up to the annual figure within 0.5% in 355. The rest are mostly years restated later for a spin-off or an accounting change, GE above all.
- Assets equal liabilities plus shareholders' equity within 2% in 250 of 283 years. The gaps are mainly minority interests, which are not shown as a line.
- Treasury's 10-year yield equals FRED's on all 244 shared days.

This check found and fixed five faults: a crash on a mis-dated Nvidia entry, missing Exxon history after its reorganisation, part-revenue read as total revenue, a full-year figure filed as a quarter by Oracle, and wrong tickers guessed from filer names.

## Speed
`python scripts/measure.py` against a running server. "First" includes any download.

Linux x86_64, Python 3.13.18, 4 CPUs

| Operation | First, ms | Median, ms | Worst after first, ms | Runs |
|---|---:|---:|---:|---:|
| Autocomplete | 24 | 3.0 | 5.2 | 40 |
| Parse a command | 2 | 1.1 | 2.0 | 40 |
| Price chart, 2 years daily | 815 | 3.4 | 274.4 | 20 |
| Screen 503 companies | 11 | 4.6 | 6.3 | 20 |
| Bond calculator | 265 | 3.0 | 499.7 | 10 |
| Option model, all Greeks | 434 | 92.5 | 129.5 | 10 |
| Correlation, 7 securities | 823 | 55.0 | 131.6 | 8 |
| Peer comparison | 3 | 1.9 | 2.2 | 10 |
| Backtest, 6 years daily, 100 null tests | 416 | 148.6 | 149.2 | 4 |

Server memory after this run: about 320 MB.
