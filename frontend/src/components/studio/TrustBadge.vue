<!-- The trust gate's verdict for one case, with its checks in the tooltip. -->
<template>
  <span :class="['badge', view.tone]" :title="tooltip">
    <i class="dot" />{{ compact ? '' : view.label }}
  </span>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { trustView } from '@/lib/trust'
import type { Case } from '@/types/api'

const props = defineProps<{ case: Case; compact?: boolean }>()
const view = computed(() => trustView(props.case))
const tooltip = computed(() =>
  [
    view.value.label,
    ...view.value.reasons.map(
      (r) => `${r.passed ? '✓' : '✗'} ${r.check}${r.detail ? `: ${r.detail}` : ''}`
    )
  ].join('\n')
)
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
.dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: currentColor;
  flex: none;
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
</style>
