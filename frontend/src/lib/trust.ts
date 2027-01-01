// One place that turns a case's trust block into what the UI shows. Phase 1 cases only have
// in_envelope; Phase 2 adds the gate's verdict (trusted / doubtful / out_of_envelope).

import type { Case, Result, TrustReason } from '@/types/api'

export type BadgeTone = 'ok' | 'warn' | 'bad' | 'info'

export interface TrustView {
  tone: BadgeTone
  label: string
  reasons: TrustReason[]
  verified: boolean // a CFD result exists for this case
}

const CFD_SOURCES = ['openfoam', 'cfd']

export function trustView(c: Case): TrustView {
  const t = c.trust ?? {}
  const reasons: TrustReason[] = (t.reasons ?? []).map((r) =>
    typeof r === 'string' ? { check: 'envelope', passed: false, detail: r } : r
  )
  const verified = c.results.some((r) => CFD_SOURCES.includes(r.source))
  if (verified) return { tone: 'ok', label: 'CFD verified', reasons, verified }
  if (t.verdict === 'trusted') return { tone: 'ok', label: 'Trusted', reasons, verified }
  if (t.verdict === 'doubtful') return { tone: 'warn', label: 'Doubtful', reasons, verified }
  if (t.verdict === 'out_of_envelope' || t.in_envelope === false)
    return { tone: 'bad', label: 'Out of envelope', reasons, verified }
  return { tone: 'info', label: 'In range', reasons, verified }
}

export const latest = (c: Case) => c.results.at(-1)

// Reynolds number on a 1 m chord, nu = 1.56e-5 m^2/s (as in backend/app/surrogate/envelope.py)
export const reynolds = (uInf: number) => uInf / 1.56e-5

export const fmt = (v: number | null | undefined, digits: number) =>
  v == null || !Number.isFinite(v) ? '–' : v.toFixed(digits)

export const caseLabel = (c: Case) => `${c.airfoil} · α ${c.aoa_deg}° · ${c.u_inf} m/s`

/** A coefficient as the UI shows it. L/D is left blank when Cd is not positive: a surrogate can
 *  return Cd <= 0 (physically impossible, and the trust gate fails it), and a ratio over it
 *  would print a large, meaningless number. */
export function coeff(
  r: Pick<Result, 'cl' | 'cd' | 'l_over_d'> | null | undefined,
  key: 'cl' | 'cd' | 'l_over_d'
): number | null {
  if (!r) return null
  if (key === 'l_over_d') return r.cd > 0 ? r.l_over_d : null
  return r[key]
}

/** Why this case's Cd (and so L/D) shouldn't be relied on, or null when it is validated or
 *  a CFD result exists. Cases stored before the drag flag have none, so they show no note. */
export function dragNote(c: Case): string | null {
  if (c.results.some((r) => CFD_SOURCES.includes(r.source))) return null
  const d = c.trust?.drag
  return d && !d.validated ? (d.detail ?? 'Drag is not validated.') : null
}

// --- explaining a verdict ----------------------------------------------------------------------
// What each trust-gate check tests, in words for the Studio's "why" panel. The numbers beside
// them are the gate's own stored value and limit (case.trust.reasons); nothing here is computed
// from the prediction. The backend's `detail` sentence stays available as the precise version.

interface CheckInfo {
  title: string
  tests: string // what a pass means
  failed: string // what a failure usually points to
  measure?: (value: number, limit: number) => string
}

const f = (v: number, d: number) => v.toFixed(d)

export const CHECKS: Record<string, CheckInfo> = {
  envelope: {
    title: 'Training range',
    tests: 'The angle and speed are inside the range the model was trained on.',
    failed: 'The model never saw this angle or speed, so its answer is an extrapolation.'
  },
  geometry_family: {
    title: 'Airfoil family',
    tests: 'The NACA parameters are inside the ranges of the training airfoils.',
    failed: 'The training data had no airfoil of this shape.'
  },
  novelty: {
    title: 'Distance from training data',
    tests: 'A training simulation with a similar shape, angle and speed exists.',
    failed:
      'This request is farther from any training simulation than 95 of 100 validation cases were: the model is filling a gap in its data.',
    measure: (v, t) => `distance ${f(v, 2)}, limit ${f(t, 2)} (standardised units)`
  },
  ensemble: {
    title: 'Seed agreement',
    tests: 'Copies of the model trained from different random seeds agree on Cl.',
    failed: 'The copies disagree, which means the training data does not pin this answer down.',
    measure: (v, t) => `Cl spread ${f(v, 3)}, limit ${f(t, 3)}`
  },
  mesh: {
    title: 'Mesh sensitivity',
    tests: 'Cl stays the same on meshes morphed from two different AirfRANS templates.',
    failed:
      'Cl changes with the mesh, which usually means the mesh morph for this shape went poorly.',
    measure: (v, t) => `Cl spread ${f(v, 3)}, limit ${f(t, 3)}`
  },
  physics: {
    title: 'Flow physics',
    tests: 'The flow is still at the wall and undisturbed far upstream, as any real flow is.',
    failed: 'The predicted flow breaks one of these rules, so it is not a plausible flow.',
    measure: (v) => `worst error ${f(v, 2)}× its limit`
  },
  baseline: {
    title: 'Thin-airfoil theory',
    tests: 'Cl is close to the textbook estimate, which is usually near CFD below 10°.',
    failed: 'Cl is far from the textbook estimate, a sign of a gross error (or of stall).',
    measure: (v, t) => `Cl gap ${f(v, 3)}, limit ${f(t, 2)}`
  }
}

export interface CheckLine {
  key: string
  title: string
  passed: boolean
  text: string // tests (passed) or failed (failed)
  measure: string | null
  ratio: number | null // value / limit, for the bar; 1 is the limit
  detail: string
}

export function checkLine(r: TrustReason): CheckLine {
  const info = CHECKS[r.check]
  const hasNumbers = r.value != null && r.threshold != null && r.threshold > 0
  return {
    key: r.check,
    title: info?.title ?? r.check,
    passed: r.passed,
    text: info ? (r.passed ? info.tests : info.failed) : (r.detail ?? ''),
    measure: hasNumbers && info?.measure ? info.measure(r.value!, r.threshold!) : null,
    ratio: hasNumbers ? r.value! / r.threshold! : null,
    detail: r.detail ?? ''
  }
}

/** The checks of a case, failed first, then in the gate's own order. */
export const checkLines = (c: Case): CheckLine[] => {
  const lines = trustView(c).reasons.map(checkLine)
  return [...lines.filter((l) => !l.passed), ...lines.filter((l) => l.passed)]
}

/** A few words on why a case is not trusted, for beside its badge: "Mesh sensitivity". */
export function failedSummary(c: Case): string {
  const failed = trustView(c).reasons.filter((r) => !r.passed)
  if (!failed.length) return ''
  const first = CHECKS[failed[0].check]?.title ?? failed[0].check
  return failed.length === 1 ? first : `${first} +${failed.length - 1}`
}

/** One sentence under the panel's heading: what the verdict means for the numbers. */
export function verdictMeaning(c: Case): string {
  const v = trustView(c)
  const failed = v.reasons.filter((r) => !r.passed).length
  const n = v.reasons.length
  if (v.verified)
    return 'These coefficients come from an OpenFOAM run. The checks below are what the gate said about the surrogate’s answer.'
  if (v.label === 'Doubtful')
    return `${failed} of ${n} checks failed. The lift may be off; an OpenFOAM run settles it.`
  if (v.label === 'Out of envelope')
    return 'The model was not trained on inputs like these. Treat its numbers as a rough guess.'
  if (v.label === 'Trusted') return `All ${n} checks passed.`
  return 'This case was stored before the trust gate existed.'
}
