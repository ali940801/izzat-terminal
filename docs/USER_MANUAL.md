# User manual

## Commands
Security, then function: `AAPL US EQUITY FA`. Short forms work: `BTC GP`, `gp btc`. A function alone uses the window's current security. A security alone opens its description. Plain requests such as `find companies with high roe` also work. A word that is both a ticker and a function, such as `W`, opens the function; type `W US EQUITY` for the share.

## Reading a screen
The strip at the bottom names each source, its date and its status. An amber SIMULATED block means example numbers are in use until you type your own. "STALE COPY" means the source is down and you see the last good copy.

## Common jobs
| Job | Steps |
|---|---|
| Research a company | `AAPL DES`, `FA`, `GF`, `RV`, `FIL`, `DCF` |
| Screen | `EQS`, then e.g. `roe > 0.2 AND net_margin > 15% AND sector = 'Energy'` |
| Price a bond | `YAS`, choose PRICE or YIELD, type values, Enter |
| Price an option or a strategy | `BTC OVME`; `BTC OSA` with legs like `+1 C 49000 45; -1 C 54000 45` |
| Build a portfolio | `PRTU` to create it and enter or import trades; `PORT`, `MARS`, `OPTM` |
| Test a strategy | `BTC LAB` |
| Paper trade | `TRD` |
| Set an alert | `ALRT` |
| Use your own prices | `IMP`, paste CSV: date,open,high,low,close,volume |
| Publish a note | `RPT` |

## The strategy laboratory
Signals use closed bars and fill at the next open, after commission, slippage and spread. Data is split into training (to 2023), validation (2024 and 2025) and a locked holdout (after). Opening the holdout is written to the audit log, because looking twice spoils it. Shuffled signals show what luck alone produces. Defaults follow your brief: $25,000, 0.5% risk a trade, Sharpe above 1, more than 300 trades, 100 null tests. It tests one security at a time, so the three-position limit is not modelled.

## Paper trading
Fills are simulated. If the last price is old, a market order waits rather than filling on a stale price, unless you tick the box to allow it. The kill switch cancels everything and blocks new orders.

## Several people
Creating the first user in `SET` turns sign-in on and gives that user the existing data.
