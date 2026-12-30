<script setup>
import { computed, nextTick, ref, watch } from 'vue'
import { ArrowUpRight, BookOpen, Download, Eye, FileCode2, History, Save, SquarePen, Trash2 } from 'lucide-vue-next'
import { api, taskLink, useAction } from './shared.js'
import { historyLink } from './traceLinks.js'
import { maxSkillBytes, utf8Bytes } from './skillText.js'
import { t } from './locale.js'
import {
  catalogFor, changed, dateLabel, findRevision, keyFor, kindName, markdownFor, publication, stateName,
} from './CurationDocuments.js'

const props = defineProps({
  row: Object, rows: Array, origin: String, persistent: Boolean, publishedView: Boolean,
  loading: Boolean, checkName: Function, refreshKey: Number,
})
const emit = defineEmits(['open', 'discard', 'edit', 'saved', 'back', 'busy'])
const { act, busy: writing, error } = useAction()
const busy = computed(() => props.loading || writing.value)
const pending = ref('')
const message = ref('')
const saved = computed(() => props.row.saved)
const source = computed(() => saved.value?.origin)
const published = computed(() => publication(props.row))
const viewing = computed(() => props.publishedView && !!published.value)
const draft = computed(() => viewing.value ? published.value.document : props.row.doc)
const naming = computed(() => props.row.pendingName || draft.value)
const sourceProvided = computed(() => !!(props.row.saved?.document.source || props.row.seed?.source))
const isSkill = computed(() => draft.value.kind === 'Skill')
const dirty = computed(() => changed(props.row))
const preview = ref(false)
const container = ref(null)
const markdown = computed(() => markdownFor(draft.value))
const instructionBytes = computed(() => utf8Bytes(draft.value.body))
const oversizedExport = computed(() => isSkill.value && utf8Bytes(markdown.value) > maxSkillBytes)
const problem = computed(() => {
  const doc = draft.value
  const nameIssue = props.checkName(naming.value, props.row)
  if (nameIssue) return nameIssue
  if (isSkill.value && instructionBytes.value > maxSkillBytes)
    return t('Instructions exceed the 256 KiB inline limit. Your text is intact.', 'As instruções ultrapassam 256 KiB. Seu texto foi preservado.')
  if (![doc.applies, doc.body, doc.exception, doc.source, ...(isSkill.value ? [doc.capability] : [])].every(v => v?.trim()))
    return t('Complete all fields before previewing.', 'Preencha todos os campos para conferir o rascunho.')
  if (isSkill.value && (/[<>]/.test(doc.applies) || !/^[a-z][a-z0-9.-]*$/.test(doc.capability)))
    return t('Check the capability and remove angle brackets from the description.', 'Confira a capacidade e remova < e > da descrição.')
  return ''
})
const fields = computed(() => ({
  title: t('Name', 'Nome'), version: t('Version', 'Versão'), capability: t('Capability', 'Capacidade'),
  applies: t('Applies to', 'Quando usar'), body: t('Text', 'Conteúdo'), exception: t('Limits', 'Limites'), source: t('Source', 'Origem'),
}))
const differences = computed(() => published.value
  ? Object.keys(fields.value).filter(key => props.row.doc[key] !== published.value.document[key]) : [])
const related = computed(() => {
  if (!source.value?.file || !source.value.test || saved.value.state !== 'draft' || published.value) return
  return props.rows.find(row => row !== props.row && row.doc.kind === draft.value.kind &&
    !row.saved?.blocked && row.saved?.origin?.file === source.value.file &&
    row.saved.origin.test === source.value.test && publication(row))
})
const reason = computed(() => ({
  'Awaiting owner evaluation': t('Awaiting owner evaluation', 'Aguardando avaliação do responsável'),
  'Evidence changed': t('Evidence changed', 'As evidências mudaram'),
  'Check the source, evidence and owner acceptance': t('Check the source, evidence and owner acceptance',
    'Confira a origem, as evidências e o aceite do responsável'),
})[saved.value?.blocked] || saved.value?.blocked)
const cannotRestore = computed(() => busy.value || !!pending.value || !!saved.value?.blocked || dirty.value)
watch(() => props.row, () => {
  preview.value = viewing.value || !dirty.value
  pending.value = message.value = error.value = ''
}, { immediate: true })
watch(() => props.refreshKey, () => { pending.value = message.value = '' })
watch(writing, value => emit('busy', value))
function showPreview(value) {
  if (value && problem.value) return
  if (value && props.row.pendingName) rename({})
  preview.value = value
  pending.value = message.value = ''
  nextTick(() => {
    container.value?.focus({ preventScroll: true })
    window.scrollTo(0, 0)
  })
}
// Invalid text stays editable without replacing the last valid name in the draft list.
function rename(update) {
  const row = props.row
  const { title, version } = { ...naming.value, ...update }
  const name = row.saved ? row.saved.document.name :
    title.trim() === row.seed.title && row.seed.name ? row.seed.name : keyFor(title)
  const next = { title, name, version }
  if (props.checkName(next, row)) row.pendingName = next
  else {
    row.pendingName = null
    Object.assign(row.doc, next)
  }
}
function discard() {
  emit('discard', props.row)
  pending.value = message.value = ''
  preview.value = true
}
function store(action, restore) {
  if (!props.persistent || viewing.value || busy.value) return
  const row = props.row
  const previous = row.saved
  const withdrawing = action === 'withdraw'
  const target = withdrawing ? published.value : previous
  if (action === 'save' && (row.conflict || (!restore && problem.value))) return
  if (action !== 'save' && (pending.value !== action || !target || (action === 'approve' && previous.blocked))) return
  const keepEdits = withdrawing && dirty.value
  message.value = ''
  act(async () => {
    const updated = action === 'save'
      ? await api('memory/save', { document: restore?.document ?? row.doc, previous: previous?.digest,
        previousState: previous?.state, restore: restore?.digest })
      : await api('memory/decision', { digest: target.digest, action })
    pending.value = ''
    if (keepEdits && updated.digest !== previous.digest) row.conflict = true
    if (!keepEdits) row.doc = { ...updated.document }
    row.saved = updated
    row.title = updated.document.title
    emit('saved')
    if (row !== props.row) return
    if (!keepEdits) preview.value = true
    message.value = action === 'save'
      ? t('Revision saved locally. Review it before reuse.', 'Revisão salva localmente. Revise antes de reutilizar.')
      : withdrawing ? t('Revision withdrawn. Earlier revisions remain inactive.', 'Revisão retirada. As anteriores continuam inativas.')
        : stateName(updated.state)
  })
}
</script>

<template>
  <article ref="container" class="editor cur-sheet" tabindex="-1">
    <header>
      <span class="cur-icon"><component :is="isSkill ? FileCode2 : BookOpen" :size="22" aria-hidden="true" /></span>
      <div class="cur-info">
        <small>{{ kindName(draft.kind) }} · v{{ draft.version }} · {{ origin }}</small>
        <h1>{{ draft.title.trim() || row.title }}</h1>
      </div>
      <span class="cur-status" :class="{ available: viewing || (!dirty && saved?.state === 'approve' && !saved.blocked) }">
        {{ viewing ? t('Published locally', 'Publicada localmente') : dirty ? t('Unsaved changes', 'Alterações não salvas') : stateName(saved.state) }}
      </span>
    </header>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
    <p v-if="message" role="status" class="notice">{{ message }}</p>
    <div v-if="viewing" class="receipt">
      <strong>{{ t('Published locally', 'Publicada localmente') }} · R{{ published.revision }}</strong>
        <button class="btn" type="button" @click="emit('edit'); preview = !dirty">
          {{ dirty || saved.state === 'draft' ? t('Open latest draft', 'Abrir rascunho mais recente') :
            t('Open latest revision', 'Abrir revisão mais recente') }}
        </button>
    </div>
    <template v-else>
      <div v-if="row.conflict" class="notice" role="alert">
        {{ t('A newer revision was saved elsewhere. Download your edits from the preview before discarding them.',
          'Há uma revisão mais recente. Baixe suas alterações na prévia antes de descartá-las.') }}
        <button class="btn" type="button" :disabled="busy" @click="discard">
          {{ t('Discard edits and load latest', 'Descartar edições e abrir a mais recente') }}
        </button>
      </div>
      <section v-if="saved" class="receipt">
        <div class="line">
          <strong>{{ t('Latest revision', 'Última revisão') }} {{ saved.revision }} · {{ stateName(saved.state) }}</strong>
          <small>{{ saved.author }} · {{ dateLabel(saved.created) }}</small>
        </div>
        <p v-if="saved.restoredFrom">{{ t('Restored from R', 'Restaurada de R') + findRevision(saved, saved.restoredFrom)?.revision }}</p>
        <template v-if="source">
          <div class="line">
            <a :href="taskLink(source.task)">{{ t('Open source delivery', 'Abrir entrega de origem') }} <ArrowUpRight :size="14" /></a>
            <a :href="historyLink(source.task,'evidence')">{{ t('Trace evidence', 'Rastrear evidências') }} <ArrowUpRight :size="14" /></a>
          </div>
          <p>{{ source.kind === 'document' ? t('Check the document against the task.', 'Confira o documento com a tarefa solicitada.') :
            t('Original assertion failed · Candidate passed', 'O teste falhou no original e passou na proposta') }}</p>
          <details v-if="saved.state === 'draft' && !published">
            <summary>{{ related ? t('Compare an existing item from this check', 'Comparar com o item do mesmo teste') :
              t('What should be kept?', 'O que vale preservar?') }}</summary>
            <template v-if="related">
              <p>{{ publication(related).document.title }}</p>
              <p>{{ fields.applies }} · {{ publication(related).document.applies }}</p>
              <p>{{ t('Exception', 'Exceção') }} · {{ publication(related).document.exception }}</p>
              <button class="btn" :disabled="busy" @click="emit('open', related)">{{ t('Open existing item', 'Abrir item existente') }}</button>
            </template>
            <p>{{ t('Update an existing rule or keep this suggestion separately if it covers a different case.',
              'Atualize a regra existente ou mantenha a sugestão separada se ela cobrir outro caso.') }}</p>
          </details>
        </template>
        <p v-if="reason" class="cur-warning">{{ reason }}. {{ t('Unavailable for reuse.', 'Indisponível para reuso.') }}</p>
        <template v-if="published">
          <div class="line">
            <strong>{{ t('Published locally', 'Publicada localmente') }} · R{{ published.revision }} · {{ saved.blocked ?
              t('Unavailable', 'Indisponível') : t('Available for selection', 'Disponível para seleção') }}</strong>
            <button v-if="pending !== 'withdraw'" class="text-btn" :disabled="busy || !!pending" @click="pending = 'withdraw'">
              {{ t('Withdraw revision', 'Retirar revisão') }}
            </button>
          </div>
          <details v-if="differences.length">
            <summary>{{ t('Compare published R', 'Comparar R') + published.revision + t(' with ', ' com ') +
              (dirty ? t('your edits', 'suas edições') : 'R' + saved.revision) }}</summary>
            <div v-for="key in differences" :key="key" class="comparison">
              <strong>{{ fields[key] }}</strong>
              <p><b>{{ t('Published', 'Publicada') }}</b> · {{ published.document[key] }}</p>
              <p><b>{{ dirty ? t('Unsaved', 'Sem salvar') : t('Latest', 'Mais recente') }}</b> · {{ draft[key] }}</p>
            </div>
          </details>
          <template v-if="pending === 'withdraw'">
            <p>{{ t('Remove this revision and block pending runs that use it? Earlier revisions stay inactive. Sent requests cannot be recalled.',
              'Retirar esta revisão e bloquear execuções pendentes que a usam? As anteriores continuam inativas. Solicitações enviadas não podem ser desfeitas.') }}</p>
            <div class="actions">
              <button class="btn primary" :disabled="busy" @click="store('withdraw')">{{ t('Confirm withdrawal', 'Confirmar retirada') }}</button>
              <button class="btn" :disabled="busy" @click="pending = ''">{{ t('Cancel', 'Cancelar') }}</button>
            </div>
          </template>
        </template>
        <strong v-else>{{ t('No revision published locally', 'Nenhuma revisão publicada localmente') }}</strong>
        <button v-if="['withdraw', 'dismiss'].includes(saved.state)" class="btn" :disabled="cannotRestore" @click="store('save', saved)">
          {{ t('Restore R', 'Restaurar R') + saved.revision + t(' as draft', ' como rascunho') }}
        </button>
        <details>
          <summary><History :size="15" aria-hidden="true" /> {{ t('Provenance & review history', 'Origem e histórico de revisão') }}</summary>
          <p class="hash">{{ t('Revision digest', 'Resumo da revisão') }} · {{ saved.digest }}</p>
          <dl v-if="source" class="hash">
            <template v-for="(v,k) in source" :key="k"><dt>{{ k }}</dt><dd>{{ typeof v === 'object' ? JSON.stringify(v) : v }}</dd></template>
          </dl>
          <p v-for="review in saved.reviews" :key="review.action">{{ stateName(review.action) }} · {{ review.actor }} · {{ dateLabel(review.created) }}</p>
          <details v-for="item in saved.history" :key="item.digest">
            <summary>{{ t('Revision', 'Revisão') }} {{ item.revision }} · {{ stateName(item.state || 'draft') }} · {{ item.author }}</summary>
            <p>{{ dateLabel(item.created) }} · {{ item.digest }}</p>
            <p v-if="item.restoredFrom">{{ t('Restored from R', 'Restaurada de R') + findRevision(saved, item.restoredFrom)?.revision }}</p>
            <p v-for="review in item.reviews" :key="review.action">{{ stateName(review.action) }} · {{ review.actor }} · {{ dateLabel(review.created) }}</p>
            <pre tabindex="0">{{ JSON.stringify(item.document, null, 2) }}</pre>
            <button class="btn" :disabled="cannotRestore" @click="store('save', item)">
              {{ t('Restore R', 'Restaurar R') + item.revision + t(' as draft', ' como rascunho') }}
            </button>
          </details>
        </details>
      </section>
    </template>
    <form v-if="!preview" class="stack-form" @submit.prevent="showPreview(true)">
      <div class="cur-fields">
        <label>{{ t('Name', 'Nome') }}<input :value="naming.title" required maxlength="160" :disabled="busy" @input="rename({ title: $event.target.value })" /></label>
        <label>{{ t('Version', 'Versão') }}<input :value="naming.version" required maxlength="32" :disabled="busy" @input="rename({ version: $event.target.value.trim() })" /></label>
      </div>
      <p v-if="row.pendingName" class="cur-warning" role="status">{{ problem }}</p>
      <label v-if="isSkill">{{ t('Capability', 'Capacidade') }}<input v-model.trim="draft.capability" required maxlength="160" placeholder="tests.design" :disabled="busy" /></label>
      <label>{{ isSkill ? t('When should the agent use this skill?', 'Quando o agente deve usar esta skill?') : t('Where does this apply?', 'Onde isso se aplica?') }}
        <textarea v-model="draft.applies" required rows="2" maxlength="512" :disabled="busy"></textarea>
      </label>
      <label>{{ isSkill ? t('Instructions for the agent', 'Instruções para o agente') : t('What should the team know?', 'O que a equipe precisa saber?') }}
        <textarea v-model="draft.body" required rows="7" :maxlength="isSkill ? undefined : 4096" :disabled="busy"></textarea>
      </label>
      <small v-if="isSkill">{{ t('Instructions use', 'As instruções usam') }} {{ instructionBytes }} {{ t('of', 'de') }} {{ maxSkillBytes }} {{ t('UTF-8 bytes. Model context limits apply separately.', 'bytes UTF-8. O contexto do modelo tem limite próprio.') }}</small>
      <label>{{ t('When would this be wrong?', 'Quando isso não vale?') }}<textarea v-model="draft.exception" required rows="2" maxlength="512" :disabled="busy"></textarea></label>
      <details v-if="sourceProvided">
        <summary>{{ t('Check source and revision', 'Conferir fonte e revisão') }}</summary>
        <label>{{ t('Source and revision', 'Fonte e revisão') }}<textarea v-model="draft.source" required rows="2" maxlength="512" :disabled="busy"></textarea></label>
      </details>
      <label v-else>{{ t('Source and revision', 'Fonte e revisão') }}<textarea v-model="draft.source" required rows="2" maxlength="512" :disabled="busy"></textarea></label>
      <small>{{ persistent ? t('Save a private revision after preview to keep edits. Use shareable text only.',
        'Após conferir, salve uma revisão privada para manter as edições. Use apenas texto compartilhável.') :
        t('Edits stay in this tab until reload or sign-out. Download to keep them.', 'Baixe para guardar. Recarregar ou sair apaga as edições desta aba.') }}</small>
      <p v-if="problem && !row.pendingName" role="status" class="cur-hint">{{ problem }}</p>
      <div class="cur-footer">
        <button v-if="dirty && !row.conflict" class="text-btn" type="button" :disabled="busy" @click="pending = 'discard'">
          <Trash2 :size="16" aria-hidden="true" />{{ saved ? t('Discard edits', 'Descartar alterações') : t('Discard draft', 'Descartar rascunho') }}
        </button>
        <button type="button" class="btn" :disabled="busy" @click="emit('back')">{{ t('Back', 'Voltar') }}</button>
        <button type="submit" class="btn primary" :disabled="busy || !!problem || !!pending">
          <Eye :size="16" aria-hidden="true" />{{ t('Preview draft', 'Conferir rascunho') }}
        </button>
      </div>
      <div v-if="pending === 'discard'" class="actions">
        <strong>{{ t('Lose unsaved changes?', 'Perder as alterações não salvas?') }}</strong>
        <button type="button" class="btn" :disabled="busy" @click="pending = ''">{{ t('Cancel', 'Cancelar') }}</button>
        <button type="button" class="btn" :disabled="busy" @click="discard">{{ t('Confirm discard', 'Confirmar descarte') }}</button>
      </div>
    </form>
    <div v-else class="preview">
      <div class="summary-text">
        <small>{{ fields.applies }}</small><p>{{ draft.applies }}</p>
        <small>{{ isSkill ? t('Instructions', 'Instruções') : t('Knowledge note', 'Nota de conhecimento') }}</small>
        <p tabindex="0" :aria-label="t('Draft preview', 'Prévia do rascunho')">{{ draft.body }}</p>
        <small>{{ fields.exception }}</small><p>{{ draft.exception }}</p>
        <details><summary>{{ t('Source and export format', 'Fonte e formato de exportação') }}</summary><pre tabindex="0">{{ markdown }}</pre></details>
      </div>
      <div v-if="persistent && !viewing && pending !== 'withdraw'" class="review">
        <template v-if="dirty">
          <p v-if="published">{{ t('Saving keeps the published revision available until you approve a replacement or withdraw it.',
            'A revisão publicada fica disponível até ser retirada ou substituída por outra aprovada.') }}</p>
          <button class="btn primary" :disabled="busy || row.conflict || !!problem" @click="store('save')">
            <Save :size="16" aria-hidden="true" />{{ saved ? t('Save new revision', 'Salvar nova revisão') : t('Save private revision', 'Salvar revisão privada') }}
          </button>
        </template>
        <template v-else-if="pending">
          <p v-if="pending === 'approve'">
            {{ t('Publish R', 'Publicar R') + saved.revision + t(' locally', ' localmente') }}<span v-if="published">
              {{ t('and replace R', 'e substituir R') + published.revision }}</span>{{ t('? Only this exact text can be sent when explicitly selected.',
              '? O texto só será enviado se alguém selecionar esta revisão.') }}
          </p>
          <p v-else>{{ t('Keep this revision in history only?', 'Manter esta revisão apenas no histórico?') }}
            <span v-if="published">{{ t('The published revision remains available.', 'A revisão publicada continuará disponível.') }}</span>
          </p>
          <div class="actions">
            <button class="btn primary" :disabled="busy" @click="store(pending)">
              {{ pending === 'approve' ? t('Confirm approval', 'Confirmar aprovação') : t('Confirm dismissal', 'Confirmar arquivamento') }}
            </button>
            <button class="btn" :disabled="busy" @click="pending = ''">{{ t('Cancel', 'Cancelar') }}</button>
          </div>
        </template>
        <div v-else-if="saved.state === 'draft'" class="actions">
          <button class="btn primary" :disabled="busy || !!saved.blocked" @click="pending = 'approve'">{{ t('Approve for local use', 'Aprovar para uso local') }}</button>
          <button class="btn" :disabled="busy" @click="pending = 'dismiss'">{{ t('Dismiss', 'Arquivar') }}</button>
        </div>
      </div>
      <p v-if="oversizedExport" role="status">{{ t('The full SKILL.md exceeds 256 KiB. Only Markdown download is available.',
        'O arquivo SKILL.md ultrapassa 256 KiB. Apenas o download em Markdown está disponível.') }}</p>
      <div class="actions">
        <button v-if="!viewing" class="btn" :disabled="busy" @click="showPreview(false)">
          <SquarePen :size="16" aria-hidden="true" />{{ t('Edit draft', 'Editar rascunho') }}
        </button>
        <a class="btn" :href="'data:text/markdown;charset=utf-8,' + encodeURIComponent(markdown)"
          :download="isSkill ? 'SKILL.md' : draft.name + '.md'"><Download :size="15" aria-hidden="true" />
          {{ isSkill ? t('Download SKILL.md', 'Baixar SKILL.md') : t('Download note', 'Baixar nota') }}</a>
        <a v-if="isSkill && !oversizedExport" class="btn" :href="'data:application/json;charset=utf-8,' + encodeURIComponent(catalogFor(draft, markdown))"
          :download="draft.name + '.json'">{{ t('Catalog draft', 'Rascunho para o catálogo') }}</a>
      </div>
      <small v-if="isSkill">{{ t('Catalog export starts disabled and requires review. No installation or plan changes.',
        'A exportação começa desativada e exige revisão. Nenhuma instalação ou alteração de plano.') }}</small>
    </div>
  </article>
</template>

<style scoped>
.editor { max-width: 940px; margin-inline: auto; padding: clamp(16px, 2.7vw, 32px) }
.editor:focus { outline: none }
.editor header, .line { display: flex; align-items: center; gap: 12px; flex-wrap: wrap }
.editor header { padding-bottom: 20px; border-bottom: 1px solid var(--cur-line); margin-bottom: 22px }
.editor h1 { font-size: clamp(1.35rem, 2vw, 1.7rem); margin-top: 4px; letter-spacing: -.035em }
.editor small { font-size: .85rem; color: var(--muted); line-height: 1.5 }
.editor .stack-form { gap: 18px }
.editor label:not(.inline) { font-size: .92rem }
.editor .stack-form label + small { margin-top: -11px }
.editor :is(input, textarea) { line-height: 1.55 }
.receipt, .comparison { display: grid; gap: 7px; grid-template-columns: minmax(0, 1fr) }
.receipt { padding: 16px 18px; border-radius: 14px; background: var(--subtle); font-size: .9rem; margin-bottom: 20px; line-height: 1.5 }
.receipt .line { justify-content: space-between }
.receipt .btn { justify-self: start }
.receipt a, summary { color: var(--accent); font-weight: 650; padding-block: 7px }
summary { cursor: pointer; font-size: .9rem }
.hash { font: .82rem/1.5 monospace }
.hash dd { margin: 0 0 6px; color: var(--muted) }
.summary-text p, pre, .comparison p { white-space: pre-wrap; max-height: 52vh; overflow: auto; margin: 3px 0 16px; font-size: .95rem; line-height: 1.65 }
.summary-text small { font-weight: 650 }
.preview, .review { display: grid; gap: 14px; grid-template-columns: minmax(0, 1fr) }
.review:not(:empty) { border-top: 1px solid var(--cur-line); padding-top: 16px; justify-items: start }
.editor .actions { flex-wrap: wrap }
@media (max-width: 520px) {
  .editor header { align-items: flex-start }
  .editor header .cur-info { flex-basis: calc(100% - 64px) }
  .editor .btn { flex: 1 0 min(100%, 10rem) }
}
</style>
