import { expect, afterEach, vi } from 'vitest'

// Mock window.fetch globally
global.fetch = vi.fn()

// Mock window.router if needed
// You can add more global mocks here

