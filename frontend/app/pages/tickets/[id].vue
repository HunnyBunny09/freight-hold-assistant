<script setup lang="ts">
const route = useRoute(); const demo = useDemo(); const user = useUser()
const t = ref<any>(null); const error = ref(''); const actionError = ref(''); const busy = ref(false)
const text = ref(''); const rejectReason = ref(''); const staff = ref<any[]>([]); const reassignTo = ref('')
async function load() {
  error.value = ''
  try {
    t.value = await api(`/api/tickets/${route.params.id}`, { query: { demo: demo.value || undefined } })
    text.value = t.value.final_text || t.value.draft_text || ''
  } catch (e) { error.value = apiError(e) }
  if (user.value?.role === 'supervisor' && !staff.value.length) staff.value = await api('/api/staff').catch(() => [])
}
watch(demo, load); onMounted(load)

const waiting = computed(() => ['Pending review', 'Manual reply needed'].includes(t.value?.status))
const a = computed(() => t.value?.agent || {})
const eng = computed(() => a.value.engine || {})
const facts = computed(() => a.value.facts || {})
const sources = computed(() => a.value.sources || {})
const edited = computed(() => t.value?.draft_text && text.value.trim() !== t.value.draft_text.trim())
const tab = ref<'why' | 'timeline' | 'docs' | 'history'>('why')
const docIssues = computed(() => (eng.value.document_check?.mismatches?.length || 0) + (eng.value.document_check?.not_checked?.length || 0))
const stepNames = ['Received', 'Draft', 'Review', 'Sent']
const steps = computed(() => {
  const st = t.value?.status; const sent = !!t.value?.sent_at
  let cur = 1, stop = false
  if (st === 'Pending review' || st === 'Manual reply needed') cur = 2
  else if (st === 'Approved' || st === 'Sending') cur = 3
  else if (st === 'Sent' || (st === 'Closed' && sent)) cur = 4
  else if (st === 'Rejected' || st === 'Closed') { cur = 2; stop = true }
  return stepNames.map((n, i) => ({ n, state: stop && i === cur ? 'stop' : i < cur ? 'done' : i === cur ? 'now' : '' }))
})
const ddRows = computed(() => Object.entries(facts.value?.dd?.by_cause || {}) as [string, any][])

async function act(kind: 'approve' | 'reject' | 'close' | 'reassign') {
  actionError.value = ''
  if (kind === 'approve' && !text.value.trim()) { actionError.value = 'Write a reply first.'; return }
  if (kind === 'reject' && !rejectReason.value.trim()) { actionError.value = 'Give a reason for rejecting.'; return }
  if (kind === 'reassign' && !reassignTo.value) { actionError.value = 'Choose a person.'; return }
  busy.value = true
  try {
    const body = kind === 'approve' ? { text: text.value } : kind === 'reject' ? { reason: rejectReason.value }
      : kind === 'reassign' ? { user_id: Number(reassignTo.value) } : {}
    await api(`/api/tickets/${route.params.id}/${kind}`, { method: 'POST', body })
    await load()
  } catch (e) { actionError.value = apiError(e) } finally { busy.value = false }
}
const srcLabel = (k: string) => ({ E: 'evidence', D: 'calculation', P: 'procedure', C: 'past case (history only)' } as any)[k[0]] || 'source'
</script>

<template>
  <div v-if="error" class="err">{{ error }}</div>
  <div v-else-if="t">
    <NuxtLink to="/tickets" class="small">← All tickets</NuxtLink>
    <div class="pagehead" style="margin-top:6px">
      <div>
        <div class="row"><h1>Ticket #{{ t.id }}</h1>
          <span class="pill" :class="STATUS_PILL[t.status]">{{ t.status }}</span>
          <span v-if="t.supervisor_required" class="pill warn">needs supervisor</span>
          <span v-if="t.demo" class="pill grey">demo mode: masked</span></div>
        <div class="sub">Job <strong>{{ t.job_no || '–' }}</strong> · chat {{ t.chat_id }} · received {{ fmt(t.received_at) }} · handled by {{ t.assigned_to || '–' }}</div>
      </div>
    </div>
    <div class="steps" style="margin-bottom:18px">
      <template v-for="(st, i) in steps" :key="st.n">
        <div v-if="i" class="step-line" :class="{ done: st.state === 'done' || st.state === 'now' && steps[i-1].state === 'done' }" />
        <div class="step" :class="st.state"><span class="dot">{{ st.state === 'done' ? '✓' : st.state === 'stop' ? '✕' : i + 1 }}</span>{{ st.n }}</div>
      </template>
    </div>

    <div class="grid2">
      <div>
        <div class="card">
          <h2>Customer message</h2>
          <div class="bubble">{{ t.message_text }}</div>
          <div v-for="r in t.reasons" :key="r" class="notice" :class="{ bad: !t.draft_text }">{{ r }}</div>
          <div v-if="t.error" class="notice bad">{{ t.error }}</div>
        </div>

        <div class="card">
          <h2>{{ t.draft_text ? 'Proposed reply' : 'Reply (no draft: write it yourself)' }}
            <span v-if="t.draft_by" class="small muted" style="font-weight:500"> · drafted by {{ t.draft_by }}</span></h2>
          <template v-if="waiting && user?.role !== 'admin'">
            <textarea v-model="text" :placeholder="t.draft_text ? '' : 'Write the reply to the customer. Shipment details only if this chat is linked to the shipment owner.'" />
            <p v-if="edited" class="small muted">You changed the draft: the change is recorded.</p>
            <div class="row" style="margin-top:12px">
              <button class="primary" :disabled="busy" @click="act('approve')">{{ edited || !t.draft_text ? 'Approve edited reply & send' : 'Approve & send' }}</button>
              <span class="spacer" />
              <input v-model="rejectReason" placeholder="Reason for rejecting" style="max-width:240px" />
              <button class="danger" :disabled="busy" @click="act('reject')">Reject</button>
            </div>
          </template>
          <div v-else class="msg">{{ t.final_text || t.draft_text || '—' }}</div>
          <p v-if="actionError" class="err">{{ actionError }}</p>
          <div v-if="t.approved_by" class="small muted" style="margin-top:10px">
            Approved by {{ t.approved_by }} at {{ fmt(t.approved_at) }}<span v-if="t.edited"> (edited)</span>
            <span v-if="t.sent_at"> · sent {{ fmt(t.sent_at) }}</span>
          </div>
          <div v-if="t.rejected_by" class="small muted">Rejected by {{ t.rejected_by }}: {{ t.reject_reason }}</div>
          <details v-if="t.edit_diff" style="margin-top:8px"><summary class="small">What was changed</summary><pre class="diff">{{ t.edit_diff }}</pre></details>
          <div v-if="a.draft?.statements?.length" style="margin-top:12px">
            <h3>Each statement and its source</h3>
            <ul class="small" style="padding-left:18px;margin:0"><li v-for="(s, i) in a.draft.statements" :key="i">{{ s.text }} <span class="muted">← {{ s.sources.join(', ') }}</span></li></ul>
          </div>
        </div>

        <div class="card" v-if="Object.keys(sources).length">
          <h2>Sources</h2>
          <table>
            <tr v-for="(s, k) in sources" :key="k">
              <td style="width:40px"><strong>{{ k }}</strong></td>
              <td><span class="pill grey tag">{{ srcLabel(String(k)) }}</span>
                <a v-if="s.link" :href="s.link" target="_blank" rel="noopener"> {{ s.citation }}</a>
                <span v-else> {{ s.citation || s.ref }}<span v-if="s.date" class="muted"> · {{ s.date }}</span></span>
                <div class="small muted" style="white-space:pre-wrap">{{ String(s.text || '').slice(0, 300) }}</div>
                <div v-if="s.flags?.length" class="small"><span v-for="f in s.flags" :key="f" class="pill bad">{{ f }}</span></div>
              </td>
            </tr>
          </table>
        </div>
      </div>

      <div>
        <div class="tabs" role="tablist">
          <button :class="{ on: tab === 'why' }" @click="tab = 'why'">Why &amp; D&amp;D</button>
          <button :class="{ on: tab === 'timeline' }" @click="tab = 'timeline'">Timeline</button>
          <button :class="{ on: tab === 'docs' }" @click="tab = 'docs'">Documents<span v-if="docIssues" class="pill warn tag" style="margin-left:6px;padding:0 7px">{{ docIssues }}</span></button>
          <button :class="{ on: tab === 'history' }" @click="tab = 'history'">History</button>
        </div>

        <div v-show="tab === 'why'">
          <div class="card" v-if="eng.primary_cause">
            <h2>Why: {{ label(eng.primary_cause) }}</h2>
            <div class="kv">
              <div>Responsible</div><div>{{ eng.responsible_party }}</div>
              <div v-if="eng.secondary_causes?.length">Also</div><div v-if="eng.secondary_causes?.length">{{ eng.secondary_causes.map(label).join(', ') }}</div>
              <div>Procedure</div><div>{{ (eng.procedure_refs || []).join('; ') || '–' }}</div>
              <div>Engine decision</div><div>{{ eng.decision }} <span class="muted small">{{ (eng.decision_reasons || []).join('; ') }}</span></div>
            </div>
            <div v-for="c in eng.conflicts || []" :key="c" class="notice">{{ c }}</div>
          </div>

          <div class="card" v-if="facts.dd">
            <h2>D&amp;D (calculated in code)</h2>
            <div class="kv">
              <div>Total</div><div><strong style="font-size:17px">RM{{ Number(facts.dd.total_myr).toFixed(2) }}</strong> · {{ facts.dd.chargeable_days }} chargeable day(s)
                <span v-if="facts.dd.running" class="pill warn">running, not final</span></div>
              <div v-if="facts.dd.credit_myr">Credit note</div><div v-if="facts.dd.credit_myr">RM{{ Number(facts.dd.credit_myr).toFixed(2) }}</div>
              <div v-if="facts.dd.free_time_ends">Free time ends</div><div v-if="facts.dd.free_time_ends">{{ facts.dd.free_time_ends }}</div>
              <div>Terms</div><div class="small">{{ facts.dd.tariff }}; split per POL-01 v2 §2</div>
            </div>
            <table v-if="ddRows.length" style="margin-top:10px">
              <thead><tr><th>Cause</th><th>Days</th><th>Amount</th><th>Party</th></tr></thead>
              <tr v-for="[c, v] in ddRows" :key="c"><td>{{ label(c) }}</td><td>{{ v.days }}</td><td>RM{{ Number(v.amount_myr).toFixed(2) }}</td><td class="small">{{ v.party }}</td></tr>
            </table>
          </div>
          <div v-if="!eng.primary_cause && !facts.dd" class="card muted">No evidence analysis for this ticket (see the notes on the left).</div>
        </div>

        <div v-show="tab === 'timeline'">
          <div class="card" v-if="eng.timeline?.length">
            <h2>Timeline</h2>
            <ul class="timeline"><li v-for="(e, i) in eng.timeline" :key="i"><span class="d">{{ e.date }}</span>{{ e.event }} <span class="small muted">({{ e.source }})</span></li></ul>
          </div>
          <div v-else class="card muted">No timeline for this ticket.</div>
        </div>

        <div v-show="tab === 'docs'">
          <div class="card" v-if="eng.document_check?.mismatches?.length || eng.document_check?.not_checked?.length">
            <h2>Document check</h2>
            <div v-for="m in eng.document_check.mismatches" :key="m.detail" class="notice" :class="{ bad: m.level === 'mismatch' }">
              <strong>{{ m.field }}</strong>: {{ m.detail }} <span class="small muted">({{ m.a }} vs {{ m.b }}; {{ m.level }})</span></div>
            <div v-for="n in eng.document_check.not_checked" :key="n" class="small muted" style="margin-top:6px">Not checked: {{ n }}</div>
          </div>
          <div v-else class="card muted">No document issues recorded for this ticket.</div>
        </div>

        <div v-show="tab === 'history'">
          <div class="card" v-if="user?.role === 'supervisor' && waiting">
            <h2>Reassign</h2>
            <div class="row"><select v-model="reassignTo" style="max-width:220px"><option value="">Choose…</option>
              <option v-for="s in staff" :key="s.id" :value="s.id">{{ s.display_name || s.username }} ({{ s.role }})</option></select>
              <button :disabled="busy" @click="act('reassign')">Reassign</button></div>
          </div>
          <div class="card">
            <div class="row"><h2 style="margin:0">History</h2><span class="spacer" />
              <button v-if="['Sent','Rejected','Manual reply needed','Pending review'].includes(t.status)" class="small" :disabled="busy" @click="act('close')">Close ticket</button></div>
            <ul class="timeline" style="margin-top:12px">
              <li v-for="(h, i) in t.history" :key="i"><span class="d">{{ fmt(h.ts) }}</span>{{ h.actor }} · {{ h.action.replaceAll('_', ' ') }}
                <span v-if="h.detail?.edited" class="pill warn tag">edited</span></li>
            </ul>
            <details v-if="a.versions" class="small muted" style="margin-top:10px"><summary>Trace</summary>
              run {{ a.run_id }} · {{ a.versions.agent }} · {{ a.versions.engine }} · prompts {{ JSON.stringify(a.versions.prompts) }} · model {{ a.versions.model }} · {{ a.total_ms }} ms
              <div v-for="s in a.steps || []" :key="s.step">{{ s.step }}: {{ s.ms }} ms {{ s.by || s.outcome || '' }}</div>
            </details>
          </div>
        </div>
      </div>
    </div>
  </div>
  <p v-else class="muted">Loading…</p>
</template>
