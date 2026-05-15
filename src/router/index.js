import { createRouter, createWebHistory } from 'vue-router'

// Lazy-load components
const MutagenForm = () =>
    import ('../components/MutagenForm.vue')
const MutagenResult = () =>
    import ('../components/MutagenResult.vue')
const ProcessingPage = () =>
    import ('../components/ProcessingPage.vue')
const JobNotFoundPage = () => import('../components/JobNotFoundPage.vue')
const DocsPage = () =>
    import ('../components/DocsPage.vue')

const router = createRouter({
    history: createWebHistory(),
    routes: [
        { path: '/', name: 'Form', component: MutagenForm },
        { path: '/docs', name: 'Docs', component: DocsPage },
        {
            path: '/processing',
            name: 'Processing',
            component: ProcessingPage,
            props: r => ({ 
                job: r.query.job, 
                seq: r.query.seq, 
                uniprotId: r.query.uniprotId,
                type: r.query.type
            })
        },
        {
            path: '/results',
            name: 'Results',
            component: MutagenResult,
            props: r => ({ seq: r.query.seq })
        },
        {
            path: '/job-not-found',
            name: 'JobNotFound',
            component: JobNotFoundPage,
        },
        // Catch-all → send unknown routes back to the form
        { path: '/:pathMatch(.*)*', redirect: { name: 'Form' } }
    ],
    scrollBehavior(to, from, saved) {
        // restore previous scroll on back/forward, else go to top
        if (saved) return saved
        return { top: 0 }
    }
})

// Optional page-view metrics (append to DATA_ROOT/metrics/page_views.jsonl via API)
router.afterEach((to) => {
    const base = (import.meta.env.VITE_API_BASE || '').replace(/\/$/, '')
    const url = `${base}/api/metrics/pageview`
    const body = JSON.stringify({ path: to.path, route: to.name || '' })
    try {
        if (typeof navigator !== 'undefined' && navigator.sendBeacon) {
            const blob = new Blob([body], { type: 'application/json' })
            navigator.sendBeacon(url, blob)
            return
        }
    } catch (_) { /* fall through */ }
    fetch(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body,
        keepalive: true,
    }).catch(() => {})
})

// Same regex as in the form (6- or 10-char UniProt accession)
const UNIPROT_RX =
    /^([OPQ]\d[A-Z0-9]{3}\d|[A-NR-Z]\d[A-Z][A-Z0-9]{2}\d(?:[A-Z0-9]{3}\d)?)$/i

function firstQueryValue(param) {
    if (param == null) return ''
    const v = Array.isArray(param) ? param[0] : param
    return String(v).trim()
}

// Guard: block direct links to /results or /processing if input is missing/invalid
router.beforeEach((to) => {
    if (to.name === 'Results' || to.name === 'Processing') {
        const job = firstQueryValue(to.query.job)
        if (job) return // Allow if job ID is present (Diamond / custom jobs)

        const seq = firstQueryValue(to.query.seq)
        if (!seq || !UNIPROT_RX.test(seq)) {
            return { name: 'Form', query: { reason: 'invalid_input' } }
        }
    }
})

export default router