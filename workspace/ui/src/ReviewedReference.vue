<script setup>
defineProps({ entry: Object, planned: Boolean, sent: Boolean })
</script>

<template>
  <div class="reference">
    <strong>{{ sent ? 'Included in the recorded prompt' : planned ? 'Planned reference' : 'Reference preview' }}</strong>
    <p>{{ entry.kind }} · {{ entry.title }} · R{{ entry.revision }} · Reviewed by {{ entry.reviewedBy }}</p>
    <p v-if="!sent">Running this plan sends the selected text to Codex as background. It grants no tools or permissions.</p>
    <details :open="!planned">
      <summary>Reference details</summary>
      <p>{{ entry.name }} · {{ entry.version }}</p>
      <p><strong>Applies to</strong> {{ entry.applies }}</p>
      <p class="body">{{ entry.body }}</p>
      <p><strong>Limits</strong> {{ entry.exception }}</p>
      <code>{{ entry.digest }}</code>
    </details>
  </div>
</template>

<style scoped>
.reference { background: var(--subtle); border: 1px solid var(--line); border-radius: 12px;
  padding: 16px; font-size: .93rem; line-height: 1.55; overflow-wrap: anywhere; min-width: 0 }
.reference p { margin: 5px 0 9px }
.reference code { font-size: .79rem; white-space: normal }
.reference .body { white-space: pre-wrap }
.reference summary { cursor: pointer; font-weight: 650; color: var(--accent); padding: 6px 0 }
</style>
