# 31. Visitor count and last-active times

Date: 2027-01-01 · Status: accepted

**Context.** With the demo link public, the admin pages only showed people who did something:
every guest start, message, prediction and run is a `usage_events` row (decision 0023), so the
Costs page lists guests who started. Someone who opened the link and left was invisible, and
neither page said when a guest or an account was last here.

**Options.** Visitors: (1) Vercel Web Analytics, (2) a self-hosted counter (a table written on
each page load), (3) Google Analytics or similar. Last seen: (a) the latest `usage_events` row,
(b) a `last_login` column on `users`, (c) a new "login" usage row.

**Decision.** (1) and (a). `@vercel/analytics` is mounted in `App.vue`; with `vue-router` it
reports each route change as a page view. The Costs page's "By user" table gains First seen and
Last active (first and last metered action that month); the Users page gains Last active (latest
metered action at any time). Both come from `usage_events`, so no migration.

**Why.** Vercel Web Analytics uses no cookies (no consent banner), counts page views, visitors
and referrers (LinkedIn), and is free on Hobby up to 50,000 events a month with a one-month
window; it sits on the frontend, so the API, the database and the budget are untouched. A
self-hosted counter would wake the API (and its cost) for every visit. For last seen, a sign-in
time says less than activity: guests resume their session without signing in (decision 0030), and
resuming calls only `/api/user/me`. The latest usage row is already there and covers the start,
messages, predictions and runs. What it misses (someone who only reads their old studies) is
small, and the visitor count covers page opens.

**Notes.** `@vercel/analytics` 2.0.1 declares `vue-router ^4` as an optional peer; the app uses
vue-router 5, whose `useRoute` it calls unchanged, so `package.json` has an `overrides` entry to let
npm accept it. `frontend/vercel.json` leaves `/_vercel/` out of the page rewrite so the script and
its reports are never answered with `index.html`. In `npm run dev` the package loads a debug
script and sends nothing.
