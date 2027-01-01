# 28. First visit: chat without a study, and a warm-up request

Date: 2027-01-01 · Status: accepted

**Context.** A new visitor (usually a guest) landed in an empty Studio whose chat box said
"Pick or create a study first": nothing worked until they found the + button. The backend never
needed that step from them, since the agent already names a study still called "New study" on its
first turn. The first guest answer on the hosted demo also took 136.8 s: Cloud Run scales to
zero, so the first request met a fresh instance that loads the GNN on demand, and each airfoil it
hadn't seen yet costs about 22 s on 2 vCPU to morph onto 2 template meshes (later angles about
1.5 s). The browser gave up on chat after 120 s, so that answer arrived behind an error toast.

**Options.** For the empty start: (1) create a study for every new visitor on sign-in;
(2) create one when the first message or Run surrogate needs it; (3) a backend chat endpoint
without a study. For the welcome: a fixed card, or an LLM greeting. For the wait: keep an
instance warm (min-instances 1), prepare the starter airfoils at start-up, or prepare them on a
request the Studio sends when it opens.

**Decision.** (2), in the frontend (`ensureStudy` in `Studio.vue`): no API change and no empty
studies for visitors who only look. A fixed welcome card in the Agent panel says what the tool
does and what a guest gets, with three starter prompts that send in one click. `POST /api/warm`
calls `Predictor.warm(settings.WARM_AIRFOILS)`, which loads the model and prepares those
airfoils' meshes without storing a result or a field; the Studio sends it on open without
waiting. It uses no chat or prediction allowance, runs once at a time per instance, is refused
past the monthly budget like any other work, and records its compute as a `warm` cost row only
when it prepared something. The starter prompts use only those airfoils. The chat timeout is now
300 s, the Cloud Run request timeout, and "Working" shows the elapsed seconds and, after 8 s, why
a new airfoil is slow.

**Why.** A fixed card is instant, costs no guest message, and holds no numbers, so every number
on screen still comes from a stored result; an LLM greeting would add nothing the card can't say.
The warm-up runs inside a request because Cloud Run gives an instance CPU only while a request
is open, so start-up work in the background would be throttled, and work during start-up would
delay every cold request, not only a visitor's first. Min-instances 1 would bill an idle
instance around the clock, a large share of the $10 monthly budget (decision 0024). About 45 instance-seconds per cold start is
under a cent. Streaming each tool step to the browser as it runs would show progress better; it
needs a streaming endpoint and is left for later.
