<script setup lang="ts">
// Floating staff chatbox: always visible bottom-right, opens a popup dialog.
// Same read-only endpoint as before (/api/chat); the server enforces the role.
const user = useUser()
const open = ref(false)
const q = ref(''); const busy = ref(false); const error = ref('')
const log = useState<{ q: string; a: any }[]>('chat-log', () => [])
const listEl = ref<HTMLElement | null>(null)
const examples = computed(() => user.value?.role === 'admin'
  ? ['What must we never promise a customer?', 'Which documents are needed for every export?']
  : ['Which tickets are overdue?', 'When should a pending import permit be escalated?',
     'Customer belum bayar duty, boleh kita advance dulu?', 'How was an empty container shortage handled before?'])

async function ask(text?: string) {
  const question = (text ?? q.value).trim()
  error.value = ''
  if (question.length < 2) { error.value = 'Type a question first.'; return }
  busy.value = true
  try {
    log.value.push({ q: question, a: await api('/api/chat', { method: 'POST', body: { question } }) })
    q.value = ''
    await nextTick()
    if (listEl.value) listEl.value.scrollTop = listEl.value.scrollHeight
  } catch (e) { error.value = apiError(e) } finally { busy.value = false }
}
function onKey(e: KeyboardEvent) { if (e.key === 'Escape') open.value = false }
onMounted(() => window.addEventListener('keydown', onKey))
onBeforeUnmount(() => window.removeEventListener('keydown', onKey))
watch(user, (u) => { if (!u) { log.value = []; open.value = false } })   // cleared on sign-out
</script>

<template>
  <div class="chat-widget">
    <section v-if="open" class="panel" role="dialog" aria-label="Ask the assistant">
      <header class="phead">
        <strong>Ask</strong>
        <span class="small muted">read-only · never approves or sends</span>
        <span class="spacer" />
        <button class="small" aria-label="Close chat" @click="open = false">✕</button>
      </header>
      <div ref="listEl" class="plist">
        <p v-if="!log.length" class="small muted">Procedures and past cases (with citations), and tickets you are allowed to see.</p>
        <div v-for="(item, i) in log" :key="i" class="entry">
          <div class="you">{{ item.q }}</div>
          <div class="small muted">Answer <span v-if="item.a.answer_by">· {{ item.a.answer_by }}</span></div>
          <div class="msg">{{ item.a.answer }}</div>
          <div v-if="item.a.citations?.length" style="margin-top:6px">
            <div v-for="c in item.a.citations" :key="c.id || c" class="small">
              <template v-if="typeof c === 'string'">{{ c }}</template>
              <template v-else><strong>{{ c.id }}</strong> <a :href="c.link" target="_blank" rel="noopener">{{ c.citation }}</a>
                <span v-if="c.history_only" class="pill grey">history, not a rule</span>
                <span v-for="f in c.flags || []" :key="f" class="pill bad">{{ f }}</span></template>
            </div>
          </div>
        </div>
        <p v-if="busy" class="small muted">Thinking…</p>
      </div>
      <div class="pfoot">
        <div class="chips small">
          <button v-for="e in examples" :key="e" class="small" :disabled="busy" @click="ask(e)">{{ e }}</button>
        </div>
        <p v-if="error" class="err">{{ error }}</p>
        <form class="row" @submit.prevent="ask()">
          <input v-model="q" placeholder="Ask your own question…" style="flex:1" @input="error = ''" />
          <button class="primary" :disabled="busy">Ask</button>
        </form>
      </div>
    </section>
    <button v-if="!open" class="fab primary" aria-label="Open chat" @click="open = true">💬 Ask</button>
  </div>
</template>

<style scoped>
.chat-widget { position:fixed; right:22px; bottom:22px; z-index:50; }
.fab { border-radius:99px; padding:13px 22px; font-weight:650; box-shadow:0 8px 22px rgba(20,88,201,.45); background:linear-gradient(135deg, var(--brand), #2a74e6); }
.panel { width:min(410px, calc(100vw - 24px)); height:min(580px, calc(100vh - 40px)); background:#fff;
  border:1px solid var(--line); border-radius:18px; box-shadow:var(--shadow-l); display:flex; flex-direction:column; overflow:hidden; }
.phead { display:flex; align-items:center; gap:8px; padding:13px 16px; background:linear-gradient(135deg, var(--navy), var(--navy-2)); color:#fff; }
.phead .muted { color:#9db6d3; } .phead button { background:rgba(255,255,255,.12); border-color:transparent; color:#fff; }
.plist { flex:1; overflow-y:auto; padding:14px; background:#f7f9fc; }
.entry { margin-bottom:16px; }
.you { background:var(--brand); color:#fff; border-radius:14px 14px 4px 14px; padding:9px 12px; margin:0 0 8px auto; width:fit-content; max-width:88%; }
.pfoot { border-top:1px solid var(--line); padding:10px 12px; background:#fff; }
.chips { display:flex; flex-wrap:wrap; gap:6px; margin-bottom:8px; max-height:100px; overflow-y:auto; }
.chips button { text-align:left; border-radius:99px; background:var(--brand-soft); border-color:transparent; color:var(--brand); font-weight:550; }
.chips button:hover { background:#d6e5ff; }
</style>
