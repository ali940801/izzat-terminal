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

## Supply map (SPLC)
- It reads sentences by rule. In three blind rounds on 15 companies not used to write the rules (Home Depot, Intel, Nike, RTX, GM, Cisco; AbbVie, Netflix, Honeywell; Target, Merck, GE, Lowe's, Starbucks, Dell), one reader judged 66 of 84 lines right, 79%. Rules were tightened after each round, and that final version has not had a new blind round. Retail and industrial companies did best; drug companies and licensing deals did worst.
- It finds only what a US annual report states. Private companies, most foreign ones and unnamed customers are missing, and a company with few lines may still have many partners.
- At most 36 other companies' reports are read per map. It is kept for 7 days. The first map takes 5 to 35 seconds.
- A share is the seller's own figure; a few are for one segment.

## TradingView widgets
- The terminal cannot read their prices, so alerts, studies, comparison, backtests and Excel for US shares still need a free key.
- Company stories are only the larger ones, often one per quarter; some shares and funds have none.
- GDELT, a free news index, was tried for company headlines and refused most requests here (HTTP 429), so it was left out.
