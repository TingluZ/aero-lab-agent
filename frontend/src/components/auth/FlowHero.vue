<!-- Hero figure for the sign-in pages: real potential flow past a Joukowski airfoil
     (src/lib/joukowski.ts), streamlines drifting, surface coloured by Cp with the same
     upper/lower palette as the workstation. Pure SVG; no WebGL on the account pages. -->
<template>
  <svg class="hero" :viewBox="viewBox" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
    <defs>
      <linearGradient id="fade" x1="0" x2="1">
        <stop offset="0" stop-color="var(--accent)" stop-opacity="0" />
        <stop offset="0.25" stop-color="var(--accent)" stop-opacity="0.55" />
        <stop offset="0.75" stop-color="var(--accent)" stop-opacity="0.55" />
        <stop offset="1" stop-color="var(--accent)" stop-opacity="0" />
      </linearGradient>
      <radialGradient id="glow" cx="0.45" cy="0.5" r="0.5">
        <stop offset="0" stop-color="#5ab0ff" stop-opacity="0.16" />
        <stop offset="1" stop-color="#5ab0ff" stop-opacity="0" />
      </radialGradient>
    </defs>
    <ellipse cx="-0.3" cy="-0.4" rx="3.4" ry="1.6" fill="url(#glow)" />
    <g class="base">
      <path v-for="(d, i) in lines" :key="i" :d="d" />
    </g>
    <g class="lines">
      <path
        v-for="(d, i) in lines"
        :key="i"
        :d="d"
        :style="{ animationDelay: `${-(i * 0.37) % 3}s` }"
      />
    </g>
    <path class="body" :d="bodyPath" />
    <g class="skin">
      <line
        v-for="(s, i) in skin"
        :key="i"
        :x1="s.x1"
        :y1="s.y1"
        :x2="s.x2"
        :y2="s.y2"
        :stroke="s.color"
      />
    </g>
  </svg>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { joukowskiFlow } from '@/lib/joukowski'

const props = withDefaults(defineProps<{ alpha?: number }>(), { alpha: 6 })

const flow = computed(() => joukowskiFlow(props.alpha, undefined, 30))
const viewBox = '-4.6 -2.4 9.2 4.8'

// SVG y grows downward
const fmt = (p: { x: number; y: number }) => `${p.x.toFixed(3)},${(-p.y).toFixed(3)}`

const lines = computed(() =>
  flow.value.streamlines.map(
    (pts) =>
      'M' +
      pts
        .filter((_, i) => i % 2 === 0)
        .map(fmt)
        .join('L')
  )
)
const bodyPath = computed(() => 'M' + flow.value.surface.map(fmt).join('L') + 'Z')

// Diverging map matching the workstation: suction (Cp < 0) blue, compression orange.
function cpColor(cp: number) {
  const t = Math.max(-1, Math.min(1, cp / 2))
  const mix = (a: number[], b: number[], u: number) =>
    a.map((v, i) => Math.round(v + (b[i]! - v) * u))
  const mid = [120, 130, 145]
  const rgb = t < 0 ? mix(mid, [90, 176, 255], -t) : mix(mid, [255, 138, 92], t)
  return `rgb(${rgb.join(',')})`
}
const skin = computed(() => {
  const s = flow.value.surface
  return s.slice(1).map((p, i) => {
    const q = s[i]!
    return {
      x1: q.x,
      y1: -q.y,
      x2: p.x,
      y2: -p.y,
      color: cpColor((p.cp + q.cp) / 2)
    }
  })
})
</script>

<style scoped>
.hero {
  width: 100%;
  height: 100%;
  display: block;
}
.base path {
  fill: none;
  stroke: url(#fade);
  stroke-width: 0.008;
  opacity: 0.45;
}
/* a short bright pulse running along each streamline */
.lines path {
  fill: none;
  stroke: url(#fade);
  stroke-width: 0.016;
  stroke-linecap: round;
  stroke-dasharray: 0.35 2.65;
  animation: drift 3s linear infinite;
}
.body {
  fill: #151a22;
}
.skin line {
  stroke-width: 0.045;
  stroke-linecap: round;
}
@keyframes drift {
  to {
    stroke-dashoffset: -3;
  }
}
@media (prefers-reduced-motion: reduce) {
  .lines path {
    animation: none;
  }
}
</style>
