<script setup>
import { ref, onMounted, onBeforeUnmount, watch, computed } from 'vue'

const el = ref(null)

const props = defineProps({
  positions:   { type: Array,  required: true },   // original order
  aaList:      { type: Array,  required: true },   // ['A','C',...,'Y']
  matrix:      { type: Array,  required: true },   // aaList x positions

  title:       { type: String, default: 'Average Pathogenicity' },
  height:      { type: Number, default: 400 },
  yMax:        { type: Number, default: 1 },

  // label every Nth x tick as <AA_with_zero><pos> (M1, E3, …)
  xtickStep:   { type: Number, default: 2 },

  bg:          { type: String,  default: '#f5f5f7' }
})

// column means (ignore nulls)
function columnMeans(matrix) {
  const rows = matrix.length, cols = rows ? matrix[0].length : 0
  const out = new Array(cols).fill(null)
  for (let c = 0; c < cols; c++) {
    let sum = 0, cnt = 0
    for (let r = 0; r < rows; r++) {
      const v = matrix[r][c]
      if (v != null && Number.isFinite(+v)) { sum += +v; cnt++ }
    }
    out[c] = cnt ? (sum / cnt) : null
  }
  return out
}

// first AA in a column that is ~0
function zeroLettersFromMatrix(matrix, aaList) {
  const rows = matrix.length, cols = rows ? matrix[0].length : 0
  const EPS = 1e-12
  const letters = new Array(cols).fill('')
  for (let c = 0; c < cols; c++) {
    for (let r = 0; r < rows; r++) {
      const v = matrix[r][c]
      if (v != null && Number.isFinite(+v) && Math.abs(+v) <= EPS) { letters[c] = aaList[r]; break }
    }
  }
  return letters
}

// ticks (0, step, 2*step, …)
const tickIdx  = computed(() => {
  const s = Math.max(1, props.xtickStep)
  return props.positions.map((_, i) => i).filter(i => i % s === 0)
})
const tickVals = computed(() => tickIdx.value.map(i => props.positions[i]))
const tickText = computed(() => {
  const letters = zeroLettersFromMatrix(props.matrix, props.aaList)
  return tickIdx.value.map(i => {
    const p = props.positions[i], L = (letters[i] ?? '')
    return L ? `${L}${p}` : String(p)
  })
})

const minX = computed(() => props.positions[0] ?? 0)
const maxX = computed(() => props.positions[props.positions.length - 1] ?? 0)

function draw() {
  if (!el.value) return

  const yAvg = columnMeans(props.matrix)
  const letters = zeroLettersFromMatrix(props.matrix, props.aaList)
  const hoverText = props.positions.map((p, i) => (letters[i] ? `${letters[i]}${p}` : String(p)))

  const traces = [{
    x: props.positions,
    y: yAvg,
    type: 'scatter',
    mode: 'lines+markers',
    marker: { 
      size: 4, 
      color: '#000000',
      line: { width: 1, color: '#ffffff' }
    },
    line: { width: 1.5, color: '#000000' },
    text: hoverText,
    hovertemplate: '<b>Residue %{text}</b><br>Position: %{x:,.0f}<br>Avg Score: %{y:.2f}<extra></extra>',
    name: 'Average Pathogenicity',
    showlegend: false
  }]

  const layout = {
    title: { 
      text: props.title, 
      x: 0.02, 
      xanchor: 'left', 
      font: { size: 18, color: '#1f2937' } 
    },
    height: props.height,
    margin: { t: 60, r: 20, b: 60, l: 80 },
    showlegend: false,
    dragmode: false,
    hovermode: 'closest',
    uirevision: 'keep',
    plot_bgcolor: props.bg,
    paper_bgcolor: '#ffffff',

    xaxis: {
      type: 'linear',
      autorange: false,
      range: [minX.value, maxX.value],
      tickmode: 'array',
      tickvals: tickVals.value,
      ticktext: tickText.value,
      tickangle: 90,
      tickfont: { size: 9, color: '#374151' },
      ticks: 'outside',
      ticklen: 5,
      tickcolor: '#d1d5db',
      fixedrange: true,
      title: { 
        text: 'Residue Position', 
        font: { size: 14, color: '#374151' },
        standoff: 10
      },
      gridcolor: '#e5e7eb',
      gridwidth: 1,
      zeroline: false,
      automargin: true
    },

    yaxis: {
      rangemode: 'tozero',
      range: [0, 1],
      fixedrange: true,
      zeroline: true,
      zerolinecolor: '#d1d5db',
      zerolinewidth: 1,
      tickfont: { size: 11, color: '#374151' },
      title: { 
        text: 'Average Pathogenicity', 
        font: { size: 14, color: '#374151' },
        standoff: 10
      },
      gridcolor: '#e5e7eb',
      gridwidth: 1,
      automargin: true
    }
  }

  const config = {
    responsive: true,
    displaylogo: false,
    doubleClick: false,
    scrollZoom: false,
    modeBarButtonsToRemove: ['pan2d', 'zoom2d', 'autoScale2d', 'resetScale2d', 'lasso2d', 'select2d', 'toggleSpikelines', 'hoverClosestCartesian', 'hoverCompareCartesian'],
    displayModeBar: false
  }

  // Use Plotly instead of ZingChart
  import('plotly.js-dist-min').then(Plotly => {
    Plotly.default.react(el.value, traces, layout, config)
  })
}

function onResize() { 
  if (el.value && window.Plotly) {
    window.Plotly.Plots.resize(el.value)
  }
}

onMounted(() => { 
  draw()
  window.addEventListener('resize', onResize) 
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', onResize)
  if (el.value && window.Plotly) {
    window.Plotly.purge(el.value)
  }
})

watch(
  () => [props.positions, props.matrix, props.height, props.yMax, props.xtickStep],
  draw,
  { deep: true }
)
</script>

<template>
  <div ref="el" style="width:100%"></div>
</template>
