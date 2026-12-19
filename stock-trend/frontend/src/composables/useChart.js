import { init, use } from 'echarts/core'
import { CanvasRenderer } from 'echarts/renderers'
import { LineChart, BarChart, HeatmapChart, CandlestickChart, ScatterChart, PieChart } from 'echarts/charts'
import {
  TooltipComponent, GridComponent, DataZoomComponent, LegendComponent,
  MarkPointComponent, MarkLineComponent, MarkAreaComponent, VisualMapComponent, GraphicComponent,
} from 'echarts/components'
import { onBeforeUnmount, ref, watch } from 'vue'
import { accent } from '../lib/theme'

use([
  CanvasRenderer, LineChart, BarChart, HeatmapChart, CandlestickChart, ScatterChart, PieChart,
  TooltipComponent, GridComponent, DataZoomComponent, LegendComponent,
  MarkPointComponent, MarkLineComponent, MarkAreaComponent, VisualMapComponent, GraphicComponent,
])

const axis = {
  axisLabel: { color: '#72839a', fontSize: 11, hideOverlap: true },
  axisTick: { show: false },
  axisLine: { lineStyle: { color: '#dce4ed' } },
  splitLine: { lineStyle: { color: '#e9eef5', type: 'dashed' } },
}
const theme = {
  color: [accent, '#d59328', '#5867b6', '#1797ac', '#dc5971'],
  textStyle: { fontFamily: 'Arial, Microsoft YaHei, sans-serif', color: '#536781' },
  categoryAxis: { ...axis, splitLine: { show: false } },
  valueAxis: { ...axis, axisLine: { show: false } },
  legend: { itemWidth: 16, itemHeight: 8, itemGap: 18, textStyle: { color: '#52657b', fontSize: 12 } },
  tooltip: { confine: true, borderWidth: 0, backgroundColor: '#16263ff2', textStyle: { color: '#fff', fontSize: 12 } },
}

// render 可以先于 v-if 挂载发生。容器重建时必须释放旧实例，再向新节点绑定观察器。
export function useChart(renderFn, { immediate = true } = {}) {
  const el = ref(null)
  let chart
  let observer
  let ready = immediate

  function render() {
    ready = true
    if (!el.value?.clientWidth || !el.value.clientHeight) return
    chart ||= init(el.value, theme)
    chart.setOption({ animationDuration: 280, ...renderFn() }, { notMerge: true })
  }
  function resize() {
    if (!el.value?.clientWidth || !el.value.clientHeight) return
    if (chart) chart.resize()
    else if (ready) render()
  }
  function dispose() {
    observer?.disconnect()
    chart?.dispose()
    chart = null
  }
  watch(el, node => {
    dispose()
    if (!node) return
    observer = new ResizeObserver(resize)
    observer.observe(node)
    if (ready) render()
  }, { flush: 'post' })
  onBeforeUnmount(dispose)
  return { el, chart: () => chart, render, resize }
}
