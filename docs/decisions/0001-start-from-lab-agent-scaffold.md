# 1. Start from the lab-agent tutorial scaffold

Date: 2026-12-17 · Status: accepted

**Context.** Login, users, file upload and a Vue admin shell are needed but are not what this
project is about. T had built them by following a tutorial, in TingluZ/lab-agent.

**Options.** Write them again; use a template; copy lab-agent.

**Decision.** Copy lab-agent (first commit is a verbatim import, so the history shows exactly what
came from the tutorial), drop the lab-booking parts, and fix what the tests exposed: no default
user password, users can't change their own role, `student` role renamed `user`, a missing
frontend API function, a broken logout.

**Why.** Saves about a week of plumbing. The README says where the scaffold came from.
