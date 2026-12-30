<script setup>
import { computed, ref } from 'vue'
import { Maximize2, ExternalLink, CheckCircle2, AlertCircle } from 'lucide-vue-next'
import { when } from './shared.js'
import { evidenceLink, linkLabel } from './evidenceLinks.js'
import { t } from './locale.js'
import CaptureExpiry, { captureExpired } from './CaptureExpiry.vue'

const props = defineProps({ content: Object, taskName: String, item: String, title: String, runner: Object, capture: Object })
const emit = defineEmits(['expand'])
const unavailable = ref({})
const gone = ref(false)
const sides = ['before', 'after']
const sideLabel = side => side === 'before' ? t('Before', 'Antes') : t('After', 'Depois')
const url = (side) => '/api/tasks/' + encodeURIComponent(props.taskName) + '/evidence/' + encodeURIComponent(props.item) + '/' + side
const peak = computed(() => Math.max(props.content.before, props.content.after) || 1)
const link = computed(() => props.item && !props.runner && evidenceLink(props.content.kind))
async function failed(side) {
  unavailable.value[side] = true
  if (props.capture?.expiresAt && await captureExpired(url(side))) gone.value = true
}
</script>

<template>
  <template v-if="content.kind === 'screenshots' || content.kind === 'lab'">
    <template v-if="content.kind === 'lab'">
      <div class="ev-check">
        <strong>{{ content.scenario === 'source-changed' ? t('Source changed', 'Origem alterada') : t('Source paused', 'Origem pausada') }} · ENG-7</strong>
        <span>{{ runner ? 'Kubernetes Job' : content.scope === 'feature' ? t('Feature environment', 'Ambiente do recurso') : t('Persistent environment', 'Ambiente persistente') }}</span>
      </div>
      <p class="ev-muted">{{ content.browser }} · {{ when(content.started) }} · {{ t('Synthetic tracker · Same build, before and after the interaction', 'Rastreador simulado · Mesma versão, antes e depois da interação') }}</p>
      <div class="ev-facts">
        <div v-for="[label, value, ok] in [
          [t('Expected HTTP 409', 'HTTP 409 esperado'), 'HTTP ' + content.httpStatus, content.httpStatus === 409],
          [t('Draft preserved', 'Rascunho preservado'), content.draftPreserved ? t('Yes', 'Sim') : t('No', 'Não'), content.draftPreserved],
          [t('Expected zero new tasks', 'Nenhuma tarefa nova esperada'), content.submissions, content.submissions === 0],
        ]" :key="label" class="lab-fact" :class="{ discrepancy: !ok }">
          <small>{{ label }}</small><strong><component :is="ok ? CheckCircle2 : AlertCircle" :size="19" aria-hidden="true"/>{{ value }}</strong>
          <small v-if="!ok">{{ t('Unexpected result', 'Resultado inesperado') }}</small>
        </div>
      </div>
    </template>
    <CaptureExpiry :item="capture" :gone="gone" />
    <div v-if="!capture?.expired && !gone" class="ev-pair">
      <figure v-for="side in sides" :key="side" class="ev-shot">
        <figcaption><strong>{{ sideLabel(side) }}</strong>
          <small>{{ content[side].width }} × {{ content[side].height }}</small></figcaption>
        <p v-if="unavailable[side]" role="alert">{{ t('Capture unavailable. Reload the task and verify access.', 'Captura indisponível. Recarregue a tarefa e verifique o acesso.') }}</p>
        <button v-else type="button" :aria-label="t('Enlarge ' + side + ' capture of ', 'Ampliar captura (' + sideLabel(side) + ') de ') + title" @click="emit('expand', item, side)">
          <img :src="url(side)" :alt="title + ' · ' + t(side, sideLabel(side))" @error="failed(side)" />
          <Maximize2 :size="17" aria-hidden="true" />
        </button>
      </figure>
    </div>
    <details v-if="content.kind === 'lab'">
      <summary>{{ t('Lab environment and inputs', 'Ambiente e entradas do laboratório') }}</summary>
      <dl class="ev-source">
        <template v-for="[label, value] in [
          ...(runner ? [
            [t('Agent execution', 'Execução do agente'), runner.executionId], ['Job', runner.namespace + '/' + runner.job],
            ['Job UID', runner.jobUID], ['Pod UID', runner.podUID],
            ...(runner.revision ? [[t('Tested Studio commit', 'Commit do Studio testado'), runner.revision]] : []),
            [t('Pinned image', 'Imagem fixada'), runner.image], [t('Observed image ID', 'ID da imagem observada'), runner.imageID],
            [t('Namespace after cleanup', 'Namespace após limpeza'), runner.cleanup],
          ] : []),
          [t('Environment', 'Ambiente'), content.environment], [t('Trial', 'Ensaio'), content.trial], ['Build SHA-256', content.build],
          [t('Input before', 'Entrada anterior'), content.sourceBefore], [t('Input after', 'Entrada posterior'), content.sourceAfter], [t('Finished', 'Fim'), when(content.finished)]
        ]" :key="label"><dt>{{ label }}</dt><dd>{{ value }}</dd></template>
      </dl>
      <p v-if="runner" class="ev-muted">{{ t('Captured by the local Evidence Runner in a temporary Kubernetes namespace. Checks exercise the named Studio build with synthetic data.', 'O Evidence Runner local fez as capturas em um namespace temporário do Kubernetes. As verificações usam dados simulados nesta versão do Studio.') }}</p>
      <p v-else class="ev-muted">{{ t('The owner supplied this report. Capture hashes are checked on import. Studio cannot authenticate the lab or attest to the tested build.', 'O responsável pela tarefa forneceu o relatório. O Studio confere os hashes das capturas ao importar, mas não autentica o laboratório nem atesta a versão testada.') }}</p>
    </details>
  </template>
  <template v-else-if="link">
    <a v-if="link.accepts(content.url)" :href="content.url" class="ev-pr" target="_blank" rel="noopener noreferrer" referrerpolicy="no-referrer">
      {{ linkLabel(content.kind) }} <ExternalLink :size="16" aria-hidden="true" /> <span>{{ t('(opens in a new tab)', '(abre em outra aba)') }}</span>
      <small>{{ content.url.slice('https://'.length) }}</small>
    </a>
    <p v-else class="error">{{ t('The saved URL does not match the selected evidence type.', 'A URL salva não corresponde ao tipo de evidência selecionado.') }}</p>
  </template>
  <ol v-else-if="content.kind === 'flow'" class="ev-flow" :class="{ vertical: content.steps.length > 4 }" :aria-label="t('Flow diagram', 'Diagrama de fluxo')">
    <li v-for="(step, i) in content.steps" :key="i"><small>{{ t('Step', 'Passo') }} {{ i + 1 }}</small>{{ step }}</li>
  </ol>
  <div v-else-if="content.kind === 'plan'" class="ev-rows">
    <div v-for="([id, type, check], i) in content.rows" :key="i">
      <strong>{{ id }} · {{ type }}</strong>
      <p>{{ check }}</p>
    </div>
    <small>{{ t('Suggested checks only. Compare with the attached observations and run checks.', 'Verificações sugeridas. Compare com as observações anexadas e os testes executados.') }}</small>
  </div>
  <div v-else-if="content.kind === 'cases'" class="ev-rows">
    <div v-for="([label, input, expected], i) in content.rows" :key="i">
      <strong>{{ label }}</strong>
      <div class="ev-pair">
        <div><small>{{ t('Input', 'Entrada') }}</small>{{ input }}</div>
        <div><small>{{ t('Expected', 'Esperado') }}</small>{{ expected }}</div>
      </div>
    </div>
  </div>
  <div v-else-if="content.kind === 'measurement'" class="ev-bars">
    <div v-for="side in sides" :key="side">
      <span>{{ sideLabel(side) }}</span>
      <div aria-hidden="true"><i :style="{ width: (content[side] / peak * 100) + '%' }"></i></div>
      <strong>{{ content[side] }} {{ content.unit }}</strong>
    </div>
    <small>{{ t('Change', 'Variação') }} · {{ Number((content.after - content.before).toPrecision(6)) }} {{ content.unit }}</small>
  </div>
  <div v-else-if="content.kind === 'test'" class="ev-pair">
    <div><small>{{ t('Expected', 'Esperado') }}</small><p class="preserve">{{ content.expected }}</p></div>
    <div><small>{{ t('Observed', 'Observado') }}</small><p class="preserve">{{ content.observed }}</p></div>
  </div>
</template>
