// ECharts 按需注册（全站共用的单一入口）。
// 直接 `import * as echarts from 'echarts'` 会把全部图表/组件打进主包（约 1MB）；
// 本项目实际只用到 折线/柱状/饼图 + Grid/Tooltip/Legend/Title，按需注册后主包显著缩小。
import * as echarts from 'echarts/core'
import { BarChart, LineChart, PieChart } from 'echarts/charts'
import {
  GridComponent,
  LegendComponent,
  TitleComponent,
  TooltipComponent,
} from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'

echarts.use([
  BarChart,
  LineChart,
  PieChart,
  GridComponent,
  LegendComponent,
  TitleComponent,
  TooltipComponent,
  CanvasRenderer,
])

export default echarts
