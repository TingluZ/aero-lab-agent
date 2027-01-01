<!-- Right rail: the study agent. Each reply shows the tools it ran (from message.meta.steps) and a
     table built by the backend from stored results, so every number here traces to a tool. -->
<template>
  <aside class="agent">
    <div class="head">
      <span class="eyebrow">Agent</span>
      <span class="tools">
        <button
          class="btn ghost"
          :disabled="!studyId"
          title="Start a new study: its own cases and its own conversation"
          @click="emit('new-study')"
        >
          New study
        </button>
        <button
          v-if="!fixed"
          class="btn ghost"
          title="Hide agent"
          aria-label="Hide agent"
          @click="emit('hide')"
        >
          »
        </button>
      </span>
    </div>
    <div ref="scroller" class="scroll">
      <!-- Fixed text, not an LLM reply: instant, costs no message, and holds no numbers, so the
           rule that every number shown comes from a stored result still holds. -->
      <p v-if="loading" class="loading-note">
        {{ loading }}
        <button v-if="loadFailed" class="btn ghost" @click="emit('retry')">Try again</button>
      </p>
      <div v-else-if="!messages.length && !sending" class="intro">
        <p class="hello">Hi, I'm the study agent.</p>
        <p>
          Ask me about a NACA 4-digit airfoil in plain words. I run a neural surrogate trained on
          CFD data, check each answer against its training range and its own consistency, and mark
          it <b class="ok">trusted</b>, <b class="warn">doubtful</b> or
          <b class="bad">out of range</b>.
          <template v-if="!guest">Doubtful cases can be checked with an OpenFOAM run.</template>
        </p>
        <p v-if="guest" class="note">
          As a guest you get the surrogate<template v-if="messagesLeft != null">
            and {{ messagesLeft }} message{{ messagesLeft === 1 ? '' : 's' }} left today</template
          >. Just type below, no setup needed.
        </p>
        <p v-else class="note">Just type below, no setup needed.</p>
        <p class="try">Try one:</p>
        <button
          v-for="s in suggestions"
          :key="s"
          class="suggest"
          :disabled="messagesLeft === 0"
          @click="emit('send', s)"
        >
          {{ s }}
        </button>
      </div>
      <div v-for="m in messages" :key="m.id" :class="['msg', m.role, m.kind]">
        <template v-if="m.role === 'user'">
          <div class="user-text">{{ m.content }}</div>
        </template>
        <template v-else>
          <ol v-if="m.meta?.steps?.length" class="steps">
            <li v-for="(s, i) in m.meta.steps" :key="i" :class="{ failed: s.ok === false }">
              <span class="tick">{{ s.ok === false ? '✗' : '✓' }}</span>
              <span class="verb">{{ toolLabel(s.tool) }}</span>
              <span class="args">{{ argSummary(s) }}</span>
            </li>
          </ol>
          <div class="text">{{ m.content }}</div>
          <table v-if="m.report?.rows?.length" class="rows num">
            <thead>
              <tr>
                <th>Airfoil</th>
                <th>α</th>
                <th>Cl</th>
                <th>Cd</th>
                <th>L/D</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="r in m.report.rows"
                :key="r.case_id"
                :class="{ out: !r.in_envelope }"
                @click="emit('select-case', r.case_id)"
              >
                <td>{{ r.airfoil.replace('NACA ', '') }}</td>
                <td>{{ r.aoa_deg }}°</td>
                <td>{{ fmt(r.cl, 3) }}</td>
                <td
                  :class="{ unverified: r.drag_validated === false }"
                  :title="r.drag_note ?? undefined"
                >
                  {{ fmt(r.cd, 4) }}
                </td>
                <td
                  :class="{ unverified: r.drag_validated === false }"
                  :title="r.drag_note ?? undefined"
                >
                  {{ fmt(coeff(r, 'l_over_d'), 1) }}
                </td>
              </tr>
            </tbody>
          </table>
          <div class="meta">
            <span>{{ m.model }}</span>
            <span v-if="m.meta?.latency_s">{{ m.meta.latency_s.toFixed(1) }} s</span>
            <span
              v-if="m.meta?.grounding"
              class="grounded"
              title="Every number in the reply was traced to a tool result"
              >numbers checked</span
            >
          </div>
        </template>
      </div>
      <div v-if="busy" class="msg assistant">
        <div class="working">
          <i /><i /><i /> Working <span class="num elapsed">{{ elapsed }} s</span>
        </div>
        <p v-if="elapsed >= 8" class="wait-hint">
          A new airfoil takes 20 to 30 s the first time while its mesh is prepared; another angle on
          it takes about 2 s.
        </p>
      </div>
      <p v-else-if="replyMissing" class="wait-hint">
        No reply arrived for this question. The server may have restarted while answering; send it
        again to retry.
      </p>
    </div>
    <div class="composer">
      <textarea
        ref="input"
        v-model="draft"
        rows="3"
        :disabled="busy || !!loading"
        placeholder="Ask the agent…  (Enter to send)"
        @keydown.enter.exact.prevent="send"
      />
      <div class="bar">
        <span class="chip num">{{ agentModel || 'agent' }}</span>
        <button
          class="btn primary send"
          :disabled="!draft.trim() || busy || !!loading"
          @click="send"
        >
          ↑
        </button>
      </div>
    </div>
  </aside>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { coeff, fmt } from '@/lib/trust'
import type { Message, ToolStep } from '@/types/api'

const props = defineProps<{
  studyId: number | null
  messages: Message[]
  sending: boolean
  agentModel: string | null
  fixed?: boolean // no hide button (the phone layout, where it is a tab of its own)
  guest?: boolean
  messagesLeft?: number | null // today's chat allowance, when there is a limit
  // when the study's last question was stored, if its reply is still being written and this page
  // isn't the one waiting for it (it was reloaded, or lost the request in the background)
  waitingSince?: number | null
  replyMissing?: boolean // the last question's wait is over and no reply came
  loading?: string | null // the studies haven't loaded yet: what to say instead of the welcome
  loadFailed?: boolean // loading gave up: offer to try again
}>()
const emit = defineEmits<{
  send: [text: string]
  'new-study': []
  retry: []
  'select-case': [id: number]
  hide: []
}>()
const draft = ref('')
const input = ref<HTMLTextAreaElement>()
const scroller = ref<HTMLDivElement>()
// Only airfoils in the backend's WARM_AIRFOILS (app/config.py), which the Studio prepares on open
// (POST /api/warm), so a first question answers in seconds rather than a minute.
const suggestions = [
  'Compare NACA 2412 and 4412 at 4 degrees, Re 3 million',
  'NACA 2412 from 0 to 10 degrees in steps of 2 at 50 m/s',
  'Can you trust NACA 0012 at 14 degrees and 40 m/s?'
]

const busy = computed(() => props.sending || props.waitingSince != null)

// seconds since the current question was sent, shown beside "Working"
const elapsed = ref(0)
let ticker = 0
watch(
  () => [props.sending, props.waitingSince] as const,
  ([sending, since]) => {
    window.clearInterval(ticker)
    const start = !sending && since != null ? since : Date.now()
    const tick = () => (elapsed.value = Math.max(0, Math.floor((Date.now() - start) / 1000)))
    tick()
    if (sending || since != null) ticker = window.setInterval(tick, 1000)
  },
  { immediate: true }
)
onBeforeUnmount(() => window.clearInterval(ticker))

const LABELS: Record<string, string> = {
  name_study: 'Named the study',
  check_training_range: 'Checked the training range',
  predict: 'Ran the surrogate',
  list_cases: 'Listed the cases',
  compare_cases: 'Compared cases'
}
const toolLabel = (tool: string) => LABELS[tool] ?? tool

function argSummary(s: ToolStep): string {
  const a = s.args as Record<string, unknown>
  if (s.tool === 'predict') {
    const angles = Array.isArray(a.aoa_deg) ? (a.aoa_deg as number[]) : [a.aoa_deg]
    const span =
      angles.length > 2
        ? `${angles[0]}…${angles.at(-1)}° (${angles.length})`
        : `${angles.join(', ')}°`
    const flow = a.u_inf != null ? `${a.u_inf} m/s` : a.reynolds != null ? `Re ${a.reynolds}` : ''
    return [a.airfoil, span, flow].filter(Boolean).join(' · ')
  }
  if (s.tool === 'name_study') return String(a.name ?? '')
  if (s.tool === 'compare_cases' && Array.isArray(a.case_ids)) return `${a.case_ids.length} cases`
  return ''
}

function send() {
  const text = draft.value.trim()
  if (!text || props.sending) return
  draft.value = ''
  emit('send', text)
}

/** Put a question in the message box for the user to send or edit (the trust panel's "Ask the
 *  agent"). It replaces an empty box only, so a half-written message is kept. */
function prefill(text: string) {
  if (!draft.value.trim()) draft.value = text
  nextTick(() => input.value?.focus())
}
defineExpose({ prefill })

watch(
  () => [props.messages.length, busy.value],
  () => nextTick(() => scroller.value && (scroller.value.scrollTop = scroller.value.scrollHeight))
)
</script>

<style scoped>
.tools {
  display: flex;
}
.loading-note {
  display: grid;
  justify-items: start;
  gap: 8px;
  margin: 8px 4px;
  color: var(--text-3);
}
/* drag not validated: muted, dotted underline, the note on hover */
td.unverified {
  opacity: 0.6;
  text-decoration: underline dotted;
  text-underline-offset: 3px;
  cursor: help;
}
.agent {
  display: flex;
  flex-direction: column;
  min-height: 0;
  border-left: 1px solid var(--line);
  background: var(--panel);
}
.head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 10px 10px 6px 16px;
}
.scroll {
  flex: 1;
  overflow-y: auto;
  padding: 4px 16px 16px;
}
.intro {
  display: grid;
  gap: 8px;
  color: var(--text-2);
}
.suggest {
  text-align: left;
  padding: 8px 10px;
  border: 1px solid var(--line-2);
  border-radius: var(--radius);
  background: transparent;
  color: var(--text);
  font: inherit;
  cursor: pointer;
}
.suggest:hover:not(:disabled) {
  border-color: var(--accent);
}
.suggest:disabled {
  opacity: 0.5;
  cursor: default;
}
.intro p {
  margin: 0;
  line-height: 1.55;
}
.intro .hello {
  color: var(--text);
  font-weight: 500;
}
.intro .ok {
  color: var(--ok);
  font-weight: 500;
}
.intro .bad {
  color: var(--bad);
  font-weight: 500;
}
.intro .warn {
  color: var(--warn);
  font-weight: 500;
}
.intro .note {
  font-size: 12px;
  color: var(--text-3);
}
.intro .try {
  margin-top: 6px;
  font-size: 12px;
  color: var(--text-3);
}
.elapsed {
  margin-left: 4px;
  color: var(--text-3);
  font-size: 11px;
}
.wait-hint {
  margin: 6px 0 0;
  font-size: 12px;
  color: var(--text-3);
}
.msg {
  margin-bottom: 18px;
  line-height: 1.55;
}
.user-text {
  padding: 9px 12px;
  border-radius: var(--radius);
  background: var(--panel-3);
  white-space: pre-wrap;
}
.text {
  white-space: pre-wrap;
}
.assistant.question .text {
  color: var(--warn);
}
.assistant.error .text {
  color: var(--bad);
}
.steps {
  list-style: none;
  margin: 0 0 8px;
  padding: 0;
  display: grid;
  gap: 3px;
  font-size: 12px;
}
.steps li {
  display: flex;
  gap: 7px;
  align-items: baseline;
  color: var(--text-3);
}
.tick {
  color: var(--accent);
  font-size: 11px;
}
.failed .tick {
  color: var(--bad);
}
.verb {
  color: var(--text-2);
}
.args {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-family: var(--mono);
  font-size: 11px;
}
.rows {
  width: 100%;
  margin-top: 8px;
  border-collapse: collapse;
  font-size: 11.5px;
}
.rows th {
  text-align: right;
  font-weight: 500;
  color: var(--text-3);
  padding: 3px 4px;
  border-bottom: 1px solid var(--line);
}
.rows td {
  text-align: right;
  padding: 3px 4px;
  border-bottom: 1px solid var(--line);
}
.rows th:first-child,
.rows td:first-child {
  text-align: left;
}
.rows tbody tr {
  cursor: pointer;
}
.rows tbody tr:hover {
  background: var(--panel-3);
}
.rows tr.out td {
  color: var(--warn);
}
.meta {
  display: flex;
  gap: 10px;
  margin-top: 6px;
  color: var(--text-3);
  font-size: 11px;
}
.grounded::before {
  content: '◆ ';
  color: var(--accent);
}
.working {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  color: var(--text-2);
}
.working i {
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: var(--accent);
  animation: blink 1.2s infinite;
}
.working i:nth-child(2) {
  animation-delay: 0.2s;
}
.working i:nth-child(3) {
  animation-delay: 0.4s;
}
@keyframes blink {
  0%,
  100% {
    opacity: 0.2;
  }
  50% {
    opacity: 1;
  }
}
.composer {
  margin: 0 12px 12px;
  border: 1px solid var(--line-2);
  border-radius: 8px;
  background: var(--panel-2);
}
.composer textarea {
  width: 100%;
  resize: none;
  border: 0;
  outline: 0;
  padding: 10px 12px 0;
  background: transparent;
  color: var(--text);
  font: inherit;
}
.bar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 6px 8px 8px 12px;
}
.chip {
  font-size: 11px;
  color: var(--text-3);
}
/* 16 px or more, or iOS zooms the page in when the box is tapped */
@media (pointer: coarse) {
  .composer textarea {
    font-size: 16px;
  }
}
.send {
  width: 30px;
  justify-content: center;
  padding: 0;
  font-size: 15px;
}
</style>
