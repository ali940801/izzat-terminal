# Security

- Listens on 127.0.0.1. Requests with an unknown Host are refused, which blocks DNS rebinding; cross-site changes and non-JSON bodies are refused.
- With accounts on: passwords are stored with scrypt, sessions are hashed and use HttpOnly SameSite cookies, sign-in is limited to 10 tries a minute, and only the first user can change keys or add users.
- Until you create an account, anyone using this computer can open the terminal.
- Keys entered in `SET` are encrypted. The key to that store, `data/master.key`, is on the same disk: this protects a copied database, not a stolen computer.
- Secrets are never sent to the browser, logged, or written to git. `.env` and `data/` are ignored by git.
- News, filings and reports are untrusted: escaped on display, XML entities refused, http links only, strict content security policy.
- The screener's expressions are parsed against a whitelist and never evaluated as Python. SQL is parameterised. Excel cells cannot start a formula.
- Orders, settings and holdout openings go into a hash-chained log. `AUD` verifies it.
- No code path can reach a broker.

Tested: host and origin checks, path traversal, injection in the screener and SQL, script in reports, secret storage, sign-in, separation between users, log tampering. **Not done**: an independent review or penetration test.
