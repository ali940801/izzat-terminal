# Data entitlements and licensing

| Source | Terms as understood | How the program complies |
|---|---|---|
| SEC EDGAR, US Treasury, BLS, BEA, Fed, FDA | US government works | Source named on screen; SEC request rate kept below its limit |
| TradingView widgets | Free embed; attribution stays; data cannot be exported | Shown unmodified in a sandboxed frame with the attribution link. Nothing is read out of it. The browser sends the ticker to TradingView |
| FRED | Terms prohibit storing or caching; some series belong to third parties | Memory only, never written to disk. Export and publication of third-party series is your responsibility |
| datahub datasets | Open data, mostly PDDL | Source and date shown |
| Binance, Deribit | Exchange API terms | Personal use; no redistribution |
| Alpaca, Twelve Data, Alpha Vantage, Finnhub | Free tiers are generally for personal use | Your key, your agreement. Read each vendor's terms |
| ECB, Bank of England feeds | Reuse with attribution | Headline and link only |

This is an engineer's reading, not legal advice.

## Not available legally for free
Consolidated live US equity quotes, exchange futures, index constituents and weights, dealer bond quotes, credit ratings, analyst consensus, supply-chain data, broker research, private messaging networks. Functions that need them say so and show nothing in their place.

Form 13F holdings are filed up to 45 days after quarter end. Screens show the report date and never present them as current trading.
