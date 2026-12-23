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
