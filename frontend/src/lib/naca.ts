// NACA 4-digit geometry, used to draw the airfoil when a case has no field yet. Standard NACA
// thickness polynomial with the closed-trailing-edge coefficient (-0.1036), as in AirfRANS.
// Like AirfRANS, the airfoil stays at zero angle and the inflow is turned by the angle of attack.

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

/** Closed outline: upper surface LE→TE, then lower TE→LE, cosine-spaced. */
export function nacaOutline({ m, p, t }: Naca4, n = 80): [number, number][] {
  const upper: [number, number][] = []
  const lower: [number, number][] = []
  for (let i = 0; i <= n; i++) {
    const x = (1 - Math.cos((Math.PI * i) / n)) / 2
    const yt =
      5 *
      t *
      (0.2969 * Math.sqrt(x) - 0.126 * x - 0.3516 * x ** 2 + 0.2843 * x ** 3 - 0.1036 * x ** 4)
    let yc = 0
    let dyc = 0
    if (m > 0 && p > 0) {
      if (x < p) {
        yc = (m / p ** 2) * (2 * p * x - x ** 2)
        dyc = ((2 * m) / p ** 2) * (p - x)
      } else {
        yc = (m / (1 - p) ** 2) * (1 - 2 * p + 2 * p * x - x ** 2)
        dyc = ((2 * m) / (1 - p) ** 2) * (p - x)
      }
    }
    const th = Math.atan(dyc)
    upper.push([x - yt * Math.sin(th), yc + yt * Math.cos(th)])
    lower.push([x + yt * Math.sin(th), yc - yt * Math.cos(th)])
  }
  return [...upper, ...lower.reverse().slice(1)]
}
