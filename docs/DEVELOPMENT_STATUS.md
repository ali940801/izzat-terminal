# Development status

Version 0.1.0, checkpoint of 2026-12-25. Everything described here is committed and the tests pass.

| Measure | Value | How it is measured |
|---|---|---|
| Functional parity | 51.6% of 91 known industry functions | Weighted score in `FEATURE_PARITY.md`; not a share of the whole Bloomberg product |
| Functions on the menu | 85 | Rows in `registry.py` |
| Visual checklist | 6 of 7 traits | `VISUAL_FIDELITY.md` |
| Data coverage | 5 of 13 providers checked against the live service | `DATA_SOURCES.md` |
| Calculation accuracy | 149 of 150 fundamentals fields within 0.5% of a second compilation; bonds, swaps, CDS and options match QuantLib | `TEST_RESULTS.md` |
| Tests | 159 automated, 18 browser workflows, all passing | `TEST_RESULTS.md`. Line coverage was not measured |
| Reliability | Outage, rate limit, stale copy, restart and reconnect tested | No long soak test has been run |
| Performance | `TEST_RESULTS.md` | One user, one machine |

| Phase | State |
|---|---|
| 1 Research, registry | Done; keep extending |
| 2 Shell, commands, windows | Done |
| 3 Equity research, valuation, screening | Done for S&P 500 screening and US filers. No share prices without a key |
| 4 Charting, news | Charts done. Seven official feeds and the 8-K stream; no transcripts or social media |
| 5 Macro, fixed income | Done without licensed bond reference data |
| 6 Options, futures, FX | Models done. Live chains for BTC and ETH only, not checked live |
| 7 Portfolio, risk, quantitative laboratory | Done, one security per backtest |
| 8 Catalyst scanner, assistant, alerts, reports | Rule-based scanner, hit rate not measured. Optional local model not tested against a running Ollama |
| 9 Paper trading, Excel, messaging | Done. Messages stay on this server |
| 10 Quality, deployment | Tests, Docker and scripts done. No signed desktop package |
| 11 Continuous parity | `NEXT_STEPS.md` |
