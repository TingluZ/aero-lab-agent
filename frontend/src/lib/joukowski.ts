// Potential flow past a Joukowski airfoil, for the sign-in pages' hero figure.
//
// The flow past a circle is known exactly: uniform stream + doublet + point vortex. The
// Joukowski map z = ζ + 1/ζ turns a circle through ζ = 1 into an airfoil with a sharp trailing
// edge, and carries the circle's streamlines with it. Choosing the vortex strength Γ so the
// velocity vanishes at ζ = 1 is the Kutta condition: the flow leaves the trailing edge smoothly,
// and Γ is the lift (Kutta-Joukowski, L' = ρUΓ). Streamlines are traced in the circle plane,
// where the velocity is simple, then mapped point by point.

type C = [number, number]

const add = (a: C, b: C): C => [a[0] + b[0], a[1] + b[1]]
const sub = (a: C, b: C): C => [a[0] - b[0], a[1] - b[1]]
const mul = (a: C, b: C): C => [a[0] * b[0] - a[1] * b[1], a[0] * b[1] + a[1] * b[0]]
const div = (a: C, b: C): C => {
  const d = b[0] * b[0] + b[1] * b[1]
  return [(a[0] * b[0] + a[1] * b[1]) / d, (a[1] * b[0] - a[0] * b[1]) / d]
}
const scale = (a: C, s: number): C => [a[0] * s, a[1] * s]
const expi = (t: number): C => [Math.cos(t), Math.sin(t)]
const abs2 = (a: C) => a[0] * a[0] + a[1] * a[1]

export interface FlowFigure {
  surface: { x: number; y: number; cp: number }[] // closed loop, chord about [-2, 2]
  streamlines: { x: number; y: number }[][]
}

/**
 * @param alphaDeg angle of attack
 * @param center circle centre in the ζ-plane: -Re sets thickness, Im sets camber
 */
export function joukowskiFlow(alphaDeg = 6, center: C = [-0.09, 0.1], lines = 22): FlowFigure {
  const a = (alphaDeg * Math.PI) / 180
  const R = Math.sqrt(abs2(sub([1, 0], center)))
  const ea = expi(a)
  const ema = expi(-a)

  // Kutta: dW/dζ = 0 at the trailing edge ζ = 1. Solve for the (real) circulation.
  const te = sub([1, 0], center)
  const uPart = sub(ema, div(scale(ea, R * R), mul(te, te)))
  const gamma = mul(scale([0, 1], 2 * Math.PI), mul(te, uPart))[0] // Γ = 2πi ζ'(...)

  // complex velocity u - iv in the ζ-plane, unit freestream
  const dW = (zeta: C): C => {
    const zp = sub(zeta, center)
    const doublet = div(scale(ea, R * R), mul(zp, zp))
    const vortex = div([0, gamma / (2 * Math.PI)], zp)
    return add(sub(ema, doublet), vortex)
  }
  const map = (zeta: C): C => add(zeta, div([1, 0], zeta))
  const dzdzeta = (zeta: C): C => sub([1, 0], div([1, 0], mul(zeta, zeta)))
  // turn the picture so the freestream runs left to right and the airfoil is pitched up
  const toScreen = (z: C) => {
    const r = mul(z, ema)
    return { x: r[0], y: r[1] }
  }

  const surface: FlowFigure['surface'] = []
  const n = 240
  for (let i = 0; i <= n; i++) {
    const t = Math.atan2(te[1], te[0]) + (2 * Math.PI * i) / n
    const zeta = add(center, scale(expi(t), R))
    const jac = dzdzeta(zeta)
    // the map is singular at the trailing edge; Cp there is the limit, so reuse a neighbour
    const v2 = abs2(jac) < 1e-4 ? NaN : abs2(dW(zeta)) / abs2(jac)
    surface.push({ ...toScreen(map(zeta)), cp: 1 - v2 })
  }
  for (const i of [0, n]) {
    const j = i === 0 ? 1 : n - 1
    if (Number.isNaN(surface[i]!.cp)) surface[i]!.cp = surface[j]!.cp
  }

  const streamlines: FlowFigure['streamlines'] = []
  const L = 7
  for (let k = 0; k < lines; k++) {
    const s = -3.2 + (6.4 * (k + 0.5)) / lines
    // seed far upstream along the freestream direction, offset across it
    let zeta: C = add(add(center, scale(ea, -L)), mul([0, s], ea))
    const pts: { x: number; y: number }[] = []
    for (let step = 0; step < 1400; step++) {
      pts.push(toScreen(map(zeta)))
      if (mul(sub(zeta, center), ema)[0] > L) break
      // midpoint step along the unit velocity (velocity = conj of dW)
      const h = 0.03
      const v1 = dW(zeta)
      const d1: C = [v1[0], -v1[1]]
      const m1 = Math.sqrt(abs2(d1)) || 1
      const mid = add(zeta, scale(d1, h / 2 / m1))
      const v2 = dW(mid)
      const d2: C = [v2[0], -v2[1]]
      const m2 = Math.sqrt(abs2(d2))
      if (m2 < 1e-3) break // ran into a stagnation point
      zeta = add(zeta, scale(d2, h / m2))
    }
    if (pts.length > 10) streamlines.push(pts)
  }
  return { surface, streamlines }
}
