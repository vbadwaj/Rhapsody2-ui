<script setup>
import { ref, computed, onMounted, onBeforeUnmount, nextTick, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import Plotly from 'plotly.js-dist-min'
import ProteinViewer3D from './ProteinViewer3D.vue' // ⬅️ 3D viewer
import { API_BASE } from '../config/api.js'
import { nudgePlotlyColorbarTitleRight } from '../utils/plotlyColorbarTitleNudge.js'

const route = useRoute()
const router = useRouter()
const seqFromUrl = computed(() => (route.query.seq || '').toString())
const seq = computed(() => apiSeq.value || seqFromUrl.value)

const jobId = computed(() => (route.query.job || '').toString())
const jobType = computed(() => (route.query.type || 'legacy').toString())
const loading = ref(false)
const errorMsg = ref('')
const job = ref(null)       
const apiSeq = ref('') 

// For custom PDB jobs: never use pdbId (avoids AlphaFold/RCSB fetches)
// For legacy jobs: fall back to Q07878 for backward compatibility
const pdbId = computed(() => {
  if (jobType.value === 'custom') return ''
  const seqValue = seq.value || ''
  return seqValue.trim() || 'Q07878'
})

/**
 * Primary symbols from UniProt `genes[]` (each block has one official `geneName`).
 * Entries can list one gene or several (e.g. fusion / polycistronic); synonyms are not included here.
 */
function extractPrimaryGeneSymbols(uniprotJson){
  const genes = uniprotJson?.genes
  if (!Array.isArray(genes) || !genes.length) return []
  const seen = new Set()
  const out = []
  for (const g of genes){
    const v = g?.geneName?.value
    if (typeof v !== 'string') continue
    const s = v.trim()
    if (!s) continue
    const key = s.toUpperCase()
    if (seen.has(key)) continue
    seen.add(key)
    out.push(s)
  }
  return out
}

function extractPrimaryProteinName(uniprotJson){
  const pd = uniprotJson?.proteinDescription
  const recommended = pd?.recommendedName?.fullName?.value
  if (typeof recommended === 'string' && recommended.trim()) return recommended.trim()
  const submitted = pd?.submissionNames?.[0]?.fullName?.value
  if (typeof submitted === 'string' && submitted.trim()) return submitted.trim()
  const alternative = pd?.alternativeNames?.[0]?.fullName?.value
  if (typeof alternative === 'string' && alternative.trim()) return alternative.trim()
  return ''
}

/** Display string: one symbol, or several joined with " / " (legacy jobs only). */
const uniprotGeneLabel = ref('')
const uniprotProteinLabel = ref('')
let uniprotGeneFetchSerial = 0

async function refreshUniprotGeneLabel() {
  if (jobType.value === 'custom') {
    uniprotGeneLabel.value = ''
    uniprotProteinLabel.value = ''
    return
  }
  const acc = (pdbId.value || '').trim()
  if (!acc) {
    uniprotGeneLabel.value = ''
    uniprotProteinLabel.value = ''
    return
  }
  const serial = ++uniprotGeneFetchSerial
  uniprotGeneLabel.value = ''
  uniprotProteinLabel.value = ''
  try {
    const r = await fetch(`https://rest.uniprot.org/uniprotkb/${encodeURIComponent(acc)}.json`)
    if (serial !== uniprotGeneFetchSerial) return
    if (!r.ok) return
    const j = await r.json()
    if (serial !== uniprotGeneFetchSerial) return
    const symbols = extractPrimaryGeneSymbols(j)
    if (symbols.length) uniprotGeneLabel.value = symbols.join(' / ')
    const proteinName = extractPrimaryProteinName(j)
    if (proteinName) uniprotProteinLabel.value = proteinName
  } catch (e) {
    console.warn('UniProt gene name lookup failed:', e)
  }
}

function stripStructureFilenameExt(name){
  const s = (name || '').toString().trim()
  if (!s) return ''
  return s.replace(/\.(pdb|cif|mmcif|ent)(\.gz)?$/i, '')
}

/** Legacy: “&lt;UniProt&gt; - &lt;Gene&gt;”. Custom: uploaded / job PDB stem + “_” + chain (no UniProt gene lookup). */
const alphafoldStructureHeading = computed(() => {
  if (jobType.value === 'custom') {
    const j = job.value
    const raw = (j?.pdb_id || j?.uniprot_id || apiSeq.value || jobId.value || '').toString().trim()
    const base = stripStructureFilenameExt(raw) || 'structure'
    const c = (pdbChain.value || 'A').toString().trim().toUpperCase()
    const ch = c && c.length >= 1 ? c.slice(0, 1) : 'A'
    return `${base}_${ch}`
  }
  const acc = (pdbId.value || '').trim()
  if (!acc) return 'AlphaFold Structure'
  const gene = (uniprotGeneLabel.value || '').trim()
  if (gene) return `${acc} - ${gene}`
  return acc
})

const alphafoldStructureProteinSubtitle = computed(() => {
  if (jobType.value === 'custom') return ''
  return (uniprotProteinLabel.value || '').trim()
})
const shouldMarqueeProteinSubtitle = computed(() => alphafoldStructureProteinSubtitle.value.length > 44)
// Chain used for analysis: set from job when loading custom PDB result, else default 'A'
const pdbChain = ref('A')

// Viewer height: fills available space (viewport - header - padding)
const viewerHeight = computed(() => Math.max(300, window.innerHeight - 160))
const selectedFragment = ref('F1')
const actualFragmentCount = ref(0) // Will be dynamically fetched from API
const fragmentPdbUrl = ref('')
watch(
  [jobId, jobType],
  () => {
    if (jobType.value === 'custom' && jobId.value) {
      fragmentPdbUrl.value = `${API_BASE}/api/custom-jobs/${jobId.value}/pdb`
    }
  },
  { immediate: true }
)
const selectionOffset = ref(0)

// Base path for local fragment data
const FRAGMENT_BASE_PATH = '/path/to/your/data'

// Dynamic fragment count - could be updated based on protein data
const maxFragments = computed(() => {
  return actualFragmentCount.value
})

// Function to load mutation data from local fragment folder
async function loadFragmentData(fragment) {
  try {
    // Use new format with uniprot_id, fallback to legacy format
    const uniprotId = pdbId.value
    const url = `${API_BASE}/api/fragment-data/${uniprotId}/${fragment}/predictions`
    const response = await fetch(url)
    if (!response.ok) {
      throw new Error(`Failed to load fragment ${fragment} data: ${response.status}`)
    }
    
    const data = await response.text()
    parseTxt(data, `predictions_${fragment}.txt`)
    
    return true
  } catch (e) {
    console.error(`Failed to load fragment ${fragment} data:`, e)
    return false
  }
}

// Function to load custom PDB mutation data
async function loadCustomPdbData() {
  const response = await fetch(`${API_BASE}/api/custom-jobs/${jobId.value}/predictions`)
  if (!response.ok) {
    let detail = 'HTTP ' + response.status
    try {
      const j = await response.json()
      if (j?.detail != null) detail = typeof j.detail === 'string' ? j.detail : JSON.stringify(j.detail)
    } catch {
      /* ignore */
    }
    throw new Error('Could not load predictions: ' + detail)
  }

  const data = await response.text()
  if (!data || !data.trim()) {
    throw new Error('Predictions file for this job is empty.')
  }
  records.value = parsePredictionText(data)
  loadedFileName.value = 'custom_pdb_' + jobId.value + '.txt'
  loadedFileText.value = data
  if (!records.value.length) {
    throw new Error(
      'No prediction rows parsed (unexpected file format). Check predictions.txt columns.'
    )
  }
}

// Function to get PDB file URL for fragment
function getFragmentPdbUrl(fragment) {
  const uniprotId = pdbId.value
  return `${API_BASE}/api/fragment-data/${uniprotId}/${fragment}/pdb`
}

// Function to fetch available fragments for a UniProt ID
async function fetchFragmentCount(uniprotId) {
  if (!uniprotId || !uniprotId.trim()) {
    return 0
  }
  
  try {
    const response = await fetch(`${API_BASE}/api/uniprot/${uniprotId}/fragments/list`)
    if (!response.ok) {
      console.warn(`Failed to fetch fragments for ${uniprotId}: ${response.status}`)
      return 0
    }
    
    const data = await response.json()
    const count = data.count || data.fragments?.length || 0
    console.log(`Found ${count} fragments for ${uniprotId}:`, data.fragments)
    return count
  } catch (e) {
    console.error(`Error fetching fragments for ${uniprotId}:`, e)
    return 0
  }
}
const aaList = ref(['A','C','D','E','F','G','H','I','K','L','M','N','P','Q','R','S','T','V','W','Y'])

const records = ref([])
const loadedFileName = ref('')
const loadedFileText = ref('')

// Windowing: always 100 columns per heatmap; create as many windows as needed
const WINDOW_SIZE = 100

// Min and max residue index seen (from uploaded records OR from sequence length)
const minPos = computed(() => {
  if (records.value.length === 0) return 1
  let minFromRecords = Infinity
  for (const r of records.value) if (r.pos < minFromRecords) minFromRecords = r.pos
  return minFromRecords === Infinity ? 1 : minFromRecords
})

const maxPos = computed(() => {
  let maxFromRecords = 0
  for (const r of records.value) if (r.pos > maxFromRecords) maxFromRecords = r.pos
  const fromSeq = seq.value?.length || 0
  return Math.max(maxFromRecords, fromSeq)
})

function parsePredictionText(text) {
  const out = []
  for (const line of text.split(/\r?\n/)) {
    if (!line || line.startsWith('#')) continue
    const cols = line.trim().split(/\s+/)
    if (cols.length < 5) continue
    const pos   = parseInt(cols[1], 10)
    const mut   = cols[3]?.toUpperCase()
    const score = Number(cols[4])
    if (Number.isFinite(pos) && mut && Number.isFinite(score)) {
      out.push({ pos, mut, score })
    }
  }
  return out
}

function parseTxt(text, filename='') {
  const out = parsePredictionText(text)
  records.value = out
  loadedFileName.value = filename
  loadedFileText.value = text
}

async function onFileChange(e) {
  const f = e.target.files?.[0]
  if (!f) return
  parseTxt(await f.text(), f.name)
}

const windows = computed(() => {
  const arr = []
  const w = WINDOW_SIZE
  const minP = minPos.value
  const maxP = Math.max(maxPos.value, minP + w - 1) // at least one window
  for (let start = minP; start <= maxP; start += w) {
    arr.push({ start, end: start + w - 1 })
  }
  return arr
})

function buildWindow(win) {
  // Use only as many positions as exist. If there are fewer than WINDOW_SIZE
  // residues remaining, do not pad the heatmap to 100 columns.
  const remaining = Math.max(0, maxPos.value - win.start + 1)
  const length = Math.min(WINDOW_SIZE, remaining || WINDOW_SIZE)
  const positions = Array.from({ length }, (_, i) => win.start + i)
  const byPos = new Map()
  for (const r of records.value) {
    if (r.pos >= win.start && r.pos <= win.end) {
      let m = byPos.get(r.pos)
      if (!m) { m = {}; byPos.set(r.pos, m) }
      m[r.mut] = r.score
    }
  }
  const matrix = aaList.value.map(aa => positions.map(p => byPos.get(p)?.[aa] ?? null))
  const wtLabels = positions.map(p => {
    const scoresByAA = byPos.get(p) || {}
    for (const aa of aaList.value) {
      const v = scoresByAA[aa]
      if (v != null && Number(v) === 0) return aa
    }
    const aaFromSeq = (seq.value?.[p - 1] || '').toUpperCase()
    return /[ACDEFGHIKLMNPQRSTVWY]/.test(aaFromSeq) ? aaFromSeq : ''
  })
  const hasData = matrix.some(row => row.some(v => v !== null))
  return { hasData, positions, aaList: aaList.value, matrix, wtLabels, start: win.start, end: win.end }
}

const windowsData = computed(() => windows.value.map(w => buildWindow(w)))

/** Heatmap / 3D coloring legend: interactive bins (widths match 0–1 scale on bar). */
const legendHoverKey = ref(null)
const legendZones = [
  { key: 'neutral', label: 'Neutral', range: '0–0.3', leftPct: 0, widthPct: 30 },
  { key: 'uncertain', label: 'Uncertain', range: '0.3–0.47', leftPct: 30, widthPct: 17 },
  { key: 'pathogenic', label: 'Pathogenic', range: '0.47–0.8', leftPct: 47, widthPct: 33 },
  { key: 'strict', label: 'High Confidence Pathogenic', range: '0.8–1', leftPct: 80, widthPct: 20 },
]

/* ======================= Score maps for 3D coloring ======================= */
const posToAAScores = computed(() => {
  const m = new Map()
  for (const r of records.value) {
    let aaObj = m.get(r.pos)
    if (!aaObj) { aaObj = {}; m.set(r.pos, aaObj) }
    aaObj[r.mut] = r.score
  }
  return m
})

// 3D viewer: average **mutations only** (exclude WT row). Every site has WT score 0 in the matrix;
// averaging all rows pulls toward ~0 and made the structure look uniformly pale/white.
/** One entry per sequence index in [minPos, maxPos] so the 3D viewer can list all 19 substitutions on click. */
const posInfoMap = computed(() => {
  const out = {}
  const minP = minPos.value
  const maxP = maxPos.value
  if (!Number.isFinite(minP) || !Number.isFinite(maxP) || maxP < minP) return out
  for (let pos = minP; pos <= maxP; pos++) {
    const aaObj = posToAAScores.value.get(pos) || {}
    let wt = ''
    for (const a of aaList.value) {
      const v = aaObj[a]
      if (v === 0) { wt = a; break }
    }
    if (!wt) {
      const fromSeq = (seq.value?.[pos - 1] || '').toUpperCase()
      if (/[ACDEFGHIKLMNPQRSTVWY]/.test(fromSeq)) wt = fromSeq
    }
    const entries = aaList.value.map(a => ({
      aa: a,
      score: (aaObj[a] != null ? Number(aaObj[a]) : NaN),
      isWT: !!(wt && a === wt),
    }))
    const vals = entries.filter(e => Number.isFinite(e.score)).map(e => e.score)
    const avg = vals.length ? vals.reduce((a, b) => a + b, 0) / vals.length : NaN
    out[pos] = { wt, entries, avg }
  }
  return out
})

const scoreMapViewer = computed(() => {
  const out = {}
  for (const [pos, aaObj] of posToAAScores.value.entries()) {
    const wt = posInfoMap.value[pos]?.wt || ''
    const vals = aaList.value
      .filter((a) => !wt || a !== wt)
      .map((a) => aaObj[a])
      .filter((v) => v != null && Number.isFinite(v))
    if (vals.length) out[pos] = vals.reduce((a, b) => a + b, 0) / vals.length
  }
  return out
})

const scoreMapViewerMin = computed(() => {
  const values = Object.values(scoreMapViewer.value).filter((v) => v != null && Number.isFinite(v))
  return values.length > 0 ? Math.min(...values) : 0
})

const scoreMapViewerMax = computed(() => {
  const values = Object.values(scoreMapViewer.value).filter((v) => v != null && Number.isFinite(v))
  return values.length > 0 ? Math.max(...values) : 1
})

/* ======================= Combined download for cards ======================= */
const cardRefs = []
const downloading = ref(false)
const hscrollRef = ref(null)
const currentGraphIndex = ref(0)
const heatmapScrollLeft = ref(0)
const heatmapMaxScrollLeft = ref(0)
let heatmapCardObserver = null

// Load JSZip dynamically
async function loadJSZip() {
  if (window.JSZip) return window.JSZip
  const JSZip = await import('jszip')
  window.JSZip = JSZip.default
  return JSZip.default
}

async function downloadAllPlots() {
  if (!records.value.length || downloading.value) return
  downloading.value = true
  
  try {
    // Wait for Vue to update the DOM
    await nextTick()
    
    const JSZip = await loadJSZip()
    const zip = new JSZip()
    
    // Create a folder for the plots named after the UniProt/sequence ID
    const folderName = (seq.value || 'mutagenesis').replace(/[^A-Za-z0-9_.-]/g, '_')
    const plotsFolder = zip.folder(folderName)
    
    const safeSeqName = (seq.value || 'mutagenesis').replace(/[^A-Za-z0-9_.-]/g, '_')
    const readContentDispositionName = (contentDisposition) => {
      if (!contentDisposition) return ''
      const cd = contentDisposition.trim()
      let m = /filename\*\s*=\s*UTF-8''([^;\s]+)/i.exec(cd)
      if (m) {
        try {
          return decodeURIComponent(m[1].trim())
        } catch {
          return m[1].trim()
        }
      }
      m = /filename\*\s*=\s*([^;\s]+)/i.exec(cd)
      if (m) {
        try {
          return decodeURIComponent(m[1].replace(/^["']|["']$/g, '').trim())
        } catch {
          return m[1].replace(/^["']|["']$/g, '').trim()
        }
      }
      m = /filename\s*=\s*"([^"]+)"/i.exec(cd)
      if (m) return m[1].trim()
      m = /filename\s*=\s*'([^']+)'/i.exec(cd)
      if (m) return m[1].trim()
      m = /filename\s*=\s*([^;\s]+)/i.exec(cd)
      if (m) return m[1].replace(/^["']|["']$/g, '').trim()
      return ''
    }
    const fetchArtifact = async (url, fallbackName) => {
      const sep = url.includes('?') ? '&' : '?'
      const resp = await fetch(`${url}${sep}_=${Date.now()}`, { cache: 'no-store' })
      if (!resp.ok) throw new Error(`${resp.status} ${resp.statusText}`.trim())
      const blob = await resp.blob()
      const fromHeader = readContentDispositionName(resp.headers.get('content-disposition') || '')
      const filename = (fromHeader || fallbackName || '').trim()
      return { blob, filename }
    }

    // Process each window that has data
    let exportedCount = 0
    for (let i = 0; i < windowsData.value.length; i++) {
      const wb = windowsData.value[i]
      if (!wb || !wb.hasData) {
        console.log(`Skipping window ${i}: no data`)
        continue
      }
      
      const card = cardRefs[i]
      if (!card) {
        console.log(`Skipping window ${i}: no card ref`)
        continue
      }
      
      // Each card has one combined plot (heatmap + line plot as subplots)
      // Plotly creates a div with class 'js-plotly-plot' inside the card
      let plot = card.querySelector('.js-plotly-plot')
      
      // If not found, try the card itself (in case Plotly attached directly)
      if (!plot && card.classList.contains('js-plotly-plot')) {
        plot = card
      }
      
      // If still not found, wait a bit and retry
      if (!plot) {
        console.log(`Skipping window ${i}: no plot element found. Card classes:`, card.className, 'Card children:', card.children.length)
        // Try waiting a bit more for this specific card
        await new Promise(resolve => setTimeout(resolve, 300))
        plot = card.querySelector('.js-plotly-plot')
        if (!plot && card.classList.contains('js-plotly-plot')) {
          plot = card
        }
        if (!plot) {
          console.log(`Still no plot after retry for window ${i}. Card HTML:`, card.innerHTML.substring(0, 200))
          continue
        }
      }
      
      try {
        // Temporarily set white backgrounds for export
        await Plotly.relayout(plot, {
          'paper_bgcolor': 'white',
          'plot_bgcolor': 'white'
        })
        
        // Wait a moment for the relayout to take effect
        await new Promise(resolve => setTimeout(resolve, 100))
        
        // Generate image from the combined plot with white background
        const plotUrl = await Plotly.toImage(plot, { format: 'png', scale: 2 })
        
        // Restore transparent backgrounds (original state)
        await Plotly.relayout(plot, {
          'paper_bgcolor': 'rgba(0,0,0,0)',
          'plot_bgcolor': 'rgba(0,0,0,0)'
        })
        
        // Convert URL to blob
        const plotBlob = await fetch(plotUrl).then(r => r.blob())
        
        // Add to zip
        const baseName = `residues_${wb.start}-${wb.end}`
        plotsFolder.file(`${baseName}_combined.png`, plotBlob)
        exportedCount++
        console.log(`Exported plot for window ${i}: ${baseName}`)
        
      } catch (err) {
        console.warn(`Failed to process card ${i}:`, err)
        // Try to restore backgrounds even if export failed
        try {
          await Plotly.relayout(plot, {
            'paper_bgcolor': 'rgba(0,0,0,0)',
            'plot_bgcolor': 'rgba(0,0,0,0)'
          })
        } catch (restoreErr) {
          // Ignore restore errors
        }
      }
    }
    
    console.log(`Total plots exported: ${exportedCount}`)

    // Include source predictions + PDB in the same zip when available.
    let extraFilesCount = 0
    let predictionsIncluded = false
    const artifactWarnings = []
    try {
      if (jobType.value === 'custom' && jobId.value) {
        try {
          const predictions = await fetchArtifact(
            `${API_BASE}/api/custom-jobs/${jobId.value}/predictions`,
            'predictions.txt'
          )
          if (predictions.filename) {
            plotsFolder.file(predictions.filename, predictions.blob)
            extraFilesCount++
            predictionsIncluded = true
          }
        } catch (err) {
          artifactWarnings.push(`Could not include predictions.txt (${err.message || err})`)
        }
        try {
          const pdb = await fetchArtifact(
            `${API_BASE}/api/custom-jobs/${jobId.value}/pdb-orinum-bfac`,
            `${safeSeqName || 'query'}_orinum_bfac.pdb`
          )
          if (pdb.filename) {
            plotsFolder.file(pdb.filename, pdb.blob)
            extraFilesCount++
          }
        } catch (err) {
          artifactWarnings.push(`Could not include source PDB (${err.message || err})`)
        }
      } else if (pdbId.value && selectedFragment.value) {
        const fragmentPredictionsName = `predictions_${selectedFragment.value}.txt`
        const fragmentOrinumName = `AF-${pdbId.value}-${selectedFragment.value}-model_v4_orinum_bfac.pdb`
        try {
          const predictions = await fetchArtifact(
            `${API_BASE}/api/fragment-data/${pdbId.value}/${selectedFragment.value}/predictions`,
            fragmentPredictionsName
          )
          if (predictions.filename) {
            plotsFolder.file(predictions.filename, predictions.blob)
            extraFilesCount++
            predictionsIncluded = true
          }
        } catch (err) {
          artifactWarnings.push(`Could not include ${fragmentPredictionsName} (${err.message || err})`)
        }
        try {
          const pdb = await fetchArtifact(
            `${API_BASE}/api/fragment-data/${pdbId.value}/${selectedFragment.value}/pdb-orinum-bfac`,
            fragmentOrinumName
          )
          if (pdb.filename) {
            plotsFolder.file(pdb.filename, pdb.blob)
            extraFilesCount++
          }
        } catch (err) {
          artifactWarnings.push(`Could not include ${fragmentOrinumName} (${err.message || err})`)
        }
      }
    } catch (err) {
      artifactWarnings.push(`Could not include source files (${err.message || err})`)
    }

    // Fallback: if no downloadable predictions endpoint is available, include the loaded text.
    if (!predictionsIncluded && loadedFileText.value && loadedFileText.value.trim()) {
      plotsFolder.file('predictions.txt', loadedFileText.value)
      extraFilesCount++
      predictionsIncluded = true
    }

    if (artifactWarnings.length) {
      console.warn('Export artifacts warnings:', artifactWarnings)
    }

    // Check if we have any files in the zip
    if (exportedCount === 0 && extraFilesCount === 0) {
      console.warn('No plots found to export')
      alert('No plots available to export. Please wait for plots to load and try again.')
      downloading.value = false
      return
    }
    
    // Generate and download zip
    const zipBlob = await zip.generateAsync({ type: 'blob' })
    const url = URL.createObjectURL(zipBlob)
    const a = document.createElement('a')
    a.href = url
    a.download = `${seq.value || 'mutagenesis'}_results.zip`
    document.body.appendChild(a)
    a.click()
    a.remove()
    setTimeout(() => URL.revokeObjectURL(url), 4000)
    
  } catch (err) {
    console.error('Failed to create zip:', err)
    alert('Failed to export plots: ' + err.message)
  } finally {
    downloading.value = false
  }
}
function plotDivFromComp(comp) { const root = comp?.$el; if (!root) return null; return root.querySelector?.('.js-plotly-plot') || root }
function downloadDataUrl(url, name) { const a = document.createElement('a'); a.href = url; a.download = name; document.body.appendChild(a); a.click(); a.remove() }
function filenameFor(wb) { const base = (seq.value || 'plot').replace(/[^A-Za-z0-9_.-]/g, '_'); return `${base}_${wb.start}-${wb.end}.png` }
async function exportBothForCard(i, wb) {
  const card = cardRefs[i]; if (!card) return
  const plot = card.querySelector('.js-plotly-plot')
  if (!plot) return
  const url = await Plotly.toImage(plot, { format: 'png', scale: 2 })
  downloadDataUrl(url, filenameFor(wb))
}
function wireButtonsForCard(i, wb) {
  const card = cardRefs[i]; if (!card) return
  const plots = card.querySelectorAll('.js-plotly-plot')
  plots.forEach(plot => {
    const modebar = plot.querySelector('.modebar')
    if (!modebar || modebar.__combinedBound) return
    const handler = (ev) => {
      const btn = ev.target.closest?.('.modebar-btn'); if (!btn) return
      const title = (btn.getAttribute('data-title') || btn.getAttribute('title') || '').toLowerCase()
      if (title.includes('download') && title.includes('png')) { ev.preventDefault(); ev.stopPropagation(); exportBothForCard(i, wb) }
    }
    modebar.addEventListener('click', handler, true)
    modebar.__combinedBound = handler
  })
}

function avgAcrossAA(matrix) {
  const rows = matrix.length, cols = rows ? matrix[0].length : 0
  const out = new Array(cols).fill(NaN)
  for (let j = 0; j < cols; j++) {
    let sum = 0, n = 0
    for (let i = 0; i < rows; i++) {
      const v = matrix[i][j]
      if (v != null && Number.isFinite(v)) { sum += v; n++ }
    }
    out[j] = n ? sum / n : NaN
  }
  return out
}

function plotCombinedInto(card, wb) {
  const mount = card
  try {
    Plotly.purge(mount)
  } catch {
    /* first draw or empty node */
  }
  const z = wb.matrix
  const x = wb.positions
  const y = wb.aaList
  const avg = avgAcrossAA(z)
  const xMin = Array.isArray(x) && x.length ? Math.min(...x) : 0
  const xMax = Array.isArray(x) && x.length ? Math.max(...x) : 1
  // One full index step padding on each side: half-step still leaves the first/last cell edge on the
  // plot border (and y-axis line), so markers and heatmap columns look clipped; a full step clears it.
  let xPad = 1
  if (Array.isArray(x) && x.length >= 2) {
    const xs = [...new Set(x.map(Number))].filter((n) => Number.isFinite(n)).sort((a, b) => a - b)
    let minGap = Infinity
    for (let i = 1; i < xs.length; i++) {
      const g = xs[i] - xs[i - 1]
      if (g > 0 && g < minGap) minGap = g
    }
    if (Number.isFinite(minGap) && minGap > 0) xPad = minGap
  }
  const xRange = [xMin - xPad, xMax + xPad]
  // Start ticks at the first positive multiple of 5 within the window so we never
  // emit a "0" tick (residue 0 is not a real biological position).
  const start5 = Math.max(5, Math.ceil(xMin / 5) * 5)
  const tickVals5 = []
  for (let p = start5; p <= xMax; p += 5) tickVals5.push(p)
  const tickText5Bottom = tickVals5.map(p => {
    const idx = x.indexOf(p)
    const wt = (idx >= 0 ? (wb.wtLabels?.[idx] || '') : '')
    return wt ? `${wt}${p}` : `${p}`
  })
  const PALETTE = { puce:'#D48D92', bittersweet:'#FA6D64', roseQuartz:'#BCA2B3', powderBlue:'#A6B4CC', babyBlue:'#8DCDED' }
  // Match Python heatmap palette - blue to red gradient
  const whiteToBrandScale = [
    [0.0,     '#FFFFFF'],
    [0.0001,     '#7AB8E0'],  // softer blue (start)
    [1.0,     '#E55555']   // softer red (end)
  ]
  // Build per-cell custom labels: "WT->Mutation" for hover
  const customData = (y || []).map((aa) => (x || []).map((pos, j) => {
    const wt = (wb.wtLabels && wb.wtLabels[j]) ? wb.wtLabels[j] : ''
    return (wt ? `${wt}->${aa}` : `-->${aa}`)
  }))

  const heat = {
    type: 'heatmap',
    z,
    x,
    y,
    zmin: 0,
    zmax: 1,
    colorscale: whiteToBrandScale,
    colorbar: {
      title: {
        text: 'Pathogenicity',
        side: 'right',
        font: { size: 13.5, family: 'Arial, sans-serif', weight: 'bold' },
      },
      thickness: 14,
      outlinewidth: 0,
    },
    xaxis: 'x',
    yaxis: 'y',
    customdata: customData,
    hovertemplate: 'Residue %{x}<br>%{customdata}<br>Score %{z:.2f}<extra></extra>',
    xgap: 0,
    ygap: 0
  }
  const line = {
    type: 'scatter',
    x,
    y: avg,
    mode: 'lines+markers',
    marker: { size: 5, color: '#000000' },
    line: { width: 1.5, color: '#000000' },
    cliponaxis: false,
    xaxis: 'x2',
    yaxis: 'y2',
    customdata: (x || []).map((p, i) => {
      const wt = (wb.wtLabels && wb.wtLabels[i]) ? wb.wtLabels[i] : ''
      return `Residue : ${wt ? wt + p : p}`
    }),
    hovertemplate: '%{customdata}<br>Avg score %{y:.2f}<extra></extra>'
  }
  const layout = {
    grid: { rows: 2, columns: 1, subplots: [['xy'], ['x2y2']], roworder: 'top to bottom' },
    // Domains adjusted to fit both plots in one view - heatmap takes more space, line plot is compact
    yaxis: { 
      title: { 
        text: 'Amino acid type', 
        standoff: 6,
        font: { color: '#000000', size: 12, family: 'Arial, sans-serif', weight: 'bold' }
      }, 
      domain: [0.28, 1.0], 
      showgrid: false, 
      fixedrange: true,
      tickfont: { color: '#1e293b', size: 10, family: 'Arial, sans-serif', weight: 'bold' }
    },
    yaxis2: { 
      title: { 
        text: 'Average Pathogenicity', 
        standoff: 6,
        font: { color: '#000000', size: 12, family: 'Arial, sans-serif', weight: 'bold' }
      }, 
      range: [0, 1], 
      domain: [0.0, 0.22], 
      showgrid: false, 
      fixedrange: true,
      tickfont: { color: '#1e293b', size: 10, family: 'Arial, sans-serif', weight: 'bold' }
    },
    xaxis: {
      title: '',
      tickmode: 'array',
      tickvals: tickVals5,
      ticktext: tickVals5.map(p => `${p}`),
      tickformat: ',d',
      tickangle: 90,
      tickfont: { color: '#1e293b', size: 11, family: 'Arial, sans-serif', weight: 'bold' },
      showgrid: false,
      zeroline: false,
      showline: false,
      showticklabels: true,
      automargin: true,
      fixedrange: false,
      autorange: false,
      range: xRange.slice()
    },
    xaxis2: {
      showgrid: false,
      zeroline: false,
      showline: false,
      title: { 
        text: 'Residue Index', 
        standoff: 10,
        font: { color: '#000000', size: 12, family: 'Arial, sans-serif', weight: 'bold' }
      },
      tickmode: 'array',
      tickvals: tickVals5,
      ticktext: tickText5Bottom,
      tickangle: 90,
      tickfont: { color: '#1e293b', size: 10, family: 'Arial, sans-serif', weight: 'bold' },
      automargin: true,
      matches: 'x',
      fixedrange: false,
      autorange: false,
      range: xRange.slice()
    },
    margin: { l: 78, r: 88, t: 4, b: 90 },
    height: Math.max(300, window.innerHeight - 200),
    showlegend: false,
    dragmode: 'zoom',

    hoverlabel: { bgcolor: 'rgba(20,20,20,0.9)', font: { color: '#fff' } },
    paper_bgcolor: 'rgba(0,0,0,0)',
    plot_bgcolor: 'rgba(0,0,0,0)'
  }
  const config = {
    responsive: true,
    displaylogo: false,
    modeBarButtonsToRemove: ['toggleSpikelines', 'select2d', 'lasso2d', 'autoScale2d', 'pan2d'],
    scrollZoom: false,
    doubleClick: false,
    toImageButtonOptions: { format: 'png', scale: 2 }
  }
  Plotly.newPlot(mount, [heat, line], layout, config)
  nudgePlotlyColorbarTitleRight(mount, 18)
  // Ensure drag-to-zoom is the active mode
  const relayoutDrag = Plotly.relayout(mount, { dragmode: 'zoom' })
  if (relayoutDrag && typeof relayoutDrag.then === 'function') {
    relayoutDrag.then(() => nudgePlotlyColorbarTitleRight(mount, 12.5))
  }
  // Clamp zoom-out to initial domain
  const clampToInitial = () => {
    const loLimit = xMin - xPad
    const hiLimit = xMax + xPad
    const r = mount.layout.xaxis.range || xRange
    let lo = r[0], hi = r[1]
    if (lo < loLimit || hi > hiLimit) {
      lo = Math.max(lo, loLimit)
      hi = Math.min(hi, hiLimit)
      Plotly.relayout(mount, { 'xaxis.range': [lo, hi], 'xaxis2.range': [lo, hi] })
    }
  }
  mount.on?.('plotly_relayout', (ev) => {
    if (ev && (ev['xaxis.range[0]'] != null || ev['xaxis.range[1]'] != null || ev['xaxis.autorange'] != null)) {
      clampToInitial()
    }
  })
}
function observeCard(i, wb) {
  const card = cardRefs[i]; if (!card || card.__observer) return
  const obs = new MutationObserver(() => wireButtonsForCard(i, wb))
  obs.observe(card, { subtree: true, childList: true })
  card.__observer = obs
  wireButtonsForCard(i, wb)
}

function goBackToForm() {
  router.push({ name: 'Form' })
}
async function fetchJobIfAny() {
  if (!jobId.value) return
  loading.value = true
  errorMsg.value = ''
  
  try {
    let resp, data
    
    if (jobType.value === 'custom') {
      // Handle custom PDB job
      resp = await fetch(`${API_BASE}/api/custom-jobs/${jobId.value}`)
      if (resp.status === 404) {
        router.replace({
          name: 'JobNotFound',
          query: { job: jobId.value, kind: 'custom' },
        })
        return
      }
      if (!resp.ok) {
        const err = await resp.json().catch(() => ({}))
        throw new Error(err.detail || `Custom job ${jobId.value} not found`)
      }
      data = await resp.json() // { job_id, status, message, uniprot_id, pdb_id, chain, email, ... }
      job.value = data

      // Results page only has data when the job finished. Send users to /processing for anything else.
      if (String(data.status) !== 'completed') {
        router.replace({
          name: 'Processing',
          query: {
            job: jobId.value,
            email: (data.email || '').toString(),
            uniprotId: (data.uniprot_id || '').toString(),
            type: 'custom',
            pdbName: (data.pdb_id || '').toString(),
            chain: (data.chain || '').toString(),
          },
        })
        return
      }

      // For custom PDB jobs: show uploaded PDB ID (pdb_id) when no UniProt ID
      apiSeq.value = (data?.pdb_id || data?.uniprot_id || '').toString()
      // `pdbChain` = upload/analysis chain; served `/custom-jobs/.../pdb` is usually orinum_bfac with chain A in the file (see ProteinViewer3D).
      let chainUsed = ''
      try {
        const chainResp = await fetch(`${API_BASE}/api/custom-jobs/${jobId.value}/chain`)
        if (chainResp.ok) {
          const chainData = await chainResp.json()
          const c = (chainData?.chain || '').toString().trim().toUpperCase()
          if (c && c.length === 1) chainUsed = c
        }
      } catch (_) {}
      if (!chainUsed || chainUsed.length !== 1) {
        chainUsed = (data?.chain || '').toString().trim().toUpperCase()
      }
      pdbChain.value = chainUsed && chainUsed.length === 1 ? chainUsed : 'A'
      
      // Custom PDBs only have one fragment (the custom PDB itself)
      actualFragmentCount.value = 1
      selectedFragment.value = 'F1'
      
      await loadCustomPdbData()
      
    } else {
      // Handle legacy job
      resp = await fetch(`${API_BASE}/api/jobs/${jobId.value}`)
      if (resp.status === 404) {
        router.replace({
          name: 'JobNotFound',
          query: { job: jobId.value, kind: 'legacy' },
        })
        return
      }
      if (!resp.ok) {
        const err = await resp.json().catch(() => ({}))
        throw new Error(err.detail || `Job ${jobId.value} not found`)
      }
      data = await resp.json() // { job_id, status, message, preview }
      job.value = data
      // If backend sent preview.seq, prefer it over the URL seq
      apiSeq.value = (data?.preview?.seq || '').toString()
      
      // Fetch fragment count for legacy jobs (will use pdbId computed from seq)
      if (apiSeq.value) {
        const count = await fetchFragmentCount(apiSeq.value.trim())
        actualFragmentCount.value = count
      }
    }
    
  } catch (e) {
    console.error(e)
    errorMsg.value = e.message || 'Failed to load job'
  } finally {
    loading.value = false
  }
}

onMounted(() => {fetchJobIfAny()})
// Navigation functions for heatmaps
const SCROLL_EDGE_TOLERANCE_PX = 2

function syncHeatmapScrollState() {
  const container = hscrollRef.value
  if (!container) {
    heatmapScrollLeft.value = 0
    heatmapMaxScrollLeft.value = 0
    return
  }
  heatmapScrollLeft.value = container.scrollLeft
  heatmapMaxScrollLeft.value = Math.max(0, container.scrollWidth - container.clientWidth)
}

function teardownHeatmapCardObserver() {
  if (!heatmapCardObserver) return
  heatmapCardObserver.disconnect()
  heatmapCardObserver = null
}

function setupHeatmapCardObserver() {
  teardownHeatmapCardObserver()
  const root = hscrollRef.value
  if (!root || windowsData.value.length <= 1) return
  heatmapCardObserver = new IntersectionObserver(
    (entries) => {
      let best = null
      for (const entry of entries) {
        if (!entry.isIntersecting) continue
        if (!best || entry.intersectionRatio > best.intersectionRatio) best = entry
      }
      if (!best) return
      const idx = Number.parseInt(best.target?.dataset?.graphIndex ?? '', 10)
      if (!Number.isFinite(idx)) return
      const clamped = Math.min(Math.max(0, idx), windowsData.value.length - 1)
      if (clamped !== currentGraphIndex.value) currentGraphIndex.value = clamped
      syncHeatmapScrollState()
    },
    {
      root,
      threshold: [0.4, 0.6, 0.8, 0.95],
    },
  )
  for (let i = 0; i < windowsData.value.length; i++) {
    const card = cardRefs[i]
    if (!card) continue
    heatmapCardObserver.observe(card)
  }
}

function resolveGraphIndexByScrollPosition() {
  const container = hscrollRef.value
  if (!container || windowsData.value.length === 0) return 0
  const lastIndex = windowsData.value.length - 1
  const scrollLeft = container.scrollLeft
  const maxScrollLeft = Math.max(0, container.scrollWidth - container.clientWidth)
  if (scrollLeft <= SCROLL_EDGE_TOLERANCE_PX) return 0
  if (scrollLeft >= maxScrollLeft - SCROLL_EDGE_TOLERANCE_PX) return lastIndex

  const offsets = []
  for (let i = 0; i < windowsData.value.length; i++) {
    const card = cardRefs[i]
    if (!card) continue
    offsets.push({ i, left: card.offsetLeft })
  }
  if (!offsets.length) return Math.min(Math.max(0, currentGraphIndex.value), lastIndex)
  if (offsets.length === 1) return offsets[0].i

  // Use midpoint boundaries between card starts; robust against inertial scroll jitter.
  for (let k = 0; k < offsets.length - 1; k++) {
    const boundary = (offsets[k].left + offsets[k + 1].left) / 2
    if (scrollLeft < boundary) {
      return offsets[k].i
    }
  }
  return offsets[offsets.length - 1].i
}

const scrollToGraph = (index) => {
  if (!hscrollRef.value || index < 0 || index >= windowsData.value.length) return
  const card = cardRefs[index]
  if (card) {
    // Update index immediately when clicking
    currentGraphIndex.value = index
    syncHeatmapScrollState()
    
    // Scroll to the card
    card.scrollIntoView({ behavior: 'smooth', block: 'nearest', inline: 'start' })

    // Update once on next paint and once after momentum settles.
    requestAnimationFrame(() => {
      updateCurrentGraphIndex()
    })
    setTimeout(() => {
      updateCurrentGraphIndex()
    }, 400)
  }
}

const scrollLeft = () => {
  const i = resolveGraphIndexByScrollPosition()
  if (i > 0) {
    scrollToGraph(i - 1)
  }
}

const scrollRight = () => {
  const i = resolveGraphIndexByScrollPosition()
  if (i < windowsData.value.length - 1) {
    scrollToGraph(i + 1)
  }
}

let scrollTimeout = null
let rafId = null

const updateCurrentGraphIndex = () => {
  if (!hscrollRef.value || windowsData.value.length === 0) {
    currentGraphIndex.value = 0
    syncHeatmapScrollState()
    return
  }

  syncHeatmapScrollState()
  const newIndex = resolveGraphIndexByScrollPosition()
  if (newIndex !== currentGraphIndex.value) {
    currentGraphIndex.value = newIndex
  }
}

const handleScroll = () => {
  // Cancel any pending updates
  if (scrollTimeout) {
    clearTimeout(scrollTimeout)
    scrollTimeout = null
  }
  if (rafId) {
    cancelAnimationFrame(rafId)
    rafId = null
  }
  
  // Update immediately on scroll using requestAnimationFrame for smooth updates
  rafId = requestAnimationFrame(() => {
    updateCurrentGraphIndex()
    rafId = null
  })
  
  // Also schedule a delayed update to catch any scroll end
  scrollTimeout = setTimeout(() => {
    updateCurrentGraphIndex()
    scrollTimeout = null
  }, 260)
}

const canScrollLeft = computed(() => {
  return windowsData.value.length > 1 && currentGraphIndex.value > 0
})
const canScrollRight = computed(() => {
  return windowsData.value.length > 1 && currentGraphIndex.value < (windowsData.value.length - 1)
})
const graphCounter = computed(() => `${currentGraphIndex.value + 1} of ${windowsData.value.length}`)

/**
 * Plotly mounts on .card nodes that only exist when `loading` is false. For custom jobs,
 * `records` is filled inside loadCustomPdbData() while `loading` is still true, so
 * `windowsData` updates before the v-for mounts — cardRefs are empty. When `loading`
 * flips false, `windowsData` is unchanged (computed cache), so a watcher on it alone
 * never runs again. We must redraw when `loading` becomes false as well.
 */
function scheduleHeatmapRedraw() {
  if (loading.value || !records.value.length) return
  nextTick(() => {
    requestAnimationFrame(() => {
      windowsData.value.forEach((wb, i) => {
        if (!wb.hasData) return
        const card = cardRefs[i]
        if (!card) return
        plotCombinedInto(card, wb)
        observeCard(i, wb)
      })
      setupHeatmapCardObserver()
      setTimeout(() => updateCurrentGraphIndex(), 300)
    })
  })
}

onMounted(() => {
  nextTick(() => {
    scheduleHeatmapRedraw()
    if (hscrollRef.value) {
      hscrollRef.value.addEventListener('scroll', handleScroll, { passive: true })
      hscrollRef.value.addEventListener('wheel', handleScroll, { passive: true })
      setTimeout(() => {
        setupHeatmapCardObserver()
        updateCurrentGraphIndex()
      }, 300)
    }
  })
})

watch(windowsData, scheduleHeatmapRedraw, { flush: 'post', deep: true })
watch(loading, scheduleHeatmapRedraw, { flush: 'post' })
watch(windowsData, () => {
  nextTick(() => setupHeatmapCardObserver())
}, { flush: 'post', deep: true })

// Update fragment count when PDB ID changes (legacy/UniProt jobs only)
watch(pdbId, async (newPdbId) => {
  // Custom PDB jobs use their own fixed URL — don't touch fragment count or URL
  if (jobType.value === 'custom') return

  if (!newPdbId || !newPdbId.trim()) {
    actualFragmentCount.value = 0
    return
  }
  
  // Fetch actual fragment count from API
  const count = await fetchFragmentCount(newPdbId.trim())
  actualFragmentCount.value = count
  
  // Reset to F1 if current selection is beyond available fragments
  if (count > 0) {
    const currentFragmentNum = parseInt(selectedFragment.value.substring(1))
    if (currentFragmentNum > count) {
      selectedFragment.value = 'F1'
    }
  } else {
    selectedFragment.value = 'F1'
  }
}, { immediate: true })

watch([pdbId, jobType], () => {
  refreshUniprotGeneLabel()
}, { immediate: true })

// Helper functions for fragment navigation
function getFragmentNumber(fragment) {
  const match = fragment?.match(/F(\d+)/)
  return match ? parseInt(match[1], 10) : 1
}

function changeFragment(delta) {
  const currentNum = getFragmentNumber(selectedFragment.value)
  const newNum = Math.max(1, Math.min(maxFragments.value, currentNum + delta))
  selectedFragment.value = `F${newNum}`
}

// Watch for fragment changes to load appropriate data and PDB (legacy/UniProt jobs only)
watch(selectedFragment, async (newFragment) => {
  // Custom PDB jobs always use their single custom PDB — set once in fetchJobIfAny, never overwrite
  if (jobType.value === 'custom') return

  if (newFragment && pdbId.value) {
    await loadFragmentData(newFragment)
    fragmentPdbUrl.value = getFragmentPdbUrl(newFragment)
  }
}, { immediate: true })

onBeforeUnmount(() => { 
  teardownHeatmapCardObserver()
  cardRefs.forEach(c => c?.__observer?.disconnect?.())
  if (hscrollRef.value) {
    hscrollRef.value.removeEventListener('scroll', handleScroll)
    hscrollRef.value.removeEventListener('wheel', handleScroll)
  }
  if (scrollTimeout) {
    clearTimeout(scrollTimeout)
  }
  if (rafId) {
    cancelAnimationFrame(rafId)
  }
})
</script>

<template>
  <div class="result-wrap">
    <header class="analysis-header">
      <div class="analysis-header-left">
        <button
          type="button"
          class="back-btn"
          @click="goBackToForm"
          aria-label="Go to home page"
        >
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
            <path d="M3 11l9-8 9 8"/>
            <path d="M5 10v10h14V10"/>
          </svg>
          <span>Home</span>
        </button>
      </div>
      <div class="analysis-info">
        <h1 class="analysis-title">Rhapsody-2 Predictions</h1>
      </div>

      <div class="analysis-controls">
        <button 
          v-if="records.length" 
          @click="downloadAllPlots" 
          :disabled="downloading"
          class="export-btn"
        >
          {{ downloading ? 'Exporting...' : 'Export Results' }}
        </button>
      </div>
    </header>

    <div v-if="errorMsg && !loading" class="result-error-banner" role="alert">
      {{ errorMsg }}
    </div>

    <!-- SEPARATE BUBBLES LAYOUT -->
    <div class="bubbles-layout">
      <!-- LEFT: 3D Protein Viewer Bubble -->
      <div class="protein-bubble">
        <div class="viewer-header">
          <div class="viewer-header-top">
            <div class="viewer-title-wrap">
              <h3 class="viewer-title">{{ alphafoldStructureHeading }}</h3>
              <p
                v-if="alphafoldStructureProteinSubtitle"
                class="viewer-subtitle"
                :class="{ 'viewer-subtitle--marquee': shouldMarqueeProteinSubtitle }"
                :title="alphafoldStructureProteinSubtitle"
              >
                <span v-if="shouldMarqueeProteinSubtitle" class="viewer-subtitle-track"
                  ><span class="viewer-subtitle-unit"
                    ><span class="viewer-subtitle-text">{{ alphafoldStructureProteinSubtitle }}</span
                    ><span class="viewer-subtitle-sep" aria-hidden="true">&nbsp;&middot;&nbsp;</span></span
                  ><span class="viewer-subtitle-unit" aria-hidden="true"
                    ><span class="viewer-subtitle-text">{{ alphafoldStructureProteinSubtitle }}</span
                    ><span class="viewer-subtitle-sep">&nbsp;&middot;&nbsp;</span></span
                ></span>
                <span v-else class="viewer-subtitle-text">{{ alphafoldStructureProteinSubtitle }}</span>
              </p>
            </div>
            <div class="fragment-badge">{{ selectedFragment }}</div>
          </div>
          <div class="viewer-controls">
            <div class="control-group chain-group">
              <label class="control-label">Chain</label>
              <input 
                :value="pdbChain"
                type="text"
                class="chain-input-sleek chain-input-readonly"
                placeholder="A"
                maxlength="1"
                readonly
                aria-readonly="true"
              />
            </div>
            <div class="control-group fragment-group">
              <label class="control-label">Fragment</label>
              <div class="fragment-selector">
                <button 
                  @click="changeFragment(-1)"
                  :disabled="getFragmentNumber(selectedFragment) <= 1 || maxFragments <= 1"
                  class="fragment-nav-btn"
                  aria-label="Previous fragment"
                >
                  <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5">
                    <path d="M15 18l-6-6 6-6"/>
                  </svg>
                </button>
                <select 
                  v-model="selectedFragment" 
                  class="fragment-select-sleek"
                  :disabled="maxFragments <= 1"
                >
                  <option 
                    v-for="i in maxFragments" 
                    :key="`F${i}`" 
                    :value="`F${i}`"
                  >
                    F{{ i }}
                  </option>
                </select>
                <button 
                  @click="changeFragment(1)"
                  :disabled="getFragmentNumber(selectedFragment) >= maxFragments || maxFragments <= 1"
                  class="fragment-nav-btn"
                  aria-label="Next fragment"
                >
                  <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5">
                    <path d="M9 18l6-6-6-6"/>
                  </svg>
                </button>
              </div>
            </div>
          </div>
        </div>
        <div class="viewer-container">
          <ProteinViewer3D
            :pdbId="pdbId"
            :url="fragmentPdbUrl"
            :chain="pdbChain"
            :fragment="selectedFragment"
            :height="viewerHeight"
            :selectionOffset="0"
            :scoreMap="scoreMapViewer"
            :scoreMin="scoreMapViewerMin"
            :scoreMax="scoreMapViewerMax"
            :posInfoMap="posInfoMap"
          />
        </div>
      </div>

      <!-- RIGHT: Heatmaps Bubble -->
      <div class="heatmaps-bubble">
        <div class="heatmaps-header">
          <div class="heatmaps-header-content">
            <button 
              v-if="records.length && windowsData.length > 1"
              @click="scrollLeft"
              :disabled="!canScrollLeft"
              class="nav-arrow-top nav-arrow-left"
              aria-label="Previous graph"
            >
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5">
                <path d="M15 18l-6-6 6-6"/>
              </svg>
            </button>
            <h3 class="heatmaps-title"><span class="heatmaps-title-in-silico">In silico</span> Saturation Mutagenesis</h3>
            <button 
              v-if="records.length && windowsData.length > 1"
              @click="scrollRight"
              :disabled="!canScrollRight"
              class="nav-arrow-top nav-arrow-right"
              aria-label="Next graph"
            >
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5">
                <path d="M9 18l6-6-6-6"/>
              </svg>
            </button>
          </div>
          <!-- Color legend -->
          <div class="color-legend">
            <span class="legend-label">Neutral</span>
            <div class="legend-bar-wrap">
              <div
                class="legend-bar-stack"
                role="group"
                aria-label="Pathogenicity score bins; hover each segment for a label."
              >
                <div class="legend-bar" aria-hidden="true"></div>
                <div class="legend-zones">
                  <button
                    v-for="z in legendZones"
                    :key="z.key"
                    type="button"
                    class="legend-zone"
                    :class="{ 'legend-zone--active': legendHoverKey === z.key }"
                    :style="{ left: z.leftPct + '%', width: z.widthPct + '%' }"
                    @mouseenter="legendHoverKey = z.key"
                    @mouseleave="legendHoverKey = null"
                    @focus="legendHoverKey = z.key"
                    @blur="legendHoverKey = null"
                    :aria-label="`${z.label}: scores ${z.range}`"
                  >
                    <span class="legend-zone-hint" aria-hidden="true">
                      <span
                        class="legend-zone-hint-text"
                        :class="{ 'legend-zone-hint-text--marquee': z.key === 'strict' }"
                      >{{ z.label }}</span>
                    </span>
                  </button>
                </div>
              </div>
              <div class="legend-ticks">
                <span>0</span>
                <span>0.3</span>
                <span>0.47</span>
                <span>0.8</span>
                <span>1</span>
              </div>
            </div>
            <span class="legend-label">Pathogenic</span>
          </div>
        </div>
        <div class="heatmaps-content">
          <p v-if="loading" class="hint">Loading predictions…</p>
          <p v-else-if="!records.length && jobType === 'custom' && errorMsg" class="hint hint-error">
            Fix the error above, or confirm the API can read this job under DATA_ROOT.
          </p>
          <p v-else-if="!records.length" class="hint">Upload a predictions file</p>
          <div v-else class="heatmaps-scroll-wrapper">
            <div ref="hscrollRef" class="hscroll">
              <div
                v-for="(wb, i) in windowsData"
                :key="wb.start"
                class="card"
                :data-graph-index="i"
                :ref="el => (cardRefs[i] = el)"
              >
                <template v-if="wb.hasData">
                  <!-- Combined Plotly subplot (heatmap + avg line) will mount here -->
                </template>
                <template v-else>
                  <div class="empty">
                    <div class="sub">No data in this window</div>
                  </div>
                </template>
              </div>
            </div>
            <div v-if="canScrollLeft" class="edge-fade-left"></div>
            <div v-if="canScrollRight" class="edge-fade-right"></div>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
/* ---- tokens you can tweak ---- */
:global(:root){
  --left-min: 520px;
  --left-ideal: 48vw;
  --left-max: 880px;
  --left-min-percent: 40%; /* Minimum 40% of viewport width */

  --gap-min: 24px;
  --gap-ideal: 3vw;
  --gap-max: 48px;

  --wrap-max: min(98vw, 2400px);

  --card-bg: rgba(255,255,255,0.06);
  --card-bd: rgba(255,255,255,0.14);
  --card-radius: 50px;
  --card-shadow: 0 4px 12px rgba(0,0,0,0.08);
}

.result-wrap {
  max-width: var(--wrap-max);
  margin: 0 auto;
  padding: 0.35rem clamp(12px, 2vw, 24px) 0.5rem;
  position: relative;
  z-index: 100;
  height: 100dvh;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  box-sizing: border-box;
}

/* New Analysis Header Styles */
.analysis-header {
  display: grid;
  grid-template-columns: 1fr auto 1fr;
  align-items: center;
  padding: 0.35rem 1rem;
  margin-bottom: 0.5rem;
  gap: 1rem;
  position: relative;
  background: var(--card-bg);
  border-radius: var(--card-radius);
  backdrop-filter: blur(8px);
  -webkit-backdrop-filter: blur(8px);
  box-shadow: none;
  border: 1px solid var(--card-bd);
  color: #1e293b;
}

.analysis-header-left {
  display: flex;
  align-items: center;
  justify-content: flex-start;
  min-width: 0;
}

.back-btn {
  display: inline-flex;
  align-items: center;
  gap: 0.4rem;
  background: rgba(255,255,255,0.9);
  border: 2px solid rgba(0,0,0,0.2);
  color: #1e293b;
  padding: 0.45rem 0.9rem;
  border-radius: 12px;
  font-weight: 700;
  font-size: 0.85rem;
  line-height: 1;
  cursor: pointer;
  box-shadow:
    0 6px 18px rgba(0,0,0,0.18),
    0 0 10px rgba(30,136,229,0.25);
  backdrop-filter: blur(8px);
  -webkit-backdrop-filter: blur(8px);
  transition: all 0.25s cubic-bezier(0.4, 0, 0.2, 1);
}

.back-btn:hover {
  transform: translateY(-1px);
  box-shadow:
    0 10px 24px rgba(0,0,0,0.24),
    0 0 14px rgba(30,136,229,0.35);
}

.back-btn:active {
  transform: translate(0, 0);
  box-shadow: 0 6px 18px rgba(0,0,0,0.18), 0 0 10px rgba(30,136,229,0.25);
}

.back-btn svg {
  flex-shrink: 0;
}

.analysis-info {
  display: flex;
  justify-content: center;
  align-items: center;
}

.analysis-title {
  font-size: 1.2rem;
  font-weight: 600;
  color: #1e293b;
  margin: 0;
  line-height: 1.1;
  letter-spacing: -0.02em;
}

.analysis-controls {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  justify-self: end;
  gap: 1rem;
  flex-shrink: 0;
}

.data-section {
  display: flex;
  align-items: center;
}

.data-upload {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  cursor: pointer;
  padding: 0;
  border: none;
  background: transparent;
  transition: opacity 0.2s ease;
}

.data-upload:hover {
  opacity: 0.8;
}

.data-upload input[type="file"] {
  display: none;
}

.upload-label {
  font-size: 1rem;
  font-weight: 600;
  color: #1e293b;
  letter-spacing: 0.01em;
}

.loaded-file {
  font-size: 0.85rem;
  font-weight: 500;
  color: #10b981;
  margin-top: 0.25rem;
  text-shadow: 0 1px 2px rgba(0,0,0,0.5);
  background: rgba(16, 185, 129, 0.1);
  padding: 0.2rem 0.5rem;
  border-radius: 8px;
  border: 1px solid rgba(16, 185, 129, 0.3);
}

.export-btn {
  background: rgba(255,255,255,0.9);
  border: 2px solid rgba(0,0,0,0.2);
  color: #1e293b;
  padding: .75rem 1.5rem;
  border-radius: 12px;
  font-weight: 700;
  box-shadow: 
    0 8px 24px rgba(0,0,0,0.25), 
    0 0 12px rgba(30,136,229,0.35);
  backdrop-filter: blur(8px);
  -webkit-backdrop-filter: blur(8px);
  transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
  letter-spacing: 0.01em;
  font-family: inherit;
  position: relative;
  overflow: hidden;
  cursor: pointer;
}

.export-btn:hover:not(:disabled) {
  background: rgba(255,255,255,0.9);
  color: #1e293b;
  transform: translateY(-1px);
  box-shadow: 
    0 12px 30px rgba(0,0,0,0.3), 
    0 0 16px rgba(30,136,229,0.4);
}

.export-btn:active {
  transform: translate(0, 0);
  box-shadow: 0 8px 24px rgba(0,0,0,0.25), 0 0 12px rgba(30,136,229,0.35);
}

.export-btn:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.meta { display:flex; gap:1rem; align-items:center; justify-content:space-between; flex-wrap:wrap; margin-bottom:.5rem; }
.controls { display:flex; gap:1rem; align-items:center; flex-wrap:wrap; }
.uploader input { padding:.35rem; }
.file-name { margin-left:.5rem; color:#444; font-size:.95rem; }
.download-btn { 
  background:#0f172a; 
  color:#fff; 
  border:0; 
  border-radius: var(--card-radius); 
  padding:8px 16px; 
  cursor:pointer; 
  font-size:14px;
  transition:opacity 0.2s;
}
.download-btn:hover { opacity:0.9; }
.download-btn:disabled { opacity:.5; cursor:not-allowed; }

/* ===== Bubbles Layout ===== */
.bubbles-layout {
  display: grid;
  grid-template-columns: 1fr; /* mobile first: stacked */
  gap: 1rem;
  align-items: stretch;
  padding: 0.25rem 0;
  margin-top: 0;
  flex: 1;
  min-height: 0;
}

/* ≥900px: side by side bubbles */
@media (min-width: 900px){
  .bubbles-layout {
    grid-template-columns: 0.9fr 1.1fr;
    gap: 1rem;
  }
}

/* ≥1400px: give heatmaps slightly more space */
@media (min-width: 1400px){
  .bubbles-layout {
    grid-template-columns: 0.85fr 1.15fr;
    gap: 1.25rem;
  }
}

/* ===== Glass Bubbles ===== */
.protein-bubble, .heatmaps-bubble {
  background: var(--card-bg);
  border: 1px solid var(--card-bd);
  border-radius: var(--card-radius);
  box-shadow: var(--card-shadow);
  height: 100%;
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  backdrop-filter: blur(8px);
  -webkit-backdrop-filter: blur(8px);
  position: relative;
  transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
  transform: translateY(0);
}

.protein-bubble:hover, .heatmaps-bubble:hover {
  transform: translateY(-2px);
  box-shadow: 
    0 20px 40px rgba(0,0,0,0.15),
    0 8px 16px rgba(0,0,0,0.1),
    inset 0 1px 0 rgba(255,255,255,0.2);
  border-color: rgba(255,255,255,0.3);
}

/* Enhanced liquid glass edge + inner glow for both bubbles */
.protein-bubble::before, .heatmaps-bubble::before {
  content: '';
  position: absolute;
  inset: 0;
  z-index: 0;
  border-radius: var(--card-radius);
  pointer-events: none;
  box-shadow: 
    inset 0 0 30px -8px rgba(255,255,255,0.8),
    inset 0 2px 4px rgba(255,255,255,0.3),
    inset 0 -2px 8px rgba(0,0,0,0.1);
}

.protein-bubble::after, .heatmaps-bubble::after {
  content: '';
  position: absolute;
  inset: 0;
  z-index: 0;
  border-radius: var(--card-radius);
  pointer-events: none;
  background: linear-gradient(135deg, rgba(255,255,255,0.4), rgba(255,255,255,0) 30%, rgba(0,140,255,0.25) 70%, rgba(255,255,255,0.4));
  mask: linear-gradient(#000, #000) content-box, linear-gradient(#000, #000);
  -webkit-mask: linear-gradient(#000, #000) content-box, linear-gradient(#000, #000);
  -webkit-mask-composite: xor;
  mask-composite: exclude;
  padding: 1px; /* creates a 1px glowing edge */
  opacity: .6;
}

/* ===== Bubble Headers ===== */
.viewer-header, .heatmaps-header {
  padding: 0.6rem 1rem;
  border-bottom: none;
  background: #ffffff;
  backdrop-filter: none;
  -webkit-backdrop-filter: none;
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
  flex-shrink: 0;
  /* Above .protein-bubble::after / .heatmaps-bubble::after so content is not painted under the glass overlay */
  position: relative;
  z-index: 20;
  isolation: isolate;
  box-shadow: none;
}

.heatmaps-header-content {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 1rem;
}

/* ===== Color Legend ===== */
.color-legend {
  display: flex;
  align-items: center;
  gap: 0.6rem;
  padding: 0 0.25rem;
  justify-content: center;
  margin-left: 25px;
}

.legend-label {
  font-size: 0.72rem;
  font-weight: 600;
  color: #64748b;
  white-space: nowrap;
  letter-spacing: 0.01em;
}

.legend-bar-wrap {
  position: relative;
  flex: 1;
  min-width: 180px;
  max-width: 320px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.legend-bar-stack {
  position: relative;
  width: 100%;
}

.legend-bar {
  height: 14px;
  width: 100%;
  border-radius: 6px;
  background: linear-gradient(to right,
    #7AB8E0 0%, #7AB8E0 8%,
    #959FBD 30%,
    #AF879B 50%,
    #CA6E78 70%,
    #E55555 92%, #E55555 100%
  );
  overflow: hidden;
  pointer-events: none;
}

.legend-zones {
  position: absolute;
  left: 0;
  right: 0;
  top: 0;
  height: 14px;
  border-radius: 6px;
  overflow: hidden;
}

.legend-zone {
  position: absolute;
  top: 0;
  height: 100%;
  margin: 0;
  padding: 0;
  border: none;
  background: transparent;
  cursor: pointer;
  box-sizing: border-box;
  -webkit-tap-highlight-color: transparent;
}

.legend-zone:focus {
  outline: none;
}

.legend-zone:focus-visible {
  z-index: 2;
  box-shadow: inset 0 0 0 2px #fff, inset 0 0 0 4px #2563eb;
}

.legend-zone--active,
.legend-zone:hover {
  z-index: 1;
  background: rgba(15, 23, 42, 0.22);
  box-shadow: inset 0 0 0 2px rgba(255, 255, 255, 0.9);
}

.legend-zone-hint {
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  text-align: center;
  padding: 0 2px;
  font-size: 0.55rem;
  font-weight: 800;
  line-height: 1.05;
  color: #fff;
  text-shadow: 0 1px 2px rgba(0, 0, 0, 0.55);
  opacity: 0;
  pointer-events: none;
  white-space: normal;
  word-break: break-word;
  transition: opacity 0.1s ease;
  overflow: hidden;
}

.legend-zone-hint-text {
  display: block;
}

.legend-zone-hint-text--marquee {
  display: inline-block;
  white-space: nowrap;
  padding-inline: 0.15rem;
  animation: legend-marquee 3.2s linear infinite alternate;
}

@keyframes legend-marquee {
  0% {
    transform: translateX(28%);
  }
  100% {
    transform: translateX(-28%);
  }
}

.legend-zone--active .legend-zone-hint,
.legend-zone:hover .legend-zone-hint,
.legend-zone:focus-visible .legend-zone-hint {
  opacity: 1;
}

.legend-ticks {
  display: flex;
  justify-content: space-between;
  font-size: 0.6rem;
  color: #475569;
  font-weight: 600;
  line-height: 1;
  padding: 0 1px;
  user-select: none;
}

.viewer-header {
  flex-shrink: 0;
}

.viewer-header-top {
  display: flex;
  justify-content: center;
  align-items: center;
  gap: 1rem;
  position: relative;
  min-height: 2rem;
}

.fragment-badge {
  position: absolute;
  right: 0;
  top: 50%;
  transform: translateY(-50%);
  z-index: 2;
  background: linear-gradient(135deg, rgba(59, 130, 246, 0.15), rgba(147, 51, 234, 0.1));
  color: #1e293b;
  font-weight: 700;
  font-size: 0.9rem;
  padding: 0.5rem 1rem;
  border-radius: 20px;
  border: 1px solid rgba(59, 130, 246, 0.3);
  box-shadow: 
    0 2px 8px rgba(59, 130, 246, 0.15),
    inset 0 1px 0 rgba(255,255,255,0.5);
  backdrop-filter: blur(8px);
  -webkit-backdrop-filter: blur(8px);
  letter-spacing: 0.05em;
  min-width: 60px;
  text-align: center;
}

.heatmaps-title {
  font-size: 1.4rem;
  font-weight: 700;
  color: #1e293b;
  margin: 0;
  letter-spacing: -0.02em;
  line-height: 1.2;
  text-align: center;
  font-family: inherit;
  transition: all 0.2s ease;
  flex: 1;
}

/* :root sets font-synthesis: none — allow sloped glyphs for Latin phrase */
.heatmaps-title-in-silico {
  font-style: italic;
  font-synthesis: style;
}

.graph-counter-top {
  text-align: center;
  font-size: 0.85rem;
  font-weight: 600;
  color: #64748b;
  font-family: inherit;
}

.viewer-title {
  font-size: 1.3rem;
  font-weight: 700;
  color: #1e293b;
  margin: 0;
  text-align: center;
  letter-spacing: -0.01em;
}

.viewer-title-wrap {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 0.2rem;
  transform: translateX(-14px);
}

.viewer-subtitle {
  margin: 0;
  font-size: 0.86rem;
  line-height: 1.2;
  color: #475569;
  font-weight: 500;
  text-align: center;
  max-width: 44ch;
  overflow: hidden;
  white-space: nowrap;
}

.viewer-subtitle-text {
  display: inline-block;
}

/* Seamless wrap: two identical units; -50% = one unit width, loops with no dead gap */
.viewer-subtitle--marquee {
  display: block;
}

.viewer-subtitle-track {
  display: inline-flex;
  flex-wrap: nowrap;
  width: max-content;
  animation: viewer-subtitle-marquee 18s linear infinite;
}

.viewer-subtitle-unit {
  display: inline-flex;
  flex-shrink: 0;
  align-items: baseline;
}

.viewer-subtitle-sep {
  user-select: none;
}

@keyframes viewer-subtitle-marquee {
  from {
    transform: translateX(0);
  }
  to {
    transform: translateX(-50%);
  }
}

.viewer-controls {
  display: flex;
  gap: 1.5rem;
  align-items: end;
  flex-wrap: wrap;
  /* Keep controls out from under the F1 pill (absolute top-right). */
  padding-right: 5.5rem;
}

.control-group {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
}

.fragment-group {
  flex: 1;
  min-width: 200px;
}

.chain-group {
  min-width: 80px;
  max-width: 80px;
}

.control-label {
  font-size: 0.7rem;
  font-weight: 600;
  color: #1e293b;
  text-transform: uppercase;
  letter-spacing: 0.1em;
  font-family: inherit;
  transition: all 0.2s ease;
}

.control-input {
  padding: 0.7rem 1rem;
  border: 2px solid rgba(255,255,255,0.3);
  border-radius: 12px;
  font-size: 0.9rem;
  font-weight: 500;
  background: linear-gradient(135deg, rgba(255,255,255,0.98), rgba(248,250,252,0.95));
  color: #0f172a;
  transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
  box-shadow: 
    0 4px 12px rgba(0,0,0,0.08),
    0 2px 4px rgba(0,0,0,0.05),
    inset 0 1px 0 rgba(255,255,255,0.9),
    inset 0 -1px 0 rgba(0,0,0,0.05);
  letter-spacing: 0.01em;
  font-family: inherit;
  line-height: 1.4;
}

.control-input:focus {
  outline: none;
  border-color: #0ea5e9;
  box-shadow: 
    0 0 0 3px rgba(14, 165, 233, 0.15),
    0 6px 20px rgba(0,0,0,0.12),
    0 3px 8px rgba(0,0,0,0.08),
    inset 0 1px 0 rgba(255,255,255,0.95),
    inset 0 -1px 0 rgba(0,0,0,0.05);
  background: linear-gradient(135deg, rgba(255,255,255,1), rgba(255,255,255,0.95));
  transform: translateY(-1px);
}

/* Sleek Fragment Selector */
.fragment-selector {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  background: rgba(255, 255, 255, 0.95);
  border-radius: 12px;
  padding: 0.25rem;
  box-shadow: 
    0 4px 12px rgba(0,0,0,0.1),
    inset 0 1px 0 rgba(255,255,255,0.9);
  border: 1px solid rgba(255,255,255,0.3);
}

.fragment-nav-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  background: transparent !important;
  border: none !important;
  border-radius: 8px;
  color: #3b82f6;
  cursor: pointer;
  transition: all 0.2s ease;
  padding: 0;
  flex-shrink: 0;
}

.fragment-nav-btn:hover:not(:disabled) {
  background: rgba(59, 130, 246, 0.1);
  transform: scale(1.1);
}

.fragment-nav-btn:active:not(:disabled) {
  transform: scale(0.95);
}

.fragment-nav-btn:disabled {
  opacity: 0.3;
  cursor: not-allowed;
}

.fragment-select-sleek:disabled {
  opacity: 0.6;
  cursor: not-allowed;
  background: rgba(255, 255, 255, 0.1);
}

.fragment-select-sleek {
  flex: 1;
  border: none;
  background: transparent;
  padding: 0.5rem 0.75rem;
  font-size: 0.95rem;
  font-weight: 600;
  color: #1e293b;
  text-align: center;
  text-transform: uppercase;
  cursor: pointer;
  outline: none;
  appearance: none;
  -webkit-appearance: none;
  -moz-appearance: none;
  font-family: inherit;
  letter-spacing: 0.05em;
}

.fragment-select-sleek:focus {
  background: rgba(59, 130, 246, 0.05);
  border-radius: 8px;
}

.fragment-select-sleek option {
  background: #ffffff;
  color: #1e293b;
  padding: 0.5rem;
  font-weight: 600;
}

.chain-input-sleek {
  width: 100%;
  max-width: 60px;
  padding: 0.6rem 0.5rem;
  border: 2px solid rgba(255,255,255,0.3);
  border-radius: 12px;
  font-size: 0.95rem;
  font-weight: 600;
  background: rgba(255, 255, 255, 0.95);
  color: #1e293b;
  text-align: center;
  text-transform: uppercase;
  transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
  box-shadow: 
    0 4px 12px rgba(0,0,0,0.08),
    inset 0 1px 0 rgba(255,255,255,0.9);
  font-family: inherit;
  letter-spacing: 0.1em;
}

.chain-input-sleek:focus {
  outline: none;
  border-color: #3b82f6;
  box-shadow: 
    0 0 0 3px rgba(59, 130, 246, 0.15),
    0 6px 20px rgba(0,0,0,0.12);
  background: #ffffff;
  transform: translateY(-1px);
}

.chain-input-readonly {
  cursor: default;
  background: rgba(248, 250, 252, 0.98);
}
.chain-input-readonly:focus {
  border-color: rgba(255,255,255,0.3);
  box-shadow: 0 4px 12px rgba(0,0,0,0.08), inset 0 1px 0 rgba(255,255,255,0.9);
  transform: none;
}

.custom-badge {
  background: linear-gradient(135deg, rgba(16, 185, 129, 0.2), rgba(16, 185, 129, 0.1));
  color: #10b981;
  font-weight: 700;
  border: 2px solid rgba(16, 185, 129, 0.4);
  text-align: center;
  padding: 0.6rem 0.9rem;
  border-radius: 12px;
  font-size: 0.9rem;
  text-shadow: 0 1px 2px rgba(0,0,0,0.3);
  box-shadow: 
    0 2px 8px rgba(16, 185, 129, 0.2),
    inset 0 1px 0 rgba(255,255,255,0.3);
  backdrop-filter: blur(8px);
  -webkit-backdrop-filter: blur(8px);
}

.viewer-container {
  flex: 1;
  padding: 0;
  background: transparent;
  border: none;
  border-radius: 0;
  box-shadow: none;
  position: relative;
  z-index: 10;
  isolation: isolate;
  overflow: hidden;
  min-height: 0;
  display: flex;
  flex-direction: column;
  align-items: stretch;
  height: 100%;
}

/* Mol* + toolbar need a bounded flex column so the canvas cannot paint over chrome */
.viewer-container > * {
  flex: 1 1 auto;
  min-height: 0;
  min-width: 0;
  align-self: stretch;
}

.heatmaps-content {
  flex: 1;
  padding: 0.5rem;
  background: transparent;
  border: none;
  border-radius: 0;
  box-shadow: none;
  position: relative;
  z-index: 1;
  overflow: hidden;
  min-height: 0;
  display: flex;
  align-items: stretch;
  justify-content: center;
  flex-direction: column;
}

.heatmaps-scroll-wrapper {
  position: relative;
  width: 100%;
  height: 100%;
  display: flex;
  align-items: center;
}

/* Enhanced button styling for viewer controls */
.viewer-container button,
.viewer-container select {
  background: linear-gradient(135deg, rgba(255,255,255,0.95), rgba(255,255,255,0.9));
  border: 2px solid rgba(255,255,255,0.2);
  border-radius: 12px;
  padding: 0.6rem 0.9rem;
  font-size: 0.9rem;
  font-weight: 600;
  color: #1e293b;
  cursor: pointer;
  transition: all 0.2s ease;
  box-shadow: 
    0 2px 8px rgba(0,0,0,0.1),
    inset 0 1px 0 rgba(255,255,255,0.8);
  backdrop-filter: blur(8px);
  -webkit-backdrop-filter: blur(8px);
}

.viewer-container button:hover,
.viewer-container select:hover {
  background: linear-gradient(135deg, rgba(255,255,255,1), rgba(255,255,255,0.95));
  border-color: rgba(14, 165, 233, 0.4);
  transform: translateY(-1px);
  box-shadow: 
    0 4px 12px rgba(0,0,0,0.15),
    inset 0 1px 0 rgba(255,255,255,0.9);
}

.viewer-container button:active,
.viewer-container select:active {
  transform: translateY(0);
  box-shadow: 
    0 2px 6px rgba(0,0,0,0.2),
    inset 0 1px 0 rgba(255,255,255,0.8);
}

/* Viewer container is now transparent - glass effects handled by parent viewer-card */

/* ===== Heatmaps Content ===== */
.heatmaps-content .hscroll {
  display: flex;
  gap: 0;
  overflow-x: auto;
  overflow-y: hidden;
  padding: 0;
  width: 100%;
  height: 100%;
  scroll-behavior: smooth;
  scroll-snap-type: x mandatory;
  -webkit-overflow-scrolling: touch;
}

/* Navigation arrows at top */
.nav-arrow-top {
  background: #ffffff !important;
  border: 1.5px solid rgba(0, 0, 0, 0.18) !important;
  border-radius: 50%;
  width: 40px;
  height: 40px;
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  color: #1e293b !important;
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.12);
  transition: all 0.2s ease;
  flex-shrink: 0;
  padding: 0;
}

.nav-arrow-top svg {
  display: block;
  stroke: #1e293b !important;
  fill: none !important;
}

.nav-arrow-top:hover:not(:disabled) {
  background: rgba(255, 255, 255, 1);
  transform: scale(1.1);
  box-shadow: 0 4px 12px rgba(0, 0, 0, 0.15);
}

.nav-arrow-top:active:not(:disabled) {
  transform: scale(0.95);
}

.nav-arrow-top:disabled {
  opacity: 0.3;
  cursor: not-allowed;
}

/* Edge fade effects */
.edge-fade-left {
  position: absolute;
  left: 0;
  top: 0;
  bottom: 0;
  width: 80px;
  background: linear-gradient(to right, rgba(255, 255, 255, 0.8), transparent);
  pointer-events: none;
  z-index: 5;
}

.edge-fade-right {
  position: absolute;
  right: 0;
  top: 0;
  bottom: 0;
  width: 80px;
  background: linear-gradient(to left, rgba(255, 255, 255, 0.8), transparent);
  pointer-events: none;
  z-index: 5;
}

/* Plotly axis titles can inherit a muted `currentColor` / fill; colorbar title lives under `g.cbtitle` */
:deep(.js-plotly-plot .infolayer g.axis-title text),
:deep(.js-plotly-plot .infolayer g.axis-title tspan) {
  fill: #000000 !important;
}

.heatmaps-content .card {
  flex: 0 0 auto;
  min-width: 680px;
  background: transparent;
  border: none;
  border-radius: 0;
  box-shadow: none;
  padding: 0.5rem 0.5rem 0;
  scroll-snap-align: start;
  height: 100%;
  position: relative;
  margin-right: 1rem;
  display: flex;
  flex-direction: column;
}

.heatmaps-content .card-title {
  position: absolute;
  bottom: 1.25rem;
  left: 0;
  right: 0;
  z-index: 10;
  font-size: 0.75rem;
  font-weight: 600;
  color: #475569;
  text-align: center;
  letter-spacing: 0.04em;
  background: transparent;
  padding: 0.2rem 0;
  pointer-events: none;
}

.result-error-banner {
  margin: 0 0 0.5rem 0;
  padding: 0.65rem 1rem;
  border-radius: 12px;
  background: #fef2f2;
  border: 1px solid #fecaca;
  color: #991b1b;
  font-size: 0.875rem;
  line-height: 1.45;
}

/* Hint spacing */
.hint { color:#6b7280; margin: 2px 2px 8px; }
.hint-error { color: #991b1b; }
.hint-error code { font-size: 0.85em; }

/* ===== Heatmap scroller ===== */
.hscroll { display:flex; gap: 0; overflow-x:auto; padding:0; }
.card {
  flex:0 0 auto;
  min-width: 680px;                  
  background: #FBFAF2;
  border: none;
  border-radius: 0;
  box-shadow: none;
  padding: 0;
  scroll-snap-align:start;
  height: 100%;
  position: relative;
  margin-right: 1rem;
}

/* Individual cards are now transparent and seamless */

/* Plotly plots have sharp corners */

/* Plotly modebar polish was removed to revert to previous behavior */
.empty { height:360px; display:flex; flex-direction:column; align-items:center; justify-content:center; color:#777; }
.empty .title { font-weight:600; margin-bottom:.35rem; }

/* Keep cards usable on very small screens */
@media (max-width: 520px){
  .card{ min-width: 90vw; }
}

/* Page chrome comes from style.css (html gradient) + main.js (transparent body).
   Avoid overriding html/body here — it caused different backgrounds on /processing vs /results. */
:global(#app) {
  min-height: 100vh;
  min-height: 100dvh;
  overscroll-behavior: none;
  overscroll-behavior-y: none;
}
</style>
