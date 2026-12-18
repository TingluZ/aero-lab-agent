<!-- Surface pressure coefficient along the chord, upper and lower surfaces. The axis is flipped
     (negative Cp up), the usual aerodynamics convention: the suction side then sits on top, and
     the area between the two curves is proportional to the section's lift. -->
<template>
  <div ref="el" class="chart" />
</template>

<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { axisStyle, echarts, legendStyle, tooltipStyle } from '@/lib/echarts'
import type { FieldPayload } from '@/types/api'

type Surface = FieldPayload['surface']
const props = defineProps<{ surface: Surface | null; baseline?: Surface | null; uInf?: number }>()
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
    type: 'line',
    data,
    showSymbol: false,
    lineStyle: { color, width: dashed ? 1 : 1.6, type: dashed ? 'dashed' : 'solid' },
    itemStyle: { color }
  })
  if (props.surface) {
    series.push(line('Upper', side(props.surface, 'upper'), '#5ab0ff'))
    series.push(line('Lower', side(props.surface, 'lower'), '#ff8a5c'))
  }
  if (props.baseline) {
    series.push(line('Baseline upper', side(props.baseline, 'upper'), '#5ab0ff', true))
    series.push(line('Baseline lower', side(props.baseline, 'lower'), '#ff8a5c', true))
  }
  chart.setOption(
    {
      animation: false,
      grid: { left: 44, right: 14, top: 26, bottom: 30 },
      legend: { ...legendStyle, top: 0, right: 8 },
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
        nameLocation: 'start',
        nameGap: 8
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
.chart {
  width: 100%;
  height: 100%;
}
</style>
