<!-- Manual case setup: NACA 4-digit shape, angle of attack and inflow speed. The shaded band on
     each slider is the surrogate's training range; outside it the trust gate flags the result. -->
<template>
  <div class="params">
    <div v-for="s in sliders" :key="s.key" class="slider">
      <div class="label">
        <span>{{ s.label }}</span>
        <span class="num value">{{ s.show(values[s.key]) }}</span>
      </div>
      <div class="track">
        <div
          v-if="s.envelope"
          class="band"
          :style="{
            left: pos(s, s.envelope[0]) + '%',
            width: pos(s, s.envelope[1]) - pos(s, s.envelope[0]) + '%'
          }"
          title="Training range"
        />
        <input
          v-model.number="values[s.key]"
          type="range"
          :min="s.min"
          :max="s.max"
          :step="s.step"
          :title="`${s.show(s.min)} to ${s.show(s.max)}`"
        />
      </div>
    </div>
    <div class="foot">
      <span class="code num">{{ code }}</span>
      <span :class="['hint', { warn: outside }]">{{
        outside ? 'Outside training range' : 'In training range'
      }}</span>
      <button class="btn primary" :disabled="disabled || busy" @click="run">
        {{ busy ? 'Running…' : 'Run surrogate' }}
      </button>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, reactive, watch } from 'vue'
import { nacaCode, parseNaca4 } from '@/lib/naca'
import type { Case } from '@/types/api'

// Same limits as backend/app/surrogate/envelope.py: Re 2e6..6e6 on a 1 m chord, alpha -5..15 deg.
const U_MIN = (2e6 * 1.56e-5) / 1
const U_MAX = (6e6 * 1.56e-5) / 1

const props = defineProps<{ source: Case | null; disabled: boolean; busy: boolean }>()
const emit = defineEmits<{ run: [data: { airfoil: string; aoa_deg: number; u_inf: number }] }>()

type Key = 'm' | 'p' | 't' | 'aoa' | 'u'
const values = reactive<Record<Key, number>>({ m: 2, p: 4, t: 12, aoa: 4, u: 50 })

interface SliderDef {
  key: Key
  label: string
  min: number
  max: number
  step: number
  envelope?: [number, number]
  show: (v: number) => string
}
const sliders: SliderDef[] = [
  { key: 'm', label: 'Max camber', min: 0, max: 9, step: 1, show: (v) => `${v}% c` },
  { key: 'p', label: 'Camber position', min: 1, max: 9, step: 1, show: (v) => `${v * 10}% c` },
  { key: 't', label: 'Thickness', min: 6, max: 24, step: 1, show: (v) => `${v}% c` },
  {
    key: 'aoa',
    label: 'Angle of attack',
    min: -10,
    max: 20,
    step: 0.5,
    envelope: [-5, 15],
    show: (v) => `${v}°`
  },
  {
    key: 'u',
    label: 'Inflow speed',
    min: 10,
    max: 120,
    step: 1,
    envelope: [U_MIN, U_MAX],
    show: (v) => `${v} m/s`
  }
]
const pos = (s: SliderDef, v: number) => ((v - s.min) / (s.max - s.min)) * 100

const code = computed(() => nacaCode({ m: values.m / 100, p: values.p / 10, t: values.t / 100 }))
const outside = computed(
  () => values.aoa < -5 || values.aoa > 15 || values.u < U_MIN || values.u > U_MAX
)

// Selecting a case loads its inputs, so "change one thing and rerun" is one slider move.
watch(
  () => props.source,
  (c) => {
    const g = c && parseNaca4(c.airfoil)
    if (!c || !g) return
    Object.assign(values, {
      m: g.m * 100,
      p: g.p * 10 || 4,
      t: g.t * 100,
      aoa: c.aoa_deg,
      u: c.u_inf
    })
  },
  { immediate: true }
)

const run = () => emit('run', { airfoil: code.value, aoa_deg: values.aoa, u_inf: values.u })
</script>

<style scoped>
.params {
  display: flex;
  flex-direction: column;
  gap: 7px;
  padding: 10px 14px 10px;
  height: 100%;
  overflow-y: auto;
}
.code {
  font-size: 13px;
  font-weight: 600;
  color: var(--text);
}
.slider {
  display: grid;
  grid-template-columns: 150px 1fr;
  align-items: center;
  column-gap: 10px;
}
.label {
  display: flex;
  justify-content: space-between;
  color: var(--text-2);
  font-size: 12px;
}
.value {
  color: var(--text);
}
.track {
  position: relative;
}
.band {
  position: absolute;
  top: 7px;
  height: 4px;
  background: var(--accent-dim);
  border-radius: 2px;
  pointer-events: none;
}
.foot {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-top: auto;
  padding-top: 4px;
  gap: 8px;
}
.foot .hint {
  white-space: nowrap;
  flex: 1;
}
.hint {
  font-size: 11px;
  color: var(--text-3);
}
.hint.warn {
  color: var(--warn);
}
</style>
