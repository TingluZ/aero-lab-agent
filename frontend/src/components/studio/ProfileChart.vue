<!-- A flow quantity along the vertical line x/c = station, from the same grid the viewport draws.
     Used for |U|, Ux, Uy and nut, which are zero on the wall, so a curve along the surface (as for
     Cp) would say nothing. y/c is the vertical axis so the chart lines up with the flow view.
     The grid step is 0.005 chord: enough for the wake and the outer flow, but only a few points
     inside the boundary layer, so the curve starts at the first grid point off the wall. -->
<template>
  <div class="wrap">
    <div class="bar">
      <label class="station"
        >x/c
        <input
          type="range"
          :min="STATION_MIN"
          :max="STATION_MAX"
          step="0.01"
          :value="station"
          title="Where the profile is taken. You can also drag the line on the 2D flow view."
          @input="emit('update:station', Number(($event.target as HTMLInputElement).value))"
        />
        <span class="num">{{ station.toFixed(2) }}</span>
      </label>
      <div class="seg small">
        <button :class="{ on: span === 0.2 }" title="Show y/c from -0.2 to 0.2" @click="span = 0.2">
          Near
        </button>
        <button :class="{ on: span === 0.5 }" title="Show y/c from -0.5 to 0.5" @click="span = 0.5">
          Full
        </button>
      </div>
      <span class="key"
        ><svg class="ln"><line x1="0" y1="4" x2="22" y2="4" /></svg>{{ label }}</span
      >
      <span v-if="baseline" class="key"
        ><svg class="ln dashed"><line x1="0" y1="4" x2="22" y2="4" /></svg>{{ baselineLabel }}</span
      >
      <span
        class="note"
        title="The stored field has one point every 0.005 chord. Curves start at the first point off the wall, and only a few points fall inside the boundary layer."
        >coarse near the wall ⓘ</span
      >
    </div>
    <div ref="el" class="chart" />
  </div>
</template>

<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { axisStyle, echarts, tooltipStyle } from '@/lib/echarts'
import { STATION_MAX, STATION_MIN, type FlowField, type QuantityDef } from '@/lib/field'

const props = defineProps<{
  field: FlowField
  baseline: FlowField | null
  quantity: QuantityDef
  station: number
  label: string
  baselineLabel?: string
}>()
const emit = defineEmits<{ 'update:station': [x: number] }>()
const el = ref<HTMLDivElement>()
const span = ref(0.2)
let chart: echarts.ECharts | null = null
const COLOR = '#3fd8c5'

function render() {
  if (!chart) return
  const key = props.quantity.key
  const own = props.field.profile(key, props.station)
  const base = props.baseline?.has(key) ? props.baseline.profile(key, props.station) : null
  // clip to the shown height so the value axis scales to what is visible
  const visible = (pts: [number, number | null][]) =>
    pts.filter(([y]) => Math.abs(y) <= span.value + 1e-9).map(([y, v]) => [v, y])
  chart.setOption(
    {
      animation: false,
      grid: { left: 48, right: 18, top: 8, bottom: 32 },
      tooltip: {
        ...tooltipStyle,
        trigger: 'item',
        formatter: (p: { seriesName: string; value: [number, number] }) =>
          `${p.seriesName}<br/>y/c ${p.value[1].toFixed(3)} · ${props.quantity.label} ${p.value[0].toPrecision(4)}`
      },
      xAxis: {
        ...axisStyle,
        type: 'value',
        scale: true,
        name: props.quantity.unit
          ? `${props.quantity.label} [${props.quantity.unit}]`
          : props.quantity.label,
        nameLocation: 'middle',
        nameGap: 18,
        axisLabel: { ...axisStyle.axisLabel, hideOverlap: true },
        axisLine: { ...axisStyle.axisLine, onZero: false }
      },
      yAxis: {
        ...axisStyle,
        type: 'value',
        min: -span.value,
        max: span.value,
        interval: span.value / 2,
        name: 'y/c',
        nameLocation: 'middle',
        nameGap: 34,
        axisLabel: { ...axisStyle.axisLabel, hideOverlap: true },
        axisLine: { ...axisStyle.axisLine, onZero: false }
      },
      series: [
        {
          name: props.label,
          type: 'line',
          z: 2,
          data: visible(own.points),
          symbolSize: 3,
          lineStyle: { color: COLOR, width: 1.8 },
          itemStyle: { color: COLOR },
          markArea: own.body && {
            silent: true,
            itemStyle: { color: 'rgba(138, 147, 158, 0.22)' },
            label: { color: '#9aa3ae', fontSize: 10, position: 'inside', formatter: 'airfoil' },
            data: [[{ yAxis: own.body[0] }, { yAxis: own.body[1] }]]
          }
        },
        ...(base
          ? [
              {
                name: props.baselineLabel,
                type: 'line',
                z: 1,
                data: visible(base.points),
                symbolSize: 3,
                showSymbol: false,
                lineStyle: { color: '#d8dde4', width: 1.2, type: [5, 4], opacity: 0.7 },
                itemStyle: { color: '#d8dde4' }
              }
            ]
          : [])
      ]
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
watch(
  () => [props.field, props.baseline, props.quantity, props.station, props.label, span.value],
  render
)
</script>

<style scoped>
.wrap {
  display: flex;
  flex-direction: column;
  height: 100%;
}
.chart {
  flex: 1;
  min-height: 0;
}
.bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 2px 14px;
  padding: 2px 8px;
  font-size: 11px;
  color: var(--text-2);
}
.station {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}
.station input {
  width: 130px;
}
.station .num {
  color: var(--text);
}
.small button {
  height: 20px;
  font-size: 11px;
}
.key {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  white-space: nowrap;
}
.ln {
  width: 22px;
  height: 8px;
}
.ln line {
  stroke: var(--accent);
  stroke-width: 1.8;
}
.ln.dashed line {
  stroke: var(--text);
  stroke-width: 1.2;
  stroke-dasharray: 5 4;
}
.note {
  margin-left: auto;
  color: var(--text-3);
  cursor: help;
  white-space: nowrap;
}
</style>
