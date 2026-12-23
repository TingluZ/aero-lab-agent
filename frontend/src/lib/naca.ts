// NACA 4- and 5-digit geometry, used to draw the airfoil when a case has no field yet. Standard
// NACA thickness polynomial with the closed-trailing-edge coefficient (-0.1036), as in AirfRANS.
// Like AirfRANS, the airfoil stays at zero angle and the inflow is turned by the angle of attack.
// The backend's app/surrogate/naca.py is the reference; this only draws pictures.

export interface Naca4 {
  m: number // max camber, fraction of chord
  p: number // position of max camber, fraction of chord
  t: number // max thickness, fraction of chord
}

export function parseNaca4(code: string): Naca4 | null {
  const digits = code.replace(/[^0-9]/g, '')
  if (digits.length !== 4) return null
  return {
    m: Number(digits[0]) / 100,
    p: Number(digits[1]) / 10,
    t: Number(digits.slice(2)) / 100
  }
}

export function nacaCode({ m, p, t }: Naca4): string {
  const mm = Math.round(m * 100)
  const pp = mm === 0 ? 0 : Math.round(p * 10)
  return `NACA ${mm}${pp}${String(Math.round(t * 100)).padStart(2, '0')}`
}

type Camber = (x: number) => [number, number] // (y_c, dy_c/dx)

function camber4({ m, p }: Naca4): Camber {
  return (x) => {
    if (m <= 0 || p <= 0) return [0, 0]
    if (x < p) return [(m / p ** 2) * (2 * p * x - x ** 2), ((2 * m) / p ** 2) * (p - x)]
    return [
      (m / (1 - p) ** 2) * (1 - 2 * p + 2 * p * x - x ** 2),
      ((2 * m) / (1 - p) ** 2) * (p - x)
    ]
  }
}

// 5-digit camber-line constants per position digit P: [r, k1 per unit design Cl], in AirfRANS's
// normalisation (k1 = textbook k1 / 6). Printed from naca.py's _normal_r/_normal_q and
// _reflex_constants (zero quarter-chord moment) for the integer digits a user can type.
const NORMAL5: Record<number, [number, number]> = {
  1: [0.058082, 194.629118],
  2: [0.125744, 28.654161],
  3: [0.202682, 8.844251],
  4: [0.290309, 3.680025],
  5: [0.391344, 1.790423],
  6: [0.51073, 0.951244],
  7: [0.658543, 0.527245],
  8: [0.862317, 0.28915]
}
const REFLEX5: Record<number, [number, number]> = {
  1: [0.059107, 193.979596],
  2: [0.13075, 28.400139],
  3: [0.216015, 8.717209],
  4: [0.317919, 3.615163],
  5: [0.44083, 1.76418],
  6: [0.590116, 0.954751],
  7: [0.768857, 0.56091]
}

function camber5(l: number, pos: number, q: number): Camber | null {
  const entry = (q ? REFLEX5 : NORMAL5)[pos]
  if (!entry) return null
  const [r, perCl] = entry
  const k1 = perCl * (3 / 20) * l
  if (!q) {
    return (x) =>
      x <= r
        ? [
            k1 * (x ** 3 - 3 * r * x ** 2 + r ** 2 * (3 - r) * x),
            k1 * (3 * x ** 2 - 6 * r * x + r ** 2 * (3 - r))
          ]
        : [k1 * r ** 3 * (1 - x), -k1 * r ** 3]
  }
  const xf = pos / 20
  const k = (3 * (r - xf) ** 2 - r ** 3) / (1 - r) ** 3
  const c = k * (1 - r) ** 3 + r ** 3
  return (x) => {
    const a = x <= r ? 1 : k // the rear cubic is k2/k1 times the front one
    return [k1 * (a * (x - r) ** 3 - c * x + r ** 3), k1 * (3 * a * (x - r) ** 2 - c)]
  }
}

/** Closed outline: upper surface LE→TE, then lower TE→LE, cosine-spaced. */
function outline(camber: Camber, t: number, n: number): [number, number][] {
  const upper: [number, number][] = []
  const lower: [number, number][] = []
  for (let i = 0; i <= n; i++) {
    const x = (1 - Math.cos((Math.PI * i) / n)) / 2
    const yt =
      5 *
      t *
      (0.2969 * Math.sqrt(x) - 0.126 * x - 0.3516 * x ** 2 + 0.2843 * x ** 3 - 0.1036 * x ** 4)
    const [yc, dyc] = camber(x)
    const th = Math.atan(dyc)
    upper.push([x - yt * Math.sin(th), yc + yt * Math.cos(th)])
    lower.push([x + yt * Math.sin(th), yc - yt * Math.cos(th)])
  }
  return [...upper, ...lower.reverse().slice(1)]
}

export function nacaOutline(g: Naca4, n = 80): [number, number][] {
  return outline(camber4(g), g.t, n)
}

/** Outline of any NACA 4- or 5-digit code ("NACA 2412", "NACA 23112"); [] if not one. */
export function airfoilOutline(code: string, n = 80): [number, number][] {
  const g = parseNaca4(code)
  if (g) return nacaOutline(g, n)
  const d = code.replace(/[^0-9]/g, '')
  if (d.length !== 5) return []
  const camber = camber5(Number(d[0]), Number(d[1]), Number(d[2]))
  return camber ? outline(camber, Number(d.slice(3)) / 100, n) : []
}
