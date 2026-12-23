<script setup>
import { computed, ref } from 'vue'
import { Maximize2, X } from 'lucide-vue-next'

const props = defineProps({ content: Object, taskName: String, item: String, title: String })
const viewer = ref(null), selected = ref(''), actual = ref(false), unavailable = ref({})
const sides = ['before', 'after']
const url = (side) => '/api/tasks/' + encodeURIComponent(props.taskName) + '/evidence/' + props.item + '/' + side
const peak = computed(() => Math.max(props.content.before, props.content.after) || 1)
function enlarge(side) {
  selected.value = side
  actual.value = false
  viewer.value.showModal()
}
</script>

<template>
  <template v-if="content.kind === 'screenshots'">
    <div class="ev-pair">
      <figure v-for="side in sides" :key="side" class="ev-shot">
        <figcaption><strong>{{ side === 'before' ? 'Before' : 'After' }}</strong>
          <small>{{ content[side].width }} × {{ content[side].height }}</small></figcaption>
        <p v-if="unavailable[side]" role="alert">Capture unavailable. Reload the task and verify access.</p>
        <button v-else type="button" :aria-label="'Enlarge ' + side + ' capture of ' + title" @click="enlarge(side)">
          <img :src="url(side)" :alt="title + ' · ' + side" @error="unavailable[side] = true" />
          <Maximize2 :size="17" aria-hidden="true" />
        </button>
      </figure>
    </div>
    <dialog ref="viewer" :aria-label="title + ' · ' + selected" class="ev-viewer" @close="selected = ''">
      <div class="actions">
        <strong>{{ title }} · {{ selected }}</strong>
        <button class="btn" type="button" @click="actual = !actual">{{ actual ? 'Fit image' : 'Actual size' }}</button>
        <button class="btn" type="button" @click="viewer.close()"><X :size="15" /> Close</button>
      </div>
      <div v-if="selected" class="ev-canvas" tabindex="0" role="region" aria-label="Enlarged capture">
        <img :src="url(selected)" :alt="title + ' · ' + selected" :class="{ actual }" />
      </div>
    </dialog>
  </template>
  <ol v-else-if="content.kind === 'flow'" class="ev-flow" :class="{ vertical: content.steps.length > 4 }" aria-label="Flow diagram">
    <li v-for="(step, i) in content.steps" :key="i"><small>Step {{ i + 1 }}</small>{{ step }}</li>
  </ol>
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
