# 25. Cost tracking and the monthly budget switch

Date: 2026-12-31 · Status: accepted

**Context.** The hosted demo has a budget of about $10 a month for hosting and LLM use
(decisions 0023, 0024). Provider caps exist but each covers one piece: OpenAI's project spend
limit the LLM, Google's budget spend cap Cloud Run (counted at list price, reported up to a day
late). The owner wants to see who spends what, and the app to stop before the budget is gone.

**Options.** (1) Read actual spend from the providers' billing APIs. (2) Estimate each action's
cost when it happens and store it on its `usage_events` row.

**Decision.** (2). A chat turn costs its tokens at `COST_LLM_INPUT_PER_M` /
`COST_LLM_OUTPUT_PER_M` plus its duration at `COST_COMPUTE_PER_S` (Cloud Run's list price for
2 vCPU and 4 GiB per instance-second). Predictions the agent makes inside a turn are stored at
zero, since the turn's duration already covers them; a prediction from the parameter panel costs
its own duration. An OpenFOAM run is `COST_OPENFOAM_RUN_USD` until the solver job reports its
real duration. When the month's total reaches `MONTHLY_BUDGET_USD` ($8), chat, new predictions
and solver runs are refused for guests and accounts until the 1st; admins keep working, and
their use still counts. `GET /api/admin/costs` and the admin Costs page show a month by kind, day
and account, with all guests as one row.

**Why.** Billing APIs report in arrears (hours to a day), need extra credentials, and can't say
which visitor caused a cost; estimates are immediate and per action. List prices ignore free
tiers, so the estimate errs high, which is the safe side for a cap, and matches how Google's
spend cap counts. Fixed costs (image storage, the bucket) are cents and left out.

**Update (2026-12-31).** The report shows one row per guest account instead of one "All
guests" row, so a single guest using up the budget stands out, with the first characters of the
daily-salted address hash as a "network" column (guests sharing it on a day came from the same
address). Usage of purged guest accounts is shown as "Deleted guests".
