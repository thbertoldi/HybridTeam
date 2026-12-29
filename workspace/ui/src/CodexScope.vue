<script setup>
import { computed } from 'vue'
import { Play } from 'lucide-vue-next'
import { validSourceRevision } from './shared.js'

const props = defineProps({ plan: Object, direct: Boolean, allowed: Boolean, enabled: Boolean, busy: Boolean, dirty: Boolean, sending: Boolean })
defineEmits(['run'])
const file = computed(() => props.plan.sourceFiles?.[0])
const model = computed(() => props.plan.components?.find(c => c.category === 'Model'))
const complete = computed(() => validSourceRevision(props.plan.fingerprint) &&
  (props.direct ? props.plan.agent === 'codex-document-author' && !!model.value :
  /^[a-f0-9]{40}$/.test(props.plan.baseCommit) && props.plan.sourceFiles?.length === 1 &&
  file.value?.path && validSourceRevision(file.value.sha256) &&
  props.plan.check?.module && validSourceRevision(props.plan.check.sha256)))
</script>

<template>
  <section class="panel scope" tabindex="-1" id="codex-scope" aria-labelledby="scope-title">
    <div class="section-header">
      <h2 id="scope-title">Codex execution scope</h2>
      <span class="meta">Local pilot · {{ enabled ? 'One CLI call' : 'Plan only' }}</span>
    </div>
    <p v-if="enabled && direct" id="dispatch-effect">One Codex call sends your request, confirmed brief, supplied material and any selected reference. The result stays in this project for review. No tools or repository access.</p>
    <p v-else-if="enabled" id="dispatch-effect">One Codex CLI call sends the request, brief, skill instructions,
      <template v-if="plan.memoryReference">selected reference, </template>source file
      and Git revision using the local operator account. The operator tests the proposed patch in isolation.
      Your working tree stays unchanged.</p>
    <p v-else class="notice">This pilot has no available run allowance. You can still inspect and update the plan.</p>
    <dl class="scope-facts">
      <div v-if="!direct"><dt>Source file</dt><dd>{{ file?.path || 'Unavailable' }}</dd></div>
      <div v-if="!direct"><dt>Local regression test</dt><dd>{{ plan.check?.module || 'Unavailable' }}</dd></div>
      <div v-if="!direct"><dt>Git base commit</dt><dd><code>{{ plan.baseCommit || 'Unavailable' }}</code></dd></div>
      <div><dt>Requested model</dt><dd>{{ model?.settings?.requestedModel || model?.displayName || model?.version || 'Unspecified' }}
        <template v-if="model?.settings?.effort"> · {{ model.settings.effort }} effort</template>
      </dd></div>
    </dl>
    <details>
      <summary>{{ direct ? 'Plan integrity' : 'Import and SHA-256 digests' }}</summary>
      <dl class="definition">
        <template v-if="plan.origin">
          <dt>Imported item</dt><dd>{{ plan.origin.project }} · {{ plan.origin.kind }} {{ plan.origin.key }}</dd>
          <template v-if="plan.origin.url"><dt>Source URL</dt><dd>{{ plan.origin.url }}</dd></template>
          <dt>Import revision</dt><dd><code>{{ plan.origin.revision }}</code></dd>
        </template>
        <template v-if="!direct"><dt>File SHA-256</dt><dd><code>{{ file?.sha256 }}</code></dd>
        <dt>Test SHA-256</dt><dd><code>{{ plan.check?.sha256 }}</code></dd></template>
        <dt>Plan fingerprint</dt><dd><code>{{ plan.fingerprint }}</code></dd>
      </dl>
    </details>
    <p v-if="!complete" class="error" role="alert">The plan is incomplete. Rebuild it before running.</p>
    <p v-else-if="dirty" class="notice" role="status">Rebuild the configuration to run with your edits.</p>
    <button v-if="enabled && allowed && plan.ready === true" :key="plan.fingerprint" class="btn primary" type="button"
      :aria-busy="sending" aria-describedby="dispatch-effect" :disabled="busy || dirty || !complete"
      @click="$emit('run', plan.fingerprint)">
      <Play :size="16" aria-hidden="true" />{{ sending ? 'Sending to Codex…' : 'Run with Codex' }}
    </button>
  </section>
</template>

<style scoped>
.scope { scroll-margin-top: 1rem; }
.scope-facts {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 24rem), 1fr));
  gap: 14px 20px;
  border-block: 1px solid var(--line);
  margin: 1rem 0 .25rem;
  padding-block: 1rem;
}
.scope-facts dt { font-weight: 650; color: var(--muted); font-size: .8rem; }
.scope-facts dd { margin: .25rem 0 0; font-size: .92rem; font-weight: 560; }
.scope code { overflow-wrap: anywhere; font-size: .82rem; }
.scope details { margin: 0; }
.scope summary { color: var(--accent); line-height: 1.5; padding-block: 12px; }
.scope .btn { min-height: 44px; margin-top: 6px; }
</style>
