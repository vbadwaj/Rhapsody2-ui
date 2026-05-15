<template>
  <div class="job-not-found-page">
    <div class="job-not-found-card">
      <p class="job-not-found-eyebrow">Rhapsody-2</p>
      <h1 class="job-not-found-title">Job not found</h1>
      <p class="job-not-found-lead">
        We could not find a job with this ID on <strong>this</strong> server. The ID may be mistyped, the run may have
        been removed, or the link may point at a different machine than the one serving your data.
      </p>
      <div v-if="displayJobId" class="job-not-found-id-block">
        <span class="job-not-found-id-label">You asked for</span>
        <code class="job-not-found-id">{{ displayJobId }}</code>
      </div>
      <p v-if="kindHint" class="job-not-found-kind">{{ kindHint }}</p>
      <div class="job-not-found-actions">
        <router-link to="/" class="job-not-found-btn primary">Back to home</router-link>
        <router-link
          :to="{ path: '/', query: { openResult: '1' } }"
          class="job-not-found-btn secondary"
        >Try another job ID</router-link>
      </div>
      <p class="job-not-found-foot">
        Tip: copy the full Job ID or processing link from the run that created the job, or use <strong>Open Result</strong>
        on the home page.
      </p>
    </div>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { useRoute } from 'vue-router'

const route = useRoute()

function qv(p) {
  if (p == null) return ''
  const v = Array.isArray(p) ? p[0] : p
  return String(v).trim()
}

const displayJobId = computed(() => qv(route.query.job))

const kindHint = computed(() => {
  const k = qv(route.query.kind)
  if (k === 'legacy') return 'This lookup was for a legacy UniProt run.'
  if (k === 'custom') return 'This lookup was for a custom PDB / Diamond run.'
  return ''
})
</script>

<style scoped>
.job-not-found-page {
  min-height: 100vh;
  min-height: 100dvh;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 2rem 1.25rem 3rem;
  box-sizing: border-box;
  font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', 'Inter', sans-serif;
  position: relative;
  z-index: 0;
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

.job-not-found-page::before {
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

.job-not-found-card {
  position: relative;
  z-index: 1;
  max-width: 520px;
  width: 100%;
  background: #fff;
  border-radius: 20px;
  padding: 2.25rem 2rem 2rem;
  box-shadow:
    0 1px 3px rgba(0, 0, 0, 0.06),
    0 12px 40px rgba(0, 0, 0, 0.1),
    0 0 0 1px rgba(0, 0, 0, 0.04);
  text-align: center;
}

.job-not-found-eyebrow {
  margin: 0 0 0.5rem;
  font-size: 0.75rem;
  font-weight: 600;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: #64748b;
}

.job-not-found-title {
  margin: 0 0 1rem;
  font-size: 1.75rem;
  font-weight: 700;
  letter-spacing: -0.02em;
  color: #0f172a;
}

.job-not-found-lead {
  margin: 0 0 1.25rem;
  font-size: 0.95rem;
  line-height: 1.6;
  color: #475569;
  text-align: left;
}

.job-not-found-id-block {
  margin: 0 0 1rem;
  padding: 0.85rem 1rem;
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  text-align: left;
}

.job-not-found-id-label {
  display: block;
  font-size: 0.72rem;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  color: #64748b;
  margin-bottom: 0.35rem;
}

.job-not-found-id {
  display: block;
  font-size: 0.82rem;
  word-break: break-all;
  color: #1e293b;
  font-family: ui-monospace, 'SF Mono', Menlo, monospace;
}

.job-not-found-kind {
  margin: 0 0 1.25rem;
  font-size: 0.85rem;
  color: #64748b;
  text-align: left;
}

.job-not-found-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 0.65rem;
  justify-content: center;
  margin-bottom: 1.25rem;
}

.job-not-found-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  padding: 0.55rem 1.15rem;
  border-radius: 10px;
  font-size: 0.9rem;
  font-weight: 600;
  text-decoration: none;
  cursor: pointer;
  border: none;
  transition: filter 0.15s ease, box-shadow 0.15s ease;
}

.job-not-found-btn.primary {
  background: linear-gradient(135deg, #3b82f6, #1d4ed8);
  color: #fff;
}

.job-not-found-btn.primary:hover {
  filter: brightness(1.05);
}

.job-not-found-btn.secondary {
  background: #f1f5f9;
  color: #334155;
  border: 1px solid #cbd5e1;
}

.job-not-found-btn.secondary:hover {
  background: #e2e8f0;
}

.job-not-found-foot {
  margin: 0;
  font-size: 0.8rem;
  line-height: 1.5;
  color: #94a3b8;
  text-align: left;
}
</style>
