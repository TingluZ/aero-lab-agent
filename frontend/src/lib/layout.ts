// The Studio's panel sizes: which side panels are open and where the dividers sit. Kept in the
// browser. Sizes are stored as the user set them and clamped to the window when read, so a
// layout made on a big screen still fits a small one and comes back when the window grows again.
// Below COMPACT_BELOW the side-by-side panels can't fit at all, and the Studio shows one panel
// at a time instead (`compact`); the stored sizes are left alone for when the window is wide.

import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'

const KEY = 'aero-lab:layout'
export const COLLAPSED = 34 // width of a hidden side panel's strip
const TOPBAR = 44
const MIN_CENTER = 520
const MIN_VIEWPORT = 180
const MIN_CHART = 300
// Under the minimum of the three columns (180 + 520 + 260) with room for the dividers.
export const COMPACT_BELOW = 900

const DEFAULTS = {
  left: 250,
  right: 370,
  leftOpen: true,
  rightOpen: true,
  params: 290, // width of Parameters, left of the chart
  dock: 244, // height of the parameters + chart row
  strip: 192 // height of the case cards
}
export type SizeKey = 'left' | 'right' | 'params' | 'dock' | 'strip'
const MIN: Record<SizeKey, number> = { left: 180, right: 260, params: 250, dock: 150, strip: 60 }

const clamp = (v: number, lo: number, hi: number) => Math.max(lo, Math.min(hi, v))

function load(): typeof DEFAULTS {
  const out = { ...DEFAULTS }
  try {
    const saved = JSON.parse(localStorage.getItem(KEY) ?? '{}')
    for (const k of Object.keys(DEFAULTS) as (keyof typeof DEFAULTS)[])
      if (typeof saved?.[k] === typeof DEFAULTS[k] && saved[k] !== null)
        Object.assign(out, { [k]: saved[k] })
  } catch {
    // unreadable: use the defaults
  }
  return out
}

export function useLayout() {
  const wanted = reactive(load())
  const win = ref({ w: window.innerWidth, h: window.innerHeight })
  const onResize = () => (win.value = { w: window.innerWidth, h: window.innerHeight })
  onMounted(() => window.addEventListener('resize', onResize))
  onBeforeUnmount(() => window.removeEventListener('resize', onResize))
  watch(wanted, () => localStorage.setItem(KEY, JSON.stringify(wanted)))

  // What fits now. Each panel yields to the minimum of the ones before it, never below its own.
  const size = computed(() => {
    const { w, h } = win.value
    const rightMin = wanted.rightOpen ? MIN.right : COLLAPSED
    const left = wanted.leftOpen
      ? clamp(wanted.left, MIN.left, Math.max(MIN.left, w - MIN_CENTER - rightMin))
      : COLLAPSED
    const right = wanted.rightOpen
      ? clamp(wanted.right, MIN.right, Math.max(MIN.right, w - MIN_CENTER - left))
      : COLLAPSED
    const center = w - left - right
    const params = clamp(wanted.params, MIN.params, Math.max(MIN.params, center - MIN_CHART))
    const rows = h - TOPBAR - MIN_VIEWPORT
    const strip = clamp(wanted.strip, MIN.strip, Math.max(MIN.strip, rows - MIN.dock))
    const dock = clamp(wanted.dock, MIN.dock, Math.max(MIN.dock, rows - strip))
    return { left, right, params, dock, strip }
  })

  const compact = computed(() => win.value.w < COMPACT_BELOW)

  // Dragging starts from the size on screen, not the stored one, so a clamped panel moves at once.
  function resize(key: SizeKey, from: number, delta: number) {
    wanted[key] = Math.round(Math.max(MIN[key], from + delta))
    wanted[key] = size.value[key]
  }
  const reset = (key: SizeKey) => (wanted[key] = DEFAULTS[key])

  return { wanted, size, compact, resize, reset }
}
