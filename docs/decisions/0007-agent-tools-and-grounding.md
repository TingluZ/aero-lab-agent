# 7. The LLM parses and talks; tools compute; every number is checked

Date: 2026-12-17 · Status: accepted

**Context.** An LLM is good at reading "NACA 2412 from 0 to 10 degrees at Re 3 million" and bad
at arithmetic it wasn't asked to show. In an engineering tool, a plausible wrong number is the
worst failure: nobody notices it. The repo rule is that every number shown comes from a stored
result, never from LLM text.

**Options.**
1. Let the model answer freely and trust the prompt ("only use tool values").
2. Structured output only (the model returns a table, no prose).
3. Prose from the model, but a code check that every number in it traces to a tool result.

**Decision.** Option 3, plus a code-built table.
- Tools (`backend/app/agent/agent.py`): `name_study`, `check_training_range`, `predict`
  (one airfoil, a list of angles, speed or Reynolds number), `list_cases`, `compare_cases`.
  They validate inputs, run the surrogate through `case_service` (so each prediction is a stored
  `Result`), and compute all derived numbers: L/D, differences, % changes, best angle, lift slope
  (`report.py`).
- Out-of-range requests are blocked in code, not just in the prompt: `predict` refuses unless
  `confirm_out_of_range=true`, which the model is told to set only after the user agreed.
- The output validator (`grounding.py`) extracts every number from the answer and matches it
  against numbers that tools returned this run, the study's stored values, and numbers the user
  typed, at the precision written (0.512 matches 0.51238). A miss sends the model back with
  "these numbers are not in any tool result". After two retries the turn ends with the stored
  results instead of the unchecked answer.
- The API returns, next to the text, a table rebuilt from the database for the cases the answer
  is about. The UI shows that table, so the numbers the user reads come from code either way.

**Why.** Option 1 fails silently. Option 2 loses the explanation, which is half of the value.
Option 3 keeps prose and makes hallucinated numbers a caught, counted failure (the evals report
it as the `grounded` check).

**Limits.** Small integers (0 to 10) pass unchecked, since prose counts things. A number written
coarsely ("about 0.5") matches anything that rounds to it. A number can be right but attached
to the wrong case; the evals' parse check covers the inputs side of that, not the prose.

**Update 2027-01-01: rounded tool results.** The model copied floats at full precision into
its prose ("Cl = 1.34317566391271"). Tool results now reach the model with every float rounded
to 4 significant figures (`round_for_model`, `AgentDeps.share`); integers such as case ids are
unchanged. The stored results and the table under each answer keep full precision, and both the
full and the rounded values are allowed numbers, so the check is as strict as before. Four
figures keep Cd's leading digits (0.01204) and percentage changes to a tenth of a percent in
the usual range.
