# Security

## What this project promises
It is built to run **on your own computer, for you alone**:
- Models run locally through Ollama. Documents, questions and answers are not sent to any third party. (`scripts/verify_local_only.py`
  checks this by sampling the app's network connections during a real order; it saw only `127.0.0.1` traffic to Ollama, Postgres and Redis.)
- The API, web app, Postgres and Redis listen on `127.0.0.1` only. One owner password (scrypt hash), a signed `HttpOnly` session cookie,
  CSRF protection, and a lockout after repeated wrong passwords.
- Cloud tracing (Langfuse) is off, and stays off unless you set `ALLOW_CLOUD_TRACING=1` yourself.

## What it does not promise
- **Do not expose it to the internet** (no port forwarding, no public tunnel, no hosting). It has one user, no rate limiting beyond the login lockout,
  no TLS, and was not designed or reviewed for hostile networks. If you must reach it remotely, use a private VPN you control.
- Uploaded files and the database are stored **unencrypted** on your disk. Use full-disk encryption.
- The models can be wrong. Treat answers as a cited first read, never as advice. A prompt injection hidden in an uploaded document could
  steer a model's wording; the code-level checks limit what an answer may claim, but they are not a security boundary.
- If you point `OLLAMA_BASE_URL` at another machine, "everything stays local" is no longer true.

## Reporting a vulnerability
Please report privately, not in a public issue: use the repository's **"Report a vulnerability"** button (GitHub private vulnerability reporting)
under the Security tab. Include what you found, how to reproduce it, and the version (git commit). You will get a reply as soon as a maintainer can
manage; this is a volunteer project, so please allow time. Do not include real personal documents in a report.
