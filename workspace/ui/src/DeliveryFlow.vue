<script setup>
import { computed, ref } from 'vue'
import { ArrowRight, CircleDot, GitFork, ListFilter, Route, Split, Target, Workflow, CornerDownRight } from 'lucide-vue-next'
import { t } from './locale.js'

const props = defineProps({ diagram: { type: Object, required: true } })
const current = ref(0)
const step = computed(() => props.diagram.steps[current.value])
function glyph(s, index) {
  if (s.alternative) return Split
  if (!index) return GitFork
  if (index === props.diagram.steps.length - 1) return Target
  return [CircleDot, ListFilter, Route][index % 3]
}
</script>

<template>
  <figure class="decision-flow">
    <figcaption>
      <small><Workflow :size="16" aria-hidden="true"/>{{ t('Agent explanation','Explicação do agente') }} · {{ diagram.criterion }}</small>
      <h3>{{ diagram.title }}</h3>
    </figcaption>
    <ol class="route">
      <li v-for="(s,index) in diagram.steps" :key="index">
        <button type="button" class="icon" :aria-pressed="current===index" @click="current=index">
          <span :class="{branch:s.alternative}">
            <component :is="glyph(s,index)" :size="22" aria-hidden="true"/>
          </span>
          {{ s.label }}
        </button>
        <ArrowRight v-if="index < diagram.steps.length-1" :size="17" aria-hidden="true"/>
      </li>
    </ol>
    <div :key="current" class="focus-step" role="status">
      <div>
        <small>{{ t('Step','Etapa') }} {{ current + 1 }} / {{ diagram.steps.length }}</small>
        <b>{{ step.label }}</b>
      </div>
      <div>
        <p>{{ step.detail }}</p>
        <p v-if="step.alternative" class="alternative"><CornerDownRight :size="17" aria-hidden="true"/>{{ step.alternative }}</p>
      </div>
    </div>
  </figure>
</template>

<style scoped>
.decision-flow {
  margin:0; padding:20px var(--pad) 24px; container-type:inline-size; overflow-wrap:anywhere;
  background:radial-gradient(ellipse at center, color-mix(in srgb,var(--accent-soft) 40%,transparent),transparent 72%);
}
.decision-flow figcaption small {display:flex;gap:7px;align-items:center;color:var(--accent)}
.decision-flow figcaption h3 {margin-top:5px;text-wrap:balance;font-size:1.08rem}
.route {
  list-style:none; padding:12px 0; margin:12px 0 16px; display:flex; gap:12px; align-items:flex-start;
  background-image:radial-gradient(color-mix(in srgb,var(--border) 50%,transparent) .85px,transparent 1px);
  background-size:15px 15px;
}
.route li {flex:1; position:relative; min-width:0; display:flex; align-items:flex-start; justify-content:center}
.route li>svg {position:absolute; right:-14px; top:23px; color:var(--muted)}
.route button.icon {
  display:flex; flex-direction:column; align-items:center; gap:12px; width:100%; height:auto;
  background:none; color:var(--ink); text-align:center; padding:8px 3px; border:0;
  font-size:.86rem; line-height:1.3; font-weight:590; border-radius:12px; text-wrap:balance;
}
.route button span {
  display:grid; place-items:center; width:46px; height:46px; color:var(--accent);
  background:var(--surface); border:1px solid var(--border); border-radius:15px;
  box-shadow:0 3px 7px #2411610c; transition:box-shadow .16s;
}
.route button span.branch {transform:rotate(45deg); border-radius:11px}
.branch svg {transform:rotate(-45deg)}
.route button:hover span {box-shadow:0 0 0 4px var(--accent-soft)}
.route button[aria-pressed=true] {color:var(--accent)}
.route button[aria-pressed=true] span {background:var(--accent);color:var(--surface);border-color:var(--accent);box-shadow:0 0 0 5px var(--accent-soft)}
.focus-step {display:grid;grid-template-columns:minmax(104px,24%) 1fr;gap:16px;padding:17px;border-radius:16px;border:1px solid var(--line);background:var(--surface)}
.focus-step b {display:block;margin-top:5px;letter-spacing:-.012em}
.focus-step p {font-size:.95rem;line-height:1.5}
.focus-step p.alternative {display:flex;gap:7px;margin-top:10px;color:var(--muted)}
.focus-step .alternative svg {color:var(--accent);margin-top:2px}
@container(max-width:600px) {
  .route{display:grid;grid-template-columns:repeat(auto-fit,minmax(68px,1fr));gap:2px}
  .route li>svg{display:none}
  .route button.icon{font-size:.8rem}
  .route button span{height:36px;width:36px}
  .focus-step{grid-template-columns:1fr;gap:8px}
}
</style>
