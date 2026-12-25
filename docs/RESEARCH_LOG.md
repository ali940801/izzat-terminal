# Research log

Function names and purposes came from public guides found by web search in December 2026. No proprietary documentation was used.

| Topic | Source |
|---|---|
| HRA is Historical Regression. The brief called it "historical return analysis" | Xavier University guide |
| CORR, BETA, SRCH, CRPR | University of Delaware (Lerner), University of Texas at Dallas, Xavier University |
| DES, WEI, ECO, ANR, CF, CN, PORT, ERN, N | Library guides of HKUST, San Diego, New York Public Library, McGill, Michigan (Kresge) |
| SEC limits and user agent | sec.gov/os/accessing-edgar-data, sec.gov/developer |
| FRED terms: key needed for the API, no storing or caching | fred.stlouisfed.org/docs/api/terms_of_use.html |

**Not confirmed by a source found**: FA, GP, YAS, OMON, WIRP, EQS, SWPM, FWCV, OVME, OVDV, BTMM, ECFC, WEC, FXFM, and CDSW with low confidence. They follow the brief and general knowledge. Free-tier quotas for Alpha Vantage, Finnhub and Twelve Data came from third-party articles.

**Decisions**: SQLite instead of PostgreSQL and Redis; canvas charts instead of a library; no language model needed for commands; Exxon's history joined across its 2026 change of SEC number.

**Added for 0.2.0**
- Supply-chain function reference: [Emory library guide](https://prod.libraries.emory.edu/sites/default/files/migrated-documents/db-pages/bloomberg-splc.pdf), [Harvard Business School library](https://www.library.hbs.edu/services/help-center/supply-chain-relationships). Used for what the function answers, not for its layout.
- TradingView widgets: [data questions](https://www.tradingview.com/widget-docs/faq/data.md) (stock data is delayed; no export; no API), [general questions](https://www.tradingview.com/widget-docs/faq/general.md) (attribution).
- SEC full-text search: [third-party write-up](https://dev.to/orthogonalinfo/reverse-engineering-sec-edgars-full-text-search-api-one-undocumented-get-request-4ie6). The address is not officially documented, so it may change.
- GDELT: [DOC 2.0 API](https://blog.gdeltproject.org/gdelt-doc-2-0-api-debuts/). Not used.
