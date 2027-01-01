# 30. Resume a guest session in the same browser

Date: 2027-01-01 · Status: accepted

**Context.** Each "Try as guest" creates a new guest account (decision 0023), and logging out
deleted its token from the browser. So a guest who logged out and chose "Try as guest" again got
a new, empty account: the earlier studies were still on the server but unreachable, and the
10-message daily limit, counted per account, started again at 10/10. Only the per-network limits
(20 guest messages and 5 guest starts a day) still held.

**Options.** (1) Keep the guest's token in the browser through logout and resume that guest.
(2) Count guest messages per network only: it would block unrelated guests on a shared network
(an office, a university). (3) An HttpOnly cookie set by the API: the frontend (Vercel) and the
API (Cloud Run) are on different sites, so it would be a third-party cookie, which Safari blocks.
(4) Give guests a way to sign back in (a code or a link): more to build and explain for a demo.

**Decision.** (1), frontend only. A guest's token is also saved as `guestToken` in
`localStorage`, which logging out leaves in place and signing in with an account doesn't touch.
The sign-in page checks it with `GET /api/user/me`; if that guest still exists, the button reads
"Continue guest session" and resumes it without the bot check, since no account is created. If
the guest has expired or been deleted, the saved token is dropped and "Try as guest" works as
before. A guest who logs out chooses "Keep my studies" or "Delete my studies"; both keep the
account, so the next person on a shared computer sees no studies and gets no fresh count.
Resuming doesn't extend the guest's life: the account and its studies are still deleted
`GUEST_RETENTION_DAYS` after it was created.

**Why.** It fixes both halves (lost studies, reset count) with no API change or redeploy, and the
account stays the only thing the per-guest limit counts. A private window, another browser or
cleared site data still starts a new guest; the per-network and all-guests limits cover that, as
decision 0023 intended.
