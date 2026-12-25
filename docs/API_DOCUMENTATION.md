# API

Base address `http://127.0.0.1:8400`. POST bodies must be JSON. Errors are `{"error": "..."}` with a 4xx code.

| Route | Purpose |
|---|---|
| `GET /api/health` | Liveness and version |
| `GET /api/me` | User, workspace, function list |
| `POST /api/login`, `/api/logout` | Session cookie, only when accounts exist |
| `POST /api/command` `{text, sec}` | Parse a command to `{fn, sec, params}` |
| `GET /api/suggest?q=` | Autocomplete |
| `POST /api/screen` `{fn, sec, params}` | Any function's document: `grid`, `blocks`, `sources`, `warnings`, or `unavailable` |
| `GET /api/bars?sec=&iv=1d&days=730` | OHLCV bars with source |
| `POST /api/action/{name}` | Changes: trades, orders, alerts, notes, settings |
| `POST /api/export` `{fn, sec, params}` | The screen as .xlsx, with a Sources sheet |
| `GET /api/report/{id}` | A published report as HTML |
| `WS /ws` | Send `{"secs": [...]}`; receive `quote` and `alert` messages |

## Spreadsheet functions
`/sheet/IZZAT_PRICE?sec=`, `/sheet/IZZAT_HISTORY?sec=&from=`, `/sheet/IZZAT_FUNDAMENTAL?sec=&field=`, `/sheet/IZZAT_ECONOMIC?series=`, `/sheet/IZZAT_PORTFOLIO?pf=`. A single value is plain text, a table is CSV. `IZZAT_PRICE` with `&meta=1` adds source, status and time. With accounts on, add `&key=` from `SHT`.

```
=VALUE(WEBSERVICE("http://127.0.0.1:8400/sheet/IZZAT_PRICE?sec=BTCUSDT%20CRYPTO"))
```

Python: `from izzat_client import Izzat` in `scripts/`.
