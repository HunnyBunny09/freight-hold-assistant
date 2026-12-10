<script setup lang="ts">
const users = ref<any[]>([]); const error = ref(''); const formError = ref('')
const form = reactive({ username: '', password: '', role: 'ops', display_name: '', email: '' })
async function load() { try { users.value = await api('/api/admin/users') } catch (e) { error.value = apiError(e) } }
async function create() {
  formError.value = ''
  if (!/^[a-zA-Z0-9_.-]{3,}$/.test(form.username)) { formError.value = 'Username: at least 3 letters/digits.'; return }
  if (form.password.length < 10) { formError.value = 'Password: at least 10 characters.'; return }
  try { await api('/api/admin/users', { method: 'POST', body: { ...form } }); Object.assign(form, { username: '', password: '', display_name: '', email: '' }); load() }
  catch (e) { formError.value = apiError(e) }
}
async function change(u: any, body: any) { try { await api(`/api/admin/users/${u.id}`, { method: 'PATCH', body }); load() } catch (e) { error.value = apiError(e) } }
onMounted(load)
</script>
<template>
  <div>
    <div class="pagehead"><div><h1>Users and roles</h1><div class="sub">Admins manage accounts and Telegram links. They cannot see ticket content or approve replies (enforced by the server).</div></div></div>
    <p v-if="error" class="err">{{ error }}</p>
    <div class="card flush"><table>
      <thead><tr><th>User</th><th>Email</th><th>Role</th><th>Active</th></tr></thead>
      <tr v-for="u in users" :key="u.id"><td>{{ u.display_name }} <span class="muted small">{{ u.username }}</span></td><td class="small">{{ u.email }}</td>
        <td><select :value="u.role" style="max-width:160px" @change="change(u, { role: ($event.target as HTMLSelectElement).value })">
          <option>ops</option><option>supervisor</option><option>admin</option></select></td>
        <td><button class="small" @click="change(u, { active: !u.active })">{{ u.active ? 'Active – disable' : 'Disabled – enable' }}</button></td></tr>
    </table></div>
    <div class="card"><h2>New user</h2>
      <div class="row">
        <input v-model="form.username" placeholder="username" style="max-width:160px" />
        <input v-model="form.display_name" placeholder="display name" style="max-width:180px" />
        <input v-model="form.email" placeholder="email (for reminders)" style="max-width:220px" />
        <select v-model="form.role" style="max-width:140px"><option>ops</option><option>supervisor</option><option>admin</option></select>
        <input v-model="form.password" type="password" placeholder="password (10+ chars)" style="max-width:200px" />
        <button class="primary" @click="create">Create</button></div>
      <p v-if="formError" class="err">{{ formError }}</p>
    </div>
  </div>
</template>
