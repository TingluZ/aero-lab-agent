// Turning the field payload into things the viewer can draw: decoded arrays, derived quantities,
// colour ranges and streamlines. Pure functions, no three.js, so they are easy to test and reuse.

import type { FieldPayload } from '@/types/api'

export type Grid = FieldPayload['grid']

export interface ScalarField {
  grid: Grid
  values: Float32Array // ny*nx, row-major (row j = y index), NaN inside the airfoil
}

export interface QuantityDef {
  key: string
  label: string
  unit: string
  diverging: boolean // centred on zero (pressure, velocity components) or not (speed, nut)
  help: string
}

// Cp and |U|/U∞ are derived in the browser from p, ux, uy and the case's inflow speed, so the
// payload stays the model's raw output.
export const QUANTITIES: QuantityDef[] = [
  {
    key: 'cp',
    label: 'Cp',
    unit: '',
    diverging: true,
    help: 'Pressure coefficient p / (½ U∞²). Negative = suction.'
  },
  {
    key: 'speed',
    label: '|U|',
    unit: 'U∞',
    diverging: false,
    help: 'Speed relative to the inflow. Above 1 = flow accelerated over the surface.'
  },
  { key: 'ux', label: 'Ux', unit: 'm/s', diverging: true, help: 'Streamwise velocity.' },
  { key: 'uy', label: 'Uy', unit: 'm/s', diverging: true, help: 'Vertical velocity (upwash > 0).' },
  {
    key: 'nut',
    label: 'νt',
    unit: 'm²/s',
    diverging: false,
    help: 'Turbulent viscosity: where the RANS model puts turbulence (boundary layer, wake).'
  }
]

// Where the profile line may sit: from just ahead of the nose to near the window's right edge.
export const STATION_MIN = -0.2
export const STATION_MAX = 1.45

export function decodeFloat32(b64: string): Float32Array {
  const bin = atob(b64)
  const bytes = new Uint8Array(bin.length)
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i)
  // The payload is little-endian, which is what every browser platform uses natively.
  return new Float32Array(bytes.buffer)
}

export class FlowField {
  readonly grid: Grid
  readonly raw: Record<string, Float32Array> = {}
  private cache = new Map<string, Float32Array>()

  constructor(
    payload: FieldPayload,
    readonly uInf: number
  ) {
    this.grid = payload.grid
    for (const [name, b64] of Object.entries(payload.quantities))
      this.raw[name] = decodeFloat32(b64)
  }

  has(key: string): boolean {
    if (key === 'cp') return 'p' in this.raw
    if (key === 'speed') return 'ux' in this.raw && 'uy' in this.raw
    return key in this.raw
  }

  scalar(key: string): ScalarField {
    let values = this.cache.get(key)
    if (!values) {
      values = this.derive(key)
      this.cache.set(key, values)
    }
    return { grid: this.grid, values }
  }

  private derive(key: string): Float32Array {
    const { p, ux, uy } = this.raw
    const n = this.grid.nx * this.grid.ny
    if (key === 'cp' && p) {
      const q = 0.5 * this.uInf * this.uInf // AirfRANS pressure is kinematic (p / rho)
      return p.map((v) => v / q)
    }
    if (key === 'speed' && ux && uy) {
      const out = new Float32Array(n)
      for (let i = 0; i < n; i++) out[i] = Math.hypot(ux[i]!, uy[i]!) / this.uInf
      return out
    }
    return this.raw[key] ?? new Float32Array(n).fill(NaN)
  }

  /** Values up the grid column nearest to x, as [y, value]; null inside the airfoil, so a line
   *  breaks there. `body` is the airfoil's extent on that column. Reads grid points directly:
   *  bilinear sampling would lose the points next to the wall. */
  profile(
    key: string,
    x: number
  ): { points: [number, number | null][]; body: [number, number] | null } {
    const { values } = this.scalar(key)
    const { x0, x1, y0, y1, nx, ny } = this.grid
    const i = Math.max(0, Math.min(nx - 1, Math.round(((x - x0) / (x1 - x0)) * (nx - 1))))
    const points: [number, number | null][] = []
    let body: [number, number] | null = null
    for (let j = 0; j < ny; j++) {
      const y = y0 + (j / (ny - 1)) * (y1 - y0)
      const v = values[j * nx + i]!
      const fluid = Number.isFinite(v)
      points.push([y, fluid ? v : null])
      if (!fluid) body = [body ? body[0] : y, y]
    }
    return { points, body }
  }

  /** Bilinear sample at (x, y); NaN outside the grid or next to the body. */
  sample(values: Float32Array, x: number, y: number): number {
    const { x0, x1, y0, y1, nx, ny } = this.grid
    const fx = ((x - x0) / (x1 - x0)) * (nx - 1)
    const fy = ((y - y0) / (y1 - y0)) * (ny - 1)
    if (fx < 0 || fy < 0 || fx > nx - 1 || fy > ny - 1) return NaN
    const i = Math.min(Math.floor(fx), nx - 2)
    const j = Math.min(Math.floor(fy), ny - 2)
    const tx = fx - i
    const ty = fy - j
    const v00 = values[j * nx + i]!
    const v10 = values[j * nx + i + 1]!
    const v01 = values[(j + 1) * nx + i]!
    const v11 = values[(j + 1) * nx + i + 1]!
    return (v00 * (1 - tx) + v10 * tx) * (1 - ty) + (v01 * (1 - tx) + v11 * tx) * ty
  }

  /**
   * Streamlines seeded on the inflow edge, integrated with midpoint (RK2) steps through the
   * velocity field. A line stops at the body (NaN), the domain edge, or a stagnation point.
   */
  streamlines(count = 28, maxSteps = 900): [number, number][][] {
    const { ux, uy } = this.raw
    if (!ux || !uy) return []
    const { x0, x1, y0, y1, nx } = this.grid
    const h = (0.7 * (x1 - x0)) / (nx - 1)
    const dir = (x: number, y: number): [number, number] | null => {
      const u = this.sample(ux, x, y)
      const v = this.sample(uy, x, y)
      const m = Math.hypot(u, v)
      return Number.isFinite(m) && m > 1e-6 ? [u / m, v / m] : null
    }
    const lines: [number, number][][] = []
    for (let k = 0; k < count; k++) {
      let x = x0 + 1e-3
      let y = y0 + ((k + 0.5) / count) * (y1 - y0)
      const line: [number, number][] = [[x, y]]
      for (let s = 0; s < maxSteps; s++) {
        const d1 = dir(x, y)
        if (!d1) break
        const d2 = dir(x + 0.5 * h * d1[0], y + 0.5 * h * d1[1])
        if (!d2) break
        x += h * d2[0]
        y += h * d2[1]
        if (x > x1 || y < y0 || y > y1) break
        line.push([x, y])
      }
      if (line.length > 2) lines.push(line)
    }
    return lines
  }
}

/** Colour range from the 2nd to 98th percentile, symmetric about 0 for diverging quantities. */
export function autoRange(values: Float32Array, diverging: boolean): [number, number] {
  const finite = Array.from(values)
    .filter(Number.isFinite)
    .sort((a, b) => a - b)
  if (!finite.length) return [0, 1]
  const at = (q: number) => finite[Math.min(finite.length - 1, Math.floor(q * finite.length))]!
  const lo = at(0.02)
  const hi = at(0.98)
  if (diverging) {
    const m = Math.max(Math.abs(lo), Math.abs(hi)) || 1
    return [-m, m]
  }
  return [lo, hi > lo ? hi : lo + 1]
}

/** Airfoil outline as one closed loop (upper surface LE→TE, lower TE→LE). */
export function outlineFromSurface(surface: FieldPayload['surface']): [number, number][] {
  const pts = surface.x.map((x, i) => ({ x, y: surface.y[i]!, side: surface.side[i] }))
  const upper = pts.filter((p) => p.side === 'upper').sort((a, b) => a.x - b.x)
  const lower = pts.filter((p) => p.side === 'lower').sort((a, b) => b.x - a.x)
  return [...upper, ...lower].map((p) => [p.x, p.y])
}
