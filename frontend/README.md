# frontend

Vue 3 + TypeScript + Vite. The workstation (`/studio`) is `src/views/Studio.vue` with its parts
in `src/components/studio/`; the field maths (decoding, Cp, streamlines) is in `src/lib/field.ts`.
See `docs/decisions/0012-workstation-frontend.md` for why it is built this way.

```sh
npm ci
npm run dev         # http://localhost:5173, proxies /api to the backend on :8000
npm run build       # vue-tsc type check, then the production bundle
npm run type-check
```
