# 23. Public demo: guests, closed sign-up, daily limits

Date: 2026-12-30 · Status: accepted

**Context.** The app is going online as a portfolio demo on a budget of about $10 a month for
hosting and LLM use together (hosting: Vercel for the frontend, Cloud Run for the API, Supabase
PostgreSQL). Visitors should be able to try the agent and the surrogate without asking for an
account; OpenFOAM runs (minutes on several cores each) only for accounts the owner creates. Until
now anyone could register, any account could queue solver runs (from the button and through the
agent's automatic checks), file upload needed no sign-in and every uploaded file was public under
`/uploads`, and nothing limited sign-in attempts. Studies and cases were already owner-scoped.

**Options.**
Guest identity: (a) no accounts, a cookie or browser fingerprint per visitor; (b) an anonymous
account per guest session, a normal JWT, limits counted per account and per network address;
(c) Supabase Auth's anonymous sign-in.
Limit storage: (a) in memory; (b) a `usage_events` table.

**Decision.** (b) and (b). "Try as guest" (`POST /api/auth/guest`) creates a `role="guest"` user
with an unusable password and returns a token valid for `GUEST_RETENTION_DAYS` (7); expired guest
accounts are deleted with their studies and field files when the next guest starts. Every chat
turn, new prediction, solver run and guest start is a `usage_events` row; limits are counted from
it per UTC day (solver runs also per month): 10 messages per guest, 20 per network address,
300 for all guests together, 40 new predictions per guest, 5 guest starts per address; accounts
get 100 messages and 3 solver runs a day, one at a time; 60 solver runs a month in total. Admins
are exempt from the per-user limits. Sign-up is off unless `SIGNUP_OPEN=true`; accounts come from
the admin Users page or `scripts/create_user.py`. A Cloudflare Turnstile check guards the guest
start when `TURNSTILE_SECRET_KEY` is set. Uploads need a non-guest account, get a full random
name, and only images are served back. Five failed sign-ins per address and account name within
15 minutes block that pair for the rest of the window.

**Why.** A guest account reuses every existing owner check, so guests can't see each other's
studies or anyone else's without new isolation code. A browser token alone is reset by a private
window and an address alone is shared by an office, so neither identifies a person; the pool for
all guests is the limit that protects the budget, and the per-guest and per-address limits keep
it fair. A table survives restarts and holds across instances, and the same rows carry the cost
estimates for cost tracking. Addresses are stored only as an HMAC keyed by the server secret and
salted with the date, so a stored value can't be reversed or linked across days. Supabase Auth
would tie the app to one vendor and replace auth code that already works. The sign-in failure
counter stays in memory because the demo runs one API instance; it moves to the table if that
changes.
