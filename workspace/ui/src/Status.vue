<script setup>
import { labels } from './shared.js'
import { t } from './locale.js'
const states = { Processing: 'Atualizando', Clarifying: 'Responder', AwaitingConfirmation: 'Revisar pedido',
  Planned: 'Pronta para executar', Blocked: 'Revisar bloqueio', Queued: 'Na fila',
  Running: 'Em execução', Succeeded: 'Concluída', Failed: 'Falhou' }
defineProps({ value: String })
</script>
<template>
  <span class="status" :data-state="value"><i></i>{{ t(labels[value], states[value]) || value }}</span>
</template>
<style scoped>
.status[data-state="Queued"] { background: var(--info-soft); color: var(--info) }
</style>
