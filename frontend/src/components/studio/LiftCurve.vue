<!-- Cl against angle of attack, one line per airfoil and speed, from the study's stored cases.
     Hollow points: the trust gate did not pass them, so they don't look like trusted values. -->
<template>
  <div ref="el" class="chart" />
</template>

<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { axisStyle, echarts, legendStyle, tooltipStyle } from '@/lib/echarts'
import { latest, reynolds, trustView } from '@/lib/trust'
import type { Case } from '@/types/api'

const props = defineProps<{ cases: Case[]; selectedId: number | null }>()
const emit = defineEmits<{ select: [id: number] }>()
const el = ref<HTMLDivElement>()
let chart: echarts.ECharts | null = null
const PALETTE = ['#3fd8c5', '#c792ea', '#f5b544', '#5ab0ff', '#ff8a5c']

function render() {
  if (!chart) return
  const groups = new Map<string, Case[]>()
  for (const c of props.cases) {
    if (!latest(c)) continue
    const key = `${c.airfoil} · Re ${(reynolds(c.u_inf) / 1e6).toFixed(1)}M`
    groups.set(key, [...(groups.get(key) ?? []), c])
  }
  const series = [...groups.entries()].map(([name, cs], k) => {
    const color = PALETTE[k % PALETTE.length]
    return {
      name,
      type: 'line',
      symbol: 'circle',
      symbolSize: (_: unknown, p: { data: { id: number } }) =>
        p.data.id === props.selectedId ? 11 : 7,
      lineStyle: { color, width: 1.4 },
      itemStyle: { color },
      data: cs
        .sort((a, b) => a.aoa_deg - b.aoa_deg)
        .map((c) => {
          const r = latest(c)!
          const t = trustView(c)
          return {
            id: c.id,
            value: [c.aoa_deg, r.cl],
            cd: r.cd,
            trust: t.label,
            itemStyle:
              t.tone === 'ok' || t.tone === 'info'
                ? undefined
                : { color: '#07090c', borderColor: color, borderWidth: 2 }
          }
        })
    }
  })
  chart.setOption(
    {
      animation: false,
      grid: { left: 44, right: 14, top: 26, bottom: 30 },
      legend: { ...legendStyle, top: 0, right: 8, type: 'scroll' },
      tooltip: {
        ...tooltipStyle,
        trigger: 'item',
        formatter: (p: {
          seriesName: string
          data: { value: number[]; cd: number; trust: string }
        }) =>
          `${p.seriesName}<br/>α ${p.data.value[0]}° · Cl ${p.data.value[1]!.toFixed(3)} · Cd ${p.data.cd.toFixed(4)}<br/>${p.data.trust}`
      },
      xAxis: { ...axisStyle, type: 'value', name: 'α (deg)', nameLocation: 'middle', nameGap: 18 },
      yAxis: { ...axisStyle, type: 'value', name: 'Cl', nameGap: 8 },
      series
    },
    { notMerge: true }
  )
}

let observer: ResizeObserver
onMounted(() => {
  chart = echarts.init(el.value!)
  chart.on('click', (p) => emit('select', (p.data as { id: number }).id))
  observer = new ResizeObserver(() => chart?.resize())
  observer.observe(el.value!)
  render()
})
onBeforeUnmount(() => {
  observer?.disconnect()
  chart?.dispose()
})
watch(() => [props.cases, props.selectedId], render, { deep: true })
</script>

<style scoped>
.chart {
  width: 100%;
  height: 100%;
}
</style>
