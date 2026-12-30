<!-- An OpenFOAM run as it goes: what stage it is at, how far through, and two charts.
     Left: the initial residual of each equation per iteration (log scale). They should fall by
     3-5 decades and flatten; a curve that climbs means the solver is diverging.
     Right: Cl and Cd per iteration. The run stops when the mean over the last window (shaded)
     differs from the window before by less than the tolerance shown in the header, so this is
     the chart that says when it will finish. A wobble that never settles (often near stall)
     ends the run at the iteration cap with no result. -->
<template>
  <div class="conv">
    <div v-if="job" class="head">
      <span :class="['stage', tone]">{{ stageLabel }}</span>
      <template v-if="p.iteration">
        <span class="num"
          >iteration <b>{{ p.iteration.toLocaleString() }}</b>
          <small v-if="p.cap"> / {{ p.cap.toLocaleString() }} max</small></span
        >
        <div v-if="p.cap" class="bar" :title="`${Math.round(pct)}% of the iteration cap`">
          <i :style="{ width: `${pct}%` }" />
        </div>
      </template>
      <span v-if="p.elapsed_s != null" class="num muted">{{ duration(p.elapsed_s) }}</span>
      <span v-if="drift && status !== 'failed'" class="num muted settle" :title="settleHelp">
        mean Cl moving <b :class="drift.ok ? 'ok' : 'warn'">{{ drift.value }}</b> · stops at ≤
        {{ drift.limit }}
      </span>
    </div>
    <p v-if="conv?.error" class="error" :title="conv.error">{{ errorLine }}</p>
    <div v-if="canStart" class="actions">
      <template v-if="job?.can_continue">
        <select v-model.number="more" aria-label="More iterations">
          <option v-for="n in CONTINUE_CHOICES" :key="n" :value="n">+{{ n }}</option>
        </select>
        <button
          class="btn primary"
          title="Goes on from the last iteration, with the same stopping rule"
          @click="start({ continue_by: more })"
        >
          Continue
        </button>
        <span class="muted">or</span>
      </template>
      <label
        >{{ job ? 'start over, up to' : 'New run, up to' }}
        <input
          v-model.number="cap"
          type="number"
          :min="MIN_CAP"
          :max="MAX_CAP"
          step="500"
          aria-label="Iteration limit"
        />
        {{ job ? '' : 'iterations' }}</label
      >
      <button
        class="btn"
        :disabled="!capOk"
        :title="capOk ? 'It stops sooner if Cl and Cd settle' : `Between ${MIN_CAP} and ${MAX_CAP}`"
        @click="start({ max_iterations: cap })"
      >
        {{ job ? 'Run again' : 'Verify CFD' }}
      </button>
    </div>
    <div v-show="hasData" ref="el" class="chart" />
    <p v-if="!hasData" class="empty">{{ emptyText }}</p>
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { axisStyle, echarts, legendStyle, tooltipStyle } from '@/lib/echarts'
import { CONTINUE_BY, CONTINUE_CHOICES, DEFAULT_CAP, MAX_CAP, MIN_CAP } from '@/lib/cfd'
import type { Convergence, Job, VerifyOptions } from '@/types/api'

const props = defineProps<{
  conv: Convergence | null
  job?: Job
  disabled?: boolean
  locked?: string // why this account can't start runs (guests); hides the run controls
}>()
const emit = defineEmits<{ run: [options: VerifyOptions] }>()

// Starting or continuing a run. After one that hit its limit, suggest a higher one: the same
// limit would stop at the same place. (The parent re-creates this component for each job.)
const more = ref(CONTINUE_BY)
const last = props.job?.progress
const hitCap = last?.cap != null && last.iteration === last.cap
const cap = ref(hitCap ? Math.min(last!.cap! + 2000, MAX_CAP) : (last?.cap ?? DEFAULT_CAP))
const capOk = computed(
  () => Number.isInteger(cap.value) && cap.value >= MIN_CAP && cap.value <= MAX_CAP
)
const sent = ref(false) // one click, one job
const canStart = computed(
  () =>
    !props.disabled && !props.locked && !sent.value && (!props.job || props.job.status === 'failed')
)
function start(options: VerifyOptions) {
  sent.value = true
  setTimeout(() => (sent.value = false), 3000) // back if the server refused
  emit('run', options)
}
const el = ref<HTMLDivElement>()
let chart: echarts.ECharts | null = null

const RESIDUAL_COLORS: Record<string, string> = {
  Ux: '#5ab0ff',
  Uy: '#c792ea',
  p: '#3fd8c5',
  k: '#f5b544',
  omega: '#ff8a5c'
}
const STAGES: Record<string, string> = {
  meshing: 'Writing mesh',
  resuming: 'Resuming',
  checkMesh: 'Checking mesh',
  potentialFoam: 'Initial field',
  decomposePar: 'Splitting mesh',
  simpleFoam: 'Solving',
  reconstructPar: 'Joining results',
  postProcess: 'Post-processing',
  'saving fields': 'Saving fields',
  done: 'Converged',
  failed: 'Failed'
}

const p = computed(() => props.conv?.progress ?? {})
const status = computed(() => props.conv?.status)
const stageLabel = computed(() => {
  if (status.value === 'queued') return 'Queued'
  if (status.value === 'failed') return 'Failed'
  if (status.value === 'done') return 'Converged'
  return STAGES[p.value.stage ?? ''] ?? p.value.stage ?? 'Starting'
})
const tone = computed(() =>
  status.value === 'failed' ? 'bad' : status.value === 'done' ? 'ok' : 'live'
)
const pct = computed(() =>
  p.value.cap ? Math.min(100, (100 * (p.value.iteration ?? 0)) / p.value.cap) : 0
)
const drift = computed(() => {
  const v = p.value.cl_drift
  const limit = p.value.max_cl_drift
  if (v == null || limit == null) return null
  return { value: v.toFixed(3), limit: limit.toFixed(3), ok: v <= limit }
})
const settleHelp = computed(
  () =>
    `The run stops once the mean Cl over the last ${p.value.average_window ?? 300} iterations ` +
    `differs from the ${p.value.average_window ?? 300} before by at most ${p.value.max_cl_drift}` +
    ` (and Cd by ${((p.value.max_cd_drift ?? 0) * 100).toFixed(0)}%). Checked after each segment.`
)
const errorLine = computed(() => props.conv?.error?.split('\n')[0] ?? '')
const hasData = computed(
  () => (p.value.residuals?.it?.length ?? 0) > 0 || (p.value.forces?.it?.length ?? 0) > 0
)
const emptyText = computed(() =>
  !props.conv && props.locked
    ? props.locked
    : !props.conv
      ? 'No OpenFOAM run for this case yet.'
      : status.value === 'queued'
        ? 'Waiting for the worker. It runs one case at a time.'
        : status.value === 'failed'
          ? 'The run stopped before the solver reported any iterations.'
          : 'Preparing the case. Curves appear once simpleFoam starts.'
)

function duration(s: number) {
  const m = Math.floor(s / 60)
  return m ? `${m} min ${Math.round(s % 60)} s` : `${Math.round(s)} s`
}

// Whole decades around the residuals, labelled every second one when there are many.
function decades(series: echarts.EChartsCoreOption[]) {
  const exps = series
    .filter((s) => s.yAxisIndex === 0)
    .flatMap((s) => s.data as [number, number | null][])
    .flatMap(([, v]) => (v ? [Math.log10(v)] : []))
  if (!exps.length) return {}
  const lo = Math.floor(exps.reduce((a, b) => Math.min(a, b)))
  const hi = Math.max(lo + 1, Math.ceil(exps.reduce((a, b) => Math.max(a, b))))
  const interval = Math.ceil((hi - lo) / 5)
  const top = lo + interval * Math.ceil((hi - lo) / interval)
  return { min: 10 ** lo, max: 10 ** top, interval }
}

function render() {
  if (!chart || !hasData.value) return
  const r = p.value.residuals
  const f = p.value.forces
  const series: echarts.EChartsCoreOption[] = []
  const names: string[] = []
  if (r) {
    for (const [name, color] of Object.entries(RESIDUAL_COLORS)) {
      const ys = r[name]
      if (!ys) continue
      names.push(name)
      series.push({
        name,
        type: 'line',
        xAxisIndex: 0,
        yAxisIndex: 0,
        showSymbol: false,
        lineStyle: { color, width: 1.2 },
        itemStyle: { color },
        data: r.it.map((it, i) => [it, ys[i] && ys[i]! > 0 ? ys[i] : null])
      })
    }
  }
  if (f?.it.length) {
    // the two windows the stopping rule compares
    const w = p.value.average_window
    const last = f.it.at(-1)!
    const markArea =
      w && last > 2 * w
        ? {
            silent: true,
            itemStyle: { color: 'rgba(63, 216, 197, 0.06)' },
            data: [
              [{ xAxis: last - 2 * w }, { xAxis: last - w }],
              [{ xAxis: last - w }, { xAxis: last, itemStyle: { color: 'rgba(63,216,197,0.12)' } }]
            ]
          }
        : undefined
    series.push({
      name: 'Cl',
      type: 'line',
      xAxisIndex: 1,
      yAxisIndex: 1,
      showSymbol: false,
      lineStyle: { color: '#3fd8c5', width: 1.4 },
      itemStyle: { color: '#3fd8c5' },
      data: f.it.map((it, i) => [it, f.cl[i]]),
      markArea
    })
    series.push({
      name: 'Cd',
      type: 'line',
      xAxisIndex: 1,
      yAxisIndex: 2,
      showSymbol: false,
      lineStyle: { color: '#c792ea', width: 1.1 },
      itemStyle: { color: '#c792ea' },
      data: f.it.map((it, i) => [it, f.cd[i]])
    })
  }
  const xMax = p.value.end ?? undefined
  const x = (gridIndex: number) => ({
    ...axisStyle,
    type: 'value',
    gridIndex,
    min: 0,
    max: xMax,
    name: 'iteration',
    nameLocation: 'middle',
    nameGap: 18,
    axisLabel: {
      ...axisStyle.axisLabel,
      hideOverlap: true,
      formatter: (v: number) => (v >= 1000 ? `${+(v / 1000).toFixed(2)}k` : `${v}`)
    }
  })
  const y = (gridIndex: number, extra: object) => ({
    ...axisStyle,
    type: 'value',
    gridIndex,
    scale: true,
    nameLocation: 'end',
    nameGap: 6,
    ...extra
  })
  chart.setOption(
    {
      animation: false,
      grid: [
        { left: 46, right: '53%', top: 24, bottom: 30 },
        { left: '55%', right: 52, top: 24, bottom: 30 }
      ],
      // residuals: plain names (the left chart is labelled by its log axis); forces: which axis
      legend: [
        { ...legendStyle, data: names, top: 0, left: 46, itemGap: 8 },
        {
          ...legendStyle,
          data: ['Cl', 'Cd'],
          top: 0,
          left: '55%',
          formatter: (n: string) => (n === 'Cd' ? 'Cd (right)' : 'Cl (left)')
        }
      ],
      tooltip: {
        ...tooltipStyle,
        trigger: 'axis',
        valueFormatter: (v: number) => (v == null ? '–' : v.toPrecision(4))
      },
      xAxis: [x(0), x(1)],
      yAxis: [
        y(0, {
          type: 'log',
          ...decades(series),
          axisLabel: {
            ...axisStyle.axisLabel,
            hideOverlap: true,
            formatter: (v: number) => `1e${Math.round(Math.log10(v))}`
          }
        }),
        y(1, {}),
        y(1, {
          position: 'right',
          splitLine: { show: false },
          axisLabel: { ...axisStyle.axisLabel, color: '#c792ea' }
        })
      ],
      series
    },
    { notMerge: true }
  )
}

let observer: ResizeObserver
onMounted(() => {
  chart = echarts.init(el.value!, undefined, { renderer: 'canvas' })
  observer = new ResizeObserver(() => chart?.resize())
  observer.observe(el.value!)
  render()
})
onBeforeUnmount(() => {
  observer?.disconnect()
  chart?.dispose()
})
watch(() => props.conv, render)
watch(hasData, () => requestAnimationFrame(() => (chart?.resize(), render())))
</script>

<style scoped>
.conv {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-height: 0;
}
.head {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 2px 12px;
  padding: 4px 8px 2px;
  font-size: 11.5px;
  color: var(--text-2);
  white-space: nowrap;
}
.head b {
  color: var(--text);
  font-weight: 600;
}
.head small {
  color: var(--text-3);
  font-size: 11px;
}
.muted {
  color: var(--text-3);
}
.settle {
  margin-left: auto;
  cursor: help;
}
.settle b.ok {
  color: var(--ok);
}
.settle b.warn {
  color: var(--warn);
}
.stage {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-weight: 600;
  color: var(--text);
}
.stage::before {
  content: '';
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--accent);
}
.stage.live::before {
  animation: pulse 1.2s ease-in-out infinite;
  box-shadow: 0 0 6px var(--accent);
}
.stage.ok::before {
  background: var(--ok);
}
.stage.bad {
  color: var(--bad);
}
.stage.bad::before {
  background: var(--bad);
}
@keyframes pulse {
  50% {
    opacity: 0.3;
  }
}
.bar {
  width: 90px;
  height: 4px;
  border-radius: 2px;
  background: var(--line-2);
  overflow: hidden;
}
.bar i {
  display: block;
  height: 100%;
  background: var(--accent);
  transition: width 0.6s ease;
}
.error {
  margin: 0 8px 2px;
  font-size: 11.5px;
  color: var(--bad);
  /* wraps; a very long message stops at three lines, with the whole text on hover */
  display: -webkit-box;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 3;
  overflow: hidden;
  overflow-wrap: anywhere;
}
.actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 8px;
  padding: 2px 8px 4px;
  font-size: 11.5px;
  color: var(--text-2);
}
.actions .btn {
  height: 22px;
  padding: 0 8px;
  font-size: 11.5px;
}
.actions select,
.actions input {
  height: 22px;
  border: 1px solid var(--line-2);
  border-radius: 4px;
  background: var(--panel-2);
  color: var(--text);
  font: inherit;
  font-family: var(--mono);
}
.actions input {
  width: 68px;
}
.chart {
  flex: 1;
  min-height: 0;
}
.empty {
  padding: 16px 8px;
  color: var(--text-3);
}
</style>
