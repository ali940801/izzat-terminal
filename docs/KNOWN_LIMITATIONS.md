# Known limitations

**Data**
- No US share prices until you add a free key. There is no consolidated real-time feed at any free tier.
- The equity screener covers S&P 500 companies and their last fiscal year only.
- Statements cover US XBRL filers since about 2009. Unusual tags can be missed: gross profit, operating income or capital spending are blank for some banks, utilities and conglomerates. Fourth-quarter EPS is blank by design.
- FX is a daily noon rate and can lag by a week. Index levels are few, and the free S&P 500 history is monthly.
- 13F data is up to 45 days old when filed and leaves out short positions.
- Live Binance, Deribit, Fed, ECB, Bank of England, FDA, BLS and BEA connections, and all keyed providers, have code and test fixtures but **have not been run against the real service**.

**Analytics**
- The backtester tests one security at a time. The three-position limit in your brief is not modelled. Results on one security chosen today carry selection bias. Fills are simulated.
- 1-minute and 5-minute US share backtests need a price key. Early-close days are not handled.
- The callable-bond, CDS and swap models use one curve and simple assumptions. Expect differences from a dealer's numbers.
- Merger arithmetic has only been tested for running, not against a worked example.
- Historical curve and revision data (vintages) are not used, so macro studies can look ahead.
- Catalyst directions are keyword and filing-item rules. Their accuracy is unknown.

**Not built**
Fund and ETF analytics, commitments of traders, sum-of-the-parts and precedent deals, linked three-statement model, saved valuation models, email or phone notifications, hosted notebooks, transcripts, live Google Sheets link, broker connections, signed desktop package, free-floating windows.

**Not reproducible**
Bloomberg's messaging network, dealer quotes, proprietary indices, ratings, estimates and research.
