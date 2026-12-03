# Security policy

## Reporting a vulnerability
Please do not open a public issue for a security problem. Use GitHub private vulnerability reporting: on [the repository](https://github.com/kunalmalvi/isomorph), open the **Security** tab and choose **Report a vulnerability** (a private security advisory). Include the affected version or commit, steps to reproduce and the impact you see. This is a single maintainer project, so response times are best effort.

## Supported versions
Only the latest commit on `main` is maintained.

## Security properties
These are the properties implemented in the code, described in [docs/deployment.md](docs/deployment.md) and `backend/core/security.py`. Several have only been tested locally (see [docs/verification-status.md](docs/verification-status.md)).
- The bundled server binds to localhost by default. Without `ISOMORPH_TOKEN` it answers only requests addressed to localhost and rejects cross-origin and non-JSON writes.
- Binding a non-loopback address requires `ISOMORPH_TOKEN`; the server refuses to start without it. It speaks plain HTTP, so put a TLS proxy in front for anything beyond localhost.
- The bundled UI is served with a strict Content-Security-Policy (`default-src 'self'`) and keeps the token in `sessionStorage`.
- Uploads are checked for size, extension and file signature, and paths are stripped.
- AI provider keys are read from the environment only and are never returned by the API. Remote providers are optional and used only for perception; problem text is sent as data, not instructions, and replies must pass a strict schema. This reduces prompt injection risk and does not remove it.
- The FastAPI stack uses scrypt password hashing and signed tokens, and requires an explicit `ISOMORPH_SECRET_KEY` of at least 32 characters in production. That stack has never been run by the author.

## Known limits
Single user local mode, in-memory rate limiter, the Next.js frontend keeps its access token in `localStorage`. See the status section of the [README](README.md).
