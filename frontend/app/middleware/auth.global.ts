// Screen guard for a smoother experience only. The backend refuses anything a role may not do.
export default defineNuxtRouteMiddleware(async (to) => {
  if (to.path === '/login') return
  const user = useUser()
  if (!user.value) {
    try { user.value = await $fetch<Me>('/api/auth/me', { credentials: 'same-origin' }) } catch { return navigateTo('/login') }
  }
  const role = user.value!.role
  if (to.path.startsWith('/admin') && role !== 'admin') return navigateTo('/')
  if ((to.path.startsWith('/audit') || to.path.startsWith('/stats')) && role !== 'supervisor') return navigateTo('/')
  if (to.path.startsWith('/tickets') && role === 'admin') return navigateTo('/admin/users')
})
