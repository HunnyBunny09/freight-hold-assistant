<script setup lang="ts">
const user = useUser()
navigateTo(user.value?.role === 'admin' ? '/admin/users' : '/tickets', { replace: true })
</script>
<template><p class="muted">Loading…</p></template>
