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
