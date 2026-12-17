<!-- Cl against angle of attack, one line per airfoil and speed, from the study's stored cases.
     Points outside the surrogate's training range are drawn hollow, so untrusted values
     don't look like trusted ones. -->
<template>
  <div ref="el" style="width: 100%; height: 300px"></div>
</template>

<script setup>
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import * as echarts from 'echarts/core'
import { LineChart } from 'echarts/charts'
import { GridComponent, LegendComponent, TooltipComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'

echarts.use([LineChart, GridComponent, LegendComponent, TooltipComponent, CanvasRenderer])

const props = defineProps({ cases: { type: Array, required: true } })
const el = ref(null)
let chart = null

function seriesFrom(cases) {
  const groups = new Map()
  for (const c of cases) {
    const latest = c.results.at(-1)
    if (!latest) continue
    // Reynolds number on a 1 m chord, nu = 1.56e-5 m^2/s (as in backend/app/surrogate/envelope.py)
    const key = `${c.airfoil} · Re ${(c.u_inf / 1.56e-5 / 1e6).toFixed(1)}M`
    if (!groups.has(key)) groups.set(key, [])
    groups.get(key).push({ c, latest })
  }
  return [...groups.entries()].map(([name, points]) => ({
    name,
    type: 'line',
    symbol: 'circle',
    symbolSize: 8,
    data: points
      .sort((a, b) => a.c.aoa_deg - b.c.aoa_deg)
      .map(({ c, latest }) => ({
        value: [c.aoa_deg, latest.cl],
        cd: latest.cd,
        source: latest.source,
        trusted: c.trust.in_envelope,
        itemStyle: c.trust.in_envelope ? undefined : { color: '#fff', borderWidth: 2 }
      }))
  }))
}

function render() {
  if (!chart) return
  chart.setOption(
    {
      tooltip: {
        trigger: 'item',
        formatter: ({ seriesName, data }) =>
          `${seriesName}<br/>α = ${data.value[0]}°<br/>Cl = ${data.value[1].toFixed(3)}` +
          `<br/>Cd = ${data.cd.toFixed(4)}<br/>${data.source}` +
          (data.trusted ? '' : '<br/><b>outside training range</b>')
      },
      legend: { top: 0, type: 'scroll' },
      grid: { left: 50, right: 20, top: 40, bottom: 40 },
      xAxis: { type: 'value', name: 'α (deg)', nameLocation: 'middle', nameGap: 26 },
      yAxis: { type: 'value', name: 'Cl' },
      series: seriesFrom(props.cases)
    },
    { notMerge: true }
  )
}

const resize = () => chart?.resize()
onMounted(() => {
  chart = echarts.init(el.value)
  render()
  window.addEventListener('resize', resize)
})
onBeforeUnmount(() => {
  window.removeEventListener('resize', resize)
  chart?.dispose()
})
watch(() => props.cases, render, { deep: true })
</script>
