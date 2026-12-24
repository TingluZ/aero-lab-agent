<!-- Surface pressure coefficient along the chord, upper and lower surfaces. The axis is flipped
     (negative Cp up), the usual aerodynamics convention: the suction side then sits on top, and
     the area between the two curves is proportional to the section's lift. -->
<template>
  <div class="wrap">
    <!-- Own legend: two keys that ECharts' legend can't show apart (its swatches are always
         solid). Colour says which surface, line style says which case. -->
    <div class="legend">
      <span class="key"><i class="sw" :style="{ background: UPPER }" />upper (suction)</span>
      <span class="key"><i class="sw" :style="{ background: LOWER }" />lower (pressure)</span>
      <span class="sep" />
      <span class="key"
        ><svg class="ln"><line x1="0" y1="4" x2="22" y2="4" /></svg
        >{{ surfaceLabel ?? 'this case' }}</span
      >
      <span v-if="baseline" class="key"
        ><svg class="ln dashed"><line x1="0" y1="4" x2="22" y2="4" /></svg
        >{{ baselineLabel ?? 'baseline' }}</span
      >
    </div>
    <div ref="el" class="chart" />
  </div>
</template>

<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { axisStyle, echarts, tooltipStyle } from '@/lib/echarts'
import type { FieldPayload } from '@/types/api'

type Surface = FieldPayload['surface']
const props = defineProps<{
  surface: Surface | null
  baseline?: Surface | null
  surfaceLabel?: string
  baselineLabel?: string
}>()
const UPPER = '#5ab0ff'
const LOWER = '#ff8a5c'
const el = ref<HTMLDivElement>()
let chart: echarts.ECharts | null = null

function side(s: Surface, which: 'upper' | 'lower') {
  return s.x
    .map((x, i) => [x, s.cp[i]!] as [number, number])
    .filter((_, i) => s.side[i] === which)
    .sort((a, b) => a[0] - b[0])
}

function render() {
  if (!chart) return
  const series: echarts.EChartsCoreOption[] = []
  const line = (name: string, data: [number, number][], color: string, dashed = false) => ({
    name,
    // a faded dashed line for the baseline, so it reads as the reference behind this case
    z: dashed ? 1 : 2,
    type: 'line',
    data,
    showSymbol: false,
    lineStyle: {
      color,
      width: dashed ? 1.1 : 1.8,
      type: dashed ? [5, 4] : 'solid',
      opacity: dashed ? 0.7 : 1
    },
    itemStyle: { color }
  })
  if (props.surface) {
    series.push(line('Upper', side(props.surface, 'upper'), UPPER))
    series.push(line('Lower', side(props.surface, 'lower'), LOWER))
  }
  if (props.baseline) {
    series.push(line('Baseline upper', side(props.baseline, 'upper'), UPPER, true))
    series.push(line('Baseline lower', side(props.baseline, 'lower'), LOWER, true))
  }
  chart.setOption(
    {
      animation: false,
      grid: { left: 48, right: 14, top: 8, bottom: 30 },
      legend: { show: false },
      tooltip: {
        ...tooltipStyle,
        trigger: 'axis',
        valueFormatter: (v: number) => v?.toFixed(3)
      },
      xAxis: {
        ...axisStyle,
        type: 'value',
        name: 'x/c',
        min: 0,
        max: 1,
        nameGap: 18,
        nameLocation: 'middle'
      },
      yAxis: {
        ...axisStyle,
        type: 'value',
        name: 'Cp',
        inverse: true,
        nameLocation: 'middle',
        nameGap: 32,
        axisLabel: { ...axisStyle.axisLabel, hideOverlap: true }
      },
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
watch(() => [props.surface, props.baseline], render)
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
.legend {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  align-items: center;
  gap: 2px 12px;
  padding: 4px 12px 0;
  font-size: 11px;
  color: var(--text-2);
  white-space: nowrap;
}
.key {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}
.sw {
  width: 9px;
  height: 9px;
  border-radius: 2px;
}
.sep {
  width: 1px;
  height: 12px;
  background: var(--line-2);
}
.ln {
  width: 22px;
  height: 8px;
}
.ln line {
  stroke: var(--text);
  stroke-width: 1.8;
}
.ln.dashed line {
  stroke: var(--text-2);
  stroke-width: 1.2;
  stroke-dasharray: 5 4;
}
</style>
