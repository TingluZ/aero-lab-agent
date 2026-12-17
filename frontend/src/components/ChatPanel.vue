<!-- Chat with the study agent. The reply's text is the model's; the table under it is built by
     the backend from stored results, so the numbers in it never come from the LLM. -->
<template>
  <div class="chat">
    <div ref="scroller" class="messages">
      <p v-if="!messages.length" class="hint">
        Ask for a prediction, e.g. "NACA 2412 from 0 to 10 degrees in steps of 2 at Re 3 million",
        or "compare NACA 2412 and 4412 at 4 degrees, 50 m/s".
      </p>
      <div v-for="m in messages" :key="m.id" :class="['msg', m.role, m.kind]">
        <div class="bubble">{{ m.content }}</div>
        <el-table
          v-if="m.report?.rows?.length"
          :data="m.report.rows"
          size="small"
          class="report"
          max-height="220"
        >
          <el-table-column prop="airfoil" label="Airfoil" width="90" />
          <el-table-column prop="aoa_deg" label="α (deg)" width="60" />
          <el-table-column label="Re" width="65">
            <template #default="{ row }">{{ (row.reynolds / 1e6).toFixed(2) }}M</template>
          </el-table-column>
          <el-table-column label="Cl" width="60">
            <template #default="{ row }">{{ row.cl.toFixed(3) }}</template>
          </el-table-column>
          <el-table-column label="Cd" width="70">
            <template #default="{ row }">{{ row.cd.toFixed(4) }}</template>
          </el-table-column>
          <el-table-column label="L/D" width="55">
            <template #default="{ row }">{{ row.l_over_d?.toFixed(1) }}</template>
          </el-table-column>
          <el-table-column label="Trust" min-width="80">
            <template #default="{ row }">
              <el-tag v-if="row.in_envelope" size="small" type="success">in range</el-tag>
              <el-tag v-else size="small" type="warning">outside</el-tag>
            </template>
          </el-table-column>
        </el-table>
        <div v-if="m.role === 'assistant'" class="meta">
          {{ m.model }}<span v-if="m.meta?.latency_s"> · {{ m.meta.latency_s.toFixed(1) }} s</span>
          <span v-if="m.meta?.grounding"> · numbers checked</span>
        </div>
      </div>
      <div v-if="sending" class="msg assistant"><div class="bubble">Thinking…</div></div>
    </div>
    <el-input
      v-model="draft"
      type="textarea"
      :autosize="{ minRows: 2, maxRows: 5 }"
      placeholder="Ask the agent (Enter to send, Shift+Enter for a new line)"
      :disabled="sending"
      @keydown.enter.exact.prevent="send"
    />
  </div>
</template>

<script setup>
import { nextTick, ref, watch } from 'vue'
import { chatApi, listMessagesApi } from '@/api/studies'

const props = defineProps({ studyId: { type: Number, required: true } })
const emit = defineEmits(['changed'])
const messages = ref([])
const draft = ref('')
const sending = ref(false)
const scroller = ref(null)

async function load() {
  const res = await listMessagesApi(props.studyId)
  if (res.code === 200) messages.value = res.data
  scrollDown()
}

async function send() {
  const text = draft.value.trim()
  if (!text || sending.value) return
  sending.value = true
  messages.value.push({ id: `pending-${Date.now()}`, role: 'user', kind: 'text', content: text })
  draft.value = ''
  scrollDown()
  try {
    const res = await chatApi(props.studyId, text)
    if (res.code === 200) emit('changed') // the agent may have added cases or renamed the study
  } finally {
    sending.value = false
    await load()
  }
}

function scrollDown() {
  nextTick(() => scroller.value && (scroller.value.scrollTop = scroller.value.scrollHeight))
}

watch(() => props.studyId, load, { immediate: true })
</script>

<style scoped>
.chat {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.messages {
  height: 420px;
  overflow-y: auto;
  padding-right: 4px;
}
.hint {
  color: #999;
  font-size: 13px;
}
.msg {
  margin-bottom: 12px;
  display: flex;
  flex-direction: column;
}
.msg.user {
  align-items: flex-end;
}
.bubble {
  max-width: 90%;
  padding: 8px 12px;
  border-radius: 8px;
  white-space: pre-wrap;
  line-height: 1.5;
}
.user .bubble {
  background: #ecf5ff;
}
.assistant .bubble {
  background: #f4f4f5;
}
.assistant.question .bubble {
  background: #fdf6ec;
}
.assistant.error .bubble {
  background: #fef0f0;
}
.report {
  margin-top: 6px;
}
.meta {
  color: #aaa;
  font-size: 11px;
  margin-top: 2px;
}
</style>
