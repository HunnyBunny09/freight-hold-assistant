<script setup lang="ts">
const route = useRoute(); const demo = useDemo(); const user = useUser()
const status = ref((route.query.status as string) || '')
const rows = ref<any[]>([]); const error = ref(''); const loading = ref(true)
async function load() {
  loading.value = true; error.value = ''
  try { rows.value = await api('/api/tickets', { query: { demo: demo.value || undefined } }) }
  catch (e) { error.value = apiError(e) } finally { loading.value = false }
}
watch(demo, load); onMounted(load)
const shown = computed(() => rows.value.filter(r => !status.value || r.status === status.value))
const count = (st: string) => rows.value.filter(r => r.status === st).length
const overdueN = computed(() => rows.value.filter(r => r.overdue).length)
const timer = setInterval(load, 30000); onBeforeUnmount(() => clearInterval(timer))
</script>

<template>
  <div>
    <div class="pagehead">
      <div><h1>Tickets</h1>
        <div class="sub">{{ user?.role === 'supervisor' ? 'All tickets' : 'Assigned to you or not yet assigned' }}</div></div>
      <span class="spacer" />
      <select v-model="status" style="width:210px">
        <option value="">All statuses</option>
        <option>Pending review</option><option>Manual reply needed</option><option>Approved</option>
        <option>Sent</option><option>Rejected</option><option>Closed</option><option>New</option><option>Processing</option>
      </select>
      <button @click="load">Refresh</button>
    </div>

    <div class="tiles">
      <button class="tile warn" :class="{ on: status === 'Pending review' }" @click="status = status === 'Pending review' ? '' : 'Pending review'">
        <div class="bar" /><div class="n">{{ count('Pending review') }}</div><div class="l">Drafts to approve</div></button>
      <button class="tile bad" :class="{ on: status === 'Manual reply needed' }" @click="status = status === 'Manual reply needed' ? '' : 'Manual reply needed'">
        <div class="bar" /><div class="n">{{ count('Manual reply needed') }}</div><div class="l">Manual reply needed</div></button>
      <div class="tile bad"><div class="bar" /><div class="n">{{ overdueN }}</div><div class="l">Overdue for review</div></div>
      <button class="tile ok" :class="{ on: status === 'Sent' }" @click="status = status === 'Sent' ? '' : 'Sent'">
        <div class="bar" /><div class="n">{{ count('Sent') }}</div><div class="l">Replies sent</div></button>
    </div>

    <p v-if="error" class="err">{{ error }}</p>
    <div class="card flush">
      <table>
        <thead><tr><th>#</th><th>Status</th><th>Job</th><th>Chat</th><th>Received</th><th>Handled by</th><th>Notes</th></tr></thead>
        <tbody>
          <tr v-for="t in shown" :key="t.id" class="click" @click="navigateTo(`/tickets/${t.id}`)">
            <td><strong>#{{ t.id }}</strong></td>
            <td><span class="pill" :class="STATUS_PILL[t.status]">{{ t.status }}</span>
              <span v-if="t.overdue" class="pill bad" style="margin-left:4px">overdue</span></td>
            <td><strong>{{ t.job_no || '–' }}</strong></td>
            <td class="muted">{{ t.chat_id }}</td>
            <td class="muted">{{ fmt(t.received_at) }}</td>
            <td>{{ t.assigned_to || '–' }}</td>
            <td class="small">
              <span v-if="t.supervisor_required" class="pill warn tag">supervisor</span>
              <span v-if="t.has_draft" class="pill tag">draft ready</span>
              <span v-if="t.reminder_sent" class="pill grey tag">reminded</span>
              <span v-if="t.reasons?.length && !t.has_draft" class="muted"> {{ t.reasons[0].split(':')[0] }}</span>
            </td>
          </tr>
          <tr v-if="!loading && !shown.length"><td colspan="7" class="muted" style="padding:28px;text-align:center">No tickets here.</td></tr>
        </tbody>
      </table>
    </div>
  </div>
</template>
