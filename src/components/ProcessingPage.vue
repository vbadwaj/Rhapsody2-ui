<template>
  <div class="processing-container">
    <div class="processing-card">
      <div class="header">
        <h2>{{ pageTitle }}</h2>
        <p class="subtitle">{{ pageSubtitle }}</p>
      </div>

      <div class="job-info">
        <div class="info-item" v-if="pdbName">
          <label>PDB</label>
          <span>{{ pdbName }}</span>
        </div>
        <div class="info-item" v-if="chain">
          <label>Chain</label>
          <span>{{ chain }}</span>
        </div>
        <div class="info-item" v-if="uniprotId">
          <label>UniProt</label>
          <span>{{ uniprotId }}</span>
        </div>
        <div class="info-item info-item-job-id">
          <label>Job ID</label>
          <div class="job-id-row">
            <span class="job-id">{{ jobId }}</span>
            <button
              v-if="jobId"
              type="button"
              class="copy-job-id-btn"
              @click="copyJobId"
            >
              {{ jobIdCopied ? 'Copied' : 'Copy Job ID' }}
            </button>
          </div>
        </div>
      </div>

      <div class="status-section">
        <div v-if="!isQueuedForBatch" class="status-indicator" :class="statusClass">
          <div class="spinner" v-if="jobStatus === 'processing' || jobStatus === 'queued'"></div>
          <div class="status-icon" v-else-if="jobStatus === 'completed'">✓</div>
          <div class="status-icon error" v-else-if="jobStatus === 'failed'">✗</div>
          <span class="status-text">{{ statusMessage || 'Starting analysis...' }}</span>
        </div>

        <div v-if="jobStatus === 'queued'" class="queue-notice">
          Your job is in the queue. It will start automatically when a slot opens. You can safely close this page and come back using the link below.
        </div>

        <div v-if="isQueuedForBatch" class="queue-notice batch-notice">
          <p>
            Diamond BLAST runs are <strong>batched every hour on the hour</strong> so all pending queries share one
            invocation. Your job will run in the next batch.
          </p>
          <p v-if="batchCountdownText" class="batch-eta">
            Next dispatch in <strong>{{ batchCountdownText }}</strong>.
          </p>
          <p class="queue-secondary">
            You can safely close this page and come back using the link below — your job ID is reserved.
          </p>
        </div>

        <!-- DNA helix animation for all running jobs -->
        <div v-if="jobStatus === 'processing' || jobStatus === 'queued' || isQueuedForBatch" class="dna-loader" aria-label="Loading">
          <div class="strand a">
            <span v-for="i in 20" :key="'a'+i" class="dot" :style="{ '--i': i }"></span>
          </div>
          <div class="strand b">
            <span v-for="i in 20" :key="'b'+i" class="dot" :style="{ '--i': i }"></span>
          </div>
        </div>
      </div>

      <div class="actions">
        <button v-if="jobStatus === 'completed'" @click="goToResults" class="btn-primary">
          View Results
        </button>
        <button v-if="jobStatus === 'failed'" @click="goBackToForm" class="btn-secondary">
          Try Again
        </button>
      </div>

      <div class="return-later-section">
        <p class="return-later-heading">Return to this result later</p>
        <p class="return-later-note">
          Save the link or Job ID below to come back anytime.
        </p>
        <div class="result-link-row">
          <textarea
            :value="resultLink"
            readonly
            rows="2"
            class="result-link-input"
            aria-label="Result link"
            @focus="($event.target).select()"
          ></textarea>
          <button type="button" class="copy-link-btn" @click="copyResultLink">
            {{ linkCopied ? 'Copied!' : 'Copy link' }}
          </button>
        </div>
      </div>

      <div class="help-text">
        <p v-if="jobStatus === 'processing'">
          Your analysis is running. You can safely close this page and return using the link above.
        </p>
        <p v-else-if="jobStatus === 'queued'">
          Your job is waiting in line and will start automatically.
        </p>
        <p v-else-if="isQueuedForBatch">
          Diamond BLAST is run on a shared hourly schedule. Your sequence will be processed together with any other
          queued submissions on the next run.
        </p>
        <p v-else-if="jobStatus === 'completed'">
          You can open results now or return later using the link above.
        </p>
        <p v-else-if="jobStatus === 'failed'">
          The analysis failed. Please check that your UniProt ID has the required PDB and MSA files available.
        </p>
      </div>

      <div v-if="errorDetails" class="error-details">
        <h4>Error Details:</h4>
        <pre>{{ errorDetails }}</pre>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted, onUnmounted, computed, nextTick } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { apiUrl } from '../config/api.js'

const router = useRouter()
const route = useRoute()

// State
const jobId      = ref('')
const uniprotId  = ref('')
const pdbName    = ref('')
const chain      = ref('')
const jobStatus  = ref('processing')
const statusMessage = ref('Starting analysis...')
const errorDetails  = ref('')
const isRefreshing  = ref(false)
const linkCopied    = ref(false)
const jobIdCopied   = ref(false)
/** ISO timestamp of next Diamond batch dispatch (only set while status = queued_for_batch) */
const nextDispatchAt = ref('')
const nowMs = ref(Date.now())


// True when running Rhapsody2 (PDB + UniProt), false for Diamond BLAST
const isRhapsodyJob = computed(() => !!uniprotId.value)

/** Human-readable countdown to the next Diamond batch dispatch. Falls back gracefully when unknown. */
const batchCountdownText = computed(() => {
  if (!nextDispatchAt.value) return ''
  const target = Date.parse(nextDispatchAt.value)
  if (Number.isNaN(target)) return ''
  const diff = Math.max(0, target - nowMs.value)
  if (diff === 0) return 'dispatching now…'
  const totalSec = Math.round(diff / 1000)
  const m = Math.floor(totalSec / 60)
  const s = totalSec % 60
  return m > 0 ? `${m}m ${String(s).padStart(2, '0')}s` : `${s}s`
})

const isQueuedForBatch = computed(() => jobStatus.value === 'queued_for_batch')

const pageTitle = computed(() => {
  switch (jobStatus.value) {
    case 'completed':
      return 'Analysis complete'
    case 'failed':
      return 'Analysis failed'
    case 'queued':
      return 'Job queued'
    case 'queued_for_batch':
      return 'Job scheduled'
    default:
      return 'Running Analysis'
  }
})

const pageSubtitle = computed(() => {
  switch (jobStatus.value) {
    case 'completed':
      return 'Your predictions are ready. Open results below when you are ready.'
    case 'failed':
      return 'Something went wrong. You can try again from the form.'
    case 'queued':
      return 'Your job is waiting for an open slot. It will start automatically.'
    case 'queued_for_batch':
      return 'Your job is scheduled for the next batch run.'
    default:
      return 'Your job is being processed.'
  }
})

const resultLink = computed(() => {
  if (!jobId.value) return ''
  const base = typeof window !== 'undefined' ? window.location.origin : ''
  const q = new URLSearchParams({ job: jobId.value, type: 'custom' })
  if (uniprotId.value) q.set('uniprotId', uniprotId.value)
  if (pdbName.value)   q.set('pdbName', pdbName.value)
  if (chain.value)     q.set('chain', chain.value)
  return `${base}/processing?${q.toString()}`
})

const statusClass = computed(() => ({
  'status-processing':       jobStatus.value === 'processing',
  'status-queued':           jobStatus.value === 'queued',
  'status-queued-for-batch': jobStatus.value === 'queued_for_batch',
  'status-completed':        jobStatus.value === 'completed',
  'status-failed':           jobStatus.value === 'failed',
}))

let statusInterval = null
let countdownInterval = null


/** @returns {Promise<boolean>} false if navigated away (job not found) */
async function fetchJobStatus() {
  try {
    isRefreshing.value = true
    const res = await fetch(apiUrl(`/api/custom-jobs/${jobId.value}`))
    if (res.status === 404) {
      stopIntervals()
      router.replace({
        name: 'JobNotFound',
        query: { job: jobId.value, kind: 'custom' },
      })
      return false
    }
    if (!res.ok) throw new Error(`HTTP ${res.status}`)
    const data = await res.json()
    jobStatus.value     = data.status
    statusMessage.value = data.message
    errorDetails.value  = data.error_details || ''
    nextDispatchAt.value = data.next_dispatch_at || ''
    if (!pdbName.value && data.pdb_id) pdbName.value = data.pdb_id
    if (!uniprotId.value && data.uniprot_id) uniprotId.value = data.uniprot_id
    if (!chain.value && data.chain)    chain.value   = (data.chain || '').toUpperCase()
    if (data.status === 'completed' || data.status === 'failed') {
      stopIntervals()
    }
    return true
  } catch (e) {
    console.error(e)
    statusMessage.value = 'Error checking status. Please try again.'
    return true
  } finally {
    isRefreshing.value = false
  }
}


async function refreshStatus() {
  await fetchJobStatus()
}

function startIntervals() {
  statusInterval = setInterval(fetchJobStatus, 3000)
  countdownInterval = setInterval(() => { nowMs.value = Date.now() }, 1000)
}

function stopIntervals() {
  clearInterval(statusInterval); statusInterval = null
  clearInterval(countdownInterval); countdownInterval = null
}

function goToResults() {
  router.push({ name: 'Results', query: { job: jobId.value, seq: uniprotId.value, type: 'custom' } })
}

function goBackToForm() {
  router.push({ name: 'Form' })
}

async function copyResultLink() {
  if (!resultLink.value) return
  try {
    await copyToClipboard(resultLink.value)
    linkCopied.value = true
    setTimeout(() => { linkCopied.value = false }, 2500)
  } catch (e) { console.warn(e) }
}

async function copyJobId() {
  if (!jobId.value) return
  try {
    await copyToClipboard(jobId.value)
    jobIdCopied.value = true
    setTimeout(() => { jobIdCopied.value = false }, 2500)
  } catch (e) {
    console.warn(e)
  }
}

async function copyToClipboard(text) {
  if (!text) return
  if (navigator.clipboard && window.isSecureContext) {
    await navigator.clipboard.writeText(text)
    return
  }

  const textArea = document.createElement('textarea')
  textArea.value = text
  textArea.setAttribute('readonly', '')
  textArea.style.position = 'fixed'
  textArea.style.top = '-9999px'
  textArea.style.left = '-9999px'
  document.body.appendChild(textArea)
  textArea.focus()
  textArea.select()

  const copied = document.execCommand('copy')
  document.body.removeChild(textArea)
  if (!copied) throw new Error('Copy command failed')
}

onMounted(async () => {
  document.documentElement.style.overflow = ''
  document.body.style.overflow = ''
  const appEl = document.getElementById('app')
  if (appEl) appEl.style.overflow = ''

  const qv = (p) => {
    if (p == null) return ''
    const v = Array.isArray(p) ? p[0] : p
    return String(v).trim()
  }
  jobId.value     = qv(route.query.job)
  uniprotId.value = qv(route.query.uniprotId)
  pdbName.value   = qv(route.query.pdbName)
  chain.value     = qv(route.query.chain).toUpperCase()

  if (!jobId.value) { router.push({ name: 'Form' }); return }

  const stillHere = await fetchJobStatus()
  if (stillHere) startIntervals()
})

onUnmounted(() => stopIntervals())
</script>

<style scoped>
/* Own scrollport: global html/body height:100% and results-page overflow:hidden would otherwise block scrolling */
.processing-container {
  max-width: 640px;
  margin: 0 auto;
  padding: 3rem 1.25rem 4rem;
  box-sizing: border-box;
  font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', 'Inter', sans-serif;
  position: relative;
  z-index: 0;
  min-height: 100vh;
  min-height: 100dvh;
  max-height: 100dvh;
  overflow-x: hidden;
  overflow-y: auto;
  -webkit-overflow-scrolling: touch;
  overscroll-behavior-y: contain;
  /* Same stack as MutagenForm .main-layout so direct /processing URLs match the home page */
  background:
    radial-gradient(ellipse 55% 45% at 12% 55%, rgba(147, 197, 253, 0.5) 0%, transparent 65%),
    radial-gradient(ellipse 45% 55% at 88% 35%, rgba(196, 181, 253, 0.45) 0%, transparent 60%),
    radial-gradient(ellipse 60% 40% at 50% 90%, rgba(167, 243, 208, 0.3) 0%, transparent 60%),
    radial-gradient(ellipse 40% 35% at 75% 75%, rgba(251, 207, 232, 0.3) 0%, transparent 55%),
    radial-gradient(ellipse 35% 30% at 30% 15%, rgba(186, 230, 253, 0.35) 0%, transparent 55%),
    radial-gradient(ellipse 50% 50% at 60% 40%, rgba(221, 214, 254, 0.2) 0%, transparent 70%),
    #fbfaf2;
  background-attachment: fixed;
}

.processing-container::before {
  content: '';
  position: fixed;
  inset: 0;
  z-index: 0;
  pointer-events: none;
  background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='300' height='300'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='0.72' numOctaves='4' stitchTiles='stitch'/%3E%3CfeColorMatrix type='saturate' values='0'/%3E%3C/filter%3E%3Crect width='300' height='300' filter='url(%23n)'/%3E%3C/svg%3E");
  background-repeat: repeat;
  background-size: 200px 200px;
  opacity: 0.038;
}

.processing-card {
  position: relative;
  z-index: 1;
  background: #ffffff;
  border-radius: 20px;
  box-shadow:
    0 1px 3px rgba(0,0,0,0.06),
    0 8px 32px rgba(0,0,0,0.10),
    0 0 0 1px rgba(0,0,0,0.04);
  padding: 2.5rem 2.5rem 2rem;
  text-align: center;
}

.header {
  margin-bottom: 2rem;
}

.header h2 {
  margin: 0 0 0.5rem 0;
  color: #0f172a;
  font-size: 1.9rem;
  font-weight: 700;
  letter-spacing: -0.02em;
}

.subtitle {
  color: #475569;
  margin: 0;
  font-size: 1rem;
  font-weight: 400;
}

.job-info {
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  padding: 1.25rem 1.5rem;
  margin-bottom: 2rem;
  text-align: left;
}

.info-item {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 0.4rem 0;
  border-bottom: 1px solid #f1f5f9;
}

.info-item:last-child {
  border-bottom: none;
  padding-bottom: 0;
}

.info-item label {
  font-weight: 600;
  color: #0f172a;
  font-size: 0.9rem;
}

.info-item span {
  color: #334155;
  font-size: 0.9rem;
}

.info-item-job-id .job-id-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.5rem;
}

.job-id {
  font-family: 'SFMono-Regular', 'Consolas', 'Courier New', monospace;
  background: #e2e8f0;
  color: #1e293b !important;
  padding: 0.3rem 0.65rem;
  border-radius: 6px;
  font-size: 0.82rem;
  letter-spacing: 0.01em;
  word-break: break-all;
}

.copy-job-id-btn {
  flex-shrink: 0;
  padding: 0.28rem 0.6rem;
  font-size: 0.75rem;
  font-weight: 600;
  border-radius: 6px;
  border: 1px solid #94a3b8;
  background: #fff;
  color: #334155;
  cursor: pointer;
}

.copy-job-id-btn:hover {
  background: #f1f5f9;
}

.return-later-section {
  background: #f0f9ff;
  border: 1px solid #bae6fd;
  border-radius: 12px;
  padding: 1rem 1.25rem;
  margin-bottom: 1.5rem;
  text-align: left;
}
.return-later-heading {
  margin: 0 0 0.35rem 0;
  font-size: 0.95rem;
  font-weight: 700;
  color: #0c4a6e;
}
.return-later-note {
  margin: 0 0 0.75rem 0;
  font-size: 0.85rem;
  color: #0369a1;
  line-height: 1.45;
}
.result-link-row {
  display: flex;
  gap: 0.5rem;
  align-items: stretch;
  flex-wrap: wrap;
}
.result-link-input {
  flex: 1 1 100%;
  min-width: 0;
  padding: 0.55rem 0.75rem;
  border-radius: 8px;
  border: 1px solid #7dd3fc;
  font-size: 0.78rem;
  font-family: ui-monospace, 'SF Mono', monospace;
  background: #fff;
  color: #0f172a;
  /* Keep the URL fully visible: wrap on word boundaries, fall back to char-break for long tokens. */
  white-space: normal;
  overflow-wrap: anywhere;
  word-break: break-all;
  line-height: 1.4;
  text-align: left;
  max-height: 4.5em;
  overflow-y: auto;
  resize: none;
}
.copy-link-btn {
  padding: 0.55rem 1rem;
  border-radius: 8px;
  font-weight: 600;
  font-size: 0.85rem;
  background: #0284c7;
  color: #fff;
  border: none;
  cursor: pointer;
  white-space: nowrap;
  flex-shrink: 0;
  align-self: flex-start;
}
.copy-link-btn:hover {
  background: #0369a1;
}

.status-section {
  margin-bottom: 1.75rem;
}

.status-indicator {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 0.6rem;
  padding: 0.55rem 1.1rem;
  border-radius: 100px;
  font-size: 0.95rem;
  font-weight: 600;
  margin-bottom: 1rem;
}

.status-processing {
  background: #eff6ff;
  color: #1d4ed8;
}

.status-queued {
  background: #fefce8;
  color: #a16207;
}

.status-queued-for-batch {
  background: #ecfeff;
  color: #0e7490;
}

.queue-notice {
  margin-top: 10px;
  padding: 10px 14px;
  background: #fefce8;
  border: 1px solid #fde047;
  border-radius: 8px;
  font-size: 0.85rem;
  color: #92400e;
  line-height: 1.5;
}

.queue-notice.batch-notice {
  background: #ecfeff;
  border-color: #67e8f9;
  color: #155e75;
}

.queue-notice.batch-notice .batch-eta {
  margin: 6px 0 0 0;
  font-size: 0.95rem;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}

.queue-notice .queue-secondary {
  margin-top: 6px;
  font-size: 0.78rem;
  opacity: 0.85;
}

.status-completed {
  background: #f0fdf4;
  color: #15803d;
}

.status-failed {
  background: #fef2f2;
  color: #b91c1c;
}

.spinner {
  width: 16px;
  height: 16px;
  border: 2px solid rgba(29, 78, 216, 0.2);
  border-top: 2px solid #1d4ed8;
  border-radius: 50%;
  animation: spin 0.8s linear infinite;
  flex-shrink: 0;
}

.status-icon {
  width: 22px;
  height: 22px;
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  font-weight: 700;
  font-size: 12px;
  flex-shrink: 0;
}

.status-icon:not(.error) {
  background: #16a34a;
  color: white;
}

.status-icon.error {
  background: #dc2626;
  color: white;
}

.actions {
  margin-bottom: 1.5rem;
}

.btn-primary {
  padding: 0.8rem 2rem;
  border-radius: 10px;
  font-weight: 600;
  font-size: 1rem;
  cursor: pointer;
  transition: all 0.2s cubic-bezier(0.4, 0, 0.2, 1);
  border: none;
  background: #1d4ed8;
  color: #ffffff;
  box-shadow: 0 2px 8px rgba(29, 78, 216, 0.3);
  letter-spacing: 0.01em;
}

.btn-primary:hover {
  background: #1e40af;
  transform: translateY(-1px);
  box-shadow: 0 4px 14px rgba(29, 78, 216, 0.38);
}

.btn-secondary {
  padding: 0.75rem 1.5rem;
  border-radius: 10px;
  font-weight: 600;
  font-size: 0.95rem;
  cursor: pointer;
  transition: all 0.2s ease;
  border: 1.5px solid #e2e8f0;
  background: #f8fafc;
  color: #334155;
  margin: 0 0.5rem;
}

.btn-secondary:hover:not(:disabled) {
  background: #f1f5f9;
  border-color: #cbd5e1;
}

.btn-secondary:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.help-text {
  color: #64748b;
  font-size: 0.875rem;
  line-height: 1.6;
  margin-bottom: 1rem;
}

/* DNA helix animation */
.dna-loader {
  position: relative;
  height: 110px;
  width: 320px;
  margin: 8px auto 0;
  perspective: 800px;
}
.dna-loader .strand { position: absolute; inset: 0; }
.dna-loader .dot {
  --count: 20;
  --gap: 16px;
  position: absolute;
  left: calc((var(--i) - 1) * var(--gap));
  width: 10px;
  height: 10px;
  border-radius: 50%;
  transform: translateY(48px) scale(0.9);
  animation: helix 1.8s linear infinite, hue 6s linear infinite;
  animation-delay: calc((var(--i) - 1) * -0.09s);
  filter: drop-shadow(0 2px 2px rgba(0,0,0,.08));
}
.dna-loader .strand.a .dot { background: #e53e3e; }
.dna-loader .strand.b .dot {
  background: #3182ce;
  animation-delay: calc((var(--i) - 1) * -0.09s - .9s);
}

@keyframes hue {
  0%   { filter: drop-shadow(0 2px 2px rgba(0,0,0,.08)); }
  25%  { background: #38a169; }
  50%  { background: #ecc94b; }
  75%  { background: #63b3ed; }
  100% { background: #fc8181; }
}

@keyframes helix {
  0%   { transform: translateY(10px)  scale(0.65) rotateY(-25deg); opacity: .45; z-index: 0; }
  25%  { transform: translateY(55px)  scale(1.0)  rotateY(0deg);   opacity: .95; z-index: 2; }
  50%  { transform: translateY(95px)  scale(0.65) rotateY(25deg);  opacity: .45; z-index: 0; }
  75%  { transform: translateY(55px)  scale(1.0)  rotateY(0deg);   opacity: .95; z-index: 2; }
  100% { transform: translateY(10px)  scale(0.65) rotateY(-25deg); opacity: .45; z-index: 0; }
}

.error-details {
  background: #fef2f2;
  border: 1px solid #fecaca;
  border-radius: 10px;
  padding: 1rem 1.25rem;
  margin-top: 1rem;
  text-align: left;
}

.error-details h4 {
  margin: 0 0 0.5rem 0;
  color: #991b1b;
  font-size: 0.875rem;
  font-weight: 600;
}

.error-details pre {
  margin: 0;
  font-size: 0.8rem;
  color: #7f1d1d;
  white-space: pre-wrap;
  word-break: break-word;
}

@keyframes spin {
  0%   { transform: rotate(0deg); }
  100% { transform: rotate(360deg); }
}

/* ── Terminal ── */

</style>
