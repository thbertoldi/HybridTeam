<script setup>
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { ArrowUpRight, ChevronLeft, ChevronRight, Link2, Paperclip, Plus, X } from 'lucide-vue-next'
import ReviewAttachment from './ReviewAttachment.vue'
import CaptureExpiry from './CaptureExpiry.vue'
import ReviewGallery from './ReviewGallery.vue'
import ReviewItem from './ReviewItem.vue'
import { evidenceLink } from './evidenceLinks.js'
import { t } from './locale.js'
import { validSourceRevision, when } from './shared.js'
import { evidenceType } from './taskTypes.js'
import './delivery-review.css'

const props = defineProps({ task: Object, criterion: Object, editable: Boolean })
const emit = defineEmits(['refresh', 'editing'])
const report = computed(() => props.task.deliveryReview)
const available = computed(() => !report.value.unavailable && validSourceRevision(report.value.digest) &&
  props.task.status.executionId && props.task.status.executionId === props.task.status.run?.executionId)
const items = computed(() => available.value ? report.value.items.filter(i => i.criterion === props.criterion?.id) : [])
const expired = computed(() => report.value.items.find(i => i.criterion === props.criterion?.id && i.expired))
const full = computed(() => report.value.items.length >= report.value.limit)
const canAdd = computed(() => props.editable && available.value && !full.value)
const suggested = computed(() => (props.criterion.expected || report.value.expected || [])
  .find(kind => ['test', 'screenshots', 'flow', 'measurement'].includes(kind) || evidenceLink(kind)) || 'test')
const dialog = ref(), gallery = ref(), opener = ref(), content = ref()
const adding = ref(false), busy = ref(false), selected = ref('')
const index = computed(() => items.value.findIndex(item => item.id === selected.value))
const item = computed(() => items.value[index.value])
const kind = computed(() => item.value?.content.kind)
const isLink = computed(() => !!evidenceLink(kind.value))
const count = computed(() => items.value.length === 1 ? t('1 attachment', '1 anexo')
  : items.value.length + t(' attachments', ' anexos'))
let savedFor

async function show(edit) {
  adding.value = edit
  if (edit) emit('editing', true)
  await nextTick()
  // The history button unmounts before the dialog opens. Give it a return target.
  if (!edit && document.activeElement === document.body) opener.value?.focus({ preventScroll: true })
  dialog.value?.showModal()
  if (edit) dialog.value?.querySelector('select')?.focus()
}
function open(itemId) {
  const target = itemId ? items.value.find(i => i.id === itemId) : items.value.at(-1)
  if (!target) return
  selected.value = target.id
  return show(false)
}
function close() {
  dialog.value?.close()
  if (adding.value) emit('editing', false)
  adding.value = busy.value = false
  selected.value = ''
}
function saved() {
  savedFor = props.criterion.id
  close()
  emit('refresh')
}
watch(() => report.value.digest, async () => {
  const focus = savedFor === props.criterion?.id
  savedFor = undefined
  if (!focus) return
  await nextTick()
  if (document.activeElement === document.body) opener.value?.focus()
})
watch(selected, () => { if (content.value) content.value.scrollTop = 0 })
watch(() => props.criterion?.id, () => { if (dialog.value?.open) close() })
onBeforeUnmount(() => { if (adding.value) emit('editing', false) })
defineExpose({ open })
</script>

<template>
  <div v-if="criterion" class="criterion-evidence">
    <CaptureExpiry v-if="expired" :item="expired" />
    <span v-else-if="!available">{{ t('Attachments unavailable', 'Anexos indisponíveis') }}</span>
    <button v-else-if="items.length" ref="opener" type="button" class="icon inspect" aria-haspopup="dialog" @click="open()">
      <Paperclip :size="17" aria-hidden="true" /> {{ count }} <ArrowUpRight :size="15" aria-hidden="true" />
    </button>
    <span v-else><Paperclip :size="17" aria-hidden="true" /> {{ t('No attachments', 'Sem anexos') }}</span>
    <button v-if="canAdd" type="button" class="icon attach" aria-haspopup="dialog" @click="show(true)">
      <Plus :size="17" aria-hidden="true" /> {{ t('Add evidence', 'Anexar evidência') }}
    </button>
    <small v-else-if="editable && full">{{ t('Attachment limit reached for this execution.', 'Limite de anexos desta execução atingido.') }}</small>

    <Teleport to="body">
      <dialog ref="dialog" class="criterion-window" :class="{ adding }" aria-labelledby="criterion-window-title"
        @cancel.prevent="!busy && close()">
        <header>
          <h2 id="criterion-window-title"><Paperclip :size="20" aria-hidden="true" />
            {{ adding ? t('Add evidence', 'Anexar evidência') : t('Attachments', 'Anexos') }} · {{ criterion.id }}
          </h2>
          <button class="icon" type="button" :aria-label="t('Close', 'Fechar')" :disabled="busy" @click="close">
            <X :size="21" aria-hidden="true" />
          </button>
        </header>
        <div ref="content" class="delivery evidence-content">
          <p class="criterion-context">{{ criterion.text }}</p>
          <ReviewAttachment v-if="adding" pilot :task="task" :criterion="criterion.id" :suggested="suggested"
            :disabled="!canAdd" @busy="busy = $event" @cancel="close" @refresh="emit('refresh')" @saved="saved" />
          <template v-else-if="item">
            <div v-if="items.length > 1" class="attachment-nav">
              <button type="button" class="icon" :aria-label="t('Previous attachment', 'Anexo anterior')"
                :disabled="index === 0" @click="selected = items[index - 1].id"><ChevronLeft :size="20" /></button>
              <select v-model="selected" :aria-label="t('Choose attachment', 'Escolher anexo')">
                <option v-for="(entry, i) in items" :key="entry.id" :value="entry.id">
                  {{ i + 1 }} / {{ items.length }} · {{ entry.title }}
                </option>
              </select>
              <button type="button" class="icon" :aria-label="t('Next attachment', 'Próximo anexo')"
                :disabled="index === items.length - 1" @click="selected = items[index + 1].id"><ChevronRight :size="20" /></button>
            </div>
            <article :key="item.id" :aria-label="item.title">
              <h3 aria-live="polite">{{ item.title }}</h3>
              <div class="attachment-origin">
                <component :is="isLink ? Link2 : evidenceType(kind).icon" :size="17" aria-hidden="true" />
                <b>{{ item.runner ? 'Evidence Runner' : isLink ? t('Owner link · unverified', 'Link do responsável · sem verificação')
                  : t('Owner attachment', 'Anexo do responsável') }}</b>
                <span v-if="!item.runner">{{ item.by }}</span><span>{{ when(item.at) }}</span>
              </div>
              <ReviewItem :task-name="task.metadata.name" :item="item.id" :title="item.title" :content="item.content" :capture="item"
                :runner="item.runner" @expand="(id, side) => gallery.open(id, side)" />
              <div class="attachment-note">
                <b>{{ t('Source and conditions', 'Origem e condições') }}</b>
                <p class="preserve">{{ item.note }}</p>
              </div>
            </article>
          </template>
          <CaptureExpiry v-else-if="expired" :item="expired" />
          <p v-else-if="selected" role="alert">{{ t('Attachment unavailable. Reload the task.', 'Anexo indisponível. Recarregue a tarefa.') }}</p>
        </div>
      </dialog>
      <ReviewGallery v-if="item" ref="gallery" :key="criterion.id" :items="items" :task-name="task.metadata.name" />
    </Teleport>
  </div>
</template>

<style scoped>
.criterion-evidence, .criterion-evidence span, .criterion-window header, .criterion-window h2,
.attachment-origin, .attachment-nav { display:flex; align-items:center; gap:7px }
.criterion-evidence { container-type:inline-size; margin-top:12px; border-top:1px solid var(--line); padding-top:10px; flex-wrap:wrap;
  justify-content:space-between; color:var(--muted); font-size:.87rem }
.criterion-evidence button { min-height:40px; font-weight:650; padding:6px }
.inspect { margin-left:-6px }
.attach { margin-right:-6px }
.criterion-window { --pad:clamp(16px,3vw,30px); width:min(1060px,95vw); max-width:100vw; max-height:92dvh;
  padding:0; color:var(--ink); background:var(--surface); border:0; border-radius:20px; box-shadow:0 12px 72px -10px #12214f50 }
.criterion-window.adding { width:min(760px,95vw) }
.criterion-window[open] { display:flex; flex-direction:column }
.criterion-window::backdrop { background:#10224252; backdrop-filter:blur(6px) }
.criterion-window header { justify-content:space-between; padding:12px var(--pad); border-bottom:1px solid var(--line) }
.criterion-window h2 { font-size:1.15rem; letter-spacing:-.02em; margin:0; gap:10px }
.criterion-window svg { flex:none; color:var(--accent) }
.criterion-window .icon { width:44px; height:44px }
.evidence-content { padding:0 var(--pad) var(--pad); overflow:auto; overscroll-behavior:contain; line-height:1.5 }
.criterion-context { margin:18px 0; font-weight:550; white-space:pre-wrap }
.attachment-nav { margin-bottom:18px; gap:12px }
.attachment-nav select { border:1px solid var(--border); border-radius:10px; padding:8px 12px; height:44px;
  min-width:0; flex:1; text-overflow:ellipsis; background:var(--surface); font-size:.92rem }
.attachment-nav button { background:var(--accent-soft) }
.evidence-content h3 { font-size:1.25rem; margin:0 0 5px; letter-spacing:-.025em }
.attachment-origin { margin-bottom:20px; font-size:.9rem; color:var(--muted); flex-wrap:wrap }
.attachment-origin b { color:var(--accent) }
.attachment-origin span::before { content:'·'; margin-right:7px }
.attachment-note { margin-top:20px; padding-top:16px; border-top:1px solid var(--line); font-size:.92rem }
.attachment-note p, .evidence-content :deep(.ev-pair p) { margin:4px 0; white-space:pre-wrap }
.evidence-content :deep(.ev-pair > div) { background:var(--paper); border-radius:12px; padding:12px 16px }
.evidence-content :deep(.ev-shot img) { max-height:48dvh; object-fit:contain }
.evidence-content :deep(.attachment-form) { padding:0; margin:0; border:0; background:none }
.evidence-content :deep(.attachment-form > p:first-child) { margin:0; background:var(--paper); padding:10px 14px; border-radius:10px }
@container (max-width:300px) {
  .criterion-evidence .icon { gap:4px; padding-inline:3px; margin-inline:0 }
  .inspect svg:last-child { display:none }
}
@media (max-width:620px) {
  .criterion-window, .criterion-window.adding { width:100vw; height:100dvh; max-height:100dvh; border-radius:0 }
  .criterion-window header { padding-block:7px }
  .criterion-window h2 { font-size:1.04rem }
  .criterion-evidence { gap:2px 6px; font-size:.83rem }
  .attachment-nav { gap:6px }
}
</style>
