<script setup>
import { computed, ref, watch } from 'vue'
import { ArrowRight, BookOpen, Check, Eye, GitBranch, LoaderCircle, Settings2 } from 'lucide-vue-next'
import ConnectionIcon from './ConnectionIcon.vue'
import { catalogLink } from './shared.js'
import { t } from './locale.js'

const props = defineProps({
  provider: Object, session: Object, busy: Boolean, connections: Array, error: String,
})
const emit = defineEmits(['cancel', 'save', 'existing', 'edit'])
const index = ref(0)
const choice = computed(() => props.provider.choices[index.value])
const entry = computed(() => choice.value?.entry)
const site = computed(() => choice.value?.site)
const isPublic = computed(() => site.value?.publicReadOnly === true)
const jira = computed(() => props.provider.kind === 'jira')
const git = computed(() => props.provider.kind === 'git')
const host = computed(() => props.provider.kind === 'github' ? 'github.com' : 'gitlab.com')
const path = ref('')
const branch = ref('')
const alias = ref(null)
watch(index, () => {
  path.value = branch.value = ''
  alias.value = null
  emit('edit')
})
const project = computed(() => {
  if (!isPublic.value) return entry.value?.project || choice.value?.repo || ''
  const input = path.value.trim()
  const prefix = 'https://' + host.value + '/'
  const slug = input.toLowerCase().startsWith(prefix) ? input.slice(prefix.length) : input
  return slug.replace(/\/$/, '').replace(/\.git$/i, '')
})
const refName = computed(() => entry.value?.ref ?? branch.value.trim())
const errorHint = computed(() => {
  const slug = project.value
  if (isPublic.value && path.value.trim() && (!/^[\w.-]+(?:\/[\w.-]+)+$/.test(slug) ||
      slug.length > 220 || slug.split('/').some(part => ['.', '..', '-'].includes(part)) ||
      (props.provider.kind === 'github' && slug.split('/').length !== 2)))
    return t('Use a repository path or a clean HTTPS link from ', 'Use um caminho ou link HTTPS de repositório em ') + host.value + '.'
  if (!entry.value && refName.value && (!/^[\w.-]+(?:\/[\w.-]+)*$/.test(refName.value) ||
      /^-|\.\.|\.$/.test(refName.value)))
    return t('Enter a branch such as main or release/v2.', 'Use uma branch como main ou release/v2.')
  return ''
})
const existing = computed(() => props.connections.find(c =>
  (c.site === site.value?.id || (isPublic.value && c.site === props.provider.kind)) &&
  (isPublic.value ? c.project.toLowerCase() === project.value.toLowerCase() : c.project === project.value) &&
  (c.ref === refName.value || (isPublic.value && !refName.value))
))
const suggested = computed(() => {
  if (!project.value || errorHint.value) return ''
  const suffix = refName.value ? ' · ' + refName.value : ''
  return (props.provider.name + ' · ' + project.value + suffix).slice(0, 90)
})
const name = computed(() => (alias.value ?? suggested.value).trim())
const conflict = computed(() => props.connections.some(c => c.name.toLowerCase() === name.value.toLowerCase()))
const config = computed(() => {
  if (!props.session.curate)
    return t('Ask a project connection manager to connect this source.', 'Peça a quem gerencia as conexões do projeto para conectar essa origem.')
  if (props.session.codexPilot) {
    if (['github', 'gitlab'].includes(props.provider.kind))
      return t('Ask the operator to start this pilot with HT_PUBLIC_FORGES=1 for public repositories.',
        'Peça ao operador para iniciar o piloto com HT_PUBLIC_FORGES=1 para ler repositórios públicos.')
    return t('This provider requires a managed workspace. ', 'Este provedor requer um ambiente gerenciado. ') +
      (git.value ? t('Ask the operator to register a local repository.', 'Peça ao operador para cadastrar um repositório local.')
        : t('The operator registers the site, then a reviewer checks the catalog integration.',
          'O operador cadastra o servidor e um revisor verifica a integração no catálogo.'))
  }
  if (git.value) return t('Ask the operator to register a local repository for this project.',
    'Peça ao operador para cadastrar um repositório local neste projeto.')
  return (props.provider.configured ? '' : t('Ask the operator to register the provider first. ', 'Peça ao operador para cadastrar o provedor. ')) +
    (jira.value ? t('An approved integration must specify the Jira site and project key.',
      'A integração aprovada deve indicar o site e a chave do projeto Jira.')
      : t('Use a catalog integration approved for this repository and branch.',
        'Use uma integração do catálogo aprovada para o repositório e a branch.'))
})
function save() {
  if (existing.value) return emit('existing', existing.value)
  if (!project.value || !name.value || errorHint.value || conflict.value || props.busy) return
  emit('save', { name: name.value, site: site.value.id, project: project.value, ref: refName.value,
    catalogRevision: entry.value?.catalogRevision || null })
}
</script>

<template>
  <section class="cx-sheet cx-editor" aria-labelledby="cx-title" @keydown.esc.prevent="!busy && emit('cancel')">
    <header class="cx-line">
      <ConnectionIcon :kind="provider.kind" :size="28" />
      <h2 id="cx-title" tabindex="-1">{{ choice && session.curate ? t('Connect to ', 'Conectar ao ') : '' }}{{ provider.name }}</h2>
      <span v-if="choice" class="cx-read"><Eye :size="17" />{{ t('Read only', 'Somente leitura') }}</span>
    </header>
    <form v-if="choice && session.curate" @submit.prevent="save" @input="emit('edit')">
      <fieldset :disabled="busy">
        <label v-if="provider.choices.length > 1">
          {{ t('Source', 'Origem') }}
          <select v-model="index">
            <option v-for="(opt, i) in provider.choices" :key="i" :value="i">
              {{ opt.site.publicReadOnly ? t('Public repository', 'Repositório público') :
                opt.entry ? (session.codexPilot ? t('Pilot repository', 'Repositório do piloto') : opt.entry.displayName) +
                  ' · ' + opt.entry.project + (opt.entry.ref ? ' / ' + opt.entry.ref : '') : opt.site.name + ' · ' + opt.repo }}
            </option>
          </select>
        </label>
        <div class="cx-fields" :class="{ 'cx-single': jira }">
          <label v-if="isPublic">{{ t('Public repository', 'Repositório público') }}
            <input v-model="path" @blur="!errorHint && (path = project)" :placeholder="host === 'github.com' ? 'octocat/Hello-World' : 'gitlab-org/gitlab'"
              maxlength="250" spellcheck="false" autocapitalize="none" autocomplete="off" required aria-describedby="cx-help" />
          </label>
          <div v-else class="cx-value">{{ jira ? t('Project key', 'Chave do projeto') : t('Repository', 'Repositório') }}
            <strong>{{ project }}</strong>
          </div>
          <div v-if="entry && !jira" class="cx-value">Branch
            <strong><GitBranch :size="17" />{{ refName || t('Default branch', 'Branch padrão') }}</strong>
          </div>
          <label v-else-if="!jira">{{ t('Branch (optional)', 'Branch (opcional)') }}
            <input v-model="branch" :placeholder="t('Default branch', 'Branch padrão')" maxlength="150"
              autocapitalize="none" autocomplete="off" spellcheck="false" />
          </label>
        </div>
        <p v-if="entry" class="cx-tip">{{ site.name }} · {{ entry.catalogRevision.version }} ·
          {{ t('revision', 'revisão') }} {{ entry.catalogRevision.generation }} ·
          <a :href="catalogLink(entry.catalogRevision.name)">{{ t('Inspect revision', 'Ver revisão') }}</a>
        </p>
        <p v-if="isPublic" id="cx-help" class="cx-tip">{{ t('Path or HTTPS link on ', 'Caminho ou link HTTPS em ') }}{{ host }}{{ t(', without credentials.', ', sem credenciais.') }}</p>
        <p v-if="errorHint" class="cx-problem" role="alert">{{ errorHint }}</p>
        <template v-else-if="existing">
          <p class="cx-existing"><Check :size="18" />{{ t('Already connected', 'Já conectado') }} · {{ existing.name }}
            <span v-if="existing.ref"> · {{ existing.ref }}</span>
          </p>
        </template>
        <template v-else>
          <label class="cx-name">{{ t('Connection name', 'Nome da conexão') }}
            <input :value="alias ?? suggested" :placeholder="t('Suggested from the repository', 'Sugerido a partir do repositório')"
              @input="alias = $event.target.value" @blur="!name && (alias = null)" maxlength="90" autocomplete="off" />
          </label>
          <p v-if="conflict" class="cx-problem" role="alert">{{ t('Choose another name. This one is taken.', 'Esse nome já existe. Escolha outro.') }}</p>
        </template>
      </fieldset>
      <p v-if="choice && !git && !jira" class="cx-tip cx-policy">
        {{ t('The branch filters commits. Issues and reviews cover the entire repository.',
          'A branch filtra os commits. Issues e revisões abrangem todo o repositório.') }}
      </p>
      <p v-if="isPublic" class="cx-tip cx-policy">
        {{ t('Importing activity does not authorize code changes in the pilot.', 'Importar atividades não autoriza alterações de código no piloto.') }}
      </p>
      <p v-if="error" role="alert" class="cx-problem">{{ error }}</p>
      <footer class="cx-footer">
        <p v-if="!existing">{{ t('Save these settings, then select Sync now to import activity.',
          'Salve a configuração e use Sincronizar para importar as atividades.') }}</p>
        <button type="button" class="text-btn" :disabled="busy" @click="emit('cancel')">{{ t('Cancel', 'Cancelar') }}</button>
        <button v-if="existing" class="btn primary" :disabled="busy">{{ t('View connection', 'Ver conexão') }}<ArrowRight :size="17" /></button>
        <button v-else class="btn primary" :disabled="busy || !project || !name || !!errorHint || conflict">
          <LoaderCircle v-if="busy" :size="17" class="cx-spin" />
          {{ busy ? t('Saving…', 'Salvando…') : t('Save connection', 'Salvar conexão') }}
        </button>
      </footer>
    </form>
    <div v-else class="cx-config">
      <h3><Settings2 :size="19" />{{ t('How to connect', 'Como conectar') }}</h3>
      <p>{{ config }}</p>
      <footer class="cx-footer">
        <button class="text-btn" @click="emit('cancel')">{{ t('Cancel', 'Cancelar') }}</button>
        <a v-if="!session.codexPilot && !git" class="btn" href="#/catalog"><BookOpen :size="17" />{{ t('Open catalog', 'Abrir catálogo') }}</a>
      </footer>
    </div>
  </section>
</template>
