// Staff screens. The browser only talks to this Nuxt server; /api and /files are forwarded to the
// FastAPI backend, so the session cookie (httpOnly, SameSite=Strict) stays on one address.
// Screens only hide what a role cannot do: every permission is checked again by the backend.
const backend = process.env.NUXT_BACKEND_URL || 'http://127.0.0.1:8000'

export default defineNuxtConfig({
  compatibilityDate: '2026-01-01',
  ssr: false,
  devtools: { enabled: false },
  css: ['~/assets/main.css'],
  app: { head: { title: 'Selat Bestari – Hold assistant', htmlAttrs: { lang: 'en' } } },
  routeRules: {
    '/api/**': { proxy: `${backend}/api/**` },
    '/files/**': { proxy: `${backend}/files/**` },
  },
  devServer: { port: 3000, host: '127.0.0.1' },
})
