# 2. Cookie sessions issued by FastAPI behind a same-origin proxy

Status: accepted (Phase 1)

## Decision
FastAPI issues an opaque random session token in an httpOnly, SameSite=Lax cookie (Secure in
production) and stores only its SHA-256 hash. Next.js rewrites `/api/*` to FastAPI, so the
cookie is first-party and no CORS is needed. Server components resolve the user by forwarding
the cookie to `/auth/me`. Mutating requests must carry `X-Requested-With` and, when present,
an allowed `Origin`. Logins are rate-limited per IP + email. Passwords use argon2.

Not JWTs (no revocation, token in JS) and not NextAuth (a second auth system to keep in sync).

## Consequences
- Logout and revocation are immediate (`revoked_at`).
- The browser never holds a credential readable by JavaScript.
- The rate limiter is in-process; it moves to Redis with the Phase 2 workers.
