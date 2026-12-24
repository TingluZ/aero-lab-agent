// ECharts with only the parts the workstation uses, plus a shared dark style.
import * as echarts from 'echarts/core'
import { LineChart, ScatterChart } from 'echarts/charts'
import {
  GridComponent,
  LegendComponent,
  MarkAreaComponent,
  MarkLineComponent,
  TooltipComponent
} from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'

echarts.use([
  LineChart,
  ScatterChart,
  GridComponent,
  LegendComponent,
  MarkAreaComponent,
  MarkLineComponent,
  TooltipComponent,
  CanvasRenderer
])

export { echarts }

const axisLine = { lineStyle: { color: '#2a313c' } }
export const axisStyle = {
  axisLine,
  axisTick: { show: false },
  axisLabel: { color: '#7d8590', fontFamily: 'ui-monospace, Menlo, monospace', fontSize: 10 },
  splitLine: { lineStyle: { color: '#161b22' } },
  nameTextStyle: { color: '#9aa3ae', fontSize: 11 }
}
export const tooltipStyle = {
  backgroundColor: '#12161c',
  borderColor: '#2a313c',
  textStyle: { color: '#d8dde4', fontSize: 11 }
}
export const legendStyle = {
  textStyle: { color: '#9aa3ae', fontSize: 11 },
  itemWidth: 14,
  itemHeight: 2,
  icon: 'rect'
}
