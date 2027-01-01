<!-- Why the trust gate gave a case its verdict: each check in words, with the gate's stored value
     against its limit, failed checks first. Opened from a TrustBadge. -->
<template>
  <div class="explain">
    <div class="head">
      <span :class="['verdict', view.tone]"><i class="dot" />{{ view.label }}</span>
      <span class="case num">{{ caseLabel(c) }}</span>
    </div>
    <p class="meaning">{{ verdictMeaning(c) }}</p>

    <ul class="checks">
      <li v-for="l in failed" :key="l.key" class="check fail">
        <div class="row">
          <span class="mark">✗</span>
          <span class="title">{{ l.title }}</span>
          <span v-if="l.measure" class="measure num">{{ l.measure }}</span>
        </div>
        <div v-if="l.ratio != null" class="bar" :title="`${l.ratio.toFixed(2)}× the limit`">
          <i :style="{ width: `${barWidth(l.ratio)}%` }" />
          <b class="limit" />
        </div>
        <p class="text">{{ l.text }}</p>
      </li>
    </ul>

    <details v-if="passed.length" class="passed" :open="!failed.length">
      <summary>{{ passed.length }} check{{ passed.length === 1 ? '' : 's' }} passed</summary>
      <ul class="checks">
        <li v-for="l in passed" :key="l.key" class="check ok">
          <div class="row">
            <span class="mark">✓</span>
            <span class="title">{{ l.title }}</span>
            <span v-if="l.measure" class="measure num">{{ l.measure }}</span>
          </div>
          <p class="text">{{ l.text }}</p>
        </li>
      </ul>
    </details>

    <p v-if="drag" class="drag">{{ drag }}</p>

    <div v-if="actions && !view.verified && view.label !== 'Trusted'" class="actions">
      <template v-if="cfdState">
        <span class="note">{{ cfdState }}</span>
      </template>
      <template v-else-if="actions.cfdLocked.value">
        <span class="note">{{ actions.cfdLocked.value }}</span>
      </template>
      <button v-else class="btn primary" @click="emit('verify')">Verify with OpenFOAM</button>
      <button class="btn ghost" @click="emit('ask')">Ask the agent</button>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, inject } from 'vue'
import { caseLabel, checkLines, dragNote, trustView, verdictMeaning } from '@/lib/trust'
import { TRUST_ACTIONS } from '@/lib/trustActions'
import type { Case } from '@/types/api'

const props = defineProps<{ case: Case }>()
const emit = defineEmits<{ verify: []; ask: [] }>()
const actions = inject(TRUST_ACTIONS, null)

const c = computed(() => props.case)
const view = computed(() => trustView(props.case))
const lines = computed(() => checkLines(props.case))
const failed = computed(() => lines.value.filter((l) => !l.passed))
const passed = computed(() => lines.value.filter((l) => l.passed))
const drag = computed(() => dragNote(props.case))

// A run already queued or going: say so instead of offering another.
const cfdState = computed(() => {
  const j = props.case.jobs.at(-1)
  if (!j || j.status === 'failed') return ''
  return j.status === 'queued'
    ? 'An OpenFOAM run is queued for this case.'
    : 'An OpenFOAM run is going for this case: see CFD run.'
})

// The bar spans 0 to 2× the limit, so the limit mark sits in the middle.
const barWidth = (ratio: number) => Math.min(100, Math.max(0, ratio * 50))
</script>

<style scoped>
.explain {
  display: flex;
  flex-direction: column;
  gap: 8px;
  font-size: 12.5px;
  color: var(--text);
  line-height: 1.45;
}
.head {
  display: flex;
  align-items: baseline;
  gap: 10px;
}
.verdict {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-weight: 600;
  font-size: 13px;
}
.dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: currentColor;
}
.case {
  color: var(--text-3);
  font-size: 11px;
}
.meaning {
  color: var(--text-2);
}
.checks {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.row {
  display: flex;
  align-items: baseline;
  gap: 6px;
  flex-wrap: wrap;
}
.mark {
  width: 12px;
  flex: none;
}
.fail .mark,
.fail .title {
  color: var(--warn);
}
.ok .mark {
  color: var(--ok);
}
.title {
  font-weight: 600;
}
.measure {
  margin-left: auto;
  font-size: 11px;
  color: var(--text-2);
}
.text {
  margin-left: 18px;
  color: var(--text-2);
}
.bar {
  position: relative;
  height: 4px;
  margin: 4px 0 4px 18px;
  background: var(--line-2);
  border-radius: 2px;
}
.bar i {
  display: block;
  height: 100%;
  background: var(--warn);
  border-radius: 2px;
}
.bar .limit {
  position: absolute;
  left: 50%;
  top: -3px;
  width: 1px;
  height: 10px;
  background: var(--text-2);
}
.passed summary {
  cursor: pointer;
  color: var(--text-2);
  padding: 2px 0;
}
.passed .checks {
  margin-top: 6px;
}
.drag {
  color: var(--text-3);
  font-size: 11.5px;
  border-top: 1px solid var(--line);
  padding-top: 8px;
}
.actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  border-top: 1px solid var(--line);
  padding-top: 10px;
}
.note {
  color: var(--text-3);
  font-size: 11.5px;
  flex-basis: 100%;
}
.ok {
  color: var(--ok);
}
.warn {
  color: var(--warn);
}
.bad {
  color: var(--bad);
}
.verdict.info {
  color: var(--text-2);
}
.check.ok {
  color: inherit;
}
</style>
