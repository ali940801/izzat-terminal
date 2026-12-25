# Troubleshooting

| You see | Do this |
|---|---|
| "Not connected" | The server is not running. Start it again; the page reconnects itself |
| "unreachable" or "blocked or refused by network" | A firewall or VPN blocks that site. `DATA` shows which |
| SEC pages fail with 403 | In `SET`, enter your name and email as `IZZAT_SEC_USER_AGENT` |
| "exchange-licensed: no official source serves them without a key" | Add a free Alpaca or Twelve Data key in `SET` |
| Port 8400 is in use | Set `IZZAT_PORT` in `.env` |
| "Host not allowed" | Open it as `127.0.0.1` or `localhost`. For another address see `DEPLOYMENT.md` |
| Excel `#VALUE!` | `WEBSERVICE` exists only in Excel for Windows. Check that the address opens in a browser |
| Keys stopped working after copying `data/` | Copy `master.key` too, or type the keys again |
| Forgotten password | There is no recovery. With the server stopped, delete the rows in the `users` and `sessions` tables of `data/izzat.db` to turn sign-in off |
| Start again | Stop the server and rename the `data` folder |
