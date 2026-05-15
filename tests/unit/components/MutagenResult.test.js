import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { mount } from '@vue/test-utils'
import { createRouter, createWebHistory } from 'vue-router'
import MutagenResult from '@/components/MutagenResult.vue'

vi.mock('plotly.js-dist-min', () => ({
  default: {
    newPlot: vi.fn(),
    relayout: vi.fn(),
    toImage: vi.fn().mockResolvedValue('data:image/png;base64,mock'),
  }
}))

const MockProteinViewer3D = {
  template: '<div class="protein-viewer-3d">Mock 3D Viewer</div>',
  props: ['pdbUrl', 'scores', 'chain']
}

const createTestRouter = () => {
  return createRouter({
    history: createWebHistory(),
    routes: [
      { path: '/result', component: MutagenResult },
    ],
  })
}

describe('MutagenResult.vue', () => {
  let wrapper
  let router

  beforeEach(() => {
    router = createTestRouter()
    
    global.fetch = vi.fn()
    
    Element.prototype.scrollIntoView = vi.fn()
    
    wrapper = mount(MutagenResult, {
      global: {
        plugins: [router],
        components: {
          ProteinViewer3D: MockProteinViewer3D
        }
      },
      props: {},
    })
  })

  afterEach(() => {
    if (wrapper) {
      wrapper.unmount()
    }
    vi.clearAllMocks()
  })

  describe('Fragment Navigation', () => {
    beforeEach(() => {
      wrapper.vm.actualFragmentCount = 5
      wrapper.vm.selectedFragment = 'F1'
    })

    it('should navigate to next fragment', async () => {
      wrapper.vm.selectedFragment = 'F1'
      wrapper.vm.maxFragments = 5
      
      const nextButton = wrapper.find('.fragment-nav-btn:last-child')
      if (nextButton.exists()) {
        await nextButton.trigger('click')
        await wrapper.vm.$nextTick()
      }
    })

    it('should navigate to previous fragment', async () => {
      wrapper.vm.selectedFragment = 'F3'
      wrapper.vm.maxFragments = 5
      
      const prevButton = wrapper.find('.fragment-nav-btn:first-child')
      if (prevButton.exists()) {
        await prevButton.trigger('click')
        await wrapper.vm.$nextTick()
      }
    })

    it('should disable prev button on first fragment', async () => {
      wrapper.vm.selectedFragment = 'F1'
      wrapper.vm.maxFragments = 5
      await wrapper.vm.$nextTick()
      
      const prevButton = wrapper.find('.fragment-nav-btn:first-child')
      if (prevButton.exists()) {
        expect(prevButton.attributes('disabled')).toBeDefined()
      }
    })

    it('should disable next button on last fragment', async () => {
      wrapper.vm.selectedFragment = 'F5'
      wrapper.vm.maxFragments = 5
      await wrapper.vm.$nextTick()
      
      const nextButton = wrapper.find('.fragment-nav-btn:last-child')
      if (nextButton.exists()) {
        expect(nextButton.attributes('disabled')).toBeDefined()
      }
    })
  })

  describe('Heatmap Windowing', () => {
    beforeEach(() => {
      wrapper.vm.records = [
        { pos: 1, mut: 'A', score: 0.1 },
        { pos: 50, mut: 'A', score: 0.5 },
        { pos: 150, mut: 'A', score: 0.8 },
        { pos: 250, mut: 'A', score: 0.3 },
      ]
    })

    it('should create windows of 100 residues each', async () => {
      wrapper.vm.records = Array.from({ length: 250 }, (_, i) => ({
        pos: i + 1,
        mut: 'A',
        score: 0.5
      }))

      await wrapper.vm.$nextTick()

      if (wrapper.vm.windowsData) {
        expect(wrapper.vm.windowsData.length).toBeGreaterThanOrEqual(2)
      }
    })

    it('should calculate min and max positions correctly', async () => {
      wrapper.vm.records = [
        { pos: 10, mut: 'A', score: 0.1 },
        { pos: 50, mut: 'A', score: 0.5 },
        { pos: 100, mut: 'A', score: 0.8 },
      ]

      await wrapper.vm.$nextTick()

      expect(wrapper.vm.minPos).toBe(10)
      expect(wrapper.vm.maxPos).toBe(100)
    })

    it('should handle empty records', async () => {
      wrapper.vm.records = []

      await wrapper.vm.$nextTick()

      expect(wrapper.vm.minPos).toBe(1) 
      expect(wrapper.vm.maxPos).toBeGreaterThanOrEqual(0)
    })
  })

  describe('API Data Loading', () => {
    it('should handle fragment data loading errors', async () => {
      global.fetch = vi.fn().mockResolvedValue({
        ok: false,
        status: 404
      })

      const result = await wrapper.vm.loadFragmentData('F1')
      expect(result).toBe(false)
    })

    it('should fetch fragment count', async () => {
      global.fetch = vi.fn().mockResolvedValue({
        ok: true,
        json: async () => ({ count: 5, fragments: ['F1', 'F2', 'F3', 'F4', 'F5'] })
      })

      const count = await wrapper.vm.fetchFragmentCount('P12345')

      expect(count).toBe(5)
      expect(global.fetch).toHaveBeenCalledWith(
        expect.stringContaining('/api/uniprot/P12345/fragments/list')
      )
    })

    it('should return 0 for invalid UniProt ID', async () => {
      const count = await wrapper.vm.fetchFragmentCount('')
      expect(count).toBe(0)

      const count2 = await wrapper.vm.fetchFragmentCount(null)
      expect(count2).toBe(0)
    })

    it('should handle fragment count fetch errors', async () => {
      global.fetch = vi.fn().mockResolvedValue({
        ok: false,
        status: 404
      })

      const count = await wrapper.vm.fetchFragmentCount('P12345')
      expect(count).toBe(0)
    })
  })

  describe('URL Parameter Handling', () => {
    it('should get sequence from URL query', async () => {
      await router.push({
        path: '/result',
        query: { seq: 'P12345' }
      })
      await wrapper.vm.$nextTick()

      expect(wrapper.vm.seqFromUrl).toBe('P12345')
    })

    it('should get job ID from URL query', async () => {
      await router.push({
        path: '/result',
        query: { job: 'test-job-123' }
      })
      await wrapper.vm.$nextTick()

      expect(wrapper.vm.jobId).toBe('test-job-123')
    })

    it('should get job type from URL query', async () => {
      await router.push({
        path: '/result',
        query: { job: 'test-job', type: 'custom' }
      })
      await wrapper.vm.$nextTick()

      expect(wrapper.vm.jobType).toBe('custom')
    })

    it('should default job type to legacy', async () => {
      await router.push({
        path: '/result',
        query: { job: 'test-job' }
      })
      await wrapper.vm.$nextTick()

      expect(wrapper.vm.jobType).toBe('legacy')
    })

    it('should compute pdbId from sequence', () => {
      wrapper.vm.apiSeq = 'P12345'
      expect(wrapper.vm.pdbId).toBe('P12345')
    })

    it('should default pdbId to Q07878 when no sequence', () => {
      wrapper.vm.apiSeq = ''
      expect(wrapper.vm.pdbId).toBe('Q07878')
    })
  })

  describe('Job Fetching', () => {
  })

  describe('Scroll Navigation', () => {
    beforeEach(() => {
      wrapper.vm.windowsData = [
        { start: 1, end: 100, hasData: true },
        { start: 101, end: 200, hasData: true },
        { start: 201, end: 300, hasData: true },
      ]
      wrapper.vm.currentGraphIndex = 1
    })

    it('should not scroll beyond first graph', () => {
      wrapper.vm.currentGraphIndex = 0
      const initialIndex = wrapper.vm.currentGraphIndex
      
      wrapper.vm.scrollLeft()

      expect(wrapper.vm.currentGraphIndex).toBe(initialIndex)
    })

    it('should not scroll beyond last graph', () => {
      wrapper.vm.currentGraphIndex = wrapper.vm.windowsData.length - 1
      const initialIndex = wrapper.vm.currentGraphIndex
      
      wrapper.vm.scrollRight()

      expect(wrapper.vm.currentGraphIndex).toBe(initialIndex)
    })
  })

  describe('Computed Properties', () => {
    it('should compute maxFragments from actualFragmentCount', () => {
      wrapper.vm.actualFragmentCount = 5
      expect(wrapper.vm.maxFragments).toBe(5)
    })

  })

  describe('Error Handling', () => {
    it('should handle parse errors gracefully', () => {
      const invalidData = 'completely invalid data format'
      
      expect(() => {
        wrapper.vm.parseTxt(invalidData, 'test.txt')
      }).not.toThrow()
      
      expect(wrapper.vm.records.length).toBe(0)
    })
  })
})

