# IZZAT TERMINAL

A keyboard-first financial workstation that runs on your own computer. Type a security, a function, or both, and press Enter: `AAPL US EQUITY RV`, `BTC GP`, `YAS`. Free public data works at once; optional keys unlock more.

It is an original program with its own name, layouts and wording. It is not affiliated with Bloomberg L.P. and contains none of its code, data or fonts.

![Four windows at once](docs/images/desk.png)

## Start

You need Python 3.11 or newer and Node.js 20 or newer (Node is used once, to build the interface).

macOS or Linux:

```bash
./start.sh
```

Windows: double-click `start.bat`. With Docker:

```bash
docker compose up --build
```

Then open <http://127.0.0.1:8400>. Type `HELP`, or `MENU` for every function.

## What works without any key
US share charts (TradingView, about 15 minutes delayed), supplier and customer maps, market headlines. Crypto prices and backtests, FX, oil, gas and gold, S&P 500 company fundamentals and screening, SEC filings, Treasury curves, bond, swap, CDS and option calculators, portfolio and risk, paper trading, alerts, notes, reports, Excel export.

## What needs something from you
| To get | Do this |
|---|---|
| US share prices | Free Alpaca or Twelve Data key, in `SET` |
| Economic release calendar | Free FRED key, in `SET` |
| Analyst recommendations, earnings surprises | Free Finnhub key, in `SET` |
| Smoother SEC access | Your name and email as the SEC user agent, in `SET` |

Read [known limitations](docs/KNOWN_LIMITATIONS.md) before relying on it. [User manual](docs/USER_MANUAL.md) | [Shortcuts](docs/KEYBOARD_SHORTCUTS.md) | [Status](docs/DEVELOPMENT_STATUS.md) | [Function registry](docs/FUNCTION_REGISTRY.md) | [Troubleshooting](docs/TROUBLESHOOTING.md)

Research software, not investment advice. It cannot place real orders.
