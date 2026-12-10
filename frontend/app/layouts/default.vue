<script setup lang="ts">
const user = useUser()
const demo = useDemo()
const route = useRoute()
const counts = ref<{ waiting_for_you: number; drafts_to_approve: number } | null>(null)
let timer: any = null

async function refreshCounts() {
  if (!user.value || user.value.role === 'admin') return
  try { counts.value = await api('/api/notifications') } catch { /* shown on next refresh */ }
}
function toggleDemo() {
  demo.value = !demo.value
  try { localStorage.setItem('demo', demo.value ? '1' : '0') } catch {}
}
async function logout() {
  await api('/api/auth/logout', { method: 'POST' }).catch(() => {})
  user.value = null
  navigateTo('/login')
}
onMounted(() => { refreshCounts(); timer = setInterval(refreshCounts, 30000) })   // while working: every 30 s
onBeforeUnmount(() => clearInterval(timer))
watch(() => route.path, refreshCounts)
</script>

<template>
  <div v-if="user && route.path !== '/login'" class="shell">
    <aside class="side">
      <div class="logo">
        <span class="mark">
          <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 17l1.5 3h15L21 17"/><path d="M5 17V9h14v8"/><path d="M9 9V5h6v4"/></svg>
        </span>
        <span><strong>Selat Bestari Logistics Sdn Bhd</strong><small>Hold assistant</small></span>
      </div>
      <nav>
        <template v-if="user.role !== 'admin'">
          <NuxtLink to="/tickets">
            <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 5h16v14H4z"/><path d="M4 10h16"/></svg>
            <span>Tickets</span>
            <span v-if="counts?.waiting_for_you" class="badge" :title="`${counts.drafts_to_approve} drafts to approve`">{{ counts.waiting_for_you }}</span>
          </NuxtLink>
        </template>
        <template v-if="user.role === 'supervisor'">
          <NuxtLink to="/stats">
            <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 20V10M10 20V4M16 20v-8M22 20H2"/></svg>
            <span>Dashboard</span>
          </NuxtLink>
          <NuxtLink to="/audit">
            <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M9 11l3 3 8-8"/><path d="M20 12v7a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h9"/></svg>
            <span>Audit log</span>
          </NuxtLink>
        </template>
        <template v-if="user.role === 'admin'">
          <NuxtLink to="/admin/users">
            <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="9" cy="8" r="3.5"/><path d="M2.5 20a6.5 6.5 0 0 1 13 0"/><path d="M17 11a3 3 0 1 0 0-6M21.5 20a5.5 5.5 0 0 0-4-5.3"/></svg>
            <span>Users</span>
          </NuxtLink>
          <NuxtLink to="/admin/links">
            <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1"/><path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/></svg>
            <span>Telegram links</span>
          </NuxtLink>
        </template>
      </nav>
      <div class="foot small">Every reply is approved by a person. The AI sees masked data only.</div>
    </aside>

    <div class="main">
      <header class="top">
        <span class="role-chip">{{ user.role }}</span>
        <span class="spacer" />
        <label class="switch" title="Show masked data only (for screenshots and video)">
          <input type="checkbox" :checked="demo" @change="toggleDemo" />
          <span class="track"><span class="knob" /></span>
          <span class="small">Demo mode {{ demo ? 'ON' : 'off' }}</span>
        </label>
        <span class="who"><span class="avatar">{{ (user.display_name || user.username || '?').slice(0, 1).toUpperCase() }}</span>
          <span class="small">{{ user.display_name || user.username }}</span></span>
        <button class="small" @click="logout">Sign out</button>
      </header>
      <div v-if="counts?.drafts_to_approve && route.path !== '/tickets'" class="wrap banner">
        <div class="notice info row">
          <span>{{ counts.drafts_to_approve }} drafted repl{{ counts.drafts_to_approve === 1 ? 'y waits' : 'ies wait' }} for your approval.</span>
          <NuxtLink to="/tickets?status=Pending%20review">Open them</NuxtLink>
        </div>
      </div>
      <main class="wrap"><slot /></main>
    </div>
    <ChatWidget />
  </div>
  <main v-else><slot /></main>
</template>

<style scoped>
.shell { display:grid; grid-template-columns:236px 1fr; min-height:100vh; }
.side { background:linear-gradient(180deg, var(--navy), #0a1d33); color:var(--navy-ink); padding:20px 14px; display:flex; flex-direction:column; position:sticky; top:0; height:100vh; }
.logo { display:flex; align-items:center; gap:11px; padding:4px 8px 22px; color:#fff; }
.logo .mark { width:36px; height:36px; border-radius:10px; background:linear-gradient(135deg, var(--brand), var(--accent)); display:grid; place-items:center; color:#fff; }
.logo strong { display:block; line-height:1.25; font-size:14px; } .logo small { color:#8fa8c4; font-size:12px; }
nav { display:flex; flex-direction:column; gap:3px; }
nav a { display:flex; align-items:center; gap:11px; color:var(--navy-ink); text-decoration:none; padding:10px 12px; border-radius:10px; font-weight:550; }
nav a:hover { background:rgba(255,255,255,.07); color:#fff; }
nav a.router-link-active { background:rgba(255,255,255,.13); color:#fff; box-shadow:inset 3px 0 0 var(--accent); }
.badge { margin-left:auto; background:#ff6b57; color:#fff; border-radius:99px; font-size:11.5px; font-weight:700; padding:1px 8px; }
.foot { margin-top:auto; color:#7f98b6; padding:10px 10px 0; border-top:1px solid rgba(255,255,255,.1); line-height:1.5; }
.main { min-width:0; }
.top { display:flex; align-items:center; gap:14px; padding:11px 28px; background:rgba(255,255,255,.85); backdrop-filter:blur(8px); border-bottom:1px solid var(--line); position:sticky; top:0; z-index:5; }
.role-chip { text-transform:capitalize; background:var(--accent-soft); color:#0a7773; font-weight:650; font-size:12px; padding:3px 11px; border-radius:99px; }
.switch { display:flex; align-items:center; gap:8px; cursor:pointer; font-weight:500; }
.switch input { position:absolute; opacity:0; width:0; height:0; }
.track { width:36px; height:20px; border-radius:99px; background:#cbd5e1; position:relative; transition:background .15s; }
.knob { position:absolute; top:2px; left:2px; width:16px; height:16px; border-radius:50%; background:#fff; transition:left .15s; box-shadow:0 1px 3px rgba(0,0,0,.3); }
.switch input:checked + .track { background:var(--brand); } .switch input:checked + .track .knob { left:18px; }
.switch input:focus-visible + .track { outline:3px solid rgba(20,88,201,.35); }
.who { display:flex; align-items:center; gap:8px; }
.avatar { width:28px; height:28px; border-radius:50%; background:var(--brand-soft); color:var(--brand); display:grid; place-items:center; font-weight:700; font-size:13px; }
.banner { padding-bottom:0; padding-top:18px; } .banner + .wrap { padding-top:14px; }
@media (max-width:860px) {
  .shell { grid-template-columns:1fr; } .side { position:static; height:auto; flex-direction:row; align-items:center; padding:10px 12px; gap:10px; overflow-x:auto; }
  .logo { padding:0 8px 0 0; } .logo small, .foot { display:none; } nav { flex-direction:row; } .wrap { padding:18px 14px 80px; }
}
</style>
