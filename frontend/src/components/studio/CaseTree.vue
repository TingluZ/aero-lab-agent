<!-- Left rail: studies, each opening to its cases. A case row shows its inputs and a trust dot. -->
<template>
  <aside class="tree">
    <div class="head">
      <span class="eyebrow">Studies</span>
      <span class="tools">
        <button
          class="btn ghost icon"
          :title="creating ? 'Creating a study…' : 'New study'"
          aria-label="New study"
          :aria-busy="creating"
          :disabled="creating"
          @click="emit('new-study')"
        >
          <span v-if="creating" class="spinner" />
          <template v-else>＋</template>
        </button>
        <button
          v-if="!fixed"
          class="btn ghost icon"
          title="Hide studies"
          aria-label="Hide studies"
          @click="emit('hide')"
        >
          «
        </button>
      </span>
    </div>
    <div class="scroll">
      <div v-for="s in studies" :key="s.id" class="study">
        <button
          :class="['row', 'study-row', { on: s.id === studyId }]"
          @click="emit('select-study', s.id)"
        >
          <span class="caret">{{ s.id === studyId ? '▾' : '▸' }}</span>
          <span class="name">{{ s.name }}</span>
          <span v-if="s.id === studyId" class="count num">{{ cases.length }}</span>
        </button>
        <div v-if="s.id === studyId" class="cases">
          <p v-if="!cases.length" class="empty">No cases yet. Ask the agent or set parameters.</p>
          <button
            v-for="c in cases"
            :key="c.id"
            :class="['row', 'case-row', { on: c.id === caseId }]"
            @click="emit('select-case', c.id)"
          >
            <TrustBadge :case="c" compact />
            <span class="name">{{ c.airfoil }}</span>
            <span class="meta num">{{ c.aoa_deg }}° · {{ c.u_inf }}</span>
            <span v-if="c.id === baselineId" class="tag">BASE</span>
          </button>
        </div>
      </div>
      <p v-if="!studies.length" class="empty">No studies yet.</p>
    </div>
    <div class="foot">
      <div class="eyebrow">Models</div>
      <div class="model">
        <span>Surrogate</span><span class="num">{{ surrogate }}</span>
      </div>
      <div class="model">
        <span>Agent</span><span class="num">{{ agentModel || '–' }}</span>
      </div>
    </div>
  </aside>
</template>

<script setup lang="ts">
import TrustBadge from './TrustBadge.vue'
import type { Case, Study } from '@/types/api'

defineProps<{
  studies: Study[]
  studyId: number | null
  cases: Case[]
  caseId: number | null
  baselineId: number | null
  surrogate: string
  agentModel: string | null
  fixed?: boolean // no hide button (the phone layout, where it is a tab of its own)
  creating?: boolean // a new study is on its way: show it on the + and ignore repeat clicks
}>()
const emit = defineEmits<{
  hide: []
  'select-study': [id: number]
  'select-case': [id: number]
  'new-study': []
}>()
</script>

<style scoped>
.tree {
  display: flex;
  flex-direction: column;
  min-height: 0;
  border-right: 1px solid var(--line);
  background: var(--panel);
}
.head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 10px 10px 6px 14px;
}
.tools {
  display: flex;
}
.icon {
  width: 26px;
  padding: 0;
  justify-content: center;
  font-size: 15px;
}
.scroll {
  flex: 1;
  overflow-y: auto;
  padding: 0 6px 10px;
}
.row {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  height: 28px;
  padding: 0 8px;
  border: 0;
  border-radius: 5px;
  background: transparent;
  color: var(--text-2);
  font: inherit;
  text-align: left;
  cursor: pointer;
}
.row:hover {
  background: var(--panel-3);
  color: var(--text);
}
.row.on {
  background: var(--panel-3);
  color: var(--text);
}
.case-row.on {
  box-shadow: inset 2px 0 0 var(--accent);
}
.caret {
  width: 10px;
  color: var(--text-3);
  font-size: 10px;
}
.name {
  flex: 1;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.study-row .name {
  font-weight: 500;
}
.cases {
  margin: 2px 0 6px 14px;
  border-left: 1px solid var(--line);
  padding-left: 4px;
}
.meta,
.count {
  color: var(--text-3);
  font-size: 11px;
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
.empty {
  padding: 6px 10px;
  color: var(--text-3);
  font-size: 12px;
}
.foot {
  border-top: 1px solid var(--line);
  padding: 10px 14px 12px;
  display: grid;
  gap: 5px;
}
.model {
  display: flex;
  justify-content: space-between;
  gap: 8px;
  color: var(--text-2);
  font-size: 11.5px;
}
.model .num {
  color: var(--text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
</style>
