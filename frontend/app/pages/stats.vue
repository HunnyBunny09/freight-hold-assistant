<script setup lang="ts">
const s = ref<any>(null); const error = ref('')
onMounted(async () => { try { s.value = await api('/api/stats') } catch (e) { error.value = apiError(e) } })
</script>
<template>
  <div>
    <div class="pagehead"><div><h1>Supervisor dashboard</h1><div class="sub">Response times and the most common causes</div></div></div>
    <p v-if="error" class="err">{{ error }}</p>
    <template v-if="s">
      <div class="tiles">
        <div class="tile"><div class="bar" /><div class="n">{{ s.tickets }}</div><div class="l">Tickets</div></div>
        <div class="tile" :class="s.overdue ? 'bad' : 'ok'"><div class="bar" /><div class="n">{{ s.overdue }}</div><div class="l">Overdue now</div></div>
        <div class="tile accent"><div class="bar" /><div class="n">{{ s.median_review_minutes ?? '–' }}<span v-if="s.median_review_minutes != null" class="small muted"> min</span></div><div class="l">Median review time</div></div>
        <div class="tile accent"><div class="bar" /><div class="n">{{ s.median_message_to_reply_minutes ?? '–' }}<span v-if="s.median_message_to_reply_minutes != null" class="small muted"> min</span></div><div class="l">Median message → reply</div></div>
        <div class="tile"><div class="bar" /><div class="n">{{ s.agent_drafted_share != null ? Math.round(s.agent_drafted_share * 100) + '%' : '–' }}</div><div class="l">Drafted by the assistant</div></div>
      </div>
      <div class="grid2">
        <div class="card">
          <h2>By status</h2>
          <div class="row"><span v-for="(n, k) in s.by_status" :key="k" class="pill" :class="STATUS_PILL[k]">{{ k }}: {{ n }}</span></div>
          <p class="small muted" style="margin-top:12px">Review time is measured from draft ready to approved.</p>
        </div>
        <div class="card">
          <h2>Most common causes</h2>
          <table><tr v-for="[c, n] in s.common_causes" :key="c"><td>{{ label(c) }}</td><td style="width:50%">
            <div :style="{ width: (n / s.common_causes[0][1] * 100) + '%', background: 'linear-gradient(90deg, var(--brand), var(--accent))', height: '10px', borderRadius: '5px' }" /></td><td><strong>{{ n }}</strong></td></tr></table>
        </div>
      </div>
    </template>
  </div>
</template>
