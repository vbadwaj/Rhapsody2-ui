<script setup>
import { ref, computed, onMounted, onBeforeUnmount, watch } from 'vue'

/* ========================== Props ========================== */
const props = defineProps({
  pdbId: { type: String, default: '' },
  url:   { type: String, default: '' },
  chain: { type: String, default: 'A' },
  fragment: { type: String, default: 'F1' },
  scoreMap:  { type: Object, default: () => ({}) },
  scoreMin:  { type: Number, default: 0 },
  scoreMax:  { type: Number, default: 1 },
  posInfoMap: { type: Object, default: () => ({}) },
  selectionOffset: { type: Number, default: 0 },
  height: { type: Number, default: 380 },
  bg:     { type: String, default: '#ffffff' },
  initialStyle:   { type: String, default: 'cartoon' }, // 'cartoon' | 'ball-and-stick' | 'wire' | 'surface' (legacy 'sticks' → cartoon)
})

/* ========================== State ========================== */
const host = ref(null)
/** Mount target for Mol* only — keep {@link dockRef} a sibling so React does not remove it. */
const molHost = ref(null)
const dockRef = ref(null)
let molViewer = null
let ro = null
let resizeHandler = null
let loadTimer = null
let hoverSub = null
let clickSub = null
/** @type {{ text: string, format: 'pdb' | 'mmcif' } | null} */
let cachedStructure = null

function normalizeViewerStyle(s){
  const v = (s || '').toString().trim().toLowerCase()
  if (v === 'sticks') return 'cartoon'
  if (v === 'ball-and-stick' || v === 'ball_and_stick' || v === 'ballandstick') return 'ball-and-stick'
  if (v === 'wire' || v === 'surface') return v
  return 'cartoon'
}
const styleKind = ref(normalizeViewerStyle(props.initialStyle))
const chainVal   = ref(props.chain)
const busy       = ref(false)
const loadedName = ref('')
const isPlaying  = ref(false)
const viewerReady = ref(false)

const dlg = ref({ open:false, pos:null })
/** Ignore Mol* picks for a short window (style <select> “leaks” a click onto the canvas below). */
const suppressPickClicksUntil = ref(0)
function openDialogForPos(predPos){
  const p = Number(predPos)
  dlg.value = { open: true, pos: Number.isFinite(p) ? p : predPos }
}
function closeDialog(){ dlg.value.open = false }

/** Rows for the residue click dialog: all non–WT amino acids (19 when WT is known), sorted by score. */
const dialogMutationRows = computed(() => {
  const pos = dlg.value.pos
  if (pos == null || dlg.value.open !== true) return []
  const info = props.posInfoMap?.[pos]
  const list = (info?.entries || []).filter((e) => !e.isWT)
  return list.slice().sort((a, b) => {
    const sa = Number.isFinite(a.score) ? a.score : -Infinity
    const sb = Number.isFinite(b.score) ? b.score : -Infinity
    return sb - sa
  })
})

/* ========================== Utils ========================== */
function isLikelyPdbId(id){ return /^[A-Za-z0-9]{4,}$/.test((id||'').trim()) }

function loadsStructureFromUrl() {
  return !!(props.url && String(props.url).trim())
}

/* ========================== Color scale (same ramp as before) ========================== */
const VIEWER_DIVERGING_SCALE = [
  [0.0,  '#0053D6'],
  [0.1,  '#1a62d8'],
  [0.2,  '#3b7add'],
  [0.3,  '#5a92e2'],
  [0.4,  '#7cabea'],
  [0.5,  '#b8bcc8'],
  [0.6,  '#d9a09d'],
  [0.7,  '#e86f65'],
  [0.8,  '#e8483c'],
  [0.9,  '#e03225'],
  [1.0,  '#D92D20'],
]

function hexToRgb(h){
  const m=/^#?([a-f\d]{2})([a-f\d]{2})([a-f\d]{2})$/i.exec(h)
  return m?{r:parseInt(m[1],16),g:parseInt(m[2],16),b:parseInt(m[3],16)}:{r:204,g:204,b:204}
}
function hexToMolstarColor(hex){
  const { r, g, b } = hexToRgb(hex)
  return (r << 16) | (g << 8) | b
}

/** Mol* uncertainty theme reverses the color list; feed reversed ramp so low B → blue, high B → red. */
function uncertaintyThemeColorParams(){
  const colors = VIEWER_DIVERGING_SCALE.map(([, h]) => hexToMolstarColor(h)).reverse()
  return {
    domain: [0, 100],
    list: { kind: 'interpolate', colors },
  }
}

function representationThemeParams(){
  return {
    theme: {
      globalName: 'uncertainty',
      globalColorParams: uncertaintyThemeColorParams(),
    },
  }
}

/** CPK-style coloring (`element-symbol`) for wire and ball-and-stick. */
function cpkElementColorProps(){
  return {
    color: 'element-symbol',
    colorParams: {
      carbonColor: { name: 'element-symbol', params: {} },
    },
  }
}

/** Map normalized score to B-factor column (0–100) for Mol* uncertainty coloring. */
function bFactorForPredScore(predPos){
  const v = props.scoreMap?.[predPos]
  if (v == null || Number.isNaN(v)) return 50
  const t = (v - props.scoreMin) / Math.max(1e-9, (props.scoreMax - props.scoreMin))
  const cl = Math.min(1, Math.max(0, t))
  return cl * 100
}

/** PDB/mmCIF text: inject ATOM/HETATM B-factors from scoreMap (PDB lines only). */
function injectBfactors(text, fmt){
  if (fmt !== 'pdb') return text
  const chainFilter = loadsStructureFromUrl() ? null : (chainVal.value || '').trim()
  const lines = text.split(/\r?\n/)
  const out = []
  for (const line of lines){
    if (!line.startsWith('ATOM') && !line.startsWith('HETATM')){
      out.push(line)
      continue
    }
    if (line.length < 26){
      out.push(line)
      continue
    }
    const chain = (line[21] || ' ').trim()
    const resSeq = parseInt(line.substring(22, 26).trim(), 10)
    if (Number.isNaN(resSeq)){
      out.push(line)
      continue
    }
    if (chainFilter && chain && chain !== chainFilter.trim()){
      out.push(setPdbTempFactorColumn(line, 50))
      continue
    }
    const predPos = resSeq - props.selectionOffset
    const b = bFactorForPredScore(predPos)
    out.push(setPdbTempFactorColumn(line, b))
  }
  return out.join('\n')
}

/** Columns 61–66 (1-based) = temperature factor; 0-based [60,66). */
function setPdbTempFactorColumn(line, b){
  const v = Math.min(999.99, Math.max(-999.99, b)).toFixed(2).padStart(6)
  const base = line.length >= 66 ? line : line.padEnd(66, ' ')
  return base.slice(0, 60) + v + base.slice(66)
}

/** Mol* hierarchy preset before optional wire / ball-and-stick repr swap (see applyStructureFromCache). */
function hierarchyRepresentationPresetForStyle(){
  if (styleKind.value === 'surface') return 'coarse-surface'
  return 'polymer-cartoon'
}

function disposeMolstar(){
  if (hoverSub){
    hoverSub.unsubscribe()
    hoverSub = null
  }
  if (clickSub){
    clickSub.unsubscribe()
    clickSub = null
  }
  if (molViewer){
    try { molViewer.dispose() } catch (e) { console.warn('Mol* dispose:', e) }
    molViewer = null
  }
  viewerReady.value = false
  if (molHost.value) molHost.value.innerHTML = ''
}

/** Mol* default viewport can show XR headset, axis gizmo, and empty control chrome — hide for embedded UI. */
function stripMolstarViewportDecorations(){
  const c3 = molViewer?.plugin?.canvas3d
  if (!c3) return
  try {
    c3.setProps({
      sceneRadiusFactor: 2.6,
      camera: {
        helper: {
          axes: { name: 'off', params: {} },
        },
      },
    })
  } catch (e) {
    console.warn('Mol* viewport decoration strip skipped:', e)
  }
}

async function ensureMolstarViewer(){
  if (molViewer || !molHost.value) return
  viewerReady.value = false
  const [{ Viewer }, { PluginConfig }] = await Promise.all([
    import('molstar/lib/apps/viewer/app.js'),
    import('molstar/lib/mol-plugin/config.js'),
  ])
  molViewer = await Viewer.create(molHost.value, {
    layoutShowControls: false,
    layoutShowSequence: false,
    layoutShowLog: false,
    layoutShowLeftPanel: false,
    collapseLeftPanel: true,
    collapseRightPanel: true,
    layoutShowRemoteState: false,
    viewportShowControls: false,
    viewportShowExpand: false,
    viewportShowScreenshotControls: false,
    viewportShowReset: false,
    viewportShowSettings: false,
    viewportShowAnimation: false,
    viewportShowSelectionMode: false,
    viewportShowTrajectoryControls: false,
    viewportShowToggleFullscreen: false,
    viewportBackgroundColor: props.bg || '#ffffff',
    viewportFocusBehavior: 'disabled',
    config: [
      [PluginConfig.Viewport.ShowXR, 'never'],
      [PluginConfig.Viewport.ShowIllumination, false],
    ],
  })
  stripMolstarViewportDecorations()
  await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)))
  viewerReady.value = true
}

/** Mol* canvas3d passes `current` as the {@link Loci} itself; some behaviors use `{ loci }`. */
function rawLociFromInteraction(ev){
  const c = ev?.current
  if (c == null) return null
  if (typeof c === 'object' && 'loci' in c && c.loci != null) return c.loci
  return c
}

/** Turn bond / mixed picks into a single residue element locus when possible. */
async function normalizePickLoci(raw){
  if (!raw) return null
  const { Loci } = await import('molstar/lib/mol-model/loci.js')
  const { StructureElement, StructureProperties, Bond } = await import('molstar/lib/mol-model/structure.js')
  if (Loci.isEmpty(raw)){
    return null
  }
  let loci = raw
  if (Bond.isLoci(loci) && !Bond.isLociEmpty(loci)){
    loci = Bond.toFirstStructureElementLoci(loci)
  }
  if (!StructureElement.Loci.is(loci) || StructureElement.Loci.isEmpty(loci)) return null
  const loc = StructureElement.Loci.getFirstLocation(loci)
  return { loci, loc, StructureProperties }
}

/** Subscribe hover / click once the plugin exists. */
async function bindStructureInteractions(){
  const plugin = molViewer?.plugin
  if (!plugin) return
  unbindStructureInteractions()

  hoverSub = plugin.behaviors.interaction.hover.subscribe(async (ev) => {
    if (Date.now() < suppressPickClicksUntil.value) {
      hideDock()
      return
    }
    const normalized = await normalizePickLoci(rawLociFromInteraction(ev))
    if (!normalized){
      hideDock()
      return
    }
    const { loc, StructureProperties } = normalized
    if (!loc){
      hideDock()
      return
    }
    if (!loadsStructureFromUrl()){
      const ch = StructureProperties.chain.label_asym_id(loc)
      if (chainVal.value && ch !== chainVal.value){
        hideDock()
        return
      }
    }
    const resSeq = StructureProperties.residue.auth_seq_id(loc)
    if (!Number.isFinite(resSeq)){
      hideDock()
      return
    }
    const predPos = Math.round(Number(resSeq)) - Number(props.selectionOffset || 0)
    showDockForPredPos(predPos)
  })

  clickSub = plugin.behaviors.interaction.click.subscribe(async (ev) => {
    if (Date.now() < suppressPickClicksUntil.value) return
    if (!isPrimaryClick(ev)) return
    const normalized = await normalizePickLoci(rawLociFromInteraction(ev))
    if (!normalized) return
    const { loc, StructureProperties } = normalized
    if (!loadsStructureFromUrl()){
      const ch = StructureProperties.chain.label_asym_id(loc)
      if (chainVal.value && ch !== chainVal.value) return
    }
    const resSeq = StructureProperties.residue.auth_seq_id(loc)
    if (!Number.isFinite(resSeq)) return
    const predPos = Math.round(Number(resSeq)) - Number(props.selectionOffset || 0)
    openDialogForPos(predPos)
  })
}

function unbindStructureInteractions(){
  if (hoverSub){ hoverSub.unsubscribe(); hoverSub = null }
  if (clickSub){ clickSub.unsubscribe(); clickSub = null }
}

/* ========================== Docked tooltip ========================== */
function dockHtmlForPos(predPos){
  const info = props.posInfoMap?.[predPos]
  const wt = info?.wt || '—'
  const avgRaw = (info?.avg ?? props.scoreMap?.[predPos])
  const avg = Number.isFinite(avgRaw) ? Number(avgRaw).toFixed(2) : '—'
  let rows = ''
  if (info?.entries?.length){
    const top = info.entries.filter(e=>Number.isFinite(e.score)).sort((a,b)=>b.score-a.score).slice(0,3)
    rows = top.map(e=>`<div class="tt-row">${wt}→${e.aa}<span class="v">${e.score.toFixed(2)}</span></div>`).join('')
  }
  return `<div class="tt-head"><strong>${wt}${predPos}</strong><span class="dot">•</span><span>Avg&nbsp;${avg}</span></div>${rows}`
}
function showDockForPredPos(predPos){
  if (!dockRef.value) return
  dockRef.value.innerHTML = dockHtmlForPos(predPos)
  dockRef.value.classList.add('show')
}
function hideDock(){ dockRef.value?.classList.remove('show') }

function isPrimaryClick(ev){
  const btn = Number(ev?.button)
  if (!Number.isFinite(btn)) return true
  // Mol* can report primary click as DOM button 0 or ButtonsType.Primary (1).
  return btn === 0 || btn === 1
}

/* ========================== Load / apply ========================== */
async function applyStructureFromCache(){
  if (!molViewer || !cachedStructure?.text) return
  const plugin = molViewer.plugin
  await plugin.clear()
  const text = injectBfactors(cachedStructure.text, cachedStructure.format)
  const data = await plugin.builders.data.rawData({
    data: text,
    label: loadedName.value || 'structure',
  })
  const trajectory = await plugin.builders.structure.parseTrajectory(data, cachedStructure.format)
  const themeParams = representationThemeParams()
  const hierarchyResult = await plugin.builders.structure.hierarchy.applyPreset(trajectory, 'default', {
    representationPreset: hierarchyRepresentationPresetForStyle(),
    representationPresetParams: themeParams,
  })
  const structRef = hierarchyResult?.structure
  if (structRef && styleKind.value === 'ball-and-stick') {
    const cpk = cpkElementColorProps()
    try {
      await plugin.builders.structure.representation.addRepresentation(
        structRef,
        {
          type: 'ball-and-stick',
          typeParams: {
            visuals: ['element-sphere', 'intra-bond', 'inter-bond'],
            sizeFactor: 0.2,
            sizeAspectRatio: 1,
            linkScale: 0.5,
            multipleBonds: 'off',
            ignoreHydrogens: false,
          },
          color: cpk.color,
          colorParams: cpk.colorParams,
        },
        { tag: 'polymer' },
      )
    } catch (e) {
      console.warn('Polymer ball-and-stick repr swap skipped:', e)
    }
  } else if (structRef && styleKind.value === 'wire') {
    const cpk = cpkElementColorProps()
    try {
      await plugin.builders.structure.representation.addRepresentation(
        structRef,
        {
          type: 'line',
          typeParams: {
            visuals: ['intra-bond', 'inter-bond'],
            sizeFactor: 1.25,
            multipleBonds: 'off',
            ignoreHydrogens: false,
          },
          color: cpk.color,
          colorParams: cpk.colorParams,
        },
        { tag: 'polymer' },
      )
    } catch (e) {
      console.warn('Polymer wire repr swap skipped:', e)
    }
  }
  await bindStructureInteractions()
  stripMolstarViewportDecorations()
  molViewer.handleResize()
}

async function loadFromPdbIdOrUrl(){
  if (!molViewer) return
  const id = (props.pdbId||'').trim()
  const hasUrl = !!(props.url || '').trim()
  if (!id && !hasUrl) return
  // UniProt IDs match this pattern too; only reject invalid ids when fetching by id (no URL).
  if (!hasUrl && id && !isLikelyPdbId(id)) return
  busy.value = true
  try{
    let text = ''
    let fmt = /** @type {'pdb'|'mmcif'} */ ('pdb')
    if (hasUrl){
      const r = await fetch(props.url,{cache:'no-store'})
      if(!r.ok) throw new Error(`HTTP ${r.status}`)
      text = await r.text()
      const ext = props.url.split('.').pop()?.toLowerCase()
      fmt = (ext==='cif'||ext==='mmcif') ? 'mmcif' : 'pdb'
      try {
        const u = new URL(props.url, typeof window !== 'undefined' ? window.location.href : 'http://local')
        const base = u.pathname.split('/').pop() || 'structure'
        loadedName.value = base.replace(/\.(pdb|cif|mmcif)$/i, '') || 'structure'
      } catch {
        loadedName.value = 'structure'
      }
    }else{
      const fragmentUrl = `https://alphafold.ebi.ac.uk/files/AF-${id}-${props.fragment}-model_v4.pdb`
      const pdb = await fetch(fragmentUrl,{cache:'no-store'})
      if (pdb.ok) {
        text = await pdb.text()
        fmt = 'pdb'
        loadedName.value = `${id}-${props.fragment}`
      } else {
        const regularPdb = await fetch(`https://files.rcsb.org/view/${id}.pdb`,{cache:'no-store'})
        if (regularPdb.ok) {
          text = await regularPdb.text()
          fmt = 'pdb'
        } else {
          const cif = await fetch(`https://files.rcsb.org/download/${id}.cif`,{cache:'no-store'})
          if(!cif.ok) throw new Error('PDB ID not found')
          text = await cif.text()
          fmt = 'mmcif'
        }
        loadedName.value = id
      }
    }
    cachedStructure = { text, format: fmt }
    await applyStructureFromCache()
  }catch(e){
    console.warn('Structure load failed:',e)
  }
  busy.value = false
}

function snapshot(){
  if (!molViewer) return
  molViewer.handleResize()
  setTimeout(() => {
    const root = molHost.value || host.value
    const canvas = root?.querySelector('.msp-viewport canvas') || root?.querySelector('canvas')
    let url = null
    if (canvas) { try { url = canvas.toDataURL('image/png') } catch {} }
    if (!url) return
    const a=document.createElement('a')
    a.href=url
    a.download=(loadedName.value || props.pdbId || 'structure') + '.png'
    document.body.appendChild(a)
    a.click()
    a.remove()
  }, 50)
}

async function resetView(){
  if (!molViewer) return
  const { PluginCommands } = await import('molstar/lib/mol-plugin/commands.js')
  await setSpinPlaying(false)
  isPlaying.value = false
  molViewer.handleResize()
  PluginCommands.Camera.Reset(molViewer.plugin, {})
}

async function setSpinPlaying(playing){
  if (!molViewer?.plugin?.canvas3d) return
  const [{ PluginCommands }, { Vec3 }] = await Promise.all([
    import('molstar/lib/mol-plugin/commands.js'),
    import('molstar/lib/mol-math/linear-algebra/3d/vec3.js'),
  ])
  const tb = molViewer.plugin.canvas3d.props.trackball
  PluginCommands.Canvas3D.SetSettings(molViewer.plugin, {
    settings: {
      trackball: {
        ...tb,
        animate: playing
          ? { name: 'spin', params: { speed: 0.06, axis: Vec3.create(0, -1, 0) } }
          : { name: 'off', params: {} },
      },
    },
  })
}

async function togglePlay(){
  if (!molViewer) return
  isPlaying.value = !isPlaying.value
  await setSpinPlaying(isPlaying.value)
}

async function init(){
  await ensureMolstarViewer()
  if (props.pdbId || props.url) scheduleLoad()
}

function scheduleLoad(){ clearTimeout(loadTimer); loadTimer=setTimeout(()=>{ loadFromPdbIdOrUrl() },300) }

onMounted(async ()=>{
  await init()
  resizeHandler = () => {
    if (!molViewer) return
    molViewer.handleResize()
  }
  window.addEventListener('resize', resizeHandler)
  ro = new ResizeObserver(resizeHandler)
  if (molHost.value) ro.observe(molHost.value)
})

onBeforeUnmount(async ()=>{
  if (isPlaying.value) await setSpinPlaying(false)
  isPlaying.value = false
  ro?.disconnect?.()
  if (resizeHandler) window.removeEventListener('resize', resizeHandler)
  unbindStructureInteractions()
  disposeMolstar()
})

watch(() => [props.pdbId, props.url, props.fragment], scheduleLoad)
watch(styleKind, async () => {
  closeDialog()
  hideDock()
  suppressPickClicksUntil.value = Date.now() + 750
  if (cachedStructure) await applyStructureFromCache()
  suppressPickClicksUntil.value = Date.now() + 400
})
watch(() => props.initialStyle, (s) => {
  const n = normalizeViewerStyle(s)
  if (styleKind.value !== n) styleKind.value = n
})
watch(chainVal, async () => {
  if (cachedStructure) await applyStructureFromCache()
})
watch(() => props.chain, async (c) => {
  chainVal.value = c
  if (cachedStructure) await applyStructureFromCache()
})
watch(() => [props.scoreMap, props.scoreMin, props.scoreMax, props.selectionOffset], async () => {
  if (cachedStructure) await applyStructureFromCache()
}, { deep: true })
watch(() => props.posInfoMap, () => {}, { deep: true })

defineExpose({ togglePlay, resetView })
</script>

<template>
  <div class="pv-wrap">
    <div class="pv-toolbar">
      <div class="left">
        <label class="lab">Style
          <select v-model="styleKind">
            <option value="cartoon">Cartoon</option>
            <option value="ball-and-stick">Ball and stick (CPK)</option>
            <option value="wire">Wire (bond lines, CPK)</option>
            <option value="surface">Surface</option>
          </select>
        </label>
      </div>
      <div class="right">
        <button class="btn" @click="togglePlay" :disabled="busy">
          {{ isPlaying ? 'Pause' : 'Play' }}
        </button>
        <button class="btn" @click="resetView" :disabled="busy">Reset</button>
        <button class="btn" @click="snapshot" :disabled="busy">Snapshot</button>
      </div>
    </div>

    <div class="pv-host" ref="host">
      <div class="pv-docktip" ref="dockRef" aria-live="polite"></div>
      <div class="pv-mol-root" :class="{ 'is-ready': viewerReady }" ref="molHost" />
    </div>
  </div>

  <Teleport to="body">
    <div v-if="dlg.open" class="pv-dialog-backdrop" @click.self="closeDialog">
      <div class="pv-dialog" role="dialog" aria-modal="true">
        <div class="pv-dialog-hdr">
          <div class="pv-dialog-hdr-text">
            <template v-if="posInfoMap[dlg.pos]">
              <span class="pv-dialog-title">
                {{ posInfoMap[dlg.pos].wt || '—' }}{{ dlg.pos }}
                <span class="pv-dialog-avg">• Avg {{ Number.isFinite(posInfoMap[dlg.pos]?.avg) ? posInfoMap[dlg.pos].avg.toFixed(2) : '—' }}</span>
              </span>
              <span class="pv-dialog-sub">Non–wild-type substitutions ({{ dialogMutationRows.length }})</span>
            </template>
            <template v-else>
              <span class="pv-dialog-title">Position {{ dlg.pos }}</span>
              <span class="pv-dialog-sub">No prediction rows for this site</span>
            </template>
          </div>
          <button class="pv-x" @click="closeDialog" aria-label="Close">✕</button>
        </div>
        <div class="pv-dialog-body">
          <template v-if="posInfoMap[dlg.pos]">
            <div
              v-for="m in dialogMutationRows"
              :key="m.aa"
              class="mut-row"
            >
              <span class="aa">{{ (posInfoMap[dlg.pos].wt || '—') }}→{{ m.aa }}</span>
              <span class="score">{{ Number.isFinite(m.score) ? m.score.toFixed(2) : '—' }}</span>
            </div>
          </template>
          <div v-else class="empty">No scores loaded for this residue index.</div>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.pv-wrap{
  display:flex;
  flex-direction:column;
  width:100%;
  min-width:400px;
  min-height:0;
  height:100%;
  max-height:100%;
  position:relative;
  overflow:hidden;
  /* Same as toolbar + Mol* viewport so padding/insets don’t reveal parent tint */
  background:#ffffff;
  border:none;
  border-radius:0;
}
.pv-toolbar{
  position:relative;
  z-index:20;
  flex-shrink:0;
  display:flex;
  justify-content:space-between;
  align-items:center;
  padding:0.65rem 1rem;
  gap:12px;
  flex-wrap:wrap;
  background:#ffffff;
  backdrop-filter:none;
  -webkit-backdrop-filter:none;
  border-bottom:1px solid rgba(15,23,42,0.08);
  box-shadow:0 1px 0 rgba(255,255,255,0.6) inset;
  isolation:isolate;
}
.pv-toolbar .left,.pv-toolbar .right{display:flex;align-items:center;gap:10px}
.lab { 
  font-size: .85rem; 
  color: #1e293b; 
  display: flex; 
  align-items: center; 
  gap: 8px; 
  font-weight: 500; 
  font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', 'Roboto', sans-serif; 
  letter-spacing: 0.01em; 
}

.lab select,
.btn { 
  width: fit-content; 
  background: rgba(255,255,255,0.9); 
  border: 2px solid rgba(0,0,0,0.2); 
  color: #1e293b; 
  padding: .5rem .8rem; 
  border-radius: 12px; 
  font-weight: 600; 
  cursor: pointer; 
  box-shadow: 
    0 4px 12px rgba(0,0,0,0.1), 
    0 2px 4px rgba(0,0,0,0.05); 
  font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', 'Roboto', sans-serif;
  letter-spacing: 0.01em;
  transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
  font-size: .85rem;
}

.lab select:hover,
.btn:hover:not(:disabled) { 
  background: #ffffff; 
  color: #0f172a; 
  border-color: rgba(0,0,0,0.3);
  transform: translateY(-1px);
  box-shadow: 
    0 6px 16px rgba(0,0,0,0.15), 
    0 3px 6px rgba(0,0,0,0.1);
}

.lab select:focus {
  outline: none;
  box-shadow: 0 0 0 3px rgba(0,0,0,0.1);
}

.lab select option { 
  background: #ffffff;
  color: #1e293b;
  padding: 0.5rem;
}

.btn:disabled { 
  opacity: .6; 
  cursor: not-allowed; 
}
.pv-host{
  position:relative;
  z-index:1;
  flex:1 1 auto;
  min-height:0;
  width:100%;
  overflow:hidden;
  padding:0;
  background:#ffffff;
  border-radius:0;
  display:flex;
  flex-direction:column;
  isolation:isolate;
}
.pv-mol-root{
  flex:1 1 auto;
  min-height:0;
  position:relative;
  width:100%;
  overflow:hidden;
  background:#ffffff;
  /* Internal viewport offsets for embedded Mol* framing. */
  --pv-viewport-pad-top: 12px;
  --pv-viewport-pad-bottom: 8px;
  --pv-viewport-pad-h: 12px;
  --pv-viewport-shift-y: 1px;
  opacity:0;
  transition:opacity .08s linear;
}
.pv-mol-root.is-ready{opacity:1}
.pv-mol-root :deep(.msp-plugin){
  position:absolute!important;
  top:var(--pv-viewport-pad-top)!important;
  right:var(--pv-viewport-pad-h)!important;
  bottom:var(--pv-viewport-pad-bottom)!important;
  left:var(--pv-viewport-pad-h)!important;
  width:auto!important;
  height:auto!important;
  max-height:none!important;
  overflow:hidden!important;
  background:transparent!important;
  transform:translateY(var(--pv-viewport-shift-y))!important;
  will-change:transform;
}
.pv-mol-root :deep(.msp-plugin-layout){
  min-height:0!important;
  max-height:100%!important;
  height:100%!important;
}
/* Force Mol* to use only this bounded region (no hidden top/side layout gutters). */
.pv-mol-root :deep(.msp-layout-top),
.pv-mol-root :deep(.msp-layout-bottom),
.pv-mol-root :deep(.msp-layout-left),
.pv-mol-root :deep(.msp-layout-right){
  display:none!important;
  width:0!important;
  height:0!important;
  border:0!important;
}
.pv-mol-root :deep(.msp-layout-region-main),
.pv-mol-root :deep(.msp-layout-main),
.pv-mol-root :deep(.msp-viewport){
  position:absolute!important;
  inset:0!important;
  flex:1 1 auto!important;
  min-height:0!important;
  max-height:100%!important;
  overflow:hidden!important;
  background:#ffffff!important;
}
.pv-mol-root :deep(canvas){
  max-width:100%!important;
  max-height:100%!important;
  background:transparent!important;
}
/* Mol* overlay: XR headset, empty “semi-transparent” control shells, etc. */
.pv-mol-root :deep(.msp-viewport-controls){display:none!important}
.pv-mol-root :deep(.msp-logo){display:none!important}
/* Mol* hover “highlight info” (Polymer / pdb | Model | …) — we use the dock tooltip instead */
.pv-mol-root :deep(.msp-highlight-info){display:none!important}
.pv-docktip{position:absolute;left:12px;right:12px;bottom:40px;z-index:50;background:rgba(17,24,39,.95);color:#fff;border-radius:8px;padding:8px 12px;font-size:13px;line-height:1.3;pointer-events:none;max-width:calc(100% - 24px);box-shadow:0 6px 20px rgba(0,0,0,.25);opacity:0;transform:translateY(8px);transition:opacity .2s,transform .2s;border:1px solid rgba(255,255,255,.1)}
.pv-docktip.show{opacity:1;transform:translateY(0)}
.pv-docktip .tt-head{display:flex;align-items:center;gap:.5rem;margin-bottom:2px}
.pv-docktip .dot{opacity:.7}
.pv-docktip .tt-row{display:flex;justify-content:space-between;gap:8px}
.pv-docktip .tt-row .v{min-width:3.4rem;text-align:right;opacity:.9}
.pv-dialog-backdrop{position:fixed;inset:0;background:rgba(0,0,0,.25);display:flex;align-items:flex-start;justify-content:center;padding:clamp(72px,10vh,120px) 16px 24px;overflow:auto;z-index:2000}
.pv-dialog{width:min(520px,90vw);max-height:min(70vh,680px);overflow:auto;background:#fff;border:1px solid #e5e7eb;border-radius:10px;box-shadow:0 16px 40px rgba(0,0,0,.25)}
.pv-dialog-hdr{display:flex;justify-content:space-between;align-items:flex-start;gap:12px;padding:10px 12px;font-weight:600;border-bottom:1px solid #eee}
.pv-dialog-hdr-text{display:flex;flex-direction:column;gap:4px;min-width:0}
.pv-dialog-title{font-size:1rem;color:#0f172a}
.pv-dialog-avg{font-weight:500;color:#64748b}
.pv-dialog-sub{font-size:0.75rem;font-weight:500;color:#64748b}
.pv-x{background:transparent;border:0;font-size:16px;cursor:pointer}
.pv-dialog-body{padding:10px 12px}
.mut-row{display:flex;justify-content:space-between;gap:8px;padding:4px 0;border-bottom:1px dashed #efefef;white-space:nowrap}
.mut-row:last-child{border-bottom:0}
.mut-row .aa{font-family:ui-monospace,SFMono-Regular,Menlo,monospace}
.mut-row .score{min-width:4.2rem;text-align:right}
.empty{opacity:.7;font-style:italic}
</style>
