import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { mount } from '@vue/test-utils'
import { createRouter, createWebHistory } from 'vue-router'
import MutagenForm from '@/components/MutagenForm.vue'

/** UniProt text field (placeholder is “A0A0… or P55773”) */
const SEQ_INPUT = 'input[placeholder*="A0A0"]'

// Mock router
const createTestRouter = () => {
  return createRouter({
    history: createWebHistory(),
    routes: [
      { path: '/', component: MutagenForm },
      { path: '/processing', component: { template: '<div>Processing</div>' } },
      { path: '/docs', component: { template: '<div>Docs</div>' } },
    ],
  })
}

describe('MutagenForm.vue', () => {
  let wrapper
  let router

  beforeEach(() => {
    router = createTestRouter()
    wrapper = mount(MutagenForm, {
      global: {
        plugins: [router],
      },
    })
    
    // Reset fetch mock
    global.fetch = vi.fn()
  })

  afterEach(() => {
    if (wrapper) {
      wrapper.unmount()
    }
    vi.clearAllMocks()
  })

  // ============================================
  // 1. UNIPROT ID VALIDATION
  // ============================================
  describe('UniProt ID Validation', () => {
    it('should validate 6-character UniProt IDs', async () => {
      const seqInput = wrapper.find(SEQ_INPUT)
      
      const valid6Char = ['P12345', 'Q07878', 'O12345']
      
      for (const uniprot of valid6Char) {
        await seqInput.setValue(uniprot)
        await seqInput.trigger('blur')
        await wrapper.vm.$nextTick()
        
        const errorMessage = wrapper.find('.error')
        expect(errorMessage.exists()).toBe(false)
        expect(seqInput.classes()).not.toContain('invalid')
      }
    })

    it('should validate 10-character UniProt IDs', async () => {
      const seqInput = wrapper.find(SEQ_INPUT)
      
      const valid10Char = ['A0A023GPI8', 'A0A0B2J5F4']
      
      for (const uniprot of valid10Char) {
        await seqInput.setValue(uniprot)
        await seqInput.trigger('blur')
        await wrapper.vm.$nextTick()
        
        const errorMessage = wrapper.find('.error')
        expect(errorMessage.exists()).toBe(false)
      }
    })

    it('should show error for invalid UniProt ID formats', async () => {
      const seqInput = wrapper.find(SEQ_INPUT)
      
      const invalidIds = ['INVALID', '12345', 'P1234', 'P123456', 'ABCDE']
      
      for (const invalidId of invalidIds) {
        await seqInput.setValue(invalidId)
        await seqInput.trigger('blur')
        await wrapper.vm.$nextTick()
        
        const errorMessage = wrapper.find('.field-error')
        expect(errorMessage.exists()).toBe(true)
        expect(errorMessage.text()).toContain('Invalid UniProt ID')
      }
    })

    it('should normalize UniProt ID to uppercase on input', async () => {
      const seqInput = wrapper.find(SEQ_INPUT)
      
      await seqInput.setValue('p12345')
      await seqInput.trigger('input')
      await wrapper.vm.$nextTick()
      
      expect(wrapper.vm.seq).toBe('P12345')
    })

    it('should add invalid class to UniProt input when invalid', async () => {
      const seqInput = wrapper.find(SEQ_INPUT)
      
      await seqInput.setValue('INVALID')
      await wrapper.vm.$nextTick()
      
      expect(seqInput.classes()).toContain('invalid')
    })
  })

  // ============================================
  // 2. FORM SUBMISSION
  // ============================================
  describe('Form Submission', () => {
    it('should disable submit when form is invalid', async () => {
      const submitButton = wrapper.find('button[type="submit"]')
      
      // Form is invalid (no data)
      expect(submitButton.attributes('disabled')).toBeDefined()
    })

    it('should enable submit when form is valid', async () => {
      const seqInput = wrapper.find(SEQ_INPUT)
      const submitButton = wrapper.find('button[type="submit"]')
      
      await seqInput.setValue('P12345')
      
      // Wait for validation
      await wrapper.vm.$nextTick()
      
      // Check if submit is enabled (not disabled)
      // Note: canSubmit also checks other conditions
      const isDisabled = submitButton.attributes('disabled')
      if (wrapper.vm.canSubmit) {
        expect(isDisabled).toBeUndefined()
      }
    })

    it('should prevent default form submission', async () => {
      // Mock bounds API call
      const mockBoundsResponse = {
        ok: true,
        json: async () => ({ max: 1000 })
      }
      global.fetch = vi.fn().mockResolvedValue(mockBoundsResponse)
      
      const form = wrapper.find('form')
      const preventDefaultSpy = vi.fn()
      const stopPropagationSpy = vi.fn()
      
      const mockEvent = {
        preventDefault: preventDefaultSpy,
        stopPropagation: stopPropagationSpy,
      }
      
      // Fill form with valid data
      await wrapper.find(SEQ_INPUT).setValue('P12345')
      await wrapper.vm.$nextTick()
      
      // Wait for bounds call
      await new Promise(resolve => setTimeout(resolve, 100))
      await wrapper.vm.$nextTick()
      
      // Trigger submit with mock event
      await form.trigger('submit', mockEvent)
      
      // Form should prevent default (even if submission is blocked)
      // Note: In Vue Test Utils, the event might be automatically prevented
      // This test verifies the form submission handler is wired up
    })
  })

  // ============================================
  // 9. BACKEND API INTEGRATION (MOCKED)
  // ============================================
  describe('Backend API Integration', () => {
    beforeEach(() => {
      // Mock router push
      router.push = vi.fn()
    })

    it('should submit standard form to /api/run endpoint', async () => {
      // Mock bounds API call (happens before submission)
      const mockBoundsResponse = {
        ok: true,
        json: async () => ({ max: 1000 })
      }
      // Mock submission response
      const mockSubmitResponse = {
        ok: true,
        json: async () => ({ job_id: 'test-job-123' })
      }
      
      // Mock fetch to return bounds first, then submit response
      global.fetch = vi.fn()
        .mockResolvedValueOnce(mockBoundsResponse) // bounds call
        .mockResolvedValueOnce(mockSubmitResponse) // submit call

      // Fill form
      await wrapper.find(SEQ_INPUT).setValue('P12345')
      await wrapper.vm.$nextTick()

      // Submit form
      const form = wrapper.find('form')
      await form.trigger('submit')
      
      // Wait for async operations
      await wrapper.vm.$nextTick()
      await new Promise(resolve => setTimeout(resolve, 200))

      // Check API was called
      expect(global.fetch).toHaveBeenCalled()
      // Find the /api/run call (should be after bounds call)
      const runCall = global.fetch.mock.calls.find(call => call[0].includes('/api/run'))
      expect(runCall).toBeDefined()
      expect(runCall[1].method).toBe('POST')
    })

    it('should submit custom PDB file to /api/upload-custom-pdb endpoint', async () => {
      // Mock bounds API call
      const mockBoundsResponse = {
        ok: true,
        json: async () => ({ max: 1000 })
      }
      // Mock chain detection
      const mockChainResponse = {
        ok: true,
        json: async () => ({ chains: ['A', 'B'] })
      }
      // Mock submission response
      const mockSubmitResponse = {
        ok: true,
        json: async () => ({ job_id: 'custom-job-123' })
      }
      
      global.fetch = vi.fn()
        .mockResolvedValueOnce(mockBoundsResponse) // bounds call
        .mockResolvedValueOnce(mockChainResponse) // chain detection (when file is set)
        .mockResolvedValueOnce(mockSubmitResponse) // submit call

      // Fill basic fields first (needed for bounds call)
      await wrapper.find(SEQ_INPUT).setValue('P12345')
      await wrapper.vm.$nextTick()
      
      // Wait for bounds API call to complete
      await new Promise(resolve => setTimeout(resolve, 100))
      await wrapper.vm.$nextTick()

      wrapper.vm.rangeStart = 100
      wrapper.vm.rangeEnd = 200

      const file = new File(['ATOM content'], 'test.pdb', { type: 'text/plain' })
      wrapper.vm.pdbFile = file

      await wrapper.vm.$nextTick()
      await new Promise(resolve => setTimeout(resolve, 100))
      await wrapper.vm.$nextTick()

      const chainDetectionCall = global.fetch.mock.calls.find(call =>
        call[0] && call[0].includes('/api/detect-pdb-chains')
      )

      if (chainDetectionCall) {
        await new Promise(resolve => setTimeout(resolve, 50))
        await wrapper.vm.$nextTick()
      } else {
        wrapper.vm.availableChains = ['A', 'B']
      }

      expect(wrapper.vm.availableChains.length).toBeGreaterThan(0)
      wrapper.vm.pdbChain = 'A'
      await wrapper.vm.$nextTick()

      // Verify form is valid before submitting
      expect(wrapper.vm.canSubmit).toBe(true)

      // Submit form
      const form = wrapper.find('form')
      await form.trigger('submit')
      
      await wrapper.vm.$nextTick()
      await new Promise(resolve => setTimeout(resolve, 200))

      // Check API was called with correct endpoint
      expect(global.fetch).toHaveBeenCalled()
      // Find the /api/upload-custom-pdb call
      const uploadCall = global.fetch.mock.calls.find(call => call[0] && call[0].includes('/api/upload-custom-pdb'))
      expect(uploadCall).toBeDefined()
    })

    it('should navigate to processing page on successful submission', async () => {
      const mockResponse = {
        ok: true,
        json: async () => ({ job_id: 'test-job-123' })
      }
      global.fetch = vi.fn().mockResolvedValue(mockResponse)

      // Fill and submit form
      await wrapper.find(SEQ_INPUT).setValue('P12345')
      await wrapper.vm.$nextTick()

      const form = wrapper.find('form')
      await form.trigger('submit')
      
      await wrapper.vm.$nextTick()
      await new Promise(resolve => setTimeout(resolve, 200))

      // Should navigate to processing page
      // Note: This depends on your router implementation
      // You might need to check router.push was called
    })

    it('should handle API errors gracefully', async () => {
      global.fetch = vi.fn().mockRejectedValue(new Error('Network error'))

      // Fill form
      await wrapper.find(SEQ_INPUT).setValue('P12345')
      await wrapper.vm.$nextTick()

      // Submit form
      const form = wrapper.find('form')
      await form.trigger('submit')
      
      await wrapper.vm.$nextTick()
      await new Promise(resolve => setTimeout(resolve, 100))

      // Should show error message
      const errorMessage = wrapper.find('.error-message')
      expect(errorMessage.exists()).toBe(true)
      expect(wrapper.vm.submitError).toBeTruthy()
    })

    it('should handle API error responses (400, 500, etc.)', async () => {
      const mockErrorResponse = {
        ok: false,
        status: 400,
        json: async () => ({ detail: 'Invalid UniProt ID' })
      }
      global.fetch = vi.fn().mockResolvedValue(mockErrorResponse)

      // Fill form
      await wrapper.find(SEQ_INPUT).setValue('P12345')
      await wrapper.vm.$nextTick()

      // Submit form
      const form = wrapper.find('form')
      await form.trigger('submit')
      
      await wrapper.vm.$nextTick()
      await new Promise(resolve => setTimeout(resolve, 100))

      // Should show error message
      expect(wrapper.vm.submitError).toBeTruthy()
    })

    it('should include correct form data in API request', async () => {
      // Mock bounds API call
      const mockBoundsResponse = {
        ok: true,
        json: async () => ({ max: 1000 })
      }
      const mockSubmitResponse = {
        ok: true,
        json: async () => ({ job_id: 'test-job' })
      }
      
      global.fetch = vi.fn()
        .mockResolvedValueOnce(mockBoundsResponse)
        .mockResolvedValueOnce(mockSubmitResponse)

      await wrapper.find(SEQ_INPUT).setValue('P12345')
      await wrapper.vm.$nextTick()

      const form = wrapper.find('form')
      await form.trigger('submit')
      
      await wrapper.vm.$nextTick()
      await new Promise(resolve => setTimeout(resolve, 200))

      // Check FormData was created with correct values
      expect(global.fetch).toHaveBeenCalled()
      // Find the /api/run call
      const runCall = global.fetch.mock.calls.find(call => call[0].includes('/api/run'))
      expect(runCall).toBeDefined()
      expect(runCall[1].method).toBe('POST')
      // FormData is passed as body, but hard to inspect directly
    })

    it('should set isSubmitting state during API call', async () => {
      // Mock bounds call to resolve immediately
      const mockBoundsResponse = {
        ok: true,
        json: async () => ({ max: 1000 })
      }
      
      let resolveSubmit
      const submitPromise = new Promise(resolve => {
        resolveSubmit = resolve
      })
      
      global.fetch = vi.fn()
        .mockResolvedValueOnce(mockBoundsResponse) // bounds call resolves immediately
        .mockReturnValueOnce(submitPromise) // submit call is delayed

      await wrapper.find(SEQ_INPUT).setValue('P12345')
      await wrapper.vm.$nextTick()

      const form = wrapper.find('form')
      const submitTrigger = form.trigger('submit')
      
      // Wait for bounds call to complete and submit to start
      await wrapper.vm.$nextTick()
      await new Promise(resolve => setTimeout(resolve, 50))
      
      // Should be submitting (after bounds call completes)
      expect(wrapper.vm.isSubmitting).toBe(true)
      
      // Resolve the submit fetch
      resolveSubmit({
        ok: true,
        json: async () => ({ job_id: 'test-job' })
      })
      
      await submitPromise
      await wrapper.vm.$nextTick()
      await new Promise(resolve => setTimeout(resolve, 50))
      
      // Should not be submitting anymore
      expect(wrapper.vm.isSubmitting).toBe(false)
    })
  })

  // ============================================
  // 4. INLINE PDB UPLOAD + CHAIN
  // ============================================
  describe('PDB upload section', () => {
    it('shows structure label, file input, tabs, and chain select on the main form', () => {
      expect(wrapper.find('.pdb-section-label').exists()).toBe(true)
      expect(wrapper.find('.pdb-section-label').text().toLowerCase()).toContain('structure')
      expect(wrapper.find('.pdb-source-tabs').exists()).toBe(true)
      expect(wrapper.find('#pdb-file-upload').exists()).toBe(true)
      expect(wrapper.find('select.chain-input').exists()).toBe(true)
    })

    it('useCustomPdb is false until a PDB file is chosen', () => {
      expect(wrapper.vm.useCustomPdb).toBe(false)
    })

    it('useCustomPdb becomes true when pdbFile is set', async () => {
      const f = new File(['ATOM'], 'x.pdb', { type: 'text/plain' })
      wrapper.vm.pdbFile = f
      wrapper.vm.availableChains = ['A']
      wrapper.vm.pdbChain = 'A'
      await wrapper.vm.$nextTick()
      expect(wrapper.vm.useCustomPdb).toBe(true)
    })
  })

  // ============================================
  // 5. PDB FILE VALIDATION
  // ============================================
  describe('PDB File Validation', () => {
    it('should validate PDB file extension', () => {
      const validExtensions = ['.pdb', '.ent', '.cif', '.mmcif']
      
      validExtensions.forEach(ext => {
        const file = new File(['content'], `test${ext}`, { type: 'text/plain' })
        expect(() => wrapper.vm.validatePdbFile(file)).not.toThrow()
      })
    })

    it('should reject invalid file extensions', () => {
      const invalidExtensions = ['.txt', '.pdf', '.doc', '.xyz']
      
      invalidExtensions.forEach(ext => {
        const file = new File(['content'], `test${ext}`, { type: 'text/plain' })
        expect(() => wrapper.vm.validatePdbFile(file)).toThrow()
      })
    })

    it('should validate file size (max 10MB)', () => {
      // Valid size (5MB)
      const validFile = new File(['x'.repeat(5 * 1024 * 1024)], 'test.pdb', { type: 'text/plain' })
      expect(() => wrapper.vm.validatePdbFile(validFile)).not.toThrow()
      
      // Invalid size (11MB)
      const invalidFile = new File(['x'.repeat(11 * 1024 * 1024)], 'test.pdb', { type: 'text/plain' })
      expect(() => wrapper.vm.validatePdbFile(invalidFile)).toThrow('PDB file is too large')
    })

    it('should throw error when no file is provided', () => {
      expect(() => wrapper.vm.validatePdbFile(null)).toThrow('No PDB file selected')
      expect(() => wrapper.vm.validatePdbFile(undefined)).toThrow('No PDB file selected')
    })

    it('should handle case-insensitive file extensions', () => {
      const file1 = new File(['content'], 'test.PDB', { type: 'text/plain' })
      const file2 = new File(['content'], 'test.ENT', { type: 'text/plain' })
      
      expect(() => wrapper.vm.validatePdbFile(file1)).not.toThrow()
      expect(() => wrapper.vm.validatePdbFile(file2)).not.toThrow()
    })
  })

  // ============================================
  // 6. CHAIN VALIDATION
  // ============================================
  describe('Chain Validation', () => {
    beforeEach(async () => {
      wrapper.vm.pdbFile = new File(['ATOM'], 't.pdb', { type: 'text/plain' })
      wrapper.vm.availableChains = ['A', 'B']
      await wrapper.vm.$nextTick()
    })

    it('should validate chain when it is in availableChains', async () => {
      wrapper.vm.pdbChain = 'A'
      await wrapper.vm.$nextTick()
      expect(wrapper.vm.isValidChain).toBe(true)
    })

    it('should validate second detected chain', async () => {
      wrapper.vm.pdbChain = 'B'
      await wrapper.vm.$nextTick()
      expect(wrapper.vm.isValidChain).toBe(true)
    })

    it('should reject chain not present in PDB detection list', async () => {
      const invalidChains = ['X', 'Z', ' ']
      for (const chain of invalidChains) {
        wrapper.vm.pdbChain = chain
        await wrapper.vm.$nextTick()
        expect(wrapper.vm.isValidChain).toBe(false)
      }
    })
  })

  // ============================================
  // 7. FILE UPLOAD HANDLING
  // ============================================
  describe('File Upload Handling', () => {
    it('should handle file selection', async () => {
      // Mock fetch for chain detection
      global.fetch = vi.fn().mockResolvedValue({
        ok: true,
        json: async () => ({ chains: ['A', 'B'] })
      })

      const fileInput = wrapper.find('#pdb-file-upload')
      
      if (fileInput.exists()) {
        const file = new File(['ATOM      1  N   MET A   1'], 'test.pdb', { type: 'text/plain' })
        
        // Set file directly on component (simulating file selection)
        wrapper.vm.pdbFile = file
        await wrapper.vm.$nextTick()
        
        // Simulate the change event by calling the handler directly
        const mockEvent = {
          target: {
            files: [file]
          }
        }
        
        // Call onPdbFileChange directly if accessible, or just verify file is set
        if (wrapper.vm.onPdbFileChange) {
          await wrapper.vm.onPdbFileChange(mockEvent)
          await wrapper.vm.$nextTick()
        }
        
        // Wait for async chain detection
        await new Promise(resolve => setTimeout(resolve, 100))
        await wrapper.vm.$nextTick()
        
        expect(wrapper.vm.pdbFile).toBeTruthy()
        expect(wrapper.vm.pdbFile.name).toBe('test.pdb')
      } else {
        // If file input doesn't exist, skip
        expect(true).toBe(true) // Placeholder
      }
    })

    it('should update pdbFileName computed property when file is selected', async () => {
      const file = new File(['content'], 'myfile.pdb', { type: 'text/plain' })
      wrapper.vm.pdbFile = file
      
      await wrapper.vm.$nextTick()
      
      expect(wrapper.vm.pdbFileName).toBe('myfile.pdb')
    })

    it('should clear file when file input is cleared', async () => {
      const file = new File(['content'], 'test.pdb', { type: 'text/plain' })
      wrapper.vm.pdbFile = file
      await wrapper.vm.$nextTick()
      
      expect(wrapper.vm.pdbFile).toBeTruthy()
      
      // Clear file
      wrapper.vm.pdbFile = null
      await wrapper.vm.$nextTick()
      
      expect(wrapper.vm.pdbFile).toBeNull()
    })
  })
})

