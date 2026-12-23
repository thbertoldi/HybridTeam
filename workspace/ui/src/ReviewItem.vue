<script setup>
import { computed, ref } from 'vue'
import { Maximize2, ExternalLink, CheckCircle2, AlertCircle } from 'lucide-vue-next'
import { when } from './shared.js'
import { evidenceLink } from './evidenceLinks.js'

const props = defineProps({ content: Object, taskName: String, item: String, title: String, runner: Object })
const emit = defineEmits(['expand'])
const unavailable = ref({})
const sides = ['before', 'after']
const url = (side) => '/api/tasks/' + encodeURIComponent(props.taskName) + '/evidence/' + props.item + '/' + side
const peak = computed(() => Math.max(props.content.before, props.content.after) || 1)
const link = computed(() => props.item && !props.runner && evidenceLink(props.content.kind))
</script>

<template>
  <template v-if="content.kind === 'screenshots' || content.kind === 'lab'">
    <template v-if="content.kind === 'lab'">
      <div class="ev-check">
        <strong>{{ content.scenario === 'source-changed' ? 'Source changed' : 'Source paused' }} · ENG-7</strong>
        <span>{{ runner ? 'Kubernetes Job' : content.scope === 'feature' ? 'Feature environment' : 'Persistent environment' }}</span>
      </div>
      <p class="ev-muted">{{ content.browser }} · {{ when(content.started) }} · Synthetic tracker · Same build, before and after the interaction</p>
      <div class="ev-facts">
        <div v-for="[label, value, ok] in [
          ['Expected HTTP 409', 'HTTP ' + content.httpStatus, content.httpStatus === 409],
          ['Draft preserved', content.draftPreserved ? 'Yes' : 'No', content.draftPreserved],
          ['Expected zero new tasks', content.submissions, content.submissions === 0],
        ]" :key="label" class="lab-fact" :class="{ discrepancy: !ok }">
          <small>{{ label }}</small><strong><component :is="ok ? CheckCircle2 : AlertCircle" :size="19" aria-hidden="true"/>{{ value }}</strong>
          <small v-if="!ok">Unexpected result</small>
        </div>
      </div>
    </template>
    <div class="ev-pair">
      <figure v-for="side in sides" :key="side" class="ev-shot">
        <figcaption><strong>{{ side === 'before' ? 'Before' : 'After' }}</strong>
          <small>{{ content[side].width }} × {{ content[side].height }}</small></figcaption>
        <p v-if="unavailable[side]" role="alert">Capture unavailable. Reload the task and verify access.</p>
        <button v-else type="button" :aria-label="'Enlarge ' + side + ' capture of ' + title" @click="emit('expand', item, side)">
          <img :src="url(side)" :alt="title + ' · ' + side" @error="unavailable[side] = true" />
          <Maximize2 :size="17" aria-hidden="true" />
        </button>
      </figure>
    </div>
    <details v-if="content.kind === 'lab'">
      <summary>Lab environment and inputs</summary>
      <dl class="ev-source">
        <template v-for="[label, value] in [
          ...(runner ? [
            ['Agent execution', runner.executionId], ['Job', runner.namespace + '/' + runner.job],
            ['Job UID', runner.jobUID], ['Pod UID', runner.podUID],
            ...(runner.revision ? [['Tested Studio commit', runner.revision]] : []),
            ['Pinned image', runner.image], ['Observed image ID', runner.imageID],
            ['Namespace after cleanup', runner.cleanup],
          ] : []),
          ['Environment', content.environment], ['Trial', content.trial], ['Build SHA-256', content.build],
          ['Input before', content.sourceBefore], ['Input after', content.sourceAfter], ['Finished', when(content.finished)]
        ]" :key="label"><dt>{{ label }}</dt><dd>{{ value }}</dd></template>
      </dl>
      <p v-if="runner" class="ev-muted">Captured by the local Evidence Runner in a temporary Kubernetes namespace. Checks exercise the named Studio build with synthetic data.</p>
      <p v-else class="ev-muted">The owner supplied this report. Capture hashes are checked on import. Studio cannot authenticate the lab or attest to the tested build.</p>
    </details>
  </template>
  <template v-else-if="link">
    <a v-if="link.accepts(content.url)" :href="content.url" class="ev-pr" target="_blank" rel="noopener noreferrer" referrerpolicy="no-referrer">
      {{ link.label }} <ExternalLink :size="16" aria-hidden="true" /> <span>(opens in a new tab)</span>
      <small>{{ content.url.slice('https://'.length) }}</small>
    </a>
    <p v-else class="error">The saved URL does not match the selected evidence type.</p>
  </template>
  <ol v-else-if="content.kind === 'flow'" class="ev-flow" :class="{ vertical: content.steps.length > 4 }" aria-label="Flow diagram">
    <li v-for="(step, i) in content.steps" :key="i"><small>Step {{ i + 1 }}</small>{{ step }}</li>
  </ol>
  <div v-else-if="content.kind === 'plan'" class="ev-rows">
    <div v-for="([id, type, check], i) in content.rows" :key="i">
      <strong>{{ id }} · {{ type }}</strong>
      <p>{{ check }}</p>
    </div>
    <small>Suggested checks only. Compare with the attached observations and run checks.</small>
  </div>
  <div v-else-if="content.kind === 'cases'" class="ev-rows">
    <div v-for="([label, input, expected], i) in content.rows" :key="i">
      <strong>{{ label }}</strong>
      <div class="ev-pair">
        <div><small>Input</small>{{ input }}</div>
        <div><small>Expected</small>{{ expected }}</div>
      </div>
    </div>
  </div>
  <div v-else-if="content.kind === 'measurement'" class="ev-bars">
    <div v-for="side in sides" :key="side">
      <span>{{ side === 'before' ? 'Before' : 'After' }}</span>
      <div aria-hidden="true"><i :style="{ width: (content[side] / peak * 100) + '%' }"></i></div>
      <strong>{{ content[side] }} {{ content.unit }}</strong>
    </div>
    <small>Change · {{ Number((content.after - content.before).toPrecision(6)) }} {{ content.unit }}</small>
  </div>
  <div v-else-if="content.kind === 'test'" class="ev-pair">
    <div><small>Expected</small><p class="preserve">{{ content.expected }}</p></div>
    <div><small>Observed</small><p class="preserve">{{ content.observed }}</p></div>
  </div>
</template>
