<script setup>
import { computed } from 'vue'
import { ArrowUpRight, BookOpen, ChevronDown, Cpu, MessageSquareText, ShieldCheck, Terminal, Wrench } from 'lucide-vue-next'
import { catalogLink, validSourceRevision } from './shared.js'
import { t } from './locale.js'

const props = defineProps({ info: Object, turns: Array, preview: Boolean, pinnedImport: Boolean })
const history = computed(() => (props.turns || []).map((turn, index) => ({
  turn, number: index + 1,
  sources: Array.isArray(turn.sources) ? turn.sources.filter(source =>
    /^[0-9a-f]{32}$/.test(source?.id) && source.project && source.title && /^#?[1-9][0-9]*$/.test(source.key)) : [],
})))
const sourced = computed(() => history.value.filter(item => item.sources.length))
const issueTool = computed(() => props.info.relatedIssueTool === 'read-linked-issue' &&
  (props.pinnedImport || sourced.value.length > 0))
const issueLabel = source => source.project + ' #' + String(source.key).replace(/^#/, '')
const parts = computed(() => [
  [props.info.modelEntry, Cpu, props.info.modelSource === 'requested' ? t('Requested model','Modelo solicitado') : t('Model','Modelo'), props.info.model],
  [props.info.harness, Terminal, t('Harness','Ambiente de elicitação')],
  [props.info.skill, BookOpen, t('Skill','Skill'), null, props.info.skillVersion],
  [issueTool.value && props.info.relatedIssueTool, Wrench, t('Local read','Leitura local'), t('Linked issue title','Título da issue relacionada')],
  [issueTool.value && props.info.relatedIssuePermission, ShieldCheck, t('Permission','Permissão'), t('Same connection','Mesma conexão')],
].filter(([name]) => name))
</script>
<template>
  <section class="intake-agent" :aria-label="t('Task elicitation','Elicitação da tarefa')">
    <div class="intake-top">
      <span><MessageSquareText :size="19" aria-hidden="true" /></span>
      <a :href="catalogLink(info.agent)">{{ t('Task elicitor','Agente de elicitação') }} <ArrowUpRight :size="15" aria-hidden="true" /></a>
      <small v-if="info.version">v{{ info.version }}</small>
    </div>
    <div v-for="{ number, sources } in sourced" :key="number" class="intake-issues">
      <small>{{ t('Turn', 'Turno') }} {{ number }} · {{ sources.length === 1
        ? t('Issue title shared with the elicitor', 'Título enviado ao agente de elicitação')
        : t('Issue titles shared with the elicitor', 'Títulos enviados ao agente de elicitação') }}</small>
      <a v-for="source in sources" :key="source.id" :href="'#/activity?item=' + encodeURIComponent(source.id)"
        :title="t('Open the current import in Activity', 'Abrir a importação atual em Atividades')">
        <span><b>{{ issueLabel(source) }}</b> · {{ source.title }}</span>
        <ArrowUpRight :size="15" aria-hidden="true" />
      </a>
    </div>
    <details>
      <summary>{{ preview ? t('Review configuration','Conferir configuração') : t('Configuration used','Configuração utilizada') }}<ChevronDown :size="17" aria-hidden="true" /></summary>
      <div class="intake-parts">
        <a v-for="[name, icon, label, display, version] in parts" :key="name" :href="catalogLink(name)">
          <component :is="icon" :size="17" aria-hidden="true" />
          <span>{{ label }}</span><b>{{ display || name }}<template v-if="(info.componentVersions?.[name] || version) && info.componentVersions?.[name] !== display"> · {{ info.componentVersions?.[name] || version }}</template></b>
        </a>
        <p v-if="info.externalTools === 'None'"><ShieldCheck :size="17" aria-hidden="true" />
          {{ issueTool ? t('The model cannot call tools directly','O modelo não pode chamar ferramentas diretamente') : t('No external tools in this profile','Perfil sem ferramentas externas') }}
        </p>
        <small>{{ t('Links open the current catalog. Versions here refer to this task.', 'Os links abrem o catálogo atual. As versões aqui são as desta tarefa.') }}</small>
        <div v-for="{ turn, number, sources } in history" :key="turn.revision" class="intake-turn">
          <b>{{ t('Turn','Turno') }} {{ number }} · {{ turn.result==='draft' ? t('Proposed brief','Proposta de tarefa') : t('Question','Pergunta') }}</b>
          <small>{{ turn.model }} · {{ t('Input tokens','Tokens de entrada') }} {{ turn.usage?.inputTokens ?? '—' }} · {{ t('Output','Saída') }} {{ turn.usage?.outputTokens ?? '—' }}</small>
          <small v-if="turn.referenceDigest">{{ t('Reviewed reference supplied to this turn','Referência revisada enviada neste turno') }}</small>
          <small v-for="source in sources" :key="source.id">{{ issueLabel(source) }} · {{ t('Synced revision', 'Revisão sincronizada') }}
            <code v-if="validSourceRevision(source.revision)">{{ source.revision }}</code>
            <template v-else>{{ t('Not recorded', 'Não registrada') }}</template>
          </small>
        </div>
      </div>
    </details>
  </section>
</template>
<style scoped>
.intake-agent { padding:15px 17px;background:var(--subtle);border:1px solid var(--line);border-radius:16px;margin:12px 0 17px;min-width:0;overflow-wrap:anywhere }
.intake-top,.intake-top a,.intake-parts p,summary {display:flex;gap:9px;align-items:center}
.intake-top span {display:grid;place-items:center;border-radius:10px;color:var(--accent);background:var(--accent-soft);width:34px;height:34px;flex:none}
.intake-top a {font-size:.98rem;font-weight:680}
.intake-top small,summary svg {margin-left:auto}
.intake-issues {margin-top:12px;padding-top:10px;border-top:1px solid var(--line)}
.intake-issues a {display:flex;align-items:center;gap:8px;min-height:44px;padding-block:6px;font-size:.93rem;line-height:1.45}
small {color:var(--muted);line-height:1.5}.intake-agent summary {cursor:pointer;list-style:none;color:var(--muted);font-size:.92rem;min-height:36px;justify-content:space-between}
details[open] summary svg {transform:rotate(180deg)}
.intake-parts {display:grid;gap:12px;padding-top:8px}.intake-parts a{display:grid;align-items:center;grid-template-columns:22px minmax(110px,auto) 1fr;gap:6px;font-size:.92rem}
.intake-parts b {font-weight:600;color:var(--ink);text-align:right;overflow-wrap:anywhere}
.intake-parts p{font-size:.92rem;margin:1px 0;color:var(--success)}
.intake-turn {display:grid;gap:3px;padding-top:10px;border-top:1px solid var(--line)}
.intake-turn b{text-align:left;font-size:.92rem}
@media(max-width:630px){.intake-parts a{grid-template-columns:22px 1fr}.intake-parts a b{grid-column:2;text-align:left}.intake-agent{padding:10px}}
</style>
