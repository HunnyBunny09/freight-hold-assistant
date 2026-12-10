<script setup lang="ts">
const username = ref(''); const password = ref(''); const error = ref(''); const busy = ref(false)
const user = useUser()
async function submit() {
  error.value = ''
  if (!username.value || !password.value) { error.value = 'Enter your username and password.'; return }
  busy.value = true
  try {
    user.value = await api<Me>('/api/auth/login', { method: 'POST', body: { username: username.value, password: password.value } })
    navigateTo('/')
  } catch (e: any) {
    error.value = e?.status === 429 ? 'Too many attempts. Wait a minute and try again.' : 'Wrong username or password.'
  } finally { busy.value = false }
}
</script>

<template>
  <div class="login">
    <section class="brand">
      <div class="mark">
        <svg viewBox="0 0 24 24" width="28" height="28" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 17l1.5 3h15L21 17"/><path d="M5 17V9h14v8"/><path d="M9 9V5h6v4"/></svg>
      </div>
      <h2>Selat Bestari Logistics Sdn Bhd</h2>
      <p><strong>Why is my container held?</strong> Evidence, timeline and charges for every held shipment, with replies drafted for a person to approve.</p>
      <ul>
        <li>Charges calculated in code, with sources</li>
        <li>Personal data masked before any AI step</li>
        <li>Nothing is sent without your approval</li>
      </ul>
    </section>
    <section class="form">
      <div class="box">
        <h1>Sign in</h1>
        <p class="muted small">Selat Bestari Logistics Sdn Bhd · staff only</p>
        <form @submit.prevent="submit">
          <label>Username</label>
          <input v-model="username" autocomplete="username" @input="error = ''" />
          <label style="display:block;margin-top:12px">Password</label>
          <input v-model="password" type="password" autocomplete="current-password" @input="error = ''" />
          <p v-if="error" class="err">{{ error }}</p>
          <button class="primary" style="margin-top:18px;width:100%;justify-content:center;padding:11px" :disabled="busy">{{ busy ? 'Signing in…' : 'Sign in' }}</button>
        </form>
      </div>
    </section>
  </div>
</template>

<style scoped>
.login { display:grid; grid-template-columns:1.05fr 1fr; min-height:100vh; }
.brand { background:radial-gradient(1200px 500px at 0% 0%, #1b5fa8 0%, transparent 60%), linear-gradient(160deg, var(--navy), #08182b); color:#e8f0fa; padding:64px 56px; display:flex; flex-direction:column; justify-content:center; }
.mark { width:54px; height:54px; border-radius:15px; background:linear-gradient(135deg, var(--brand), var(--accent)); display:grid; place-items:center; color:#fff; margin-bottom:26px; }
.brand h2 { font-size:32px; line-height:1.15; letter-spacing:-.02em; margin:0 0 14px; color:#fff; max-width:420px; }
.brand p { color:#b8cbe2; max-width:420px; font-size:16px; }
.brand ul { margin:22px 0 0; padding:0; list-style:none; } .brand li { padding:6px 0 6px 26px; position:relative; color:#d4e2f3; }
.brand li::before { content:"✓"; position:absolute; left:0; color:var(--accent); font-weight:700; }
.form { display:grid; place-items:center; padding:32px; background:var(--bg); }
.box { width:100%; max-width:380px; background:#fff; border:1px solid var(--line); border-radius:18px; padding:32px; box-shadow:var(--shadow-l); }
@media (max-width:820px) { .login { grid-template-columns:1fr; } .brand { padding:32px 26px; } .brand h2 { font-size:24px; } .brand ul { display:none; } }
</style>
