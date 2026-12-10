<script setup lang="ts">
const links = ref<any[]>([]); const error = ref(''); const formError = ref('')
const chat = ref(''); const party = ref('')
async function load() { try { links.value = await api('/api/admin/chat-links') } catch (e) { error.value = apiError(e) } }
async function link() {
  formError.value = ''
  chat.value = chat.value.replace(/\s+/g, ''); party.value = party.value.replace(/\s+/g, '').toUpperCase()
  if (!/^-?\d{3,20}$/.test(chat.value)) { formError.value = 'Chat id: digits only (find it in the ticket or with the bot).'; return }
  if (!/^P\d{3,6}$/.test(party.value)) { formError.value = 'Customer id looks like P1001.'; return }
  try { await api('/api/admin/chat-links', { method: 'POST', body: { chat_id: chat.value, party_id: party.value } }); chat.value = ''; party.value = ''; load() }
  catch (e) { formError.value = apiError(e) }
}
async function unlink(id: string) { try { await api(`/api/admin/chat-links/${id}`, { method: 'DELETE' }); load() } catch (e) { error.value = apiError(e) } }
onMounted(load)
</script>
<template>
  <div>
    <div class="pagehead"><div><h1>Telegram chat links</h1></div></div>
    <p class="muted small" style="max-width:820px;margin:0 0 14px">A chat gets shipment details only when it is linked to the customer that owns the shipment (POL-02 §1). Verify the person before linking. Only the chat id and the customer id are stored. Telegram is an overseas service.</p>
    <p v-if="error" class="err">{{ error }}</p>
    <div class="card"><div class="row">
      <input v-model="chat" placeholder="Telegram chat id" style="max-width:200px" />
      <input v-model="party" placeholder="Customer id (e.g. P1031)" style="max-width:200px" />
      <button class="primary" @click="link">Link</button></div>
      <p v-if="formError" class="err">{{ formError }}</p></div>
    <div class="card flush"><table>
      <thead><tr><th>Chat</th><th>Customer</th><th>Linked by</th><th>When</th><th></th></tr></thead>
      <tr v-for="l in links" :key="l.chat_id"><td>{{ l.chat_id }}</td><td>{{ l.party_id }}</td><td>{{ l.linked_by }}</td><td class="small muted">{{ fmt(l.linked_at) }}</td>
        <td><span v-if="!l.active" class="pill grey">unlinked</span><button v-else class="small danger" @click="unlink(l.chat_id)">Unlink</button></td></tr>
    </table></div>
  </div>
</template>
