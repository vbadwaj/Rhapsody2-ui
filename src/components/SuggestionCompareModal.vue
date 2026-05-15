<template>
  <Teleport to="body">
    <div
      v-if="show"
      class="scm-backdrop"
      @click.self="$emit('close')"
      @keydown.esc.capture="$emit('close')"
    >
      <div class="scm-modal" role="dialog" aria-modal="true" :aria-labelledby="titleId">
        <!-- Header -->
        <div class="scm-header">
          <div class="scm-header-text">
            <h3 :id="titleId" class="scm-title">Sequence comparison</h3>
            <p class="scm-subtitle">
              Your chain vs <strong>{{ suggestion.uniprot_id }}</strong>
            </p>
          </div>
          <button type="button" class="scm-close" aria-label="Close" @click="$emit('close')">
            ✕
          </button>
        </div>

        <!-- Stats row -->
        <div class="scm-stats">
          <div class="scm-stat">
            <span class="scm-stat-label" title="Identical positions over the aligned region (HSP) only">Identity</span>
            <span class="scm-stat-val" :class="identityClass">{{ suggestion.identity }}%</span>
          </div>
          <div class="scm-stat">
            <span class="scm-stat-label">Aligned</span>
            <span class="scm-stat-val">{{ suggestion.aligned_length }} aa</span>
          </div>
          <div class="scm-stat">
            <span class="scm-stat-label">Coverage</span>
            <span class="scm-stat-val">{{ coverage }}%</span>
          </div>
          <div class="scm-stat">
            <span class="scm-stat-label">E-value</span>
            <span class="scm-stat-val scm-mono">{{ formattedEvalue }}</span>
          </div>
        </div>

        <!-- Alignment blocks -->
        <div class="scm-aln-wrap">
          <div v-if="!hasAlignment" class="scm-no-aln">
            Alignment strings not available for this hit.
          </div>
          <div v-else class="scm-blocks">
            <div
              v-for="(block, i) in alignmentBlocks"
              :key="i"
              class="scm-block"
              :style="{ '--scm-label-w': `${LABEL_W}ch`, '--scm-pos-w': `${POS_W}ch` }"
            >
              <!-- Query row -->
              <div class="scm-aln-row">
                <span class="scm-lbl scm-col-lbl">Query</span>
                <span class="scm-num scm-col-pos">{{ block.qStart }}</span>
                <span class="scm-seq-inline scm-col-seq">{{ block.query.join('') }}</span>
                <span class="scm-num scm-col-end">{{ block.qEnd }}</span>
              </div>
              <!-- Match row -->
              <div class="scm-aln-row scm-match-row">
                <span class="scm-lbl scm-col-lbl"></span>
                <span class="scm-num scm-col-pos"></span>
                <span class="scm-seq-inline scm-col-seq scm-match-line">{{ block.query.map((ch, j) => matchChar(ch, block.subject[j])).join('') }}</span>
                <span class="scm-num scm-col-end"></span>
              </div>
              <!-- Subject row -->
              <div class="scm-aln-row">
                <span class="scm-lbl scm-col-lbl">{{ suggestion.uniprot_id }}</span>
                <span class="scm-num scm-col-pos">{{ block.sStart }}</span>
                <span class="scm-seq-inline scm-col-seq">{{ block.subject.join('') }}</span>
                <span class="scm-num scm-col-end">{{ block.sEnd }}</span>
              </div>
            </div>
          </div>
          <p class="scm-hsp-note">Identity % is calculated over the aligned region shown above (best HSP), not the full protein length.</p>
        </div>

        <!-- Actions -->
        <div class="scm-actions">
          <button type="button" class="scm-btn-copy" @click="copyAlignment">
            {{ copied ? 'Copied!' : 'Copy alignment' }}
          </button>
          <button type="button" class="scm-btn-use" @click="$emit('select', suggestion.uniprot_id)">
            Use {{ suggestion.uniprot_id }}
          </button>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<script setup>
import { computed, ref } from 'vue'

const props = defineProps({
  show: { type: Boolean, default: false },
  suggestion: { type: Object, required: true },
  querySequence: { type: String, default: '' },
})

defineEmits(['close', 'select'])

const BLOCK = 60
const titleId = `scm-title-${Math.random().toString(36).slice(2, 7)}`
const copied = ref(false)
let copyTimer = null

const hasAlignment = computed(() =>
  !!(props.suggestion.query_aligned && props.suggestion.subject_aligned)
)

const coverage = computed(() => {
  if (!props.querySequence) return '—'
  const qLen = props.querySequence.length
  const qAln = props.suggestion.query_aligned || ''
  const nonGap = qAln.split('').filter(c => c !== '-').length
  return qLen > 0 ? Math.round((nonGap / qLen) * 100) : '—'
})

const formattedEvalue = computed(() => {
  const e = props.suggestion.evalue
  if (e == null) return '—'
  if (e === 0) return '0'
  if (e < 0.001) return e.toExponential(1)
  return e.toPrecision(2)
})

const identityClass = computed(() => {
  const id = Number(props.suggestion.identity)
  if (id >= 90) return 'scm-val-high'
  if (id >= 50) return 'scm-val-mid'
  return 'scm-val-low'
})

const alignmentBlocks = computed(() => {
  if (!hasAlignment.value) return []
  const q = props.suggestion.query_aligned
  const s = props.suggestion.subject_aligned
  const blocks = []
  let qPos = props.suggestion.qstart ?? 1
  let sPos = props.suggestion.sstart ?? 1
  for (let start = 0; start < q.length; start += BLOCK) {
    const qSlice = q.slice(start, start + BLOCK).split('')
    const sSlice = s.slice(start, start + BLOCK).split('')
    const qNonGap = qSlice.filter(c => c !== '-').length
    const sNonGap = sSlice.filter(c => c !== '-').length
    blocks.push({
      query: qSlice,
      subject: sSlice,
      qStart: qPos,
      qEnd: qPos + qNonGap - 1,
      sStart: sPos,
      sEnd: sPos + sNonGap - 1,
    })
    qPos += qNonGap
    sPos += sNonGap
  }
  return blocks
})

const LABEL_W = computed(() => Math.max(5, props.suggestion.uniprot_id.length))
const POS_W = computed(() => {
  const maxPos = Math.max(
    ...alignmentBlocks.value.flatMap(b => [b.qEnd, b.sEnd])
  )
  return String(maxPos).length
})

function matchChar(qCh, sCh) {
  if (qCh === '-' || sCh === '-') return ' '
  if (qCh === sCh) return '|'
  return '.'
}

function buildAlignmentText() {
  if (!hasAlignment.value) return ''
  return alignmentBlocks.value.map(b => [
    `Query  ${String(b.qStart).padStart(6)}  ${b.query.join('')}  ${b.qEnd}`,
    `            ${b.query.map((c, j) => matchChar(c, b.subject[j])).join('')}`,
    `Subj   ${String(b.sStart).padStart(6)}  ${b.subject.join('')}  ${b.sEnd}`,
    '',
  ].join('\n')).join('\n')
}

async function copyAlignment() {
  const text = [
    `Query vs ${props.suggestion.uniprot_id}`,
    `Identity: ${props.suggestion.identity}%  Aligned: ${props.suggestion.aligned_length} aa  E-value: ${formattedEvalue.value}`,
    '',
    buildAlignmentText(),
  ].join('\n')
  try {
    await navigator.clipboard.writeText(text)
    copied.value = true
    if (copyTimer) clearTimeout(copyTimer)
    copyTimer = setTimeout(() => { copied.value = false }, 2000)
  } catch { /* ignore */ }
}
</script>

<style scoped>
.scm-backdrop {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.45);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 9999;
  padding: 1rem;
}

.scm-modal {
  background: #ffffff;
  border-radius: 16px;
  box-shadow: 0 24px 60px rgba(0, 0, 0, 0.22), 0 8px 24px rgba(0, 0, 0, 0.1);
  width: min(780px, calc(100vw - 2rem));
  max-height: min(80vh, 640px);
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

/* Header */
.scm-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  padding: 1.25rem 1.5rem 1rem;
  border-bottom: 1px solid #e2e8f0;
  flex-shrink: 0;
}

.scm-title {
  margin: 0 0 0.2rem;
  font-size: 1.05rem;
  font-weight: 650;
  color: #0f172a;
  letter-spacing: -0.01em;
}

.scm-subtitle {
  margin: 0;
  font-size: 0.82rem;
  color: #64748b;
}

.scm-close {
  background: none;
  border: none;
  font-size: 1rem;
  color: #94a3b8;
  cursor: pointer;
  padding: 0.25rem 0.35rem;
  border-radius: 6px;
  line-height: 1;
  flex-shrink: 0;
  margin-top: -0.1rem;
}
.scm-close:hover { color: #475569; background: #f1f5f9; }

/* Stats row */
.scm-stats {
  display: flex;
  gap: 1.5rem;
  padding: 0.85rem 1.5rem;
  background: #f8fafc;
  border-bottom: 1px solid #e2e8f0;
  flex-shrink: 0;
  flex-wrap: wrap;
}

.scm-stat {
  display: flex;
  flex-direction: column;
  gap: 0.15rem;
}

.scm-stat-label {
  font-size: 0.7rem;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.06em;
  color: #94a3b8;
}

.scm-stat-val {
  font-size: 0.95rem;
  font-weight: 600;
  color: #1e293b;
}

.scm-val-high { color: #15803d; }
.scm-val-mid  { color: #a16207; }
.scm-val-low  { color: #b91c1c; }

/* Alignment */
.scm-aln-wrap {
  flex: 1;
  overflow-y: auto;
  overflow-x: hidden;
  padding: 1rem 1.5rem 0.5rem;
}

.scm-blocks {
  overflow-x: auto;
}

.scm-no-aln {
  color: #94a3b8;
  font-size: 0.875rem;
  padding: 1rem 0;
}

.scm-hsp-note {
  margin-top: 0.75rem;
  font-size: 0.78rem;
  color: #64748b;
  font-style: italic;
}

.scm-block {
  margin-bottom: 1.25rem;
}

.scm-aln-row {
  display: grid;
  grid-template-columns: var(--scm-label-w) var(--scm-pos-w) max-content var(--scm-pos-w);
  align-items: baseline;
  column-gap: 2ch;
  font-family: ui-monospace, 'SF Mono', Menlo, monospace;
  font-size: 0.82rem;
  line-height: 1.9;
  font-variant-ligatures: none;
  letter-spacing: 0;
}

.scm-match-row {
  opacity: 0.55;
}

.scm-lbl {
  color: #64748b;
  font-weight: 600;
}

.scm-num {
  color: #94a3b8;
}

.scm-col-lbl {
  white-space: nowrap;
}

.scm-col-pos {
  text-align: right;
  white-space: nowrap;
}

.scm-col-seq {
  white-space: nowrap;
}

.scm-col-end {
  text-align: right;
  white-space: nowrap;
}

/* Force exact character columns for visual alignment */
.scm-seq-inline {
  display: inline-block;
  white-space: nowrap;
  color: #15803d;
}

.scm-seq-inline { display: inline; }

.scm-match-line {
  color: #475569;
}

.scm-mono {
  font-family: ui-monospace, 'SF Mono', Menlo, monospace;
}

/* Residue coloring */
.c-match    { color: #15803d; }
.c-mismatch { color: #b91c1c; }
.c-gap      { color: #94a3b8; }

/* Actions */
.scm-actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 0.75rem;
  padding: 0.85rem 1.5rem;
  border-top: 1px solid #e2e8f0;
  flex-shrink: 0;
}

.scm-btn-copy {
  padding: 0.45rem 1rem;
  border-radius: 8px;
  font-size: 0.875rem;
  font-weight: 500;
  border: 1px solid #e2e8f0;
  background: #f8fafc;
  color: #475569;
  cursor: pointer;
  font-family: inherit;
  transition: background 0.15s;
}
.scm-btn-copy:hover { background: #f1f5f9; }

.scm-btn-use {
  padding: 0.45rem 1.25rem;
  border-radius: 8px;
  font-size: 0.875rem;
  font-weight: 600;
  border: none;
  background: #1e293b;
  color: #fff;
  cursor: pointer;
  font-family: inherit;
  transition: background 0.15s;
}
.scm-btn-use:hover { background: #0f172a; }
</style>
