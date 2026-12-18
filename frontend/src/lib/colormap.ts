// Colour maps as lookup tables (256 RGBA texels) for the field shader and the legend.
// Both are perceptually ordered: lightness changes monotonically away from the reference value,
// so a reader can rank values by brightness alone.

type Stop = [number, string]

// Diverging with a dark centre: zero sits on the background colour, so attention goes to where
// the flow departs from freestream (suction in blue, stagnation/compression in orange).
const DIVERGING: Stop[] = [
  [0.0, '#c6e6ff'],
  [0.18, '#5ab0ff'],
  [0.36, '#1f4f8f'],
  [0.5, '#121418'],
  [0.64, '#8a3a1c'],
  [0.82, '#ff8a3d'],
  [1.0, '#ffe2b8']
]

// Sequential, dark to bright, for magnitudes (speed, turbulent viscosity).
const SEQUENTIAL: Stop[] = [
  [0.0, '#0b0d1a'],
  [0.2, '#21255a'],
  [0.42, '#3f5fb8'],
  [0.62, '#2fb6c2'],
  [0.82, '#9fe6a0'],
  [1.0, '#f4ffd8']
]

export const COLORMAPS = { diverging: DIVERGING, sequential: SEQUENTIAL }
export type ColormapName = keyof typeof COLORMAPS

const hex = (h: string) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16))

export function lut(name: ColormapName, n = 256): Uint8Array {
  const stops = COLORMAPS[name]
  const out = new Uint8Array(n * 4)
  for (let i = 0; i < n; i++) {
    const t = i / (n - 1)
    let k = 0
    while (k < stops.length - 2 && t > stops[k + 1]![0]) k++
    const [t0, c0] = stops[k]!
    const [t1, c1] = stops[k + 1]!
    const f = Math.min(1, Math.max(0, (t - t0) / (t1 - t0)))
    const a = hex(c0)
    const b = hex(c1)
    for (let c = 0; c < 3; c++) out[i * 4 + c] = Math.round(a[c]! + (b[c]! - a[c]!) * f)
    out[i * 4 + 3] = 255
  }
  return out
}

export function cssGradient(name: ColormapName): string {
  return `linear-gradient(90deg, ${COLORMAPS[name].map(([t, c]) => `${c} ${t * 100}%`).join(', ')})`
}
