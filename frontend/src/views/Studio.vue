<!-- The workstation: studies and cases on the left, the flow field in the middle with the
     parameter panel, charts and variant cards under it, the agent on the right.
     On a narrow screen (`compact`) the same panels are shown one at a time, picked from a tab bar
     at the bottom: Agent, Flow (the viewport), Charts (parameters and charts) and Cases (studies
     and case cards). -->
<template>
  <div
    :class="['studio', { compact }, `pane-${pane}`]"
    :style="
      compact ? undefined : { gridTemplateColumns: `${size.left}px minmax(0, 1fr) ${size.right}px` }
    "
  >
    <header class="topbar">
      <div class="brand">
        <svg viewBox="0 0 24 24" class="logo">
          <path d="M2 14c5-6 14-7 20-3-6-1-13 0-20 3z" />
          <path d="M2 14c6 1 13 1 20-3" />
        </svg>
        <span>AERO<b>LAB</b></span>
      </div>
      <nav class="crumbs">
        <template v-if="loadState === 'ready' || study">
          <span>{{ study?.name ?? 'No study' }}</span>
          <!-- reconnecting with a study still on screen: say so, or it looks stuck -->
          <span v-if="loadState === 'loading'" class="load-note">
            · {{ reconnecting ? 'Reconnecting…' : 'Loading…' }}
          </span>
          <template v-else-if="loadState === 'failed'">
            <span class="load-note bad">· Can't connect</span>
            <button class="linkish" @click="openStudio">Try again</button>
          </template>
        </template>
        <template v-else-if="loadState === 'failed'">
          <span class="load-note bad">Can't connect</span>
          <button class="linkish" @click="openStudio">Try again</button>
        </template>
        <span v-else class="load-note">{{ reconnecting ? 'Reconnecting…' : 'Loading…' }}</span>
        <template v-if="selected && !compact"
          ><i>/</i><span class="num">{{ caseLabel(selected) }}</span></template
        >
      </nav>
      <div class="right">
        <span
          v-if="usage?.chat_limit_per_day != null"
          class="quota"
          :title="
            isGuest ? `Guest session: the surrogate only. For OpenFOAM runs, ${usage.contact}.` : ''
          "
          ><template v-if="compact"
            >{{ Math.max(0, usage.chat_limit_per_day - usage.chat_used_today) }}/{{
              usage.chat_limit_per_day
            }}
            msgs</template
          ><template v-else
            >{{ isGuest ? 'Guest · ' : ''
            }}{{ Math.max(0, usage.chat_limit_per_day - usage.chat_used_today) }} of
            {{ usage.chat_limit_per_day }} messages left today</template
          ></span
        >
        <span class="status"><i class="live" />API</span>
        <el-dropdown trigger="click" @command="onUserCommand">
          <button class="btn ghost user">{{ userInfo?.name ?? 'Account' }} ▾</button>
          <template #dropdown>
            <el-dropdown-menu>
              <template v-if="!isGuest">
                <el-dropdown-item command="profile">Profile</el-dropdown-item>
                <el-dropdown-item command="password">Change password</el-dropdown-item>
              </template>
              <template v-if="userInfo?.role === 'admin'">
                <el-dropdown-item command="user">Users</el-dropdown-item>
                <el-dropdown-item command="costs">Costs</el-dropdown-item>
              </template>
              <el-dropdown-item divided command="logout">Log out</el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
      </div>
    </header>

    <button
      v-if="!compact && !layout.leftOpen"
      class="rail left"
      title="Show studies"
      @click="layout.leftOpen = true"
    >
      » <span class="eyebrow">Studies</span>
    </button>
    <CaseTree
      v-else
      v-show="!compact || pane === 'cases'"
      class="left"
      :studies="studies"
      :study-id="studyId"
      :cases="cases"
      :case-id="caseId"
      :baseline-id="baselineId"
      :surrogate="surrogateName"
      :agent-model="agentModel"
      :fixed="compact"
      :creating="creatingStudy"
      @select-study="selectStudy"
      @select-case="pickCase"
      @new-study="newStudy"
      @hide="layout.leftOpen = false"
    />

    <main
      class="center"
      :style="
        compact ? undefined : { gridTemplateRows: `minmax(0, 1fr) ${size.dock}px ${size.strip}px` }
      "
    >
      <section v-show="!compact || pane === 'flow'" class="viewport">
        <FieldViewer
          ref="viewer"
          :key="viewerKey"
          :field="field"
          :quantity="quantity"
          :range="range"
          :colormap="quantityDef.diverging ? 'diverging' : 'sequential'"
          :outline="outline"
          :aoa-deg="selected?.aoa_deg ?? 0"
          :mode="mode"
          :streamlines="streamlines"
          :station="showStation ? station : null"
          @probe="probe = $event"
          @update:station="station = $event"
          @context-lost="viewerKey++"
        />

        <div class="overlay top-left">
          <div v-if="selected" class="case-head">
            <div class="case-title">{{ selected.airfoil }}</div>
            <div class="case-sub num">
              α {{ selected.aoa_deg }}° · {{ selected.u_inf }} m/s · Re
              {{ (reynolds(selected.u_inf) / 1e6).toFixed(2) }}M
            </div>
            <div class="case-tags">
              <TrustBadge :case="selected" with-reason />
              <span class="src num">{{ latest(selected)?.source }}</span>
            </div>
          </div>
        </div>

        <div class="overlay toolbar">
          <div class="seg" title="Field quantity">
            <button
              v-for="q in QUANTITIES"
              :key="q.key"
              :class="{ on: quantity === q.key }"
              :disabled="!!field && !field.has(q.key)"
              :title="q.help"
              @click="quantity = q.key"
            >
              {{ q.label }}
            </button>
          </div>
          <div class="seg">
            <button :class="{ on: mode === '2d' }" @click="mode = '2d'">2D</button>
            <button :class="{ on: mode === '3d' }" @click="mode = '3d'">3D</button>
          </div>
          <div class="seg">
            <button
              :class="{ on: streamlines }"
              title="Streamlines"
              @click="streamlines = !streamlines"
            >
              ≋
            </button>
            <button title="Reset view" @click="viewer?.resetView()">⟲</button>
          </div>
        </div>

        <div v-if="selected && !field && !loadingField" class="overlay notice">
          <div class="eyebrow">No flow field</div>
          <p>
            This case was predicted by <b>{{ latest(selected)?.source }}</b
            >, which gives coefficients only. Fields come from the GNN surrogate.
          </p>
        </div>
        <div v-if="!selected" class="overlay notice">
          <div class="eyebrow">Nothing here yet</div>
          <p>
            Ask the agent for a prediction, or set an airfoil in the parameter panel and run the
            surrogate. Results show here.
          </p>
          <button v-if="compact || !layout.rightOpen" class="btn primary start" @click="openAgent">
            Ask the agent
          </button>
        </div>

        <div v-if="field?.has(quantity)" class="overlay legend">
          <div class="legend-head">
            <span
              >{{ quantityDef.label
              }}<small v-if="quantityDef.unit"> [{{ quantityDef.unit }}]</small></span
            >
          </div>
          <div class="num probe">
            <template v-if="probe">
              x {{ probe.x.toFixed(3) }} · y {{ probe.y.toFixed(3) }} →
              <b>{{ probe.value.toPrecision(4) }}</b>
            </template>
            <template v-else>{{ compact ? 'tap' : 'point at' }} the flow to read it</template>
          </div>
          <div
            class="bar"
            :style="{ background: cssGradient(quantityDef.diverging ? 'diverging' : 'sequential') }"
          />
          <div class="ticks num">
            <span>{{ range[0].toPrecision(3) }}</span>
            <span>{{ ((range[0] + range[1]) / 2).toPrecision(3) }}</span>
            <span>{{ range[1].toPrecision(3) }}</span>
          </div>
        </div>

        <div v-if="selected && latest(selected)" class="overlay coeff">
          <div class="eyebrow">
            {{ baseline && baseline.id !== selected.id ? 'vs base' : 'Coefficients' }}
          </div>
          <div v-for="k in coeffKeys" :key="k.key" class="coeff-row num">
            <span class="k">{{ k.label }}</span>
            <span class="v">{{ fmt(coeff(latest(selected), k.key), k.digits) }}</span>
            <span v-if="baselineDelta(k.key) != null" :class="['d', deltaTone(k.key)]">
              {{ baselineDelta(k.key)! >= 0 ? '+' : '' }}{{ fmt(baselineDelta(k.key), k.digits) }}
            </span>
          </div>
          <div v-if="baseline && baseline.id !== selected.id" class="base-name num">
            base: {{ caseLabel(baseline) }}
          </div>
        </div>
      </section>

      <section
        v-show="!compact || pane === 'charts'"
        class="dock"
        :style="compact ? undefined : { gridTemplateColumns: `${size.params}px minmax(0, 1fr)` }"
      >
        <PanelDivider
          v-if="!compact"
          axis="x"
          label="Parameters width"
          :style="{ left: `${size.params}px`, top: 0, bottom: 0 }"
          @start="dragFrom = size.params"
          @move="resize('params', dragFrom, $event)"
          @reset="reset('params')"
        />
        <div class="panel params-panel">
          <div class="panel-head"><span class="eyebrow">Parameters</span></div>
          <ParameterPanel :source="selected" :busy="running" @run="runCase" />
        </div>
        <div class="panel charts">
          <div class="panel-head">
            <div class="tabs">
              <button :class="{ on: chartTab === 'cp' }" @click="chartTab = 'cp'">
                {{ quantity === 'cp' ? 'Surface Cp' : `${quantityDef.label} profile` }}
              </button>
              <button :class="{ on: chartTab === 'lift' }" @click="chartTab = 'lift'">
                Lift curve
              </button>
              <button
                :class="{ on: chartTab === 'cfd' }"
                title="Residuals and Cl/Cd of this case's OpenFOAM run"
                @click="chartTab = 'cfd'"
              >
                CFD run<i v-if="selected && activeJob(selected)" class="live-dot" />
              </button>
            </div>
          </div>
          <div class="chart-body">
            <template v-if="chartTab === 'cp'">
              <p v-if="!fieldPayload || !field" class="chart-empty">
                This chart needs a flow field (GNN surrogate).
              </p>
              <CpChart
                v-else-if="quantity === 'cp'"
                :surface="fieldPayload.surface"
                :baseline="shownBaseline?.payload.surface"
                :surface-label="ownLabel"
                :baseline-label="baselineLabel"
              />
              <ProfileChart
                v-else
                v-model:station="station"
                :field="field"
                :baseline="shownBaseline?.field ?? null"
                :quantity="quantityDef"
                :label="ownLabel"
                :baseline-label="baselineLabel"
              />
            </template>
            <ConvergenceChart
              v-else-if="chartTab === 'cfd'"
              :key="`${caseId}:${selected?.jobs.at(-1)?.id}`"
              :conv="convergence"
              :job="selected?.jobs.at(-1)"
              :disabled="!selected"
              :locked="cfdLocked"
              @run="caseId != null && verify(caseId, $event)"
            />
            <LiftCurve v-else :cases="cases" :selected-id="caseId" @select="selectCase" />
          </div>
        </div>
      </section>

      <section v-show="!compact || pane === 'cases'" class="variants">
        <VariantStrip
          :cases="cases"
          :selected-id="caseId"
          :baseline-id="baselineId"
          :can-verify="!cfdLocked"
          :vertical="compact"
          @select="pickCase"
          @baseline="setBaseline"
          @verify="verify"
          @open-cfd="openCfd"
        />
      </section>

      <PanelDivider
        v-if="!compact"
        axis="y"
        label="Chart height"
        :style="{ bottom: `${size.dock + size.strip}px`, left: 0, right: 0 }"
        @start="dragFrom = size.dock"
        @move="resize('dock', dragFrom, -$event)"
        @reset="reset('dock')"
      />
      <PanelDivider
        v-if="!compact"
        axis="y"
        label="Case cards height"
        :style="{ bottom: `${size.strip}px`, left: 0, right: 0 }"
        @start="dragFrom = size.strip"
        @move="resize('strip', dragFrom, -$event)"
        @reset="reset('strip')"
      />
    </main>

    <button
      v-if="!compact && !layout.rightOpen"
      class="rail right-rail"
      title="Show agent"
      @click="layout.rightOpen = true"
    >
      « <span class="eyebrow">Agent</span>
    </button>
    <!-- v-show, not v-if: hiding the agent keeps a half-written message -->
    <AgentPanel
      ref="agentPanel"
      v-show="compact ? pane === 'agent' : layout.rightOpen"
      class="right-rail"
      :study-id="studyId"
      :messages="messages"
      :sending="sending"
      :waiting-since="waitingSince"
      :reply-missing="replyMissing"
      :loading="loadNote"
      :load-failed="loadState === 'failed'"
      :creating-study="creatingStudy"
      :agent-model="agentModel"
      :fixed="compact"
      :guest="isGuest"
      :messages-left="messagesLeft"
      @send="sendChat"
      @retry="openStudio"
      @new-study="newStudy"
      @select-case="pickCase"
      @hide="layout.rightOpen = false"
    />

    <PanelDivider
      v-if="!compact && layout.leftOpen"
      axis="x"
      label="Studies width"
      :style="{ left: `${size.left}px`, top: '44px', bottom: 0 }"
      @start="dragFrom = size.left"
      @move="resize('left', dragFrom, $event)"
      @reset="reset('left')"
    />
    <PanelDivider
      v-if="!compact && layout.rightOpen"
      axis="x"
      label="Agent width"
      :style="{ left: `calc(100% - ${size.right}px)`, top: '44px', bottom: 0 }"
      @start="dragFrom = size.right"
      @move="resize('right', dragFrom, -$event)"
      @reset="reset('right')"
    />

    <nav v-if="compact" class="tabbar">
      <button
        v-for="t in PANES"
        :key="t.key"
        :class="{ on: pane === t.key }"
        :aria-current="pane === t.key ? 'page' : undefined"
        @click="show(t.key)"
      >
        {{ t.label }}<i v-if="unseen.has(t.key)" class="new-dot" />
      </button>
    </nav>
  </div>
</template>

<script setup lang="ts">
import {
  computed,
  nextTick,
  onBeforeUnmount,
  onMounted,
  provide,
  reactive,
  ref,
  shallowRef,
  watch
} from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage } from 'element-plus'
import router from '@/router'
import { logout } from '@/utils/auth'
import { getUsageApi } from '@/api/user'
import { useUser } from '@/utils/user'
import AgentPanel from '@/components/studio/AgentPanel.vue'
import CaseTree from '@/components/studio/CaseTree.vue'
import ConvergenceChart from '@/components/studio/ConvergenceChart.vue'
import CpChart from '@/components/studio/CpChart.vue'
import FieldViewer from '@/components/studio/FieldViewer.vue'
import LiftCurve from '@/components/studio/LiftCurve.vue'
import PanelDivider from '@/components/studio/PanelDivider.vue'
import ParameterPanel from '@/components/studio/ParameterPanel.vue'
import ProfileChart from '@/components/studio/ProfileChart.vue'
import TrustBadge from '@/components/studio/TrustBadge.vue'
import { TRUST_ACTIONS } from '@/lib/trustActions'
import VariantStrip from '@/components/studio/VariantStrip.vue'
import {
  chatApi,
  createCaseApi,
  createStudyApi,
  warmApi,
  getConvergenceApi,
  getFieldApi,
  listCasesApi,
  listMessagesApi,
  listStudiesApi,
  verifyCaseApi
} from '@/api/studies'
import { autoRange, FlowField, outlineFromSurface, QUANTITIES } from '@/lib/field'
import { cssGradient } from '@/lib/colormap'
import { useLayout } from '@/lib/layout'
import { airfoilOutline } from '@/lib/naca'
import { caseLabel, coeff, fmt, latest, reynolds } from '@/lib/trust'
import type {
  Case,
  Convergence,
  FieldPayload,
  Job,
  Message,
  Study,
  VerifyOptions
} from '@/types/api'

const { userInfo } = useUser()
// Today's usage against the demo's daily limits (GET /api/user/usage)
const usage = ref<{
  role: string
  can_run_openfoam: boolean
  openfoam_note: string | null
  chat_used_today: number
  chat_limit_per_day: number | null
  contact: string
} | null>(null)
const messagesLeft = computed(() =>
  usage.value?.chat_limit_per_day != null
    ? Math.max(0, usage.value.chat_limit_per_day - usage.value.chat_used_today)
    : null
)
const isGuest = computed(() => (usage.value?.role ?? userInfo.value?.role) === 'guest')
// Why this account can't start OpenFOAM runs (guests, or a deployment without the solver)
const cfdLocked = computed(() => {
  if (isGuest.value)
    return `OpenFOAM runs need an account. Guests get the surrogate only; for an account, ${usage.value?.contact ?? 'contact the site owner'}.`
  if (usage.value?.can_run_openfoam === false)
    return usage.value.openfoam_note ?? 'OpenFOAM runs are not available.'
  return undefined
})
async function loadUsage() {
  // the response interceptor unwraps axios responses to the API's {code, data} envelope
  const res = (await getUsageApi().catch(() => null)) as { code?: number; data?: any } | null
  if (res?.code === 200) usage.value = res.data
}
const route = useRoute()
const { wanted: layout, size, compact, resize, reset } = useLayout()
let dragFrom = 0 // the panel's size when the current drag began

// --- the phone layout: one panel at a time ----------------------------------------------------
const PANES = [
  { key: 'agent', label: 'Agent' },
  { key: 'flow', label: 'Flow' },
  { key: 'charts', label: 'Charts' },
  { key: 'cases', label: 'Cases' }
] as const
type Pane = (typeof PANES)[number]['key']
const pane = ref<Pane>('agent')
const unseen = reactive(new Set<Pane>()) // tabs with something new since they were last open
function show(p: Pane) {
  pane.value = p
  unseen.delete(p)
}

const studies = ref<Study[]>([])
const studyId = ref<number | null>(null)
const cases = ref<Case[]>([])
const caseId = ref<number | null>(null)
const messages = ref<Message[]>([])
const sending = ref(false)
const running = ref(false)

const fieldPayload = shallowRef<FieldPayload | null>(null)
const field = shallowRef<FlowField | null>(null)
const baselineData = shallowRef<{ payload: FieldPayload; field: FlowField } | null>(null)
const loadingField = ref(false)
const quantity = ref('cp')
const mode = ref<'2d' | '3d'>('2d')
const streamlines = ref(true)
const probe = ref<{ x: number; y: number; value: number } | null>(null)
const chartTab = ref<'cp' | 'lift' | 'cfd'>('cp')
const convergence = shallowRef<Convergence | null>(null)
const station = ref(0.5) // x/c of the profile line
const viewer = ref<InstanceType<typeof FieldViewer>>()
const viewerKey = ref(0) // bumped to rebuild the viewer when its WebGL context is gone for good

const study = computed(() => studies.value.find((s) => s.id === studyId.value) ?? null)
const selected = computed(() => cases.value.find((c) => c.id === caseId.value) ?? null)
const quantityDef = computed(() => QUANTITIES.find((q) => q.key === quantity.value)!)
const range = computed<[number, number]>(() =>
  field.value?.has(quantity.value)
    ? autoRange(field.value.scalar(quantity.value).values, quantityDef.value.diverging)
    : [-1, 1]
)
const outline = computed<[number, number][]>(() => {
  if (fieldPayload.value) return outlineFromSurface(fieldPayload.value.surface)
  return selected.value ? airfoilOutline(selected.value.airfoil) : []
})
const agentModel = computed(
  () => [...messages.value].reverse().find((m) => m.role === 'assistant' && m.model)?.model ?? null
)
const surrogateName = computed(() => (selected.value && latest(selected.value)?.source) || '–')

// --- baseline: one per study, remembered in the browser ----------------------------------------
const baselineKey = (id: number) => `aero-lab:baseline:${id}`
const baselineId = ref<number | null>(null)
const baseline = computed(() => cases.value.find((c) => c.id === baselineId.value) ?? null)
function setBaseline(id: number) {
  baselineId.value = id
  if (studyId.value) localStorage.setItem(baselineKey(studyId.value), String(id))
}
// The base is drawn dashed on every case but itself.
const shownBaseline = computed(() =>
  baselineId.value !== caseId.value ? baselineData.value : null
)
// Name the angle too: in an angle sweep every case is the same airfoil.
const chartLabel = (c: Case, source?: string) => {
  const speed = baseline.value?.u_inf !== selected.value?.u_inf ? ` ${c.u_inf} m/s` : ''
  return `${c.airfoil} ${c.aoa_deg}°${speed} · ${source}`
}
const ownLabel = computed(() =>
  selected.value ? chartLabel(selected.value, fieldPayload.value?.source) : ''
)
const baselineLabel = computed(() =>
  baseline.value
    ? `base: ${chartLabel(baseline.value, baselineData.value?.payload.source)}`
    : undefined
)
const showStation = computed(
  () => chartTab.value === 'cp' && quantity.value !== 'cp' && !!field.value?.has(quantity.value)
)

const coeffKeys = [
  { key: 'cl', label: 'Cl', digits: 3, higherIsBetter: true },
  { key: 'cd', label: 'Cd', digits: 4, higherIsBetter: false },
  { key: 'l_over_d', label: 'L/D', digits: 1, higherIsBetter: true }
] as const
type CoeffKey = (typeof coeffKeys)[number]['key']
function baselineDelta(key: CoeffKey): number | null {
  const s = coeff(selected.value && latest(selected.value), key)
  const b = coeff(
    baseline.value && baseline.value.id !== selected.value?.id ? latest(baseline.value) : null,
    key
  )
  return s != null && b != null ? s - b : null
}
function deltaTone(key: CoeffKey) {
  const d = baselineDelta(key)
  const better = coeffKeys.find((k) => k.key === key)!.higherIsBetter
  return d == null || d === 0 ? '' : d > 0 === better ? 'up' : 'down'
}

// --- loading -----------------------------------------------------------------------------------
async function loadStudies(quiet = false): Promise<boolean> {
  const res = await listStudiesApi(quiet).catch(() => null)
  if (res?.code !== 200) return false
  studies.value = res.data
  return true
}

// `preferCase`: select this case if the study has it (a refresh, a queued run), else the newest.
// Returns false when the cases or messages didn't load (what was on screen stays). `quiet`: no
// error toast, for retries and background refreshes.
async function selectStudy(
  id: number,
  preferCase: number | null = null,
  quiet = false
): Promise<boolean> {
  studyId.value = id
  const [c, m] = await Promise.all([
    listCasesApi(id, quiet).catch(() => null),
    listMessagesApi(id, quiet).catch(() => null)
  ])
  if (studyId.value !== id) return false // another study was opened meanwhile
  if (c?.code === 200) cases.value = c.data
  if (m?.code === 200) messages.value = m.data
  if (c?.code !== 200 || m?.code !== 200) return false
  followPendingQuestion()
  const stored = Number(localStorage.getItem(baselineKey(id)))
  baselineId.value = cases.value.some((x) => x.id === stored)
    ? stored
    : (cases.value[0]?.id ?? null)
  const next =
    preferCase != null && cases.value.some((x) => x.id === preferCase)
      ? preferCase
      : cases.value.at(-1)?.id
  if (next != null) await selectCase(next)
  else {
    clearField()
    rememberView()
  }
  return true
}

// --- opening the Studio, and coming back to it -------------------------------------------------
// A phone often reloads a page that sat in the background, and the reload can reach a server that
// has scaled to zero and is still starting. So the first load is retried, and until it succeeds
// the Studio says it is loading rather than showing the empty first-visit welcome as if there
// were no studies. Chat and Run surrogate wait for it too, so they can't start a new study that
// hides the one being loaded.
type LoadState = 'loading' | 'ready' | 'failed'
const loadState = ref<LoadState>('loading')
const reconnecting = ref(false) // the first try failed and the Studio is trying again
const RETRY_S = [2, 4, 8, 15] // waits between tries: about half a minute, plus the tries themselves
const loadNote = computed(() =>
  loadState.value === 'ready'
    ? null
    : loadState.value === 'failed'
      ? "Can't reach the server right now."
      : reconnecting.value
        ? 'Reconnecting to the server…'
        : 'Loading your studies…'
)
const sleep = (ms: number) => new Promise((done) => window.setTimeout(done, ms))

async function loadOnce(): Promise<boolean> {
  if (!(await loadStudies(true))) return false
  const view = savedView()
  // GET /api/studies lists the newest first
  const id = studies.value.some((s) => s.id === view.study) ? view.study : studies.value[0]?.id
  return id == null || (await selectStudy(id, view.case, true))
}

// The load in progress, if any: a second caller waits for the same one.
let opening: Promise<void> | null = null
function openStudio(): Promise<void> {
  opening ??= loadWithRetries().finally(() => (opening = null))
  return opening
}
async function loadWithRetries() {
  loadState.value = 'loading'
  reconnecting.value = false
  for (let attempt = 0; ; attempt++) {
    if (await loadOnce()) {
      loadState.value = 'ready'
      break
    }
    if (attempt === RETRY_S.length) {
      loadState.value = 'failed'
      break
    }
    reconnecting.value = true
    await sleep(RETRY_S[attempt]! * 1000)
  }
  loadUsage()
}

// Ready to create a study: the studies are loaded, or a load (started now if none is running)
// gets there. Without this a click during a reconnect would do nothing at all.
async function whenReady(): Promise<boolean> {
  if (loadState.value !== 'ready') await openStudio()
  return loadState.value === 'ready'
}

// Back from another app or tab without a reload: catch up on what changed meanwhile (an answer
// that finished, a run). A short glance away needs nothing.
const AWAY_MS = 20_000
let hiddenAt: number | null = null
async function onVisibility() {
  if (document.hidden) {
    hiddenAt = Date.now()
    return
  }
  const away = hiddenAt != null && Date.now() - hiddenAt >= AWAY_MS
  hiddenAt = null
  if (away) await catchUp()
}
// Safari's back-forward cache can also bring the page back as it was
async function onPageShow(ev: PageTransitionEvent) {
  if (ev.persisted) await catchUp()
}
async function catchUp() {
  if (opening || sending.value) return // a load is running, or the chat reply will refresh it
  if (loadState.value !== 'ready') return openStudio()
  loadUsage()
  const id = studyId.value
  const ok =
    (await loadStudies(true)) && (id == null || (await selectStudy(id, caseId.value, true)))
  if (!ok) await openStudio()
}

// --- an answer still being written --------------------------------------------------------------
// The server stores the question when it arrives and the reply when the turn ends
// (backend/app/services/chat_service.py). If the page lost the chat request (a reload, or the
// phone dropping the connection in the background), the study ends on a question with no reply.
// While that question is recent, say the agent is working and re-read the messages until the
// reply is there. Past the server's own request time limit no reply is coming.
const REPLY_WAIT_MS = 330_000 // Cloud Run --timeout 300 s, and a little
const REPLY_POLL_MS = 4000
const waitingSince = ref<number | null>(null) // when the unanswered question was stored
const replyMissing = ref(false)
let replyTimer: number | undefined

function storedAt(m: Message): number | null {
  if (!m.create_time) return null
  // SQLite drops the zone; the server stores UTC either way
  const iso = /(Z|[+-]\d\d:?\d\d)$/.test(m.create_time) ? m.create_time : `${m.create_time}Z`
  const t = Date.parse(iso)
  return Number.isNaN(t) ? null : t
}

function followPendingQuestion() {
  window.clearTimeout(replyTimer)
  const last = messages.value.at(-1)
  const since = !sending.value && last?.role === 'user' ? storedAt(last) : null
  if (since == null) {
    waitingSince.value = null
    replyMissing.value = false
    return
  }
  const left = since + REPLY_WAIT_MS - Date.now()
  waitingSince.value = left > 0 ? since : null
  replyMissing.value = left <= 0
  if (left > 0) replyTimer = window.setTimeout(checkForReply, Math.min(REPLY_POLL_MS, left))
}

async function checkForReply() {
  const id = studyId.value
  if (id == null || sending.value) return
  if (document.hidden) {
    replyTimer = window.setTimeout(checkForReply, REPLY_POLL_MS)
    return
  }
  const res = await listMessagesApi(id, true).catch(() => null)
  if (studyId.value !== id || sending.value) return
  if (res?.code === 200 && res.data.at(-1)?.role === 'assistant') {
    // the reply is in: load it the way a finished chat request does (new cases, a new name)
    loadUsage()
    await loadStudies(true)
    await selectStudy(id, null, true)
    return
  }
  followPendingQuestion() // polls again, or gives up once the wait is over
}

// --- where you are survives a refresh: ?study=&case= in the URL, and the last view in the
// browser for when you come back to /studio without them ---------------------------------------
const LAST_VIEW = 'aero-lab:last-view'
function rememberView() {
  const query: Record<string, string> = {}
  if (studyId.value != null) query.study = String(studyId.value)
  if (caseId.value != null) query.case = String(caseId.value)
  router.replace({ query })
  localStorage.setItem(LAST_VIEW, JSON.stringify({ study: studyId.value, case: caseId.value }))
}
function savedView(): { study: number | null; case: number | null } {
  const q = route.query
  if (q.study) return { study: Number(q.study), case: q.case ? Number(q.case) : null }
  try {
    return JSON.parse(localStorage.getItem(LAST_VIEW) ?? '') ?? { study: null, case: null }
  } catch {
    return { study: null, case: null }
  }
}

function clearField() {
  caseId.value = null
  fieldPayload.value = null
  field.value = null
}

// Fields come from the newest source that has them: OpenFOAM's once a check has converged.
const fieldSource = (c: Case) => (latest(c)?.source === 'openfoam' ? 'openfoam' : 'gnn')

async function fetchField(c: Case): Promise<FieldPayload | null> {
  let res = await getFieldApi(c.id, fieldSource(c))
  if (!res && fieldSource(c) !== 'gnn') res = await getFieldApi(c.id, 'gnn')
  return res?.code === 200 ? res.data : null
}

async function selectCase(id: number) {
  const changed = caseId.value !== id
  caseId.value = id
  rememberView()
  const c = cases.value.find((x) => x.id === id)
  if (changed) {
    probe.value = null
    convergence.value = null
    if (c && activeJob(c)) chartTab.value = 'cfd'
    else if (chartTab.value === 'cfd' && c && !c.jobs.length) chartTab.value = 'cp'
  }
  loadConvergence(id)
  loadingField.value = true
  if (!baselineData.value) loadBaseline() // in case the last try failed
  const payload = c ? await fetchField(c) : null
  loadingField.value = false
  if (caseId.value !== id) return // a newer selection won
  if (payload && c) {
    fieldPayload.value = payload
    field.value = new FlowField(payload, c.u_inf)
  } else {
    fieldPayload.value = null
    field.value = null
  }
}

// A case picked by hand (case list, card, agent table). On a phone the field is on its own tab,
// so go there to show it.
async function pickCase(id: number) {
  if (compact.value) show('flow')
  await selectCase(id)
}

// New cases or agent replies in the open study mark their tab while another one is showing.
watch(
  () => [studyId.value, cases.value.length, messages.value.length] as const,
  ([study, nCases, nMessages], [studyBefore, nCasesBefore, nMessagesBefore]) => {
    if (!compact.value || study !== studyBefore) return
    if (nCases > nCasesBefore && pane.value !== 'flow') unseen.add('flow')
    if (nMessages > nMessagesBefore && pane.value !== 'agent') unseen.add('agent')
  }
)

async function loadConvergence(id: number) {
  const c = cases.value.find((x) => x.id === id)
  if (!c?.jobs.length) {
    convergence.value = null
    return
  }
  const res = await getConvergenceApi(id)
  if (caseId.value === id) convergence.value = res?.code === 200 ? res.data : null
}

// --- following solver runs ---------------------------------------------------------------------
// While any case in the open study has a queued or running OpenFOAM job, re-read the cases
// every few seconds (and the selected case's convergence). When a job finishes, say so and, if
// it is the case on screen, load its new fields. Nothing polls when no run is open.
const POLL_MS = 3000
const activeJob = (c: Case): Job | undefined =>
  c.jobs.find((j) => j.status === 'queued' || j.status === 'running')
let pollTimer: number | undefined
let polling = false

async function poll() {
  const id = studyId.value
  if (polling || id == null || document.hidden || !cases.value.some(activeJob)) return
  polling = true
  try {
    const before = new Map(cases.value.flatMap((c) => c.jobs.map((j) => [j.id, j.status])))
    const res = await listCasesApi(id, true).catch(() => null)
    if (res?.code !== 200 || studyId.value !== id) return
    cases.value = res.data
    for (const c of res.data) {
      for (const j of c.jobs) {
        const was = before.get(j.id)
        if (!was || was === j.status || (j.status !== 'done' && j.status !== 'failed')) continue
        announce(c, j)
        if (c.id === caseId.value) await selectCase(c.id)
      }
    }
    if (caseId.value != null && selected.value?.jobs.length) loadConvergence(caseId.value)
  } finally {
    polling = false
  }
}

function announce(c: Case, j: Job) {
  const what = `${c.airfoil} at ${c.aoa_deg}°`
  if (j.status === 'done') {
    const r = latest(c)
    ElMessage.success(
      `OpenFOAM finished ${what}: Cl ${fmt(r?.cl, 3)}, Cd ${fmt(r?.cd, 4)} (now shown)`
    )
  } else {
    ElMessage({
      type: 'warning',
      duration: 8000,
      message: `OpenFOAM run for ${what} failed: ${j.error?.split('\n')[0] ?? 'no reason given'}`
    })
  }
}

// The base's field is loaded when the base changes, or when an OpenFOAM check gives it a better
// one, and kept whatever case is on screen, so it is there when another case is picked.
const baselineFieldKey = computed(() =>
  baseline.value ? `${baseline.value.id}:${fieldSource(baseline.value)}` : null
)
async function loadBaseline() {
  const key = baselineFieldKey.value
  const c = baseline.value
  const payload = c ? await fetchField(c) : null
  if (baselineFieldKey.value !== key) return // the base changed meanwhile
  baselineData.value = payload && c ? { payload, field: new FlowField(payload, c.u_inf) } : null
}
watch(baselineFieldKey, () => {
  baselineData.value = null
  loadBaseline()
})

// --- actions -----------------------------------------------------------------------------------
// Both New study buttons. `creatingStudy` shows a spinner on them and ignores repeat clicks; a
// cold server can take 10-20 s to answer.
const creatingStudy = ref(false)
async function newStudy() {
  if (creatingStudy.value) return
  creatingStudy.value = true
  try {
    if (!(await whenReady())) {
      ElMessage.error("Can't reach the server right now. Try again in a moment.")
      return
    }
    const res = await createStudyApi({ name: 'New study' }).catch(() => null)
    if (res?.code !== 200) return // request.js has shown why
    await loadStudies()
    await selectStudy(res.data.id)
  } finally {
    creatingStudy.value = false
  }
}

// The open study, or a new one when none is open: a first visit can go straight to asking the
// agent or running the surrogate. The agent renames a study still called 'New study' on its first
// turn (name_study in backend/app/agent/agent.py).
async function ensureStudy(): Promise<number | null> {
  if (studyId.value != null) return studyId.value
  // the studies haven't loaded: wait for them, so a new study can't hide one being loaded
  if (!(await whenReady())) {
    ElMessage.error("Can't reach the server right now. Try again in a moment.")
    return null
  }
  if (studyId.value != null) return studyId.value // the load opened one
  const res = await createStudyApi({ name: 'New study' })
  if (res.code !== 200) return null
  studyId.value = res.data.id
  cases.value = []
  messages.value = []
  await loadStudies()
  rememberView()
  return res.data.id
}

function openAgent() {
  if (compact.value) show('agent')
  else layout.rightOpen = true
}

async function runCase(data: { airfoil: string; aoa_deg: number; u_inf: number }) {
  running.value = true
  try {
    const id = await ensureStudy()
    if (id == null) return
    try {
      const res = await createCaseApi(id, data)
      if (res.code === 200) await selectStudy(id, res.data.id)
    } catch {
      // The request dropped (timeout, phone switched apps) but the server may still have saved
      // the case: reload the study so it shows up instead of only an error.
      await selectStudy(id, null, true)
    }
  } finally {
    running.value = false
  }
}

async function sendChat(text: string) {
  if (sending.value) return
  sending.value = true
  const id = await ensureStudy()
  if (id == null) {
    sending.value = false
    return
  }
  waitingSince.value = null
  replyMissing.value = false
  messages.value.push({ id: `pending-${Date.now()}`, role: 'user', kind: 'text', content: text })
  try {
    await chatApi(id, text)
  } finally {
    sending.value = false
    loadUsage()
    await loadStudies(true) // the agent may have renamed the study
    // If the request was lost rather than answered, this shows the question still waiting and
    // follows it (followPendingQuestion)
    await selectStudy(id)
  }
}

async function openCfd(id: number) {
  await selectCase(id)
  if (caseId.value === id) chartTab.value = 'cfd'
  if (compact.value) show('charts')
}

// The trust badges' "why" panel: queue a run, or hand the question to the agent.
const agentPanel = ref<InstanceType<typeof AgentPanel>>()
provide(TRUST_ACTIONS, {
  compact,
  cfdLocked,
  verify: (id) => verify(id),
  ask: (text) => {
    if (compact.value) show('agent')
    else layout.rightOpen = true
    nextTick(() => agentPanel.value?.prefill(text))
  }
})

async function verify(id: number, options?: VerifyOptions) {
  const res = await verifyCaseApi(id, options)
  if (res.code === 200) {
    ElMessage.success('OpenFOAM run queued. Its progress shows under CFD run.')
    if (studyId.value) await selectStudy(studyId.value, id)
    chartTab.value = 'cfd'
    if (compact.value) show('charts')
  }
}

function onUserCommand(cmd: string) {
  if (cmd === 'logout') {
    logout()
    router.push('/login')
  } else router.push(`/manager/${cmd}`)
}

onMounted(async () => {
  warmApi() // prepare the starter prompts' airfoils while the visitor reads the welcome
  document.addEventListener('visibilitychange', onVisibility)
  window.addEventListener('pageshow', onPageShow)
  pollTimer = window.setInterval(poll, POLL_MS)
  await openStudio()
})
onBeforeUnmount(() => {
  window.clearInterval(pollTimer)
  window.clearTimeout(replyTimer)
  document.removeEventListener('visibilitychange', onVisibility)
  window.removeEventListener('pageshow', onPageShow)
})
</script>

<style scoped>
.studio {
  position: relative;
  display: grid;
  grid-template-rows: 44px minmax(0, 1fr);
  height: 100vh;
  height: 100dvh; /* the visible height: on phones 100vh runs under the browser's toolbars */
  background: var(--bg);
}
.topbar {
  grid-column: 1 / -1;
  display: flex;
  align-items: center;
  gap: 20px;
  padding: 0 12px 0 14px;
  border-bottom: 1px solid var(--line);
  background: var(--panel);
}
.brand {
  display: flex;
  align-items: center;
  gap: 8px;
  letter-spacing: 0.16em;
  font-size: 12px;
  color: var(--text-2);
}
.brand b {
  color: var(--text);
  font-weight: 700;
}
.logo {
  width: 22px;
  height: 22px;
  fill: none;
  stroke: var(--accent);
  stroke-width: 1.6;
}
.crumbs {
  display: flex;
  gap: 8px;
  color: var(--text-2);
  min-width: 0;
  white-space: nowrap;
  overflow: hidden;
}
.crumbs i {
  color: var(--text-3);
  font-style: normal;
}
.load-note {
  color: var(--text-3);
}
.load-note.bad {
  color: var(--bad);
}
.linkish {
  flex-shrink: 0;
  padding: 0;
  border: 0;
  background: none;
  color: var(--text);
  font: inherit;
  text-decoration: underline;
  cursor: pointer;
}
.right {
  margin-left: auto;
  display: flex;
  align-items: center;
  gap: 12px;
}
.status {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 11px;
  color: var(--text-3);
}
.live {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--ok);
  box-shadow: 0 0 6px var(--ok);
}
.user {
  color: var(--text-2);
}
.quota {
  font-size: 11px;
  color: var(--text-3);
}

/* a hidden side panel: a thin strip that opens it again */
.rail {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 12px 0;
  border: 0;
  background: var(--panel);
  color: var(--text-2);
  font: inherit;
  writing-mode: vertical-rl;
  cursor: pointer;
}
.rail:hover {
  background: var(--panel-3);
}
.rail.left {
  border-right: 1px solid var(--line);
}
.rail.right-rail {
  border-left: 1px solid var(--line);
}

.center {
  position: relative;
  display: grid;
  min-width: 0;
  min-height: 0;
}
.center > * {
  min-width: 0;
}
.viewport {
  position: relative;
  overflow: hidden;
  background: radial-gradient(ellipse at 40% 45%, #10151c 0%, var(--bg) 70%);
}
.overlay {
  position: absolute;
  z-index: 2;
}
.top-left {
  top: 12px;
  left: 14px;
  pointer-events: none;
}
.case-title {
  font-size: 16px;
  font-weight: 600;
}
.case-sub {
  color: var(--text-2);
  font-size: 12px;
  margin-top: 2px;
}
.case-tags {
  pointer-events: auto; /* the trust badge opens its explanation; the rest passes to the field */
  width: max-content;
  display: flex;
  gap: 10px;
  align-items: center;
  margin-top: 6px;
}
.src {
  font-size: 11px;
  color: var(--text-3);
  border: 1px solid var(--line-2);
  border-radius: 3px;
  padding: 0 5px;
}
.toolbar {
  top: 12px;
  right: 12px;
  display: flex;
  gap: 8px;
}
.toolbar .seg button:disabled {
  opacity: 0.35;
  cursor: default;
}
.notice {
  left: 50%;
  bottom: 18px;
  transform: translateX(-50%);
  max-width: 420px;
  padding: 10px 14px;
  border: 1px solid var(--line-2);
  border-radius: 8px;
  background: rgba(13, 16, 21, 0.85);
  color: var(--text-2);
  line-height: 1.5;
  backdrop-filter: blur(6px);
}
.legend {
  left: 14px;
  bottom: 14px;
  width: 214px;
  padding: 8px 10px;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: rgba(13, 16, 21, 0.8);
  backdrop-filter: blur(6px);
}
.legend-head {
  display: flex;
  justify-content: space-between;
  gap: 8px;
  font-size: 12px;
}
.legend-head small {
  color: var(--text-3);
}
.probe {
  color: var(--text-2);
  font-size: 11px;
}
.probe b {
  color: var(--text);
}
.bar {
  height: 8px;
  border-radius: 2px;
  margin: 6px 0 3px;
}
.ticks {
  display: flex;
  justify-content: space-between;
  font-size: 10px;
  color: var(--text-3);
}
.coeff {
  right: 14px;
  bottom: 14px;
  min-width: 200px;
  padding: 10px 12px;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: rgba(13, 16, 21, 0.8);
  backdrop-filter: blur(6px);
}
.coeff-row {
  display: flex;
  align-items: baseline;
  gap: 10px;
  margin-top: 4px;
  font-size: 14px;
}
.coeff-row .k {
  width: 30px;
  color: var(--text-3);
  font-size: 12px;
}
.coeff-row .d {
  margin-left: auto;
  font-size: 12px;
  color: var(--text-3);
}
.d.up {
  color: var(--ok);
}
.d.down {
  color: var(--bad);
}
.base-name {
  margin-top: 6px;
  font-size: 10.5px;
  color: var(--text-3);
}

.dock {
  position: relative;
  display: grid;
  border-top: 1px solid var(--line);
  min-height: 0;
}
.panel {
  display: flex;
  flex-direction: column;
  min-height: 0;
  background: var(--panel);
}
.params-panel {
  border-right: 1px solid var(--line);
}
.panel-head {
  display: flex;
  align-items: center;
  height: 32px;
  padding: 0 14px;
  border-bottom: 1px solid var(--line);
}
.tabs {
  display: flex;
  gap: 14px;
  height: 100%;
}
.tabs button {
  border: 0;
  background: transparent;
  color: var(--text-3);
  font: inherit;
  font-size: 12px;
  cursor: pointer;
  border-bottom: 2px solid transparent;
}
.tabs button.on {
  color: var(--text);
  border-bottom-color: var(--accent);
}
.live-dot {
  display: inline-block;
  width: 6px;
  height: 6px;
  margin-left: 6px;
  vertical-align: 1px;
  border-radius: 50%;
  background: var(--accent);
  box-shadow: 0 0 6px var(--accent);
  animation: blink 1.2s ease-in-out infinite;
}
@keyframes blink {
  50% {
    opacity: 0.3;
  }
}
.chart-body {
  flex: 1;
  min-height: 0;
  padding: 4px 6px 2px;
}
.chart-empty {
  padding: 16px;
  color: var(--text-3);
}
.variants {
  border-top: 1px solid var(--line);
  background: var(--bg);
  min-height: 0;
}

/* --- the phone layout: top bar, one panel, tab bar ------------------------------------------ */
.studio.compact {
  grid-template-columns: minmax(0, 1fr);
  grid-template-rows: auto minmax(0, 1fr) auto;
}
.studio.compact.pane-cases {
  grid-template-rows: auto auto minmax(0, 1fr) auto; /* studies, then the case cards */
}
/* the centre's sections become panels of their own; the hidden ones take no row */
.compact .center {
  display: contents;
}
.compact .topbar {
  gap: 10px;
  min-height: 44px;
  padding-top: env(safe-area-inset-top);
}
.compact .crumbs span {
  overflow: hidden;
  text-overflow: ellipsis;
}
.compact .quota {
  white-space: nowrap;
}
.compact .brand span,
.compact .status {
  display: none;
}
.compact .left {
  max-height: 40dvh;
  border-right: 0;
  border-bottom: 1px solid var(--line);
}
.compact .right-rail {
  border-left: 0;
}
.compact .variants {
  overflow-y: auto;
  border-top: 0;
}
.compact .dock {
  display: flex;
  flex-direction: column;
  overflow-y: auto;
  border-top: 0;
}
.compact .params-panel {
  flex: none;
  border-right: 0;
  border-bottom: 1px solid var(--line);
}
.compact .charts {
  flex: 1 0 340px;
}
/* Flow on a phone: toolbar, case header and coefficients in a column above the field, so the
   field gets only the space under them and nothing floats over anything else */
.compact .viewport {
  display: flex;
  flex-direction: column;
}
.compact .viewport > .overlay:not(.legend):not(.notice) {
  position: static;
}
.compact .viewport > :deep(.viewer) {
  position: relative;
  order: 4;
  flex: 1;
  min-height: 0;
}
.compact .toolbar {
  order: 1;
  margin: 8px 8px 0;
  overflow-x: auto;
  scrollbar-width: none;
}
.compact .toolbar .seg {
  flex: none;
}
.compact .top-left {
  order: 2;
  margin: 10px 10px 0;
}
.compact .case-title {
  font-size: 14px;
}
.compact .case-tags {
  width: auto;
  flex-wrap: wrap;
  row-gap: 4px;
}
.compact .case-tags :deep(.badge) {
  white-space: normal; /* a long trust reason wraps instead of running off the screen */
}
/* the three coefficients side by side, each with its change against the base under it */
.compact .coeff {
  order: 3;
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  column-gap: 8px;
  margin: 8px 8px 0;
  min-width: 0;
  padding: 6px 10px;
}
.compact .coeff .eyebrow {
  display: none;
}
.compact .coeff-row {
  flex-wrap: wrap;
  column-gap: 6px;
  row-gap: 0;
  margin-top: 0;
  font-size: 13px;
}
.compact .coeff-row .k {
  width: auto;
}
.compact .coeff-row .d {
  flex-basis: 100%;
  margin-left: 0;
  font-size: 11px;
}
.compact .base-name {
  grid-column: 1 / -1;
  margin-top: 4px;
}
.compact .legend {
  left: 8px;
  right: 8px;
  bottom: 8px;
  width: auto;
}
.notice .start {
  margin-top: 8px;
}
.compact .notice {
  left: 8px;
  right: 8px;
  bottom: 8px;
  max-width: none;
  transform: none;
}
.tabbar {
  grid-column: 1 / -1;
  display: flex;
  border-top: 1px solid var(--line);
  background: var(--panel);
  padding-bottom: env(safe-area-inset-bottom);
}
.tabbar button {
  position: relative;
  flex: 1;
  height: 50px;
  border: 0;
  border-top: 2px solid transparent;
  background: transparent;
  color: var(--text-3);
  font: inherit;
  font-size: 13px;
  cursor: pointer;
}
.tabbar button.on {
  color: var(--text);
  border-top-color: var(--accent);
}
.new-dot {
  position: absolute;
  top: 12px;
  margin-left: 4px;
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--accent);
}
</style>
