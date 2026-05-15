<script setup>
import Plotly from 'plotly.js-dist-min'
import { nudgePlotlyColorbarTitleRight, detachPlotlyColorbarTitleNudge } from '@/utils/plotlyColorbarTitleNudge.js'
import { ref, onMounted, watch, onBeforeUnmount, computed } from 'vue'

const el = ref(null)

const props = defineProps({
  positions: { type: Array, required: true },   
  aaList:    { type: Array, required: true },   
  matrix:    { type: Array, required: true },   
  title:     { type: String, default: '' },
  height:    { type: Number, default: 460 },

  zMin:          { type: Number, default: 0 },
  zMax:          { type: Number, default: 1 },
  colorbarTitle: { type: String, default: 'Pathogenicity' },
  xTitle:        { type: String, default: 'Residue Index' },
  yTitle:        { type: String, default: 'Amino Acids' },

  gapBg:         { type: String, default: '#f2f2f2' },

  xDtick:        { type: Number, default: 3 }
})


function clampMatrix () {
  const EPS = 1e-5, lo = 0, hi = 1
  return props.matrix.map(row =>
    row.map(v => {
      if (v == null || Number.isNaN(v)) return null
      let n = +v
      if (n > 0 && n < EPS) n = EPS
      return Math.min(hi, Math.max(lo, n))
    })
  )
}

function createMatrixWithGaps() {
  const clamped = clampMatrix()
  const ordered = clamped.map(row => colOrder.value.map(idx => row[idx] ?? null))
  
  const withGaps = []
  for (let i = 0; i < ordered.length; i++) {
    const row = []
    for (let j = 0; j < ordered[i].length; j++) {
      row.push(ordered[i][j])
      if (j < ordered[i].length - 1) {
        row.push(null) 
      }
    }
    withGaps.push(row)
    if (i < ordered.length - 1) {
      withGaps.push(new Array(row.length).fill(null)) 
    }
  }
  
  return withGaps
}

function buildWTMapFromZeros(matrix, aaList) {
  const rows = aaList.length
  const cols = rows ? (matrix[0]?.length || 0) : 0
  const map = new Map() 
  for (let c = 0; c < cols; c++) {
    let wt = ''
    for (let r = 0; r < rows; r++) {
      const v = matrix[r][c]
      if (v != null && Number.isFinite(+v) && +v === 0) { wt = aaList[r]; break }
    }
    map.set(c, wt)
  }
  return map
}

const PALETTE = {
  puce:'#D48D92', bittersweet:'#FA6D64', roseQuartz:'#BCA2B3',
  powderBlue:'#A6B4CC', babyBlue:'#8DCDED',
}
const whiteToBrandScale = [
  [0.00000, '#ffffff'],
  [0.00001, '#ffffff'], 
  [0.001,   '#D48D92'],
  [0.25,    '#A6B4CC'],
  [0.50,    '#BCA2B3'],
  [0.75,    '#FA6D64'],
  [1.00,    '#8DCDED']
]

const posSorted = computed(() => {
  const arr = [...props.positions].map(Number).filter(Number.isFinite)
  return Array.from(new Set(arr)).sort((a,b)=>a-b)
})
const colOrder = computed(() =>
  posSorted.value.map(p => props.positions.indexOf(p))
)

const minX = computed(() => posSorted.value[0] ?? 0)
const maxX = computed(() => posSorted.value[posSorted.value.length - 1] ?? 0)


const xPad = computed(() => {
  const xs = posSorted.value
  if (xs.length < 2) return 1
  let minGap = Infinity
  for (let i = 1; i < xs.length; i++) {
    const g = xs[i] - xs[i - 1]
    if (g > 0 && g < minGap) minGap = g
  }
  return Number.isFinite(minGap) && minGap > 0 ? minGap : 1
})
const xRangePadded = computed(() => [minX.value - xPad.value, maxX.value + xPad.value])

const dynamicHeight = computed(() => {
  const perRow = 26, padding = 160
  return Math.max(props.height, perRow * props.aaList.length + padding)
})

function orderMatrix(z) {
  return z.map(row => colOrder.value.map(idx => row[idx] ?? null))
}


function buildTextMatrixFromWTMap(wtMap) {
  
  return props.aaList.map((mutAA, r) =>
    colOrder.value.map(origColIdx => {
      const v = props.matrix?.[r]?.[origColIdx]
      const wt = wtMap.get(origColIdx) || ''
      if (v != null && Number.isFinite(+v) && +v === 0) return wt
      return wt ? `${wt}→${mutAA}` : `${mutAA}`
    })
  )
}


function draw () {
  if (!el.value) return

  const wtMap      = buildWTMapFromZeros(props.matrix, props.aaList)

  const zOrdered   = orderMatrix(clampMatrix())
  const textMatrix = buildTextMatrixFromWTMap(wtMap)

  const data = [{
    x: posSorted.value,
    y: props.aaList,
    z: zOrdered,
    text: textMatrix,                                           
    type: 'heatmap',
    colorscale: whiteToBrandScale,
    zmin: props.zMin,
    zmax: props.zMax,
    xgap: 3,  
    ygap: 3,  
    colorbar: {
      title: {
        text: props.colorbarTitle || 'Pathogenicity',
        side: 'right',
        font: { size: 16, weight: 'bold' },
      },
      tick0: props.zMin,
      dtick: (props.zMax - props.zMin) / 5,
      ticks: 'outside',
      tickformat: '.1f',
      thickness: 18,
      len: 0.9
    },
    hovertemplate: '%{text}<br>Pos %{x:,.0f}<br>%{z:.2f}<extra></extra>'
  }]

  const layout = {
    title: { text: props.title, x: 0.02, xanchor: 'left' },
    margin: { t: 48, r: 128, b: 22, l: 120 },
    height: dynamicHeight.value,
    uirevision: 'keep',
    dragmode: false,

    xaxis: {
      title: { text: props.xTitle || 'Residue Index', font: { size: 15 }, standoff: 25 },
      type: 'linear',
      autorange: false,
      range: xRangePadded.value.slice(),
      fixedrange: true,
      tickmode: 'linear',
      tick0: minX.value,
      dtick: props.xDtick,
      tickformat: ',d',
      ticklen: 0,
      ticks: '',
      showgrid: true,
      gridcolor: 'white',
      gridwidth: 1,
      rangeslider: {
        visible: true,
        range: xRangePadded.value.slice(),
        thickness: 0.12,
        bgcolor: '#eef2f7',
        bordercolor: '#cbd5e1',
        borderwidth: 1
      }
    },

    yaxis: {
      title: { text: props.yTitle || 'Amino Acids', font: { size: 18 }, standoff: 16 },
      autorange: 'reversed',
      fixedrange: true,
      tickmode: 'array',
      ticktext: props.aaList,
      tickfont: { size: 12 },
      automargin: true,
      ticklen: 0,
      ticks: '',
      showgrid: true,
      gridcolor: 'white',
      gridwidth: 1
    },

    paper_bgcolor: '#fefefe',
    plot_bgcolor: '#e0e0e0'  
  }

  const config = {
    responsive: true,
    displaylogo: false,
    scrollZoom: false,
    doubleClick: false,
    modeBarButtonsToRemove: ['pan2d', 'zoom2d', 'autoScale2d', 'resetScale2d']
  }

  Plotly.react(el.value, data, layout, config)
  nudgePlotlyColorbarTitleRight(el.value, 18)
}

function onResize () { if (el.value) Plotly.Plots.resize(el.value) }

onMounted(() => { draw(); window.addEventListener('resize', onResize) })
onBeforeUnmount(() => {
  window.removeEventListener('resize', onResize)
  detachPlotlyColorbarTitleNudge(el.value)
})
watch(
  () => [props.positions, props.aaList, props.matrix, props.title, props.height, props.zMin, props.zMax, props.xDtick],
  draw,
  { deep: true }
)
</script>

<template>
  <div ref="el" style="width:100%"></div>
</template>
