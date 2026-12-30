<script>
// Image error events omit HTTP status. Check the authenticated route only
// after a failed load so a revoked session never looks like expiration.
export async function captureExpired(src) {
  try {
    const response = await fetch(src, { mode: 'same-origin', cache: 'no-store' })
    await response.body?.cancel()
    return response.status === 410
  } catch {
    return false
  }
}
</script>

<script setup>
import { computed } from 'vue'
import { Clock3 } from 'lucide-vue-next'
import { t } from './locale.js'

const props = defineProps({ item: Object, gone: Boolean })
const expired = computed(() => props.gone || props.item?.expired)
const date = computed(() => props.item?.expiresAt && new Date(props.item.expiresAt * 1000))
</script>

<template>
  <small v-if="date" class="capture-expiry" :class="{ expired }" role="status">
    <Clock3 :size="15" aria-hidden="true" />
    <span>{{ expired ? t('Captures expired on', 'Capturas expiradas em') : t('Captures expire on', 'Capturas válidas até') }}
      <time :datetime="date.toISOString()">{{ date.toLocaleString(t('en', 'pt-BR'), { dateStyle: 'medium', timeStyle: 'short' }) }}</time>
      <template v-if="gone"> · {{ t('Reload the task to update the review.', 'Recarregue a tarefa para atualizar a avaliação.') }}</template>
    </span>
  </small>
</template>

<style scoped>
.capture-expiry { display:flex; align-items:center; gap:6px; font-size:.86rem; line-height:1.45; margin:6px 0; color:var(--muted) }
.capture-expiry svg { flex:none }
.capture-expiry.expired { color:var(--warning, #965009); font-weight:650 }
.gallery-info .capture-expiry { color:inherit; margin:2px 0 0 }
</style>
