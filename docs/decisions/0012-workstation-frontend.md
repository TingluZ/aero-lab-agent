# 0012 · Workstation frontend: Vue 3 + TypeScript, custom UI, three.js

**Context.** The Phase 1 frontend was the tutorial scaffold: Element Plus admin layout, light
theme, a chat box and a table. The product is an engineering tool whose centre is a flow field
and a trust verdict, so the UI should read as a workstation: studies on the left, the field in
the middle, the agent on the right, coefficients and changes against a baseline always visible.

**Options.**
- Restyle Element Plus with its dark theme. Fastest, but still an admin template.
- React + TypeScript + react-three-fiber. Common in industry, but a rewrite and a new framework
  to learn while the backend is still moving.
- Vue 3 + TypeScript, own design system, three.js directly. Keeps the Vue T has learned; the
  hard part (WebGL field rendering) is framework-free three.js in any case.

**Decision.** Vue 3 + TypeScript with our own CSS tokens (`src/assets/css/global.css`); T chose
it on 2026-12-18. Element Plus stays only for the account pages' forms and toasts (dark mode).
The workstation lives in `src/views/Studio.vue` and `src/components/studio/`.

**How the field is drawn.** The backend resamples the surrogate's node values onto a regular
grid (`GET /api/cases/{id}/field`, shape agreed with the Phase 2 thread). The browser uploads it
once as a float texture; a fragment shader maps values through a 256-entry colour lookup table,
so changing the colour range is a uniform update. The airfoil is extruded into a short wing and
the 2D field is its mid-span slice: a 2D RANS case is one section of an infinitely long wing.
Cp and |U|/U∞ are derived in the browser from p, ux, uy and the case's inflow speed
(`src/lib/field.ts`); streamlines are integrated in the browser with midpoint steps.

**Colour maps.** Diverging with a dark centre for signed quantities (Cp, Ux, Uy): freestream
blends into the background and suction/compression stand out. Sequential dark-to-bright for
magnitudes (|U|, νt). Both change lightness monotonically.

**Why.** Least relearning for T, typed API shapes (`src/types/api.ts`) catch backend drift at
build time (`vue-tsc` runs in `npm run build`), and no wrapper library sits between us and
three.js.
