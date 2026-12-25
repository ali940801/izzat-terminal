# Data sources

| Source | Used for | Key | Delay | Checked against the live source? |
|---|---|---|---|---|
| Binance public archive (Amazon S3) | Crypto bars, futures curve | no | Next day | Yes |
| Binance market-data API | Live crypto | no | Live | Yes, on the user's Mac; blocked where this was built |
| datahub datasets (GitHub) | FX (Fed H.10), oil, gas, gold, VIX, S&P 500 monthly, GDP, CPI, company list, last-year fundamentals from SEC XBRL | no | Days to a year; shown on screen | Yes |
| SEC EDGAR | Filings, statements, Forms 3/4, 13F | no | Minutes | Yes, on 25 large companies |
| SEC full-text search | Who names whom as customer or supplier (`SPLC`) | no | Annual reports | Yes |
| TradingView widgets | US share charts and stories, display only | no | About 15 minutes | Yes: NASDAQ, NYSE and one ETF |
| FRED | Economic series, rates | no for series; yes for calendar | By release | Series: yes. Calendar: no key |
| US Treasury | Par yield curve | no | Daily | Yes, equal to FRED on 244 days |
| Official feeds: Fed, SEC, ECB, Bank of England, FDA, BLS, BEA | Headlines | no | Minutes | No: blocked where this was built |
| Deribit | BTC and ETH option chains | no | Live | No: blocked where this was built |
| Alpaca, Twelve Data, Alpha Vantage | Share prices | free key | Plan-dependent, labelled | No: no key |
| Finnhub | Recommendations, surprises | free key | Plan-dependent | No: no key |
| Your CSV files | Anything | no | Labelled USER | Yes |

If the first source for a price fails, the next is tried and the label changes with it. `DATA` shows every provider's state, errors and quota.

Published limits respected: SEC asks for at most 10 requests a second and a declared user agent; this program uses 8. Quotas coded for Alpha Vantage (25 a day), Finnhub (60 a minute) and Twelve Data (800 a day) came from third-party articles, not vendor pages. Confirm them when you sign up.
