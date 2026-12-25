# Architecture

```
Browser (React, canvas charts)  --/api, /ws-->  FastAPI  -->  screens  -->  analytics (pure functions)
Excel, Python  -----/sheet------------------->           -->  providers --> http.fetch --> public sources
                                                         -->  SQLite (one file in data/)
```

- **One process, one file database.** The brief suggested PostgreSQL, TimescaleDB and Redis. They were left out on purpose: they would make a single-user local program harder to start and add nothing at this data size. SQL sits behind small helpers in `core.py`, so a move is possible.
- **Screens are documents.** A function returns typed blocks (table, figure list, form, chart, heat grid, text) and its own CSS grid. The client only draws them. That gives each function its own layout, and gives every screen Excel export, keyboard navigation and source labels for free.
- **Provenance travels with data.** Providers return `(data, Prov)`. The strip under each window is built from it.
- **One door to the network.** `providers/http.py` handles throttling, daily quotas, caching, retry with back-off, a circuit breaker, and falling back to an aged copy marked STALE.
- **Commands.** `commands.py` resolves security, asset class and function, then tries plain-language patterns. No language model is needed.
- **Background worker.** Every 30 seconds it checks alerts and working paper orders; every 12 hours it backs up the database and keeps seven copies.
- **Workspace.** Windows, splits, text size and history are saved on the server per user. Linked windows follow one security, also across detached browser windows.
