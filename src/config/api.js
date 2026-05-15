/**
 * API Configuration
 * 
 * In development, this uses relative URLs (handled by Vite proxy)
 * In production, set VITE_API_BASE environment variable to your backend URL
 */
export const API_BASE = import.meta.env.VITE_API_BASE || ''

/**
 * Helper function to build API URLs
 */
export function apiUrl(path) {
  // Remove leading slash if present to avoid double slashes
  const cleanPath = path.startsWith('/') ? path : `/${path}`
  return `${API_BASE}${cleanPath}`
}

