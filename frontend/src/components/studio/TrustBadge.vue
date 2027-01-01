<!-- The trust gate's verdict for one case. Clicking (or tapping) it opens TrustExplain: next to
     the badge on a wide screen, as a sheet from the bottom on a phone. `compact` is the bare dot
     used in the case list, where a click selects the row instead. -->
<template>
  <span v-if="compact" :class="['badge', view.tone]" :aria-label="view.label">
    <i class="dot" />
  </span>
  <template v-else>
    <el-popover
      v-if="!sheet"
      v-model:visible="open"
      trigger="click"
      placement="bottom-start"
      :width="360"
      popper-class="trust-pop"
    >
      <template #reference>
        <button
          type="button"
          :class="['badge', 'clickable', view.tone]"
          :aria-label="`${view.label}: why?`"
          @click.stop
        >
          <i class="dot" />{{ view.label
          }}<span v-if="withReason && reason" class="reason">{{ reason }}</span
          ><span class="why">?</span>
        </button>
      </template>
      <TrustExplain :case="props.case" @verify="verify" @ask="ask" />
    </el-popover>
    <template v-else>
      <button
        type="button"
        :class="['badge', 'clickable', view.tone]"
        :aria-label="`${view.label}: why?`"
        @click.stop="open = true"
      >
        <i class="dot" />{{ view.label
        }}<span v-if="withReason && reason" class="reason">{{ reason }}</span
        ><span class="why">?</span>
      </button>
      <el-drawer
        v-model="open"
        direction="btt"
        size="auto"
        :with-header="false"
        append-to-body
        class="trust-sheet"
      >
        <TrustExplain :case="props.case" @verify="verify" @ask="ask" />
      </el-drawer>
    </template>
  </template>
</template>

<script setup lang="ts">
import { computed, inject, ref } from 'vue'
import TrustExplain from './TrustExplain.vue'
import { failedSummary, trustView } from '@/lib/trust'
import { TRUST_ACTIONS } from '@/lib/trustActions'
import type { Case } from '@/types/api'

const props = defineProps<{
  case: Case
  compact?: boolean
  withReason?: boolean // name the failed check beside the label (the case header)
}>()
const actions = inject(TRUST_ACTIONS, null)
const view = computed(() => trustView(props.case))
const reason = computed(() => (view.value.verified ? '' : failedSummary(props.case)))
const sheet = computed(() => actions?.compact.value ?? false)
const open = ref(false)

function verify() {
  open.value = false
  actions?.verify(props.case.id)
}
function ask() {
  open.value = false
  actions?.ask(
    `Why is the ${props.case.airfoil} result at ${props.case.aoa_deg}° ${view.value.label.toLowerCase()}?`
  )
}
</script>

<style scoped>
.badge {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 11px;
  color: var(--text-2);
  white-space: nowrap;
}
.clickable {
  font: inherit;
  font-size: 11px;
  background: none;
  border: 1px solid transparent;
  border-radius: 10px;
  padding: 1px 6px 1px 4px;
  margin-left: -4px;
  cursor: pointer;
}
.clickable:hover,
.clickable:focus-visible {
  border-color: currentColor;
  outline: none;
}
.dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: currentColor;
  flex: none;
}
.reason {
  color: var(--text-2);
  margin-left: 4px;
}
.reason::before {
  content: '· ';
  color: var(--text-3);
}
.why {
  display: inline-grid;
  place-items: center;
  width: 13px;
  height: 13px;
  margin-left: 3px;
  border-radius: 50%;
  border: 1px solid currentColor;
  font-size: 9px;
  font-weight: 700;
  opacity: 0.7;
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
.info {
  color: var(--text-2);
}
/* phones: a bigger target for a finger */
@media (pointer: coarse) {
  .clickable {
    min-height: 32px;
    font-size: 12px;
    padding: 4px 10px 4px 8px;
  }
}
</style>

<style>
/* teleported out of the component, so not scoped */
.trust-pop.el-popover.el-popper {
  padding: 14px 16px;
  background: var(--panel-2);
  border-color: var(--line-2);
  max-height: min(70vh, 560px);
  overflow: auto;
}
.trust-sheet.el-drawer {
  background: var(--panel-2);
  border-radius: 14px 14px 0 0;
  max-height: 85dvh;
}
.trust-sheet .el-drawer__body {
  padding: 18px 18px calc(18px + env(safe-area-inset-bottom));
  overflow: auto;
}
</style>
