<template>
  <div class="main-layout">
    <div v-if="queueLimitToast" class="queue-limit-toast" role="alert" aria-live="polite">
      {{ queueLimitToast }}
    </div>
    <!-- Header -->
    <div class="header-section">
      <div class="header-bubble">
        <h1 class="logo">Rhapsody-2</h1>
        <nav class="nav">
          <a href="#" class="nav-link">Python package</a>
          <a :href="allPredictionsDownloadUrl" class="nav-link">All Predictions</a>
          <router-link to="/docs" class="nav-link">Docs</router-link>
          <a href="https://www.pnas.org/doi/epdf/10.1073/pnas.2418100122" class="nav-link" target="_blank" rel="noopener noreferrer">About</a>
        </nav>
  </div>
    </div>

    <!-- Main content -->
    <div class="content-section">
      <!-- Centered blurb (full width row) -->
      <div class="blurb-center-row">
        <p class="rhapsody-blurb">
          Rhapsody-2 predicts pathogenic missense variants using
          <span class="blurb-keyword">structure</span>,
          <span class="blurb-keyword">dynamics</span>
          and <span class="blurb-keyword">evolution</span>
          to perform In-Silico Saturation Mutagenesis and guide rational variant interpretation
        </p>
      </div>
      <!-- Form + video row -->
      <div class="content-row">
      <div class="form-container">
        <div class="glass">
    <h2>Run Saturation Mutagenesis</h2>

    <div class="form-tabs">
      <button
        type="button"
        class="form-tab"
        :class="{ active: formTab === 'new' }"
        @click="formTab = 'new'"
      >
        New Job
      </button>
      <button
        type="button"
        class="form-tab"
        :class="{ active: formTab === 'open' }"
        @click="formTab = 'open'"
      >
        Open Result
      </button>
    </div>

    <div v-show="formTab === 'open'" class="open-result-panel">
      <p class="open-result-desc">
        Paste the full Job ID from the processing page (36 characters including dashes: 8-4-4-4-12 hex). Use
        <strong>Copy Job ID</strong> there to avoid a missing leading digit.
      </p>
      <div class="open-result-row">
        <input
          v-model="viewJobId"
          type="text"
          placeholder="e.g. 6e5e9b43-9338-422a-8cef-e5e9a5c67744"
          class="open-result-input"
          @keydown.enter.prevent="goToResult"
        />
        <button
          type="button"
          class="open-result-btn"
          @click="goToResult"
          :disabled="!viewJobId.trim() || openResultBusy"
        >
          {{ openResultBusy ? 'Checking…' : 'View result' }}
        </button>
      </div>
      <p v-if="openResultError" class="open-result-error" role="alert">{{ openResultError }}</p>
    </div>

    <form v-show="formTab === 'new'" @submit="handleFormSubmit" novalidate>
      <!-- UniProt ID -->
      <label>
        Uniprot sequence ID:
        <div class="uniprot-autocomplete">
          <input
            ref="seqInputEl"
            v-model="seq"
            @input="onSeqInput"
            @focus="onSeqFocus"
            @blur="onSeqBlur"
            @keydown.down.prevent="onSeqArrowDown"
            @keydown.up.prevent="onSeqArrowUp"
            @keydown.esc.prevent="hideSeqSuggestions"
            @keydown.enter="onSeqEnter"
            placeholder="A0A0A0MRZ7 or P55773"
            :required="!useCustomPdb"
            :pattern="UNIPROT_PATTERN"
            title="Enter a 6- or 10-character UniProt accession. Leave empty with a custom PDB file to run Diamond BLAST."
            autocomplete="off"
            :class="{ invalid: seq && !isValidSeq, 'seq-highlight': seqInputFlash }"
          />
          <div v-if="showSeqSuggestions" class="seq-suggestions" @mousedown.prevent>
            <div v-if="seqSuggestLoading" class="seq-suggestion-empty">Searching...</div>
            <div v-else-if="seqSuggestError" class="seq-suggestion-empty">{{ seqSuggestError }}</div>
            <button
              v-for="(item, idx) in seqSuggestions"
              v-else
              :key="item"
              type="button"
              class="seq-suggestion-item"
              :class="{ active: idx === seqActiveIndex }"
              @mousedown.prevent="applySeqSuggestion(item)"
            >
              {{ item }}
            </button>
            <div v-if="!seqSuggestLoading && !seqSuggestions.length" class="seq-suggestion-empty">
              No matching UniProt IDs in local results
            </div>
          </div>
        </div>
        <small class="muted">Access pathogenicity profiles of 23,000+ human proteins instantly</small>
      </label>
      <div v-if="seq && !isValidSeq" class="field-error">
        Invalid UniProt ID. Examples: <code>A0A0A0MRZ7</code> or <code>P55773</code>
      </div>

      <!-- Structure: local file vs PDB ID (tabbed) -->
      <div class="pdb-section spaced-top">
        <label class="pdb-section-label">Structure <span class="pdb-opt">(optional)</span></label>
        <div
          ref="structureHintHostRef"
          class="pdb-section-hint-host"
          @pointerenter="onStructureHintPointerEnter"
          @pointerleave="onStructureHintPointerLeave"
        >
          <button
            type="button"
            class="pdb-section-hint pdb-section-hint--tip"
            :aria-expanded="structureHintOpen"
            aria-controls="pdb-structure-hint-popover"
            id="pdb-structure-hint-trigger"
            @click="onStructureHintClick"
            @keydown.escape.prevent="structureHintOpen = false"
          >
            Add a local <code>.pdb</code> file or a four-character PDB ID
          </button>
          <div
            v-show="structureHintOpen"
            id="pdb-structure-hint-popover"
            class="pdb-section-hint-popover"
            role="tooltip"
            :aria-hidden="!structureHintOpen"
          >
            {{ STRUCTURE_HINT_DETAIL }}
          </div>
        </div>

        <div class="pdb-structure-card" role="group" aria-label="Structure source">
          <div class="pdb-source-tabs" role="tablist" aria-label="How to provide structure">
            <button
              type="button"
              role="tab"
              class="pdb-tab"
              :class="{ 'pdb-tab-active': pdbStructureTab === 'file' }"
              :aria-selected="pdbStructureTab === 'file'"
              @click="selectPdbStructureTab('file')"
            >
              Local <code>.pdb</code>
            </button>
            <button
              type="button"
              role="tab"
              class="pdb-tab"
              :class="{ 'pdb-tab-active': pdbStructureTab === 'rcsb' }"
              :aria-selected="pdbStructureTab === 'rcsb'"
              @click="selectPdbStructureTab('rcsb')"
            >
              PDB ID
            </button>
          </div>

          <div class="pdb-toolbar">
            <div class="pdb-toolbar-panel">
              <div v-show="pdbStructureTab === 'file'" class="pdb-panel pdb-panel-file">
                <div class="upload-zone pdb-upload-compact" :class="{ 'has-file': !!pdbFileName }">
                  <input
                    ref="pdbFileInput"
                    type="file"
                    class="file-input"
                    id="pdb-file-upload"
                    accept=".pdb"
                    @change="onPdbFileChange"
                  >
                  <label for="pdb-file-upload" class="upload-label pdb-upload-label">
                    <span v-if="!pdbFileName" class="pdb-upload-prompt">Choose file</span>
                    <span v-else class="file-selected pdb-upload-filename" :title="pdbFileName">{{ pdbFileName }}</span>
                  </label>
                  <button
                    v-if="pdbFileName"
                    type="button"
                    class="pdb-clear-btn"
                    aria-label="Clear file"
                    @click.stop="clearPdbUpload"
                  >×</button>
                </div>
              </div>

              <div v-show="pdbStructureTab === 'rcsb'" class="pdb-panel pdb-panel-rcsb">
                <div class="pdb-rcsb-inline">
                  <input
                    v-model="pdbRcsbInput"
                    type="text"
                    class="glass-input pdb-rcsb-input"
                    placeholder="8FE5"
                    maxlength="12"
                    autocapitalize="characters"
                    autocomplete="off"
                    aria-label="PDB ID"
                    @keydown.enter.prevent="loadPdbFromRcsb"
                  />
                  <button
                    type="button"
                    class="pdb-rcsb-fetch-btn"
                    :disabled="!canLoadFromRcsb || detectingChains"
                    @click="loadPdbFromRcsb"
                  >
                    {{ detectingChains ? '…' : 'Fetch' }}
                  </button>
                  <button
                    v-if="rcsbLoadedCode"
                    type="button"
                    class="pdb-clear-btn pdb-clear-rcsb"
                    aria-label="Clear structure"
                    @click.stop="clearPdbUpload"
                  >×</button>
                </div>
              </div>
            </div>

            <div class="pdb-toolbar-chain">
              <select
                id="pdb-chain-select"
                v-model="pdbChain"
                class="glass-input chain-input pdb-chain-select"
                aria-label="Chain"
                :disabled="!hasPdbStructureSource || detectingChains || availableChains.length === 0"
              >
                <option value="" disabled>
                  {{
                    !hasPdbStructureSource
                      ? 'Chain'
                      : detectingChains
                        ? 'Detecting…'
                        : (availableChains.length === 0 ? 'No chains' : 'Chain')
                  }}
                </option>
                <option
                  v-for="chain in availableChains"
                  :key="chain"
                  :value="chain"
                >
                  {{ chain === ' ' ? '(none)' : chain }}
                </option>
              </select>
            </div>
          </div>

          <small v-if="detectingChains && hasPdbStructureSource" class="pdb-chain-status">Reading structure…</small>
          <small v-else-if="chainFilterNote && hasPdbStructureSource" class="pdb-chain-hint">{{ chainFilterNote }}</small>
        </div>

        <transition name="fade-slide">
          <div
            v-if="useCustomPdb && !seqmsaSuggestionsExpanded && pdbChain && (suggestingUniprots || uniprotSuggestions.length > 0 || suggestError)"
            class="seqmsa-suggestions-collapsed"
          >
            <button
              type="button"
              class="seqmsa-toggle-link"
              @click="seqmsaSuggestionsExpanded = true"
            >
              <span v-if="suggestingUniprots" class="seqmsa-toggle-text">
                <span class="spinner-dot spinner-dot-inline"></span>
                SeqMSA suggestions · Searching…
              </span>
              <span v-else class="seqmsa-toggle-text">
                Show SeqMSA suggestions
              </span>
            </button>
          </div>
        </transition>

        <transition name="fade-slide">
          <div
            v-if="useCustomPdb && seqmsaSuggestionsExpanded && (suggestingUniprots || uniprotSuggestions.length > 0 || suggestError) && pdbChain"
            class="uniprot-suggestions"
          >
            <div class="suggestions-header">
              <span class="suggestions-title">
                Similar SeqMSA to pair with your PDB for Rhapsody2
              </span>
              <span class="suggestions-header-actions">
                <button
                  type="button"
                  class="suggestions-hide"
                  title="Hide suggestions"
                  @click="seqmsaSuggestionsExpanded = false"
                >
                  Hide
                </button>
              </span>
            </div>

            <div v-if="suggestingUniprots" class="suggestions-loading">
              <span class="spinner-dot"></span> Searching…
            </div>

            <div v-else-if="filteredUniprotSuggestions.length > 0" class="suggestions-chips-row">
              <div
                v-for="s in filteredUniprotSuggestions"
                :key="s.uniprot_id"
                class="suggestion-chip-wrap"
              >
                <button
                  type="button"
                  class="suggestion-chip"
                  :class="[identityClass(s.identity), { 'chip-selected': seq === s.uniprot_id }]"
                  :title="`${s.aligned_length} aa aligned`"
                  @click="applySuggestedUniprot(s.uniprot_id)"
                >
                  <span class="chip-id">{{ s.uniprot_id }}</span>
                  <span class="chip-pct">{{ s.identity }}%</span>
                  <span v-if="seq === s.uniprot_id" class="chip-check">✓</span>
                </button>
                <button
                  type="button"
                  class="chip-compare-btn"
                  title="Compare sequences"
                  @click.stop="openCompare(s)"
                >⊟</button>
              </div>
            </div>

            <div
              v-else-if="!suggestingUniprots && uniprotSuggestions.length > 0 && filteredUniprotSuggestions.length === 0"
              class="suggestions-empty"
            >
              No local UniProt matches above {{ SEQMSA_SUGGEST_MIN_PCT }}% identity. You can run Diamond BLAST or enter a UniProt ID manually.
            </div>

            <div v-else-if="suggestError" class="suggestions-empty">
              {{ suggestError }}
            </div>
          </div>
        </transition>
      </div>

      <div v-if="submitError" class="error-message">
        {{ submitError }}
      </div>

      <!-- Diamond BLAST confirmation dialog: teleport to body so it overlays the full page -->
      <Teleport to="body">
        <div v-if="showDiamondDialog" class="diamond-dialog-backdrop" @click.self="showDiamondDialog = false">
          <div class="diamond-dialog" role="dialog" aria-modal="true" aria-labelledby="diamond-dialog-title">
            <h3 id="diamond-dialog-title" class="diamond-dialog-title">Diamond BLAST will run</h3>
            <p class="diamond-dialog-text">
              No UniProt ID was provided. We will extract the sequence from your PDB and run
              <strong>Diamond BLAST</strong> against a protein database to build a multiple sequence alignment,
              then run Rhapsody-2. This step can take <strong>several minutes</strong>.
            </p>
            <p class="diamond-dialog-text">Do you want to continue?</p>
            <div class="diamond-dialog-actions">
              <button type="button" class="diamond-dialog-btn secondary" @click="showDiamondDialog = false">
                Cancel
              </button>
              <button type="button" class="diamond-dialog-btn primary" :disabled="isSubmitting" @click="confirmDiamondAndSubmit">
                {{ isSubmitting ? 'Starting…' : 'Continue' }}
              </button>
            </div>
          </div>
        </div>
      </Teleport>

      <!-- Submit button -->
      <button
        type="submit"
        :disabled="!canSubmit"
        :class="{ loading: isSubmitting }"
      >
        <span v-if="isSubmitting">Processing...</span>
        <span v-else>Submit Job</span>
      </button>
    </form>
        </div>
      </div>

      <!-- Video container -->
      <figure class="video-container">
        <div class="video-bg" aria-hidden="true">
          <img class="bg-video" :src="bgImage" alt="" />
        </div>
        <figcaption class="video-caption">
          <span class="caption-icon" aria-hidden="true">i</span>
          <em>PIK3CA colour-coded by residue-averaged pathogenicity as predicted using Rhapsody-2 (red)</em>
        </figcaption>
      </figure>
      </div>
    </div>

    <!-- Footer -->
    <div class="footer-section">
      <div class="footer-links">
        <a href="mailto:anupam.banerjee@stonybrook.edu" class="footer-link">anupam.banerjee@stonybrook.edu</a>
        <a href="mailto:vishal.vyamajala@stonybrook.edu" class="footer-link">vishal.vyamajala@stonybrook.edu</a>
        <a href="http://www.bahargroup.org/Faculty/bahar/" class="footer-link" target="_blank">Bahar Lab</a>
      </div>
    </div>
  </div>

  <!-- Sequence comparison modal -->
  <SuggestionCompareModal
    v-if="compareTarget"
    :show="!!compareTarget"
    :suggestion="compareTarget"
    :querySequence="querySequence"
    @close="compareTarget = null"
    @select="(id) => { applySuggestedUniprot(id); compareTarget = null }"
  />
</template>

<script setup>
import { ref, computed, onMounted, onBeforeUnmount, watch, watchEffect, nextTick } from 'vue'
import { useRouter, useRoute, isNavigationFailure } from 'vue-router'
import { apiUrl } from '../config/api.js'
import { UNIPROT_PATTERN, normalizeUniprot, isValidUniprot } from '../lib/uniprot'
import SuggestionCompareModal from './SuggestionCompareModal.vue'

/** Custom job folder names are lowercase UUIDs (8-4-4-4-12 hex). */
const CUSTOM_JOB_UUID_RE =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/
const CUSTOM_JOB_UUID_7_FIRST_RE =
  /^([0-9a-f]{7})-([0-9a-f]{4})-([0-9a-f]{4})-([0-9a-f]{4})-([0-9a-f]{12})$/

/** 4-character PDB ID (e.g. 8FE5), same rule as backend PDB_CODE_RE */
const PDB_ID_PATTERN = /^[0-9][A-Z0-9]{3}$/i

function normalizePdbId(raw) {
  let s = (raw || '').trim().toUpperCase().replace(/\s+/g, '')
  if (s.endsWith('.PDB')) s = s.slice(0, -4)
  return s.trim()
}
import { useLogger } from '../utils/logger'
import bgImage from '../assets/background.png'

const router = useRouter()
const route = useRoute()
const { logger, userAction, formSubmission, apiCall, apiResponse } = useLogger('MutagenForm')
const allPredictionsDownloadUrl = apiUrl('/api/downloads/all-predictions')


// Core fields
const seq          = ref('')
const seqInputEl   = ref(null)
const seqInputFlash = ref(false)
const seqSuggestions = ref([])
const seqSuggestLoading = ref(false)
const seqSuggestError = ref('')
const showSeqSuggestions = ref(false)
const seqActiveIndex = ref(-1)
let seqSuggestTimer = null
let seqBlurTimer = null
let seqJustApplied = false
const viewJobId = ref('')
const openResultError = ref('')
const openResultBusy = ref(false)
const formTab = ref('new')  // 'new' | 'open'

// Custom PDB (optional): file upload and/or PDB ID fetch (mutually exclusive; UI tabs)
const pdbStructureTab = ref('file') // 'file' | 'rcsb'
const pdbFileInput = ref(null)
const pdbFile = ref(null)
/** Set after successful /api/detect-pdb-chains via pdbCode (normalized ID). */
const rcsbLoadedCode = ref('')
const pdbRcsbInput = ref('')
const hasPdbStructureSource = computed(() => pdbFile.value != null || !!rcsbLoadedCode.value)
const useCustomPdb = computed(() => hasPdbStructureSource.value)
const canLoadFromRcsb = computed(() => PDB_ID_PATTERN.test(normalizePdbId(pdbRcsbInput.value)))
const pdbChain = ref('')
const availableChains   = ref([])       // Available chains detected from uploaded PDB
const chainRanges       = ref({})       // { chainId: { firstResidue, lastResidue } } from detect-pdb-chains
const detectingChains   = ref(false)    // Loading state for chain detection
/** API note when chains are filtered by UniProt + local Diamond DB (or filter skipped). */
const chainFilterNote = ref('')
// UniProt suggestions from local DB
const uniprotSuggestions   = ref([])    // [{ uniprot_id, identity, aligned_length, evalue, query_aligned, subject_aligned }]
const suggestingUniprots   = ref(false)
const suggestError         = ref('')
const querySequence        = ref('')
const compareTarget        = ref(null)  // suggestion object open in compare modal
/** Expanded vs one-line “Show SeqMSA suggestions”. */
const seqmsaSuggestionsExpanded = ref(true)
/** Only list chips with identity strictly greater than this percent (“more than 90%”). */
const SEQMSA_SUGGEST_MIN_PCT = 90
const filteredUniprotSuggestions = computed(() =>
  uniprotSuggestions.value.filter((s) => Number(s.identity) > SEQMSA_SUGGEST_MIN_PCT)
)
// Dynamic bounds
const boundsMax   = ref(null)
const rangeStart  = ref(null)
const rangeEnd    = ref(null)
const showDiamondDialog = ref(false)

/** Long structure hint (shown in custom popover; avoids slow native title tooltips) */
const STRUCTURE_HINT_DETAIL =
  'If you provide a structure but leave UniProt empty we run Diamond BLAST to build the alignment before Rhapsody-2'

const structureHintHostRef = ref(null)
const structureHintOpen = ref(false)
/** Hover: wait before opening so casual mouse movement does not flash the popover */
const STRUCTURE_HINT_HOVER_DELAY_MS = 650
const STRUCTURE_HINT_CLOSE_DELAY_MS = 200
let structureHintLeaveTimer = null
let structureHintEnterTimer = null

function structureHintCanHover() {
  if (typeof window === 'undefined') return false
  return window.matchMedia('(hover: hover) and (pointer: fine)').matches
}

function onStructureHintPointerEnter() {
  if (!structureHintCanHover()) return
  if (structureHintLeaveTimer) {
    clearTimeout(structureHintLeaveTimer)
    structureHintLeaveTimer = null
  }
  if (structureHintEnterTimer) clearTimeout(structureHintEnterTimer)
  structureHintEnterTimer = setTimeout(() => {
    structureHintEnterTimer = null
    structureHintOpen.value = true
  }, STRUCTURE_HINT_HOVER_DELAY_MS)
}

function onStructureHintPointerLeave() {
  if (!structureHintCanHover()) return
  if (structureHintEnterTimer) {
    clearTimeout(structureHintEnterTimer)
    structureHintEnterTimer = null
  }
  structureHintLeaveTimer = setTimeout(() => {
    structureHintOpen.value = false
    structureHintLeaveTimer = null
  }, STRUCTURE_HINT_CLOSE_DELAY_MS)
}

function onStructureHintClick(e) {
  if (structureHintCanHover()) {
    // Keyboard / assistive click has detail 0; mouse still uses delayed hover only
    if (e.detail === 0) {
      structureHintOpen.value = !structureHintOpen.value
      e.stopPropagation()
    }
    return
  }
  structureHintOpen.value = !structureHintOpen.value
  e.stopPropagation()
}

function onStructureHintDocPointerDown(ev) {
  if (!structureHintOpen.value || !structureHintHostRef.value) return
  if (structureHintHostRef.value.contains(ev.target)) return
  structureHintOpen.value = false
}

async function fetchBoundsForSeq() {
  boundsMax.value = null
  if (!isValidSeq.value) return
  try {
    const id = normalizeUniprot(seq.value)
    const resp = await fetch(`/api/uniprot/${id}/fragments/bounds`)
    if (!resp.ok) throw new Error('Failed to fetch bounds')
    const data = await resp.json()
    boundsMax.value = Number(data.max) || null
  } catch (e) {
    boundsMax.value = null
  }
}

onMounted(() => {
  const o = route.query.openResult
  if (o === '1' || o === 'true') formTab.value = 'open'
  if (seq.value) fetchBoundsForSeq()
  document.addEventListener('pointerdown', onStructureHintDocPointerDown, true)
})

onBeforeUnmount(() => {
  if (seqSuggestTimer) clearTimeout(seqSuggestTimer)
  if (seqBlurTimer) clearTimeout(seqBlurTimer)
  if (structureHintLeaveTimer) clearTimeout(structureHintLeaveTimer)
  if (structureHintEnterTimer) clearTimeout(structureHintEnterTimer)
  if (queueLimitToastTimer) clearTimeout(queueLimitToastTimer)
  document.removeEventListener('pointerdown', onStructureHintDocPointerDown, true)
})

watchEffect(() => {
  // whenever seq changes to a valid uniprot, refresh bounds
  if (seq.value && isValidSeq.value) {
    fetchBoundsForSeq()
  }
})

watch(seq, (newSeq) => {
  const normalized = normalizeUniprot(newSeq || '')
  if (normalized !== newSeq) {
    seq.value = normalized
    return
  }
  scheduleSeqSuggestFetch()
})

watch(pdbChain, (newChain) => {
  if (useCustomPdb.value && newChain && chainRanges.value[newChain]) {
    applyRangeForChain(newChain)
  }
  if (useCustomPdb.value && newChain) {
    suggestUniprots()
  }
})

function uniprotForChainFilter() {
  const u = normalizeUniprot(seq.value || '')
  return u && isValidUniprot(u) ? u : ''
}

watch(
  () => uniprotForChainFilter(),
  async (newU, oldU) => {
    if (!useCustomPdb.value) return
    if (!hasPdbStructureSource.value || detectingChains.value) return
    if (newU === oldU) return
    try {
      if (pdbFile.value) {
        await detectChainsFromPdb(pdbFile.value)
      } else if (rcsbLoadedCode.value) {
        const code = normalizePdbId(pdbRcsbInput.value)
        if (code === rcsbLoadedCode.value) {
          await loadPdbFromRcsb()
        }
      }
    } catch {
      /* errors handled inside loaders */
    }
  },
)

// Form state
const isSubmitting = ref(false)
const submitError = ref('')
const queueLimitToast = ref('')
let queueLimitToastTimer = null

function showQueueLimitToast(message) {
  queueLimitToast.value = message
  if (queueLimitToastTimer) clearTimeout(queueLimitToastTimer)
  queueLimitToastTimer = setTimeout(() => {
    queueLimitToast.value = ''
    queueLimitToastTimer = null
  }, 4500)
}


// Helpers
const pdbFileName = computed(() => (pdbFile.value ? pdbFile.value.name : ''))

/** Switch structure source tab; clears the other source and chain state. */
function selectPdbStructureTab(tab) {
  if (pdbStructureTab.value === tab) return
  if (tab === 'file') {
    rcsbLoadedCode.value = ''
    pdbRcsbInput.value = ''
  } else {
    pdbFile.value = null
    if (pdbFileInput.value) pdbFileInput.value.value = ''
  }
  pdbChain.value = ''
  availableChains.value = []
  chainRanges.value = {}
  chainFilterNote.value = ''
  uniprotSuggestions.value = []
  suggestError.value = ''
  seqmsaSuggestionsExpanded.value = true
  pdbStructureTab.value = tab
}

// Validation
const isValidSeq    = computed(() => isValidUniprot(seq.value))
const isValidChain = computed(() => {
  if (!useCustomPdb.value) return true
  return pdbChain.value !== '' && availableChains.value.includes(pdbChain.value)
})

// Submit enabled? (Custom PDB + no UniProt → Diamond BLAST; UniProt optional in that case)
const canSubmit = computed(() => {
  if (isSubmitting.value) return false
  const diamondMode = useCustomPdb.value && (!seq.value || !seq.value.trim())
  if (!diamondMode && !isValidSeq.value) return false
  if (useCustomPdb.value) {
    if (!hasPdbStructureSource.value || !pdbChain.value || availableChains.value.length === 0) return false
    if (!diamondMode) {
      const s = Number(rangeStart.value)
      const e = Number(rangeEnd.value)
      if (!Number.isFinite(s) || !Number.isFinite(e)) return false
      if (e < s) return false
      if (boundsMax.value && (s < 1 || e > boundsMax.value)) return false
      const len = e - s + 1
      if (len < 5 || len > 1400) return false
    }
  }
  return true
})

async function onPdbFileChange(e) {
  const f = e.target.files?.[0]
  pdbStructureTab.value = 'file'
  pdbFile.value = f || null
  pdbChain.value = ''
  rcsbLoadedCode.value = ''
  pdbRcsbInput.value = ''
  availableChains.value = []
  chainRanges.value = {}
  chainFilterNote.value = ''
  uniprotSuggestions.value = []
  suggestError.value = ''
  seqmsaSuggestionsExpanded.value = true

  if (f) {
    console.log('PDB file selected:', f.name)
    await detectChainsFromPdb(f)
  }
}

function applyRangeForChain(chainId) {
  const ranges = chainRanges.value[chainId]
  if (!ranges || ranges.firstResidue == null || ranges.lastResidue == null) return
  rangeStart.value = ranges.firstResidue
  rangeEnd.value = ranges.lastResidue
  if (boundsMax.value == null) boundsMax.value = ranges.lastResidue
}

async function detectChainsFromPdb(file) {
  detectingChains.value = true
  chainRanges.value = {}
  try {
    const formData = new FormData()
    formData.append('pdbFile', file)
    const uf = uniprotForChainFilter()
    if (uf) {
      formData.append('uniprotId', uf)
    }

    const response = await fetch((import.meta.env.VITE_API_BASE || '') + '/api/detect-pdb-chains', {
      method: 'POST',
      body: formData
    })

    if (!response.ok) {
      const err = await response.json().catch(() => ({}))
      throw new Error(extractErrorMessage(err, response))
    }

    const data = await response.json()
    availableChains.value = data.chains || []
    chainRanges.value = data.ranges || {}
    chainFilterNote.value = (data.alignment_note || '').toString()

    if (availableChains.value.length > 0) {
      pdbChain.value = availableChains.value[0]
      applyRangeForChain(pdbChain.value)
    } else {
      pdbChain.value = ''
    }

    console.log('Detected chains:', availableChains.value, 'ranges:', chainRanges.value)
  } catch (error) {
    console.error('Error detecting chains:', error)
    availableChains.value = []
    chainRanges.value = {}
    chainFilterNote.value = ''
    submitError.value = toErrorMessage(error)
  } finally {
    detectingChains.value = false
  }
}

async function loadPdbFromRcsb() {
  if (!canLoadFromRcsb.value) return
  const code = normalizePdbId(pdbRcsbInput.value)
  submitError.value = ''
  detectingChains.value = true
  pdbChain.value = ''
  availableChains.value = []
  chainRanges.value = {}
  chainFilterNote.value = ''
  uniprotSuggestions.value = []
  suggestError.value = ''
  seqmsaSuggestionsExpanded.value = true
  try {
    const formData = new FormData()
    formData.append('pdbCode', code)
    const uf = uniprotForChainFilter()
    if (uf) {
      formData.append('uniprotId', uf)
    }
    const response = await fetch((import.meta.env.VITE_API_BASE || '') + '/api/detect-pdb-chains', {
      method: 'POST',
      body: formData,
    })
    if (!response.ok) {
      const err = await response.json().catch(() => ({}))
      throw new Error(extractErrorMessage(err, response))
    }
    const data = await response.json()
    availableChains.value = data.chains || []
    chainRanges.value = data.ranges || {}
    chainFilterNote.value = (data.alignment_note || '').toString()
    rcsbLoadedCode.value = code
    pdbStructureTab.value = 'rcsb'
    pdbFile.value = null
    if (pdbFileInput.value) pdbFileInput.value.value = ''
    if (availableChains.value.length > 0) {
      pdbChain.value = availableChains.value[0]
      applyRangeForChain(pdbChain.value)
    } else {
      pdbChain.value = ''
    }
  } catch (error) {
    console.error('PDB ID fetch failed:', error)
    rcsbLoadedCode.value = ''
    chainFilterNote.value = ''
    submitError.value = toErrorMessage(error)
  } finally {
    detectingChains.value = false
  }
}

async function suggestUniprots() {
  if (!pdbChain.value || (!pdbFile.value && !rcsbLoadedCode.value)) return
  uniprotSuggestions.value = []
  suggestError.value = ''
  suggestingUniprots.value = true
  try {
    const formData = new FormData()
    if (rcsbLoadedCode.value) {
      formData.append('pdbCode', rcsbLoadedCode.value)
    } else {
      formData.append('pdbFile', pdbFile.value)
    }
    formData.append('chain', pdbChain.value)
    const response = await fetch((import.meta.env.VITE_API_BASE || '') + '/api/suggest-uniprot', {
      method: 'POST',
      body: formData,
    })
    if (!response.ok) {
      const err = await response.json().catch(() => ({}))
      suggestError.value = err.detail || 'Suggestion search failed.'
      return
    }
    const data = await response.json()
    uniprotSuggestions.value = data.suggestions || []
    querySequence.value = data.query_sequence || ''
    if (uniprotSuggestions.value.length === 0) {
      suggestError.value = 'No similar UniProts found in existing results. You can still run Diamond.'
    } else {
      suggestError.value = ''
    }
  } catch (e) {
    suggestError.value = 'Could not reach the server for suggestions.'
  } finally {
    suggestingUniprots.value = false
  }
}

function clearPdbUpload() {
  pdbFile.value = null
  rcsbLoadedCode.value = ''
  pdbRcsbInput.value = ''
  pdbChain.value = ''
  availableChains.value = []
  chainRanges.value = {}
  chainFilterNote.value = ''
  uniprotSuggestions.value = []
  suggestError.value = ''
  seqmsaSuggestionsExpanded.value = true
  if (pdbFileInput.value) pdbFileInput.value.value = ''
}

watch(pdbRcsbInput, () => {
  if (!rcsbLoadedCode.value) return
  if (normalizePdbId(pdbRcsbInput.value) !== rcsbLoadedCode.value) {
    rcsbLoadedCode.value = ''
    pdbChain.value = ''
    availableChains.value = []
    chainRanges.value = {}
    chainFilterNote.value = ''
    uniprotSuggestions.value = []
    suggestError.value = ''
    seqmsaSuggestionsExpanded.value = true
  }
})

function openCompare(s) {
  compareTarget.value = s
}

function applySuggestedUniprot(uniprotId) {
  // Keep the uploaded PDB in place — just pair it with the selected UniProt MSA
  // Use seqJustApplied to suppress the autocomplete dropdown that watch(seq) would trigger
  seqJustApplied = true
  seq.value = uniprotId
  hideSeqSuggestions()
  nextTick(() => { seqJustApplied = false })
}

function identityClass(pident) {
  if (pident >= 90) return 'badge-high'
  if (pident >= 50) return 'badge-mid'
  return 'badge-low'
}

/**
 * Validates file before submission
 */
function validatePdbFile(file) {
  if (!file) {
    throw new Error('No PDB file selected')
  }
  
  // Check file size (max 10MB)
  const maxSize = 10 * 1024 * 1024 // 10MB
  if (file.size > maxSize) {
    throw new Error('PDB file is too large. Maximum size is 10MB.')
  }
  
  // Check file extension
  const validExtensions = ['.pdb', '.ent', '.cif', '.mmcif']
  const lastDotIndex = file.name.lastIndexOf('.')
  
  if (lastDotIndex === -1) {
    throw new Error('File must have an extension. Please upload a PDB, ENT, CIF, or mmCIF file.')
  }
  
  const fileExtension = file.name.toLowerCase().substring(lastDotIndex).trim()
  console.log('File name:', file.name, 'Extension:', fileExtension) // Debug log
  
  if (!validExtensions.includes(fileExtension)) {
    throw new Error(`Invalid file type "${fileExtension}". Please upload a PDB, ENT, CIF, or mmCIF file.`)
  }
  
  return true
}

/**
 * Submits job to the legacy demo endpoint (for PDB codes)
 */
async function submitLegacyJob(formData) {
  apiCall('POST', '/api/run', { formData: Object.fromEntries(formData) })
  
  const startTime = Date.now()
  const response = await fetch((import.meta.env.VITE_API_BASE || '') + '/api/run', {
    method: 'POST',
    body: formData
  })
  const responseTime = Date.now() - startTime
  
  if (!response.ok) {
    const errorData = await response.json().catch(() => ({}))
    apiResponse('POST', '/api/run', response.status, responseTime, { error: errorData })
    throw new Error(extractErrorMessage(errorData, response))
  }
  
  const data = await response.json()
  apiResponse('POST', '/api/run', response.status, responseTime, { jobId: data.job_id })
  
  // Navigate to results page for legacy jobs
  userAction('navigate_to_results', { jobId: data.job_id, type: 'legacy' })
  router.push({ 
    name: 'Results', 
    query: { 
      job: data.job_id, 
      seq: normalizeUniprot(seq.value),
      type: 'legacy'
    } 
  })
  
  return data
}

function onSeqInput() {
  seq.value = normalizeUniprot(seq.value || '')
  scheduleSeqSuggestFetch()
}

function onSeqFocus() {
  if (seqBlurTimer) clearTimeout(seqBlurTimer)
  if (seq.value.trim().length >= 2) {
    showSeqSuggestions.value = true
    scheduleSeqSuggestFetch()
  }
}

function onSeqBlur() {
  seqBlurTimer = setTimeout(() => {
    hideSeqSuggestions()
  }, 120)
}

function hideSeqSuggestions() {
  showSeqSuggestions.value = false
  seqActiveIndex.value = -1
  seqSuggestError.value = ''
}

function onSeqArrowDown() {
  if (!showSeqSuggestions.value) showSeqSuggestions.value = true
  if (!seqSuggestions.value.length) return
  seqActiveIndex.value = Math.min(seqActiveIndex.value + 1, seqSuggestions.value.length - 1)
}

function onSeqArrowUp() {
  if (!seqSuggestions.value.length) return
  seqActiveIndex.value = Math.max(seqActiveIndex.value - 1, 0)
}

function onSeqEnter(event) {
  if (!showSeqSuggestions.value || seqActiveIndex.value < 0 || seqActiveIndex.value >= seqSuggestions.value.length) {
    return
  }
  event.preventDefault()
  applySeqSuggestion(seqSuggestions.value[seqActiveIndex.value])
}

function applySeqSuggestion(uniprotId) {
  seqJustApplied = true
  seq.value = normalizeUniprot(uniprotId)
  if (seqSuggestTimer) { clearTimeout(seqSuggestTimer); seqSuggestTimer = null }
  hideSeqSuggestions()
  fetchBoundsForSeq()
  nextTick(() => { seqJustApplied = false })
}

function scheduleSeqSuggestFetch() {
  if (seqJustApplied) return
  if (seqSuggestTimer) clearTimeout(seqSuggestTimer)
  seqSuggestTimer = setTimeout(fetchSeqSuggestions, 120)
}

async function fetchSeqSuggestions() {
  const q = normalizeUniprot(seq.value || '')
  if (q.length < 2) {
    seqSuggestions.value = []
    seqActiveIndex.value = -1
    seqSuggestError.value = ''
    showSeqSuggestions.value = false
    return
  }
  seqSuggestLoading.value = true
  seqSuggestError.value = ''
  showSeqSuggestions.value = true
  try {
    const url = (import.meta.env.VITE_API_BASE || '') + `/api/uniprot/suggest?q=${encodeURIComponent(q)}&limit=8`
    const resp = await fetch(url)
    if (!resp.ok) {
      if (resp.status === 404) {
        throw new Error('Suggestion endpoint unavailable')
      }
      throw new Error(`Failed to fetch suggestions: ${resp.status}`)
    }
    const data = await resp.json()
    seqSuggestions.value = Array.isArray(data.suggestions) ? data.suggestions : []
    seqActiveIndex.value = seqSuggestions.value.length ? 0 : -1
  } catch (err) {
    seqSuggestions.value = []
    seqActiveIndex.value = -1
    seqSuggestError.value = 'Suggestion service unavailable. Restart backend to load /api/uniprot/suggest.'
    console.warn('UniProt suggest failed:', err)
  } finally {
    seqSuggestLoading.value = false
  }
}

async function ensureUniprotHasFragments(uniprotId) {
  const id = normalizeUniprot(uniprotId || '')
  if (!id) {
    throw new Error('Please enter a valid UniProt ID')
  }

  const response = await fetch((import.meta.env.VITE_API_BASE || '') + `/api/uniprot/${id}/fragments/list`)
  if (response.ok) return true

  if (response.status === 404) {
    throw new Error(
      `No precomputed results found for ${id}. Try another UniProt ID or use a custom PDB (Diamond mode).`
    )
  }

  const errorData = await response.json().catch(() => ({}))
  throw new Error(extractErrorMessage(errorData, response))
}

/**
 * Submits custom PDB file to the new processing endpoint
 */
async function submitCustomPdbJob(formData) {
  const response = await fetch((import.meta.env.VITE_API_BASE || '') + '/api/upload-custom-pdb', {
    method: 'POST',
    body: formData
  })

  if (!response.ok) {
    const errorData = await response.json().catch(() => ({}))
    const err = new Error(extractErrorMessage(errorData, response))
    err.status = response.status
    throw err
  }

  const data = await response.json()
  const jobIdRaw = data?.job_id ?? data?.jobId
  if (jobIdRaw == null || String(jobIdRaw).trim() === '') {
    throw new Error(
      'Server started the job but did not return job_id in the response. Check the API / network tab.'
    )
  }
  const jobIdStr = String(jobIdRaw).trim()

  const pdbBaseName = rcsbLoadedCode.value
    || (pdbFile.value ? pdbFile.value.name.replace(/\.pdb$/i, '') : '')

  const seqQ = normalizeUniprot(seq.value || '')
  const uni = data.uniprot_id != null && String(data.uniprot_id).trim() !== '' ? String(data.uniprot_id).trim() : ''
  const chainQ = (pdbChain.value || '').trim()

  const query = {
    job: jobIdStr,
    type: 'custom',
  }
  if (seqQ) query.seq = seqQ
  if (uni) query.uniprotId = uni
  if (pdbBaseName) query.pdbName = pdbBaseName
  if (chainQ) query.chain = chainQ

  try {
    await router.push({ path: '/processing', query })
  } catch (err) {
    if (!isNavigationFailure(err)) throw err
    submitError.value =
      'Could not open the processing page (navigation was blocked). Your job may have started — use Open Result with Job ID: ' +
      jobIdStr
  }

  return data
}

/**
 * Resolve custom job UUID: exact match, or first block with 7 hex digits (missing leading nibble).
 */
async function resolveCustomJobId(raw) {
  const id = raw.trim().toLowerCase()
  if (CUSTOM_JOB_UUID_RE.test(id)) {
    const r = await fetch(apiUrl(`/api/custom-jobs/${id}`))
    return r.ok ? id : { error: 'not_found' }
  }
  const m = id.match(CUSTOM_JOB_UUID_7_FIRST_RE)
  if (m) {
    const [, a, b, c, d, e] = m
    for (const h of '0123456789abcdef') {
      const candidate = `${h}${a}-${b}-${c}-${d}-${e}`
      const r = await fetch(apiUrl(`/api/custom-jobs/${candidate}`))
      if (r.ok) return candidate
    }
    return { error: 'not_found_7' }
  }
  return { error: 'invalid' }
}

/**
 * Open result page for a given job ID (custom PDB jobs)
 */
async function goToResult() {
  openResultError.value = ''
  const raw = viewJobId.value?.trim()
  if (!raw) return
  openResultBusy.value = true
  try {
    const res = await resolveCustomJobId(raw)
    if (typeof res === 'string') {
      viewJobId.value = res
      router.push({
        name: 'Results',
        query: { job: res, seq: '', type: 'custom' },
      })
      return
    }
    if (res.error === 'not_found' || res.error === 'not_found_7') {
      router.push({ name: 'JobNotFound', query: { job: raw } })
      return
    } else {
      openResultError.value =
        'That does not look like a full Job ID. Use 8-4-4-4-12 hex digits with dashes (36 characters total).'
    }
  } finally {
    openResultBusy.value = false
  }
}

/**
 * After user confirms Diamond BLAST dialog: submit custom PDB without UniProt ID
 */
async function confirmDiamondAndSubmit() {
  showDiamondDialog.value = false
  if (!pdbFile.value && !rcsbLoadedCode.value) return
  submitError.value = ''
  isSubmitting.value = true
  try {
    const formData = new FormData()
    formData.append('seq', '')
    formData.append('uniprotId', '')
    if (rcsbLoadedCode.value) {
      formData.append('pdbCode', rcsbLoadedCode.value)
    } else {
      validatePdbFile(pdbFile.value)
      formData.append('pdbFile', pdbFile.value)
    }
    if (Number.isFinite(Number(rangeStart.value)) && Number.isFinite(Number(rangeEnd.value))) {
      formData.append('start', String(rangeStart.value))
      formData.append('end', String(rangeEnd.value))
    }
    if (pdbChain.value) {
      formData.append('chain', pdbChain.value)
    }
    await submitCustomPdbJob(formData)
  } catch (error) {
    console.error('Diamond BLAST submission error:', error)
    submitError.value = toErrorMessage(error)
  } finally {
    isSubmitting.value = false
  }
}

function handleFormSubmit(event) {
  event.preventDefault()
  event.stopPropagation()
  onSubmit()
  return false
}

/**
 * Main form submission handler with comprehensive error handling
 */
async function onSubmit() {
  // Prevent double submission
  if (!canSubmit.value || isSubmitting.value) {
    logger.warn('Form submission blocked - already submitting or invalid state', {
      canSubmit: canSubmit.value,
      isSubmitting: isSubmitting.value
    })
    return
  }
  
  // Log form submission start
  formSubmission('MutagenForm', {
    seq: seq.value,
    useCustomPdb: useCustomPdb.value,
    pdbChain: pdbChain.value,
    hasPdbFile: !!pdbFile.value,
    pdbRcsb: !!rcsbLoadedCode.value,
  })
  
  // Clear previous errors
  submitError.value = ''
  isSubmitting.value = true
  
  try {
    const diamondMode = useCustomPdb.value && (!seq.value || !seq.value.trim())
    if (!diamondMode && !isValidSeq.value) {
      throw new Error('Please enter a valid UniProt ID')
    }

    const formData = new FormData()
    formData.append('seq', normalizeUniprot(seq.value || ''))

    if (useCustomPdb.value) {
      if (!pdbFile.value && !rcsbLoadedCode.value) {
        throw new Error('Please upload a PDB file or fetch a structure by PDB ID')
      }
      const noUniprot = !seq.value || !seq.value.trim()
      if (noUniprot) {
        showDiamondDialog.value = true
        isSubmitting.value = false
        return
      }
      if (rcsbLoadedCode.value) {
        formData.append('pdbCode', rcsbLoadedCode.value)
      } else {
        validatePdbFile(pdbFile.value)
        formData.append('pdbFile', pdbFile.value)
      }
      formData.append('uniprotId', normalizeUniprot(seq.value || ''))
      if (Number.isFinite(Number(rangeStart.value)) && Number.isFinite(Number(rangeEnd.value))) {
        formData.append('start', String(rangeStart.value))
        formData.append('end', String(rangeEnd.value))
      }
      if (pdbChain.value) {
        formData.append('chain', pdbChain.value)
      }
      console.log(
        rcsbLoadedCode.value
          ? `Submitting PDB ${rcsbLoadedCode.value} for UniProt: ${seq.value}`
          : `Submitting custom PDB file: ${pdbFile.value.name} for UniProt: ${seq.value}`
      )
      await submitCustomPdbJob(formData)
    } else {
      // Default mode - use legacy endpoint
      console.log(`Submitting default analysis for UniProt: ${seq.value}`)
      // Guard against unknown IDs so we don't navigate to an empty results page.
      await ensureUniprotHasFragments(seq.value)
      
      // Submit to legacy endpoint
      await submitLegacyJob(formData)
    }
    
  } catch (error) {
    console.error('Form submission error:', error)
    
    // Set user-friendly error message
    submitError.value = toErrorMessage(error)
    
    // Don't navigate on error - let user fix and retry
    
  } finally {
    isSubmitting.value = false
  }
}

/** FastAPI/Pydantic 422 detail[] → readable text (avoids bare "Field required"). */
function formatValidationDetailArray(detail) {
  if (!Array.isArray(detail) || detail.length === 0) return null
  const skipLoc = new Set(['body', 'query', 'path', 'header', 'cookie'])
  const parts = []
  for (const err of detail) {
    if (typeof err === 'string' && err.trim()) {
      parts.push(err.trim())
      continue
    }
    if (!err || typeof err !== 'object') continue
    const msg = (err.msg || '').trim()
    const loc = Array.isArray(err.loc)
      ? err.loc.filter((x) => typeof x === 'string' && !skipLoc.has(x)).join('.')
      : ''
    if (msg === 'Field required' && loc) {
      parts.push(`Missing required field: ${loc}`)
    } else if (loc && msg) {
      parts.push(`${loc}: ${msg}`)
    } else if (msg) {
      parts.push(msg)
    }
  }
  if (!parts.length) return null
  const text = parts.join('; ')
  if (parts.some((p) => /email/i.test(p))) {
    return `${text} Restart the API server if you still see this an older process may require email.`
  }
  return text
}

function extractErrorMessage(errorData, response) {
  const fallback = `Server error: ${response.status} ${response.statusText}`
  if (!errorData) return fallback

  const detail = errorData.detail
  if (typeof detail === 'string' && detail.trim()) return detail

  if (Array.isArray(detail) && detail.length > 0) {
    const formatted = formatValidationDetailArray(detail)
    if (formatted) return formatted
    const first = detail[0]
    if (typeof first === 'string' && first.trim()) return first
    if (first && typeof first === 'object' && typeof first.msg === 'string' && first.msg.trim()) {
      return first.msg
    }
  }

  if (detail && typeof detail === 'object') {
    if (typeof detail.msg === 'string' && detail.msg.trim()) return detail.msg
    if (typeof detail.message === 'string' && detail.message.trim()) return detail.message
    return JSON.stringify(detail)
  }

  if (typeof errorData.message === 'string' && errorData.message.trim()) return errorData.message
  return fallback
}

function toErrorMessage(error) {
  if (!error) return 'An unexpected error occurred. Please try again.'
  const msg = typeof error === 'string' ? error : (error.message || '')
  const status = typeof error === 'object' && error !== null ? error.status : null
  if (status === 429 && msg.trim()) {
    showQueueLimitToast(msg)
    // Queue-limit message is already shown as a fixed-position toast; suppress the
    // inline copy so the form does not grow taller and push the header off-screen.
    return ''
  }
  if (msg.trim()) return msg
  try { return JSON.stringify(error) } catch { return 'An unexpected error occurred. Please try again.' }
}
</script>

<style scoped>

/* Header bubble on background */
.header-bubble {
  position: fixed;
  top: 2vh;
  left: 50%;
  transform: translateX(-50%);
  width: calc(100% - 40px);
  max-width: clamp(960px, 88vw, 1800px);
  border-radius: 25px;
  z-index: 1000;
  padding: 1.5rem 2rem;
  display: flex;
  justify-content: space-between;
  align-items: center;
  background: url('../assets/trial_bg.png');
  background-size: cover;
  background-position: center;
  background-repeat: no-repeat;
  box-shadow: 0 18px 40px rgba(0,0,0,0.25);
  border: 1px solid rgba(255,255,255,0.14);
  position: relative;
  overflow: hidden;
  transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
}

.header-bubble:hover {
  transform: translateX(-50%) translateY(-2px);
  box-shadow: 
    0 24px 50px rgba(0,0,0,0.3),
    0 8px 20px rgba(0,0,0,0.15);
  border-color: rgba(255,255,255,0.2);
}


.header-bubble::after {
  content: '';
  position: absolute;
  inset: -1px;
  border-radius: 26px;
  pointer-events: none;
  background: linear-gradient(135deg, rgba(255,255,255,0.6), rgba(255,255,255,0) 30%, rgba(0,140,255,0.4) 70%, rgba(255,255,255,0.5));
  mask: linear-gradient(#000, #000) content-box, linear-gradient(#000, #000);
  -webkit-mask: linear-gradient(#000, #000) content-box, linear-gradient(#000, #000);
  -webkit-mask-composite: xor;
  mask-composite: exclude;
  padding: 1px;
  opacity: .8;
}

.logo {
  color: #2C2C2C;
  font-size: 1.8rem;
  font-weight: 600;
  margin: 0;
  letter-spacing: -0.02em;
  position: relative;
  z-index: 1;
  font-family: inherit;
  transition: all 0.2s ease;
}

.nav {
  display: flex;
  gap: 2rem;
  align-items: center;
  position: relative;
  z-index: 1;
}

.nav-link {
  color: #2C2C2C;
  text-decoration: none;
  font-size: 1rem;
  font-weight: 500;
  transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
  padding: 0.75rem 0;
  font-family: inherit;
  letter-spacing: 0.01em;
}

.nav-link:hover {
  transform: translateY(-4px);
}

/* Footer links */
.footer-links {
  position: fixed;
  bottom: 2vh;
  left: 50%;
  transform: translateX(-50%);
  display: flex;
  gap: 2rem;
  align-items: center;
  z-index: 1000;
}

.footer-link {
  color: #1e293b;
  text-decoration: none;
  font-size: 0.9rem;
  font-weight: 400;
  opacity: 0.8;
  transition: opacity 0.2s ease, color 0.2s ease;
}

.footer-link:hover {
  opacity: 1;
  color: #64b5f6;
}

/* Adjust main content - with header */
.center-wrap {
  margin-top: 26px; /* Space for header bubble */
}
.video-bg { 
  width: 100%; 
  height: 400px; 
  background-color: #ffffff; 
  border-radius: 20px; 
  box-shadow: none;
  border: 1px solid rgba(255,255,255,0.2);
  overflow: hidden;
}
.bg-image, .bg-video { width: 100%; height: 100%; object-fit: cover; background-color: #F0EAD6; }
@media (prefers-reduced-motion: reduce) { .bg-image, .bg-video { display: none; } }

/* Form-specific container styling */

/* Main layout container */
.main-layout {
  height: 100vh;
  display: flex;
  flex-direction: column;
  position: relative;
  overscroll-behavior: none;
  overscroll-behavior-y: none;
  background:
    radial-gradient(ellipse 55% 45% at 12% 55%, rgba(147, 197, 253, 0.50) 0%, transparent 65%),
    radial-gradient(ellipse 45% 55% at 88% 35%, rgba(196, 181, 253, 0.45) 0%, transparent 60%),
    radial-gradient(ellipse 60% 40% at 50% 90%, rgba(167, 243, 208, 0.30) 0%, transparent 60%),
    radial-gradient(ellipse 40% 35% at 75% 75%, rgba(251, 207, 232, 0.30) 0%, transparent 55%),
    radial-gradient(ellipse 35% 30% at 30% 15%, rgba(186, 230, 253, 0.35) 0%, transparent 55%),
    radial-gradient(ellipse 50% 50% at 60% 40%, rgba(221, 214, 254, 0.20) 0%, transparent 70%),
    #FBFAF2;
  background-attachment: fixed;
}

.main-layout::before {
  content: '';
  position: absolute;
  inset: 0;
  z-index: 0;
  pointer-events: none;
  background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='300' height='300'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='0.72' numOctaves='4' stitchTiles='stitch'/%3E%3CfeColorMatrix type='saturate' values='0'/%3E%3C/filter%3E%3Crect width='300' height='300' filter='url(%23n)'/%3E%3C/svg%3E");
  background-repeat: repeat;
  background-size: 200px 200px;
  opacity: 0.038;
}

/* Header section */
.header-section {
  position: fixed;
  top: 0;
  left: 0;
  right: 0;
  z-index: 1000;
}

/* Main content area */
.content-section {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 120px 2rem 80px;
  position: relative;
  z-index: 1;
  gap: 0;
  min-height: calc(100vh - 160px);
  /* If inline content (errors, suggestions) grows taller than the viewport,
     allow the page to scroll instead of pushing the fixed header off-screen. */
  overflow-y: auto;
  overflow: hidden;
}

.blurb-center-row {
  width: 100%;
  display: flex;
  justify-content: center;
  align-items: center;
  margin-top: 2.0rem;
  margin-bottom: 0.75rem;
  /* Reserve enough height for the full blurb at any wrap — 4 lines max */
}

.content-row {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: clamp(3rem, 6vw, 12rem);
}

/* Form container */
.form-container {
  flex: 0 0 auto;
  width: clamp(420px, 32vw, 820px);
  display: flex;
  flex-direction: column;
  color: #1e293b;
}

.rhapsody-blurb {
  font-size: clamp(0.85rem, 1vw, 1.05rem);
  color: #64748b;
  line-height: 1.6;
  text-align: center;
  margin: 0 auto;
  max-width: clamp(600px, 60vw, 1100px);
  white-space: normal;
  word-break: break-word;
  animation: blurb-fade-in 0.9s ease both;
}

.blurb-keyword {
  color: #2563eb;
  font-weight: 600;
}

@keyframes blurb-fade-in {
  from { opacity: 0; transform: translateY(6px); }
  to   { opacity: 1; transform: translateY(0);   }
}

@keyframes blink {
  50% { opacity: 0; }
}

/* Video container */
.video-container {
  flex: 0 0 auto;
  width: clamp(320px, 28vw, 620px);
  display: flex;
  flex-direction: column;
  justify-content: center;
  align-items: center;
  gap: 0.75rem;
  margin-top: 2.5rem;
}

.video-caption {
  display: flex;
  align-items: flex-start;
  gap: 0.5rem;
  font-size: 0.8125rem;
  color: #64748b;
  text-align: left;
  line-height: 1.4;
  max-width: 100%;
}

.video-caption em {
  font-style: italic;
  flex: 1;
}

.caption-icon {
  flex-shrink: 0;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 0.675rem;
  height: 0.675rem;
  border-radius: 50%;
  border: 1px solid #64748b;
  font-size: 0.55rem;
  font-weight: 600;
  font-style: normal;
}

/* Footer section */
.footer-section {
  position: fixed;
  bottom: 0;
  left: 0;
  right: 0;
  z-index: 1000;
  background: linear-gradient(135deg, #1e3a8a 0%, #3b82f6 50%, #1e40af 100%);
}

/* Responsive breakpoints */
@media (max-width: 1100px) {
  .content-section {
    gap: 1.5rem;
    padding: 100px 1.5rem 2rem;
  }

  .form-container {
    width: clamp(380px, 44vw, 560px);
  }

  .video-container {
    width: clamp(260px, 32vw, 380px);
  }
}

@media (max-width: 768px) {
  .content-section {
    padding: 80px 1rem 1rem;
    gap: 1rem;
  }
  
  .form-container {
    width: min(400px, 50%);
  }
  
  .video-container {
    width: min(300px, 40%);
  }
  
  .video-bg {
    height: 250px;
  }
}

@media (max-width: 600px) {
  .content-section {
    flex-direction: column;
    align-items: center;
    gap: 1.5rem;
  }

  .content-row {
    flex-direction: column;
    gap: 1.5rem;
    padding-left: 0;
  }
  
  .form-container {
    width: 100%;
    max-width: 500px;
  }
  
  .video-container {
    width: 100%;
    max-width: 350px;
  }
}

.glass { 
  position: relative;
  background: rgba(251, 250, 242, 0.55);
  border-radius: 20px;
  padding: 18px 22px 20px;
  backdrop-filter: blur(20px) saturate(1.4);
  -webkit-backdrop-filter: blur(20px) saturate(1.4);
  box-shadow:
    0 8px 32px rgba(0, 0, 0, 0.08),
    0 2px 8px rgba(0, 0, 0, 0.04),
    inset 0 1px 0 rgba(255, 255, 255, 0.9);
  border: 1px solid rgba(255, 255, 255, 0.7);
  z-index: 10;
}

/* Enhanced Typography on dark bg */
h2 { 
  color: #1e293b; 
  margin: 0 0 0.5rem 0; 
  font-size: 1.35rem;
  font-weight: 600;
  letter-spacing: -0.01em;
  font-family: inherit;
  line-height: 1.3;
}

.form-tabs {
  display: inline-flex;
  gap: 0;
  margin-bottom: 1rem;
  padding: 3px;
  background: rgba(0,0,0,0.04);
  border-radius: 10px;
  width: fit-content;
}
.form-tab {
  padding: 0.45rem 1.1rem;
  font-size: 0.85rem;
  font-weight: 600;
  letter-spacing: 0.02em;
  color: #64748b;
  background: transparent;
  border: none;
  border-radius: 10px;
  cursor: pointer;
  transition: color 0.2s ease, background 0.2s ease, box-shadow 0.2s ease;
  -webkit-tap-highlight-color: transparent;
}
.form-tab:focus,
.form-tab:focus-visible {
  outline: none;
}
.form-tab:hover {
  color: #475569;
  background: rgba(255,255,255,0.6);
}
.form-tab.active {
  color: #0a5fcf;
  background: #fff;
  box-shadow: 0 2px 8px rgba(0,0,0,0.08), 0 1px 2px rgba(0,0,0,0.04);
}
.form-tab.active:hover {
  color: #0952b3;
}

.open-result-panel {
  padding: 0.1rem 0 0;
}
.open-result-desc {
  margin: 0 0 0.5rem 0;
  font-size: 0.825rem;
  color: #64748b;
  line-height: 1.4;
}
.open-result-panel .open-result-row {
  display: flex;
  gap: 0.5rem;
  align-items: center;
}
.open-result-panel .open-result-input {
  flex: 1;
  min-width: 0;
  padding: 0.55rem 0.75rem;
  border-radius: 10px;
  border: 1px solid rgba(0,0,0,0.12);
  font-size: 0.9rem;
  font-family: ui-monospace, 'SF Mono', monospace;
  background: rgba(255,255,255,0.9);
}
.open-result-panel .open-result-input::placeholder { color: #94a3b8; }
.open-result-panel .open-result-btn {
  padding: 0.55rem 1.1rem;
  border-radius: 10px;
  font-weight: 600;
  font-size: 0.875rem;
  background: linear-gradient(135deg, #3b82f6, #1d4ed8);
  color: #fff;
  border: none;
  cursor: pointer;
  white-space: nowrap;
}
.open-result-panel .open-result-btn:hover:not(:disabled) {
  filter: brightness(1.05);
}
.open-result-panel .open-result-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.open-result-error {
  margin: 0.5rem 0 0 0;
  font-size: 0.8rem;
  color: #b91c1c;
  line-height: 1.4;
}

label { 
  color: #1e293b; 
  font-weight: 500;
  font-family: inherit;
  letter-spacing: 0.01em;
}

.muted { 
  color: #64748b; 
  font-size: 0.8rem;
  font-weight: 400;
  font-family: inherit;
  margin-top: 0.2rem;
}

/* Glass buttons (submit and toggle) */

.toggle-btn {
  background: linear-gradient(135deg, #ffffff, #f8fafc);
  border: 2px solid #0a5fcf;
  color: #0a5fcf;
  padding: .55rem 1.2rem;
  border-radius: 12px;
  font-weight: 700;
  box-shadow: 
    6px 6px 0 #0b3f9b, 
    0 8px 24px rgba(0,0,0,0.25),
    inset 0 1px 0 rgba(255,255,255,0.8);
  transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
  letter-spacing: 0.01em;
  font-family: inherit;
  position: relative;
  overflow: hidden;
}

button[type="submit"] {
  background: rgba(255,255,255,0.9);
  border: 2px solid rgba(0,0,0,0.2);
  color: #1e293b;
  padding: .55rem 1.2rem;
  border-radius: 12px;
  font-weight: 700;
  margin-top: 1.35rem;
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
}

.toggle-btn:hover {
  background: rgba(255,255,255,0.9);
  color: #1e293b;
  transform: translateY(-1px);
  box-shadow: 
    0 12px 30px rgba(0,0,0,0.3), 
    0 0 16px rgba(30,136,229,0.4);
}

button[type="submit"]:hover:not(:disabled) {
  background: rgba(255,255,255,0.9);
  color: #1e293b;
  transform: translateY(-1px);
  box-shadow: 
    0 12px 30px rgba(0,0,0,0.3), 
    0 0 16px rgba(30,136,229,0.4);
}

.toggle-btn::after,
button[type="submit"]::after { content: none; }
label { margin-bottom: 0.6rem; display: flex; flex-direction: column; font-weight: 600; color: #1e293b; }
label.spaced-top { margin-top: 0.6rem; }
input { 
  padding: 0.5rem 0.85rem; 
  font-size: 0.95rem; 
  margin-top: 0.3rem; 
  border: 1px solid rgba(0, 0, 0, 0.1);
  border-radius: 12px; 
  background: rgba(255, 255, 255, 0.5);
  backdrop-filter: blur(8px);
  -webkit-backdrop-filter: blur(8px);
  color: #1e293b; 
  font-weight: 500;
  letter-spacing: 0.01em;
  line-height: 1.4;
  transition: all 0.25s cubic-bezier(0.4, 0, 0.2, 1);
  box-shadow: 
    inset 0 1px 0 rgba(255, 255, 255, 0.8),
    inset 0 -1px 0 rgba(0, 0, 0, 0.04),
    0 1px 4px rgba(0, 0, 0, 0.06);
}

input:focus {
  outline: none;
  border-color: rgba(59, 130, 246, 0.5);
  background: rgba(255, 255, 255, 0.72);
  box-shadow: 
    0 0 0 3px rgba(59, 130, 246, 0.12),
    inset 0 1px 0 rgba(255, 255, 255, 0.9),
    0 2px 8px rgba(59, 130, 246, 0.08);
  transform: translateY(-1px);
}
input[type="checkbox"], input[type="radio"] { margin: 0; padding: 0; }
input.invalid {
  border-color: #f87171;
}
.muted { color: #64748b; font-weight: 600; margin-top: .25rem; opacity: 0.98; }
.info { margin-left: .35rem; cursor: help; color: #147dd9; }
.error { color: #e53e3e; font-size: 0.9rem; margin: -0.4rem 0 0.8rem; }

.field-error {
  margin-top: 0.25rem;
  color: #dc2626;
  font-size: 0.8rem;
  line-height: 1.4;
}

.uniprot-autocomplete {
  position: relative;
  width: 100%;
}

.uniprot-autocomplete > input {
  width: 100%;
  box-sizing: border-box;
}

.seq-suggestions {
  position: absolute;
  top: calc(100% + 6px);
  left: 0;
  right: 0;
  z-index: 80;
  display: flex;
  flex-direction: column;
  gap: 4px;
  max-height: 220px;
  overflow-y: auto;
  padding: 8px;
  border-radius: 12px;
  border: 1px solid rgba(148, 163, 184, 0.35);
  background: rgba(255, 255, 255, 0.98);
  box-shadow: 0 16px 30px rgba(2, 6, 23, 0.12);
}

.seq-suggestion-item {
  border: none;
  border-radius: 8px;
  background: transparent;
  color: #1e293b;
  font-size: 0.9rem;
  text-align: left;
  padding: 0.45rem 0.6rem;
  cursor: pointer;
}

.seq-suggestion-item:hover,
.seq-suggestion-item.active {
  background: rgba(99, 102, 241, 0.12);
}

.seq-suggestion-empty {
  color: #64748b;
  font-size: 0.85rem;
  padding: 0.35rem 0.45rem;
}

.field-error code {
  background: rgba(239, 68, 68, 0.1);
  padding: 0.125rem 0.375rem;
  border-radius: 4px;
  font-family: 'SF Mono', 'Monaco', 'Inconsolata', 'Roboto Mono', monospace;
  font-size: 0.8125rem;
  color: #b91c1c;
  font-weight: 600;
}

@keyframes slideIn {
  from {
    opacity: 0;
    transform: translateY(-4px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}

.toggle-btn { 
  width: fit-content; 
  background: rgba(255,255,255,0.9); 
  border: 2px solid rgba(0,0,0,0.2); 
  color: #1e293b; 
  padding: .5rem .8rem; 
  border-radius: 12px; 
  font-weight: 600; 
  margin: .25rem 0 1rem; 
  cursor: pointer; 
  box-shadow: 
    0 8px 24px rgba(0,0,0,0.25), 
    0 0 12px rgba(30,136,229,0.35); 
  backdrop-filter: blur(8px); 
  -webkit-backdrop-filter: blur(8px);
  font-family: inherit;
  letter-spacing: 0.01em;
  transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
}

.toggle-btn:hover { 
  background: rgba(255,255,255,0.9); 
  color: #1e293b; 
  transform: translateY(-1px);
  box-shadow: 
    0 12px 30px rgba(0,0,0,0.3), 
    0 0 16px rgba(30,136,229,0.4);
}

.toggle-btn.incomplete {
  border-color: #ef4444;
  box-shadow: 
    0 8px 24px rgba(0,0,0,0.25), 
    0 0 12px rgba(239,68,68,0.5);
  animation: pulse-red 2s ease-in-out infinite;
}

.toggle-btn.incomplete:hover {
  border-color: #dc2626;
  box-shadow: 
    0 12px 30px rgba(0,0,0,0.3), 
    0 0 16px rgba(239,68,68,0.6);
}

@keyframes pulse-red {
  0%, 100% {
    box-shadow: 
      0 8px 24px rgba(0,0,0,0.25), 
      0 0 12px rgba(239,68,68,0.5);
  }
  50% {
    box-shadow: 
      0 8px 24px rgba(0,0,0,0.25), 
      0 0 20px rgba(239,68,68,0.7);
  }
}

.advanced {
  position: relative;
  padding: .9rem 1rem;
  margin-bottom: 1rem;
  border-radius: 16px;
  background: rgba(255, 255, 255, 0.8); /* light background */
  color: #1e293b;
  border: 1px solid rgba(255,255,255,0.25);
  backdrop-filter: blur(6px);
  -webkit-backdrop-filter: blur(6px);
  box-shadow: 0 12px 28px rgba(0,0,0,0.20);
  overflow: hidden;
}
.advanced::before {
  content: '';
  position: absolute;
  inset: 0;
  pointer-events: none;
  border-radius: 16px;
  box-shadow: inset 0 0 18px -6px rgba(255,255,255,0.6); /* inner glow */
}
.advanced::after {
  content: '';
  position: absolute;
  inset: -1px;
  pointer-events: none;
  border-radius: 18px;
  background: linear-gradient(135deg, rgba(255,255,255,0.55), rgba(255,255,255,0) 35%, rgba(0,160,255,0.35) 75%, rgba(255,255,255,0.45));
  mask: linear-gradient(#000, #000) content-box, linear-gradient(#000, #000);
  -webkit-mask: linear-gradient(#000, #000) content-box, linear-gradient(#000, #000);
  -webkit-mask-composite: xor; mask-composite: exclude;
  padding: 1px; /* thin glowing edge */
  opacity: .75;
}
.advanced label { color: #1e293b; }
.advanced .radio { color: #1e293b; }
.advanced .hint { color: #64748b; }
.check { flex-direction: row; align-items: center; gap: .5rem; font-weight: 600; }

.pdb-options { display: flex; flex-direction: column; gap: .75rem; margin-left: 1.4rem; margin-top: .5rem; }
.pdb-options.disabled { opacity: 1; }

.pdb-row { display: grid; grid-template-columns: 160px 1fr; align-items: center; gap: .5rem .75rem; }
.radio { display: inline-flex; align-items: center; gap: .35rem; font-weight: 500; }
.pdb-code  { max-width: 160px; }
.pdb-chain { max-width: 100px; text-transform: uppercase; }
.hint { grid-column: 2; color: rgba(255,255,255,0.8); font-size: .875rem; margin-top: .15rem; }

/* File input styled like primary buttons */
input[type="file"] { color: #0a5fcf; font-size: 0.95rem; }
input[type="file"]::file-selector-button {
  background: #ffffff;
  border: 1px solid #0a5fcf;
  color: #0a5fcf;
  padding: .35rem .8rem;
  border-radius: 8px;
  font-weight: 600;
  margin-right: .75rem;
  box-shadow: 4px 4px 0 #0b3f9b, 0 6px 16px rgba(0,0,0,0.16);
  cursor: pointer;
}
input[type="file"]::file-selector-button:hover {
  background: #f7fbff;
  transform: translate(-0.5px, -0.5px);
  box-shadow: 5px 5px 0 #0b3f9b, 0 8px 20px rgba(0,0,0,0.18);
}
input[type="file"]::file-selector-button:active {
  transform: translate(0, 0);
  box-shadow: 3px 3px 0 #0b3f9b, 0 5px 14px rgba(0,0,0,0.18);
}

button[type="submit"] { position: relative; min-height: 2.5rem; display: flex; align-items: center; justify-content: center; }
button[type="submit"]:active { transform: translate(0, 0); box-shadow: 0 8px 24px rgba(0,0,0,0.25), 0 0 12px rgba(30,136,229,0.35); }
button[type="submit"]:disabled { opacity: 0.6; cursor: not-allowed; }
button[type="submit"].loading { cursor: wait; }

.error-message {
  background: #fff5f5;
  border: 1px solid #feb2b2;
  border-radius: 4px;
  padding: 0.75rem;
  margin: 1rem 0;
  color: #c53030;
  font-size: 0.9rem;
  line-height: 1.4;
}

.queue-limit-toast {
  position: fixed;
  top: 1.25rem;
  right: 1.25rem;
  max-width: min(460px, calc(100vw - 2.5rem));
  z-index: 12000;
  background: #fff7ed;
  color: #9a3412;
  border: 1px solid #fdba74;
  border-left: 5px solid #ea580c;
  border-radius: 10px;
  padding: 0.75rem 0.9rem;
  box-shadow: 0 10px 24px rgba(0, 0, 0, 0.14);
  font-size: 0.9rem;
  line-height: 1.35;
}

/* Diamond BLAST confirmation dialog (teleported to body — overlays full page) */
.diamond-dialog-backdrop {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.45);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 9999;
}
.diamond-dialog {
  background: #fff;
  border-radius: 12px;
  padding: 1.5rem;
  max-width: 420px;
  box-shadow: 0 20px 40px rgba(0, 0, 0, 0.2);
}
.diamond-dialog-title {
  margin: 0 0 0.75rem;
  font-size: 1.15rem;
  color: #1e293b;
}
.diamond-dialog-text {
  margin: 0 0 0.5rem;
  font-size: 0.95rem;
  color: #475569;
  line-height: 1.5;
}
.diamond-dialog-text:last-of-type {
  margin-bottom: 1.25rem;
}
.diamond-dialog-actions {
  display: flex;
  gap: 0.75rem;
  justify-content: flex-end;
}
.diamond-dialog-btn {
  padding: 0.5rem 1rem;
  border-radius: 8px;
  font-weight: 500;
  cursor: pointer;
  border: none;
}
.diamond-dialog-btn.secondary {
  background: #f1f5f9;
  color: #475569;
}
.diamond-dialog-btn.primary {
  background: #1e293b;
  color: #fff;
}
.diamond-dialog-btn.primary:disabled {
  opacity: 0.7;
  cursor: not-allowed;
}

/* fade */
.fade-enter-active, .fade-leave-active { transition: opacity .15s ease; }
.fade-enter-from, .fade-leave-to { opacity: 0; }

/* Responsive: on smaller screens, let form take full width and overlay video faintly */
@media (max-width: 900px) {
  .video-bg { position: fixed; inset: 0; width: 100vw; opacity: 0.3; }
  .center-wrap { width: 100vw; justify-content: center; padding: 2rem 1rem; }
}

/* Form page background - applied to form container instead of global body */

/* Heatmap animation for header */
@keyframes heatmapShift {
  0% {
    background-position: 0% 50%;
  }
  50% {
    background-position: 100% 50%;
  }
  100% {
    background-position: 0% 50%;
  }
}

/* Slide-right animation */
.slide-right-enter-active,
.slide-right-leave-active {
  transition: transform 0.3s ease-in-out;
}

.slide-right-enter-from {
  transform: translateX(100%);
}

.slide-right-leave-to {
  transform: translateX(100%);
}


/* BEAUTIFUL GLASS MORPHISM ADVANCED SETTINGS */

/* Glass Panel */
.glass-panel {
  position: fixed;
  top: 50%;
  left: 50%;
  transform: translate(-50%, -50%);
  background: #ffffff;
  border: 1px solid rgba(0, 0, 0, 0.1);
  border-radius: 24px;
  box-shadow: 
    0 20px 60px rgba(0, 0, 0, 0.4),
    0 8px 32px rgba(0, 0, 0, 0.2),
    inset 0 1px 0 rgba(255, 255, 255, 0.8);
  width: min(480px, calc(100vw - 2rem));
  max-height: 65vh;
  overflow: hidden;
  z-index: 1500;
}

/* Glass Header */
.glass-header {
  background: linear-gradient(135deg, 
    #f8fafc 0%,
    #e2e8f0 100%);
  border-bottom: 1px solid rgba(0, 0, 0, 0.08);
  padding: 1.5rem 2rem;
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.header-actions {
  display: flex;
  align-items: center;
  gap: 0.75rem;
}

.header-content {
  display: flex;
  align-items: center;
}

.glass-header h3 {
  margin: 0 0 0.25rem 0;
  font-size: 1.4rem;
  font-weight: 700;
  color: #1e293b;
  text-shadow: none;
}

.glass-header p {
  margin: 0;
  font-size: 0.9rem;
  color: #64748b;
  text-shadow: none;
}

.glass-close {
  background: #f1f5f9;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  width: 40px;
  height: 40px;
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  transition: all 0.2s cubic-bezier(0.4, 0, 0.2, 1);
  color: #64748b;
}

.glass-close:hover {
  background: #e2e8f0;
  color: #1e293b;
  transform: scale(1.05);
  box-shadow: 0 4px 12px rgba(0, 0, 0, 0.15);
}

/* Glass Content */
.glass-content {
  padding: 2rem;
  overflow-y: auto;
  overflow-x: hidden;
  max-height: calc(65vh - 100px);
  width: 100%;
  box-sizing: border-box;
}

/* Settings Card */
.settings-card {
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 20px;
  overflow: hidden;
  box-shadow: 
    0 4px 16px rgba(0, 0, 0, 0.08),
    inset 0 1px 0 rgba(255, 255, 255, 0.8);
}

.card-header {
  background: linear-gradient(135deg, 
    #ffffff 0%,
    #f1f5f9 100%);
  border-bottom: 1px solid #e2e8f0;
  padding: 1.5rem;
  display: flex;
  align-items: center;
  gap: 1rem;
}


.card-title {
  flex: 1;
}

.card-title h4 {
  margin: 0 0 0.25rem 0;
  font-size: 1.1rem;
  font-weight: 600;
  color: #1e293b;
  text-shadow: none;
}

.card-title span {
  font-size: 0.85rem;
  color: #64748b;
  text-shadow: none;
}

/* Beautiful Toggle Switch */
.glass-toggle {
  cursor: pointer;
}

.glass-toggle input {
  display: none;
}

.toggle-track {
  width: 48px;
  height: 26px;
  background: rgba(255, 255, 255, 0.2);
  border: 1px solid rgba(255, 255, 255, 0.3);
  border-radius: 13px;
  position: relative;
  transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
  display: block;
}

.toggle-thumb {
  position: absolute;
  top: 2px;
  left: 2px;
  width: 20px;
  height: 20px;
  background: linear-gradient(135deg, #ffffff, #f8fafc);
  border-radius: 50%;
  transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.2);
}

.glass-toggle input:checked + .toggle-track {
  background: linear-gradient(135deg, #3b82f6, #1d4ed8);
  border-color: rgba(59, 130, 246, 0.5);
}

.glass-toggle input:checked + .toggle-track .toggle-thumb {
  transform: translateX(22px);
  box-shadow: 0 4px 12px rgba(59, 130, 246, 0.4);
}

/* Card Content */
.card-content {
  padding: 1.5rem;
}

/* Option Cards */
.option-cards {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 1rem;
  margin-bottom: 1.5rem;
  width: 100%;
  min-width: 0;
}

.option-card {
  background: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 16px;
  padding: 1rem;
  cursor: pointer;
  transition: all 0.2s cubic-bezier(0.4, 0, 0.2, 1);
  position: relative;
  overflow: hidden;
}

.option-card::before {
  content: '';
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  bottom: 0;
  background: linear-gradient(135deg, 
    rgba(59, 130, 246, 0.1) 0%,
    rgba(147, 51, 234, 0.05) 100%);
  opacity: 0;
  transition: opacity 0.2s;
}

.option-card:hover::before {
  opacity: 1;
}

.option-card.active {
  background: rgba(59, 130, 246, 0.15);
  border-color: rgba(59, 130, 246, 0.4);
  transform: translateY(-2px);
  box-shadow: 0 8px 25px rgba(59, 130, 246, 0.2);
}

.option-card input {
  display: none;
}

.card-body {
  display: flex;
  align-items: center;
  position: relative;
  z-index: 1;
}

.option-text {
  display: flex;
  flex-direction: column;
}

.option-text strong {
  color: #1e293b;
  font-size: 0.9rem;
  font-weight: 600;
  text-shadow: none;
}

.option-text small {
  color: #64748b;
  font-size: 0.75rem;
  text-shadow: none;
}

/* Input Sections */
.input-section {
  margin-bottom: 1.5rem;
}

.input-section h5 {
  margin: 0 0 1rem 0;
  font-size: 1rem;
  font-weight: 600;
  color: #1e293b;
  text-shadow: none;
}

.input-grid {
  display: grid;
  grid-template-columns: 1fr auto;
  gap: 1rem;
  align-items: end;
  width: 100%;
  min-width: 0;
}

/* Ensure no browser defaults interfere */
.glass-input[type="number"],
.glass-input[type="text"] {
  -webkit-appearance: none;
  -moz-appearance: textfield;
  appearance: none;
  background: #ffffff !important;
}

/* Glass Input Fields */
.glass-field {
  display: flex;
  flex-direction: column;
  min-width: 0;
  overflow: hidden;
}

.glass-field label {
  font-size: 0.85rem;
  font-weight: 500;
  color: #374151;
  margin-bottom: 0.5rem;
  text-shadow: none;
}

.glass-input {
  background: #ffffff !important;
  border: 2px solid #e2e8f0;
  border-radius: 12px;
  padding: 0.875rem 1rem;
  font-size: 0.9rem;
  color: #1e293b;
  transition: all 0.2s cubic-bezier(0.4, 0, 0.2, 1);
  width: 100%;
  min-width: 0;
  box-sizing: border-box;
  box-shadow: none;
  outline: none;
}

.glass-input::placeholder {
  color: #94a3b8;
}

.glass-input:focus {
  outline: none !important;
  background: #ffffff !important;
  border-color: #3b82f6;
  box-shadow: 0 0 0 3px rgba(59, 130, 246, 0.1) !important;
}

.chain-input {
  width: 80px;
  text-align: center;
  text-transform: uppercase;
}

.chain-input select {
  width: 100%;
  background: transparent;
  border: none;
  color: inherit;
  font-size: inherit;
  cursor: pointer;
  padding: 0;
  text-align: center;
}

.chain-input select:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.chain-input select option {
  background: rgba(255, 255, 255, 0.95);
  color: #1a1a1a;
  padding: 0.5rem;
}

/* PDB row: same visual size as UniProt text input (`input` rule above) */
.pdb-section-label {
  display: block;
  font-weight: 600;
  font-size: inherit;
  color: #1e293b;
  margin-bottom: 0.15rem;
  letter-spacing: 0.01em;
}

.pdb-opt {
  font-weight: 500;
  color: #64748b;
}

.pdb-section-hint-host {
  position: relative;
  display: block;
  width: 100%;
  max-width: 100%;
  margin: 0 0 0.35rem;
  z-index: 2;
}

.pdb-section-hint {
  margin: 0;
  font-size: 0.8rem;
  line-height: 1.35;
  color: #64748b;
}

button.pdb-section-hint.pdb-section-hint--tip {
  display: inline;
  width: auto;
  max-width: 100%;
  font: inherit;
  font-size: 0.8rem;
  line-height: 1.35;
  color: #64748b;
  background: none;
  border: none;
  border-bottom: 1px dotted rgba(100, 116, 139, 0.22);
  border-radius: 0;
  cursor: default;
  padding: 0;
  text-align: left;
  box-shadow: none;
}

button.pdb-section-hint.pdb-section-hint--tip:hover {
  color: #52606f;
}

button.pdb-section-hint.pdb-section-hint--tip:focus-visible {
  outline: 1px solid rgba(100, 116, 139, 0.45);
  outline-offset: 2px;
}

.pdb-section-hint-popover {
  position: absolute;
  top: calc(100% + 6px);
  left: 0;
  max-width: min(100%, 22rem);
  width: max-content;
  min-width: min(11rem, 100%);
  padding: 0.5rem 0.65rem;
  font-size: 0.76rem;
  line-height: 1.42;
  color: #334155;
  background: rgba(255, 255, 255, 0.97);
  border: 1px solid rgba(15, 23, 42, 0.08);
  border-radius: 8px;
  box-shadow: 0 4px 18px rgba(15, 23, 42, 0.09);
  z-index: 1500;
  pointer-events: auto;
  box-sizing: border-box;
}

@media (max-width: 520px) {
  .pdb-section-hint-popover {
    left: 0;
    right: 0;
    width: auto;
    max-width: 100%;
    min-width: 0;
  }
}

/* Structure card: tabs + one row (source + chain) */
.pdb-structure-card {
  margin-top: 0.35rem;
  padding: 0.65rem 0.75rem 0.75rem;
  border-radius: 14px;
  border: 1px solid rgba(15, 23, 42, 0.08);
  background: rgba(255, 255, 255, 0.35);
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.6);
}

.pdb-source-tabs {
  display: flex;
  gap: 0;
  margin-bottom: 0.65rem;
  padding: 3px;
  border-radius: 11px;
  background: rgba(15, 23, 42, 0.06);
}

.pdb-tab {
  flex: 1;
  border: none;
  margin: 0;
  padding: 0.4rem 0.65rem;
  font-size: 0.82rem;
  font-weight: 600;
  font-family: inherit;
  color: #64748b;
  background: transparent;
  border-radius: 8px;
  cursor: pointer;
  transition: color 0.15s, background 0.15s, box-shadow 0.15s;
  -webkit-tap-highlight-color: transparent;
}
.pdb-tab:focus,
.pdb-tab:focus-visible {
  outline: none;
}

.pdb-tab code {
  font-size: 0.88em;
  font-weight: 600;
}

.pdb-tab:hover:not(.pdb-tab-active) {
  color: #334155;
  background: rgba(255, 255, 255, 0.4);
}

.pdb-tab-active {
  color: #0f172a;
  background: rgba(255, 255, 255, 0.95);
  box-shadow: 0 1px 3px rgba(15, 23, 42, 0.12);
}

.pdb-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: stretch;
  gap: 0.5rem 0.75rem;
}

.pdb-toolbar-panel {
  flex: 1 1 200px;
  min-width: 0;
  display: flex;
  align-items: stretch;
}

.pdb-panel {
  width: 100%;
  display: flex;
  align-items: stretch;
}

.pdb-rcsb-inline {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.45rem;
  width: 100%;
}

.pdb-rcsb-input {
  flex: 1 1 100px;
  min-width: 88px;
  max-width: 200px;
  padding: 0.5rem 0.75rem;
  font-size: 0.95rem;
  text-transform: uppercase;
  letter-spacing: 0.06em;
}

.pdb-rcsb-fetch-btn {
  padding: 0.45rem 1rem;
  font-weight: 600;
  font-size: 0.88rem;
  border-radius: 10px;
  border: 1px solid rgba(59, 130, 246, 0.45);
  background: rgba(59, 130, 246, 0.14);
  color: #1d4ed8;
  cursor: pointer;
  font-family: inherit;
  transition: background 0.15s, border-color 0.15s;
}

.pdb-rcsb-fetch-btn:hover:not(:disabled) {
  background: rgba(59, 130, 246, 0.22);
  border-color: rgba(37, 99, 235, 0.55);
}

.pdb-rcsb-fetch-btn:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.pdb-clear-rcsb {
  margin-left: 0.1rem;
}

.pdb-toolbar-chain {
  flex: 0 0 auto;
  display: flex;
  align-items: stretch;
}

.pdb-section .upload-zone.pdb-upload-compact {
  flex: 1 1 0;
  min-width: 0;
  max-width: 100%;
  display: flex;
  align-items: stretch;
  box-sizing: border-box;
  padding: 0.5rem 0.85rem;
  font-size: 0.95rem;
  line-height: 1;
  font-weight: 500;
  letter-spacing: 0.01em;
  color: #1e293b;
  justify-content: center;
  text-align: center;
  border-radius: 12px;
  border: 1px solid rgba(0, 0, 0, 0.1);
  border-style: solid;
  background: rgba(255, 255, 255, 0.5);
  backdrop-filter: blur(8px);
  -webkit-backdrop-filter: blur(8px);
  box-shadow:
    inset 0 1px 0 rgba(255, 255, 255, 0.8),
    inset 0 -1px 0 rgba(0, 0, 0, 0.04),
    0 1px 4px rgba(0, 0, 0, 0.06);
  transition: all 0.25s cubic-bezier(0.4, 0, 0.2, 1);
  cursor: pointer;
}

.pdb-section .upload-zone.pdb-upload-compact:hover {
  border-color: rgba(59, 130, 246, 0.45);
  background: rgba(255, 255, 255, 0.65);
}

.pdb-section .upload-zone.pdb-upload-compact.has-file {
  background: rgba(240, 253, 244, 0.72);
  border-color: rgba(16, 185, 129, 0.4);
}

.pdb-clear-btn {
  flex-shrink: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 1.4rem;
  height: 1.4rem;
  margin-left: 0.4rem;
  padding: 0;
  border: none;
  background: transparent;
  color: #94a3b8;
  font-size: 1.1rem;
  line-height: 1;
  border-radius: 50%;
  cursor: pointer;
  transition: color 0.15s, background 0.15s;
}

.pdb-clear-btn:hover {
  color: #ef4444;
  background: rgba(239, 68, 68, 0.08);
}

.pdb-upload-label {
  flex: 1;
  min-width: 0;
  min-height: 100%;
  width: 100%;
  display: grid;
  align-items: center;
  justify-items: stretch;
  text-align: center;
  cursor: pointer;
  overflow: hidden;
  align-self: stretch;
}

.pdb-upload-prompt {
  font-size: 0.95rem;
  line-height: 1;
  font-weight: 500;
  color: #64748b;
  margin: 0;
  min-width: 0;
  max-width: 100%;
  text-align: center;
  transform: translateY(0.1em);
}

.pdb-upload-filename {
  font-size: 0.95rem;
  line-height: 1;
  font-weight: 500;
  color: #0f172a;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  margin: 0;
  min-width: 0;
  width: 100%;
  max-width: 100%;
  text-align: center;
  /* Nudge down so the name reads vertically centered in the box */
  transform: translateY(0.1em);
}

.pdb-section .pdb-upload-filename.file-selected {
  color: #047857 !important;
}

select.pdb-chain-select.chain-input {
  box-sizing: border-box;
  width: auto;
  min-width: min(100%, 13.5rem);
  max-width: 20rem;
  margin: 0;
  padding: 0.5rem 0.85rem;
  font-size: 0.95rem;
  line-height: 1.4;
  font-weight: 500;
  letter-spacing: 0.01em;
  font-family: inherit;
  color: #1e293b;
  border-radius: 12px;
  border: 1px solid rgba(0, 0, 0, 0.1);
  background: rgba(255, 255, 255, 0.5);
  backdrop-filter: blur(8px);
  -webkit-backdrop-filter: blur(8px);
  box-shadow:
    inset 0 1px 0 rgba(255, 255, 255, 0.8),
    inset 0 -1px 0 rgba(0, 0, 0, 0.04),
    0 1px 4px rgba(0, 0, 0, 0.06);
  text-align: left;
  text-transform: none;
  cursor: pointer;
  transition: all 0.25s cubic-bezier(0.4, 0, 0.2, 1);
  align-self: stretch;
}

select.pdb-chain-select.chain-input:focus {
  outline: none;
  border-color: rgba(59, 130, 246, 0.5);
  background: rgba(255, 255, 255, 0.72);
  box-shadow:
    0 0 0 3px rgba(59, 130, 246, 0.12),
    inset 0 1px 0 rgba(255, 255, 255, 0.9),
    0 2px 8px rgba(59, 130, 246, 0.08);
}

select.pdb-chain-select.chain-input:disabled {
  opacity: 0.65;
  cursor: not-allowed;
}

.pdb-chain-status {
  display: block;
  margin-top: 0.3rem;
  color: #94a3b8;
  font-size: 0.8rem;
}

.pdb-chain-hint {
  display: block;
  margin-top: 0.3rem;
  color: #64748b;
  font-size: 0.8rem;
  line-height: 1.35;
}

@media (max-width: 480px) {
  .pdb-toolbar {
    flex-direction: column;
    align-items: stretch;
  }

  .pdb-toolbar-chain {
    width: 100%;
  }

  select.pdb-chain-select.chain-input {
    max-width: none;
    width: 100%;
    flex: 1;
    min-width: 0;
  }
}

/* File Upload Zone */
.upload-zone {
  background: #f8fafc;
  border: 2px dashed #cbd5e1;
  border-radius: 16px;
  padding: 1.5rem 1rem;
  text-align: center;
  transition: all 0.2s cubic-bezier(0.4, 0, 0.2, 1);
  cursor: pointer;
  width: 100%;
  box-sizing: border-box;
}

.upload-zone:hover {
  background: #f1f5f9;
  border-color: #3b82f6;
}

.upload-zone.has-file {
  background: #f0fdf4;
  border-color: #10b981;
}

.file-input {
  display: none;
}

.upload-label {
  cursor: pointer;
  display: block;
}

.upload-content {
  display: flex;
  flex-direction: column;
  align-items: center;
}

.upload-text {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 0.25rem;
}

.upload-text span {
  color: #1e293b;
  font-weight: 500;
  text-shadow: none;
}

.file-selected {
  color: #10b981 !important;
  font-weight: 600 !important;
}

.upload-text small {
  color: #64748b;
  font-size: 0.8rem;
  text-shadow: none;
}

/* Beautiful Animations */
.glass-modal-enter-active, .glass-modal-leave-active {
  transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
}

.glass-modal-enter-from, .glass-modal-leave-to {
  opacity: 0;
  transform: translate(-50%, -50%) scale(0.9);
}

.smooth-expand-enter-active, .smooth-expand-leave-active {
  transition: all 0.4s cubic-bezier(0.4, 0, 0.2, 1);
  overflow: hidden;
}

.smooth-expand-enter-from, .smooth-expand-leave-to {
  max-height: 0;
  opacity: 0;
  transform: translateY(-10px);
}

.smooth-expand-enter-to, .smooth-expand-leave-from {
  max-height: 600px;
  opacity: 1;
  transform: translateY(0);
}

.slide-fade-enter-active, .slide-fade-leave-active {
  transition: all 0.25s cubic-bezier(0.4, 0, 0.2, 1);
}

.slide-fade-enter-from, .slide-fade-leave-to {
  opacity: 0;
  transform: translateY(-8px);
}

/* Responsive Design */
@media (max-width: 768px) {
  .modal-backdrop {
    padding: 1rem;
  }
  
  .glass-panel {
    border-radius: 20px;
  }
  
  .glass-header {
    padding: 1.25rem 1.5rem;
  }
  
  .glass-content {
    padding: 1.5rem;
  }
  
  .option-cards {
    grid-template-columns: 1fr;
  }
  
  .input-grid {
    grid-template-columns: 1fr;
  }
}

/* Responsive positioning for smaller screens */
@media (max-width: 600px) {
  .glass-panel {
    width: calc(100vw - 1rem);
    max-height: 90vh;
    border-radius: 16px;
  }
  
  .glass-header {
    padding: 1rem 1.5rem;
  }
  
  .glass-content {
    padding: 1rem;
    max-height: calc(90vh - 80px);
  }
  
  .option-cards {
    grid-template-columns: 1fr;
    gap: 0.75rem;
  }
  
  .input-grid {
    grid-template-columns: 1fr;
    gap: 0.75rem;
  }
  
  .upload-zone {
    padding: 1rem 0.75rem;
  }

  .pdb-section .upload-zone.pdb-upload-compact {
    padding: 0.5rem 0.85rem;
    font-size: 0.95rem;
  }

  .glass-input {
    padding: 0.75rem;
    font-size: 0.85rem;
  }
}

/* Done Button in Header */
.done-btn-header {
  background: linear-gradient(135deg, #3b82f6, #1d4ed8);
  color: #ffffff;
  border: none;
  border-radius: 10px;
  padding: 0.625rem 1.5rem;
  font-size: 0.95rem;
  font-weight: 600;
  cursor: pointer;
  transition: all 0.2s cubic-bezier(0.4, 0, 0.2, 1);
  box-shadow: 
    0 4px 12px rgba(59, 130, 246, 0.3),
    0 2px 4px rgba(0, 0, 0, 0.1);
  font-family: inherit;
  white-space: nowrap;
}

.done-btn-header:hover {
  background: linear-gradient(135deg, #2563eb, #1e40af);
  transform: translateY(-1px);
  box-shadow: 
    0 6px 16px rgba(59, 130, 246, 0.4),
    0 3px 6px rgba(0, 0, 0, 0.15);
}

.done-btn-header:active {
  transform: translateY(0);
  box-shadow: 
    0 2px 8px rgba(59, 130, 246, 0.3),
    0 1px 3px rgba(0, 0, 0, 0.1);
}

@media (max-width: 600px) {
  .header-actions {
    gap: 0.5rem;
  }
  
  .done-btn-header {
    padding: 0.5rem 1rem;
    font-size: 0.85rem;
  }
}

/* ── UniProt input flash highlight ──────────────────────────── */
@keyframes seq-flash {
  0%   { box-shadow: 0 0 0 0 rgba(99, 102, 241, 0); border-color: inherit; }
  20%  { box-shadow: 0 0 0 4px rgba(99, 102, 241, 0.45); border-color: #6366f1; }
  60%  { box-shadow: 0 0 0 4px rgba(99, 102, 241, 0.25); border-color: #6366f1; }
  100% { box-shadow: 0 0 0 0 rgba(99, 102, 241, 0); border-color: inherit; }
}
.seq-highlight {
  animation: seq-flash 1.8s ease forwards;
  outline: none;
}

/* ── UniProt Suggestions ─────────────────────────────────────── */
.uniprot-suggestions {
  margin-top: 0.6rem;
  border: 1px solid #e0e7ff;
  border-radius: 10px;
  background: #f5f3ff;
  padding: 0.55rem 0.75rem;
  font-size: 0.85rem;
}

.suggestions-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.5rem;
  margin-bottom: 0.4rem;
  flex-wrap: nowrap;
}

.suggestions-header-actions {
  display: flex;
  align-items: center;
  gap: 0.35rem;
  flex-shrink: 0;
}

.suggestions-hide {
  background: #eef2ff;
  border: 1px solid #c7d2fe;
  border-radius: 6px;
  padding: 0.2rem 0.5rem;
  font-size: 0.72rem;
  font-weight: 600;
  color: #4338ca;
  cursor: pointer;
  font-family: inherit;
}

.suggestions-hide:hover {
  background: #e0e7ff;
}

.suggestions-title {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-weight: 600;
  color: #4f46e5;
  font-size: 0.82rem;
  letter-spacing: 0.01em;
  flex: 1;
  min-width: 0;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.seqmsa-suggestions-collapsed {
  margin-top: 0.45rem;
}

.seqmsa-toggle-link {
  background: transparent;
  border: none;
  padding: 0.15rem 0;
  cursor: pointer;
  font-family: inherit;
  text-align: left;
}

.seqmsa-toggle-text {
  font-size: 0.8rem;
  font-weight: 600;
  color: #4f46e5;
  text-decoration: underline;
  text-underline-offset: 2px;
}

.seqmsa-toggle-link:hover .seqmsa-toggle-text {
  color: #3730a3;
}

.spinner-dot-inline {
  display: inline-block;
  vertical-align: middle;
  margin-right: 0.35rem;
  width: 0.55rem;
  height: 0.55rem;
}

.suggestions-loading {
  color: #6366f1;
  display: flex;
  align-items: center;
  gap: 0.4rem;
  font-size: 0.82rem;
}

@keyframes dotpulse {
  0%, 80%, 100% { transform: scale(0); opacity: 0.4; }
  40% { transform: scale(1); opacity: 1; }
}
.spinner-dot {
  display: inline-block;
  width: 7px; height: 7px;
  border-radius: 50%;
  background: #6366f1;
  animation: dotpulse 1.2s infinite ease-in-out;
}

.suggestions-chips-row {
  display: flex;
  flex-direction: row;
  flex-wrap: nowrap;
  gap: 0.4rem;
  overflow-x: auto;
  padding: 2px 2px 4px 2px;
  scrollbar-width: thin;
  scrollbar-color: #c7d2fe transparent;
}
.suggestions-chips-row::-webkit-scrollbar {
  height: 3px;
}
.suggestions-chips-row::-webkit-scrollbar-thumb {
  background: #c7d2fe;
  border-radius: 99px;
}

.suggestion-chip-wrap {
  display: inline-flex;
  align-items: center;
  gap: 0.2rem;
  flex-shrink: 0;
}

.chip-compare-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  padding: 0.18rem 0.3rem;
  border: none;
  background: transparent;
  color: #94a3b8;
  font-size: 0.8rem;
  cursor: pointer;
  border-radius: 6px;
  transition: color 0.15s, background 0.15s;
  font-family: inherit;
  line-height: 1;
}
.chip-compare-btn:hover {
  color: #4f46e5;
  background: rgba(99, 102, 241, 0.1);
}

.suggestion-chip {
  display: inline-flex;
  align-items: center;
  gap: 0.35rem;
  padding: 0.28rem 0.65rem;
  border-radius: 99px;
  border: 1.5px solid transparent;
  font-family: inherit;
  font-size: 0.78rem;
  font-weight: 600;
  cursor: pointer;
  white-space: nowrap;
  transition: filter 0.15s, transform 0.1s;
  flex-shrink: 0;
}
.suggestion-chip:hover {
  filter: brightness(0.93);
  transform: translateY(-1px);
}
.suggestion-chip:active {
  transform: translateY(0);
}

/* Reuse identity colours for the chip background */
.suggestion-chip.badge-high { background: #dcfce7; color: #15803d; border-color: #86efac; }
.suggestion-chip.badge-mid  { background: #fef9c3; color: #a16207; border-color: #fde68a; }
.suggestion-chip.badge-low  { background: #fee2e2; color: #b91c1c; border-color: #fca5a5; }

.chip-id {
  font-family: 'JetBrains Mono', 'Fira Mono', monospace;
  letter-spacing: 0.01em;
}
.chip-pct {
  font-size: 0.72rem;
  opacity: 0.8;
}
.chip-check {
  font-size: 0.72rem;
  font-weight: 700;
}
.chip-selected {
  box-shadow: inset 0 0 0 2px rgba(0,0,0,0.25);
}

.suggestions-empty {
  color: #6b7280;
  font-size: 0.8rem;
  padding: 0.25rem 0;
}

.fade-slide-enter-active, .fade-slide-leave-active {
  transition: opacity 0.25s ease, transform 0.25s ease;
}
.fade-slide-enter-from, .fade-slide-leave-to {
  opacity: 0;
  transform: translateY(-6px);
}

</style>
