<!-- Bottom strip: one card per case with its coefficients and the change against the baseline.
     Differences are plain arithmetic on stored results; nothing here comes from the LLM. -->
<template>
  <div class="strip">
    <div
      v-for="c in cases"
      :key="c.id"
      :class="['card', { on: c.id === selectedId }]"
      @click="emit('select', c.id)"
    >
      <div class="top">
        <span class="title">{{ c.airfoil }}</span>
        <span v-if="c.id === baselineId" class="tag">BASE</span>
        <TrustBadge :case="c" class="trust" />
      </div>
      <svg viewBox="-0.02 -0.12 1.04 0.24" class="foil" preserveAspectRatio="xMinYMid meet">
        <polygon :points="silhouette(c.airfoil)" />
      </svg>
      <div class="sub num">α {{ c.aoa_deg }}° · {{ c.u_inf }} m/s</div>
      <div class="coeffs num">
        <div>
          <span>Cl</span>{{ fmt(latest(c)?.cl, 3)
          }}<em :class="tone(delta(c, 'cl'), true)">{{ pct(delta(c, 'cl')) }}</em>
        </div>
        <div :class="{ unverified: dragNote(c) }" :title="dragNote(c) ?? undefined">
          <span>Cd</span>{{ fmt(latest(c)?.cd, 4)
          }}<em :class="tone(delta(c, 'cd'), false)">{{ pct(delta(c, 'cd')) }}</em>
        </div>
        <div :class="{ unverified: dragNote(c) }" :title="dragNote(c) ?? undefined">
          <span>L/D</span>{{ fmt(coeff(latest(c), 'l_over_d'), 1)
          }}<em :class="tone(delta(c, 'l_over_d'), true)">{{ pct(delta(c, 'l_over_d')) }}</em>
        </div>
      </div>
      <div class="actions">
        <button v-if="c.id !== baselineId" class="btn ghost" @click.stop="emit('baseline', c.id)">
          Set base
        </button>
        <button
          class="btn ghost"
          :disabled="c.status === 'verifying'"
          :title="'Queue an OpenFOAM run for this case'"
          @click.stop="emit('verify', c.id)"
        >
          {{ c.status === 'verifying' ? 'CFD queued' : 'Verify CFD' }}
        </button>
      </div>
    </div>
    <div v-if="!cases.length" class="empty">
      Cases appear here as the agent or the parameter panel runs them.
    </div>
  </div>
</template>

<script setup lang="ts">
import TrustBadge from './TrustBadge.vue'
import { nacaOutline, parseNaca4 } from '@/lib/naca'
import { coeff, dragNote, fmt, latest } from '@/lib/trust'
import type { Case } from '@/types/api'

const props = defineProps<{ cases: Case[]; selectedId: number | null; baselineId: number | null }>()
const emit = defineEmits<{ select: [id: number]; baseline: [id: number]; verify: [id: number] }>()

const silhouette = (code: string) => {
  const g = parseNaca4(code)
  return g
    ? nacaOutline(g, 30)
        .map(([x, y]) => `${x},${-y}`)
        .join(' ')
    : ''
}

type Key = 'cl' | 'cd' | 'l_over_d'
function delta(c: Case, key: Key): number | null {
  const base = props.cases.find((b) => b.id === props.baselineId)
  if (!base || base.id === c.id) return null
  const a = coeff(latest(c), key)
  const b = coeff(latest(base), key)
  return a != null && b != null && b !== 0 ? (a - b) / Math.abs(b) : null
}
const pct = (d: number | null) => (d == null ? '' : `${d >= 0 ? '+' : ''}${(d * 100).toFixed(1)}%`)
// more lift and L/D is good, more drag is bad
const tone = (d: number | null, higherIsBetter: boolean) =>
  d == null || Math.abs(d) < 0.0005 ? '' : d > 0 === higherIsBetter ? 'up' : 'down'
</script>

<style scoped>
.strip {
  display: flex;
  gap: 10px;
  overflow-x: auto;
  padding: 10px 12px 12px;
  height: 100%;
}
.card {
  flex: none;
  width: 196px;
  padding: 10px 11px;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: var(--panel-2);
  cursor: pointer;
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.card:hover {
  border-color: var(--line-2);
}
.card.on {
  border-color: var(--accent);
  box-shadow: 0 0 0 1px var(--accent-dim);
}
.top {
  display: flex;
  align-items: center;
  gap: 6px;
  height: 22px;
}
.foil {
  width: 100%;
  height: 18px;
  margin: 2px 0;
}
.foil polygon {
  fill: #6b7582;
}
.trust {
  margin-left: auto;
}
.tag {
  font-size: 9px;
  font-weight: 700;
  letter-spacing: 0.06em;
  padding: 1px 4px;
  border-radius: 3px;
  color: #04110f;
  background: var(--accent);
}
.title {
  font-weight: 600;
  white-space: nowrap;
}
.sub {
  color: var(--text-3);
  font-size: 11px;
}
.coeffs {
  display: grid;
  gap: 0;
  margin-top: 2px;
  font-size: 12px;
}
.coeffs div {
  display: flex;
  align-items: baseline;
  gap: 6px;
}
/* drag not validated: muted, dotted underline, the note on hover */
.coeffs div.unverified {
  opacity: 0.6;
  text-decoration: underline dotted;
  text-underline-offset: 3px;
  cursor: help;
}
.coeffs span {
  width: 26px;
  color: var(--text-3);
}
.coeffs em {
  margin-left: auto;
  font-style: normal;
  font-size: 11px;
  color: var(--text-3);
}
.coeffs em.up {
  color: var(--ok);
}
.coeffs em.down {
  color: var(--bad);
}
.actions {
  display: flex;
  gap: 4px;
  margin-top: auto;
}
.actions .btn {
  height: 22px;
  padding: 0 6px;
  font-size: 11px;
}
.empty {
  color: var(--text-3);
  align-self: center;
  padding: 0 8px;
}
</style>
