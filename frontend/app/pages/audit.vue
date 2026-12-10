<script setup lang="ts">
const rows = ref<any[]>([]); const error = ref(''); const filter = ref('')
onMounted(async () => { try { rows.value = await api('/api/audit', { query: { limit: 500 } }) } catch (e) { error.value = apiError(e) } })
const shown = computed(() => rows.value.filter(r => !filter.value || r.action.includes(filter.value) || (r.actor || '').includes(filter.value)))
</script>
<template>
  <div>
    <div class="pagehead"><div><h1>Audit log</h1><div class="sub">Who asked, approved and sent what</div></div>
      <span class="spacer" /><input v-model="filter" placeholder="Filter: approved, sent, ops1 …" style="max-width:260px" /></div>
    <p v-if="error" class="err">{{ error }}</p>
    <div class="card flush"><table>
      <thead><tr><th>When</th><th>Who</th><th>Action</th><th>Ticket</th><th>Details</th></tr></thead>
      <tr v-for="(r, i) in shown" :key="i"><td class="muted small">{{ fmt(r.ts) }}</td><td>{{ r.actor }}</td><td>{{ r.action.replaceAll('_', ' ') }}</td>
        <td><NuxtLink v-if="r.ticket_id" :to="`/tickets/${r.ticket_id}`">#{{ r.ticket_id }}</NuxtLink></td>
        <td class="small muted">{{ r.detail ? JSON.stringify(r.detail).slice(0, 160) : '' }}</td></tr>
    </table></div>
  </div>
</template>
