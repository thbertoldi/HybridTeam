<script setup>
import { computed, nextTick, ref } from 'vue'
import { ArrowLeft, ArrowRight, Maximize2, Minimize2, X } from 'lucide-vue-next'

const props = defineProps({ items: Array, taskName: String })
const viewer = ref(), position = ref(-1), actual = ref(false), failed = ref(false)
const frames = computed(() => props.items.filter(i => ['screenshots', 'lab'].includes(i.content.kind))
  .flatMap(i => ['before','after'].map(side => ({
    side, title: i.title, criterion: i.criterion, id: i.id,
    src: '/api/tasks/' + encodeURIComponent(props.taskName) + '/evidence/' + i.id + '/' + side,
  }))))
const current = computed(() => frames.value[position.value])
async function open(id, side) {
  const index = frames.value.findIndex(f => f.id === id && f.side === side)
  if (index < 0) return
  position.value = index
  actual.value = failed.value = false
  await nextTick()
  viewer.value?.showModal()
}
function move(index) {
  if (!frames.value.length) return
  failed.value = false
  position.value = (index + frames.value.length) % frames.value.length
}
function keyboard(event) {
  if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return
  const keys = { ArrowLeft: position.value - 1, ArrowRight: position.value + 1, Home: 0, End: frames.value.length - 1 }
  if (!Object.hasOwn(keys, event.key)) return
  event.preventDefault()
  move(keys[event.key])
}
let touch
function start(e) { touch = e.touches.length === 1 && !actual.value ? e.touches[0] : null }
function swipe(e) {
  if (!touch || e.touches.length) return
  const dx = e.changedTouches[0].clientX - touch.clientX
  const dy = e.changedTouches[0].clientY - touch.clientY
  if (Math.abs(dx) > Math.max(45, 1.5 * Math.abs(dy))) move(position.value + (dx > 0 ? -1 : 1))
  touch = null
}
defineExpose({ open })
</script>

<template>
  <dialog ref="viewer" @close="position = -1" aria-label="Delivery captures" class="ev-viewer" @keydown="keyboard">
    <template v-if="current">
      <div class="gallery-bar">
        <div class="gallery-info" aria-live="polite" aria-atomic="true">
          <span>{{ current.criterion }} · {{ position + 1 }} of {{ frames.length }} · {{ current.side === 'before' ? 'Before' : 'After' }}</span>
          <strong>{{ current.title }}</strong>
        </div>
        <button type="button" @click="actual = !actual">
          <component :is="actual ? Minimize2 : Maximize2" :size="16" aria-hidden="true" />{{ actual ? 'Fit image' : 'Actual size' }}
        </button>
        <button type="button" aria-label="Close" @click="viewer.close()"><X :size="20" aria-hidden="true" /></button>
      </div>
      <div class="ev-canvas" tabindex="0" role="region" aria-label="Enlarged capture"
        @touchstart.passive="start" @touchend.passive="swipe" @touchcancel="touch = null">
        <p v-if="failed" role="alert">Capture unavailable. Choose another image or reload the task.</p>
        <img v-else :key="current.src" :src="current.src" :alt="current.title + ' · ' + current.side"
          :class="{ actual }" @error="failed = true" />
      </div>
      <div class="gallery-bar controls" v-if="frames.length > 1">
        <button type="button" aria-label="Previous image" aria-keyshortcuts="ArrowLeft" @click="move(position - 1)">
          <ArrowLeft :size="19" aria-hidden="true"/><span>Previous</span>
        </button>
        <div class="toggle" role="group" aria-label="Compare this pair">
          <button v-for="(side,i) in ['Before','After']" :key="side" type="button"
            :aria-pressed="current.side === side.toLowerCase()" @click="move(position - position % 2 + i)">{{ side }}</button>
        </div>
        <button type="button" aria-label="Next image" aria-keyshortcuts="ArrowRight" @click="move(position + 1)">
          <span>Next</span><ArrowRight :size="19" aria-hidden="true"/>
        </button>
      </div>
    </template>
  </dialog>
</template>

<style scoped>
.ev-viewer { background: #17192d; color: #fff; border-radius: 14px; width: min(96vw,1700px); max-width: 100vw;
  height: 94dvh; max-height: 100dvh; padding: 0; border: 1px solid #535872; overflow: auto }
.ev-viewer[open] { display: grid; grid-template-rows: auto minmax(90px,1fr) auto }
.ev-viewer::backdrop { background: #070817dc }
.ev-viewer button { display: inline-flex; align-items: center; justify-content: center; gap: 8px; padding: 0 13px;
  min-height: 44px; min-width: 44px; font-size: .9rem; font-weight: 650; background: #282b45; color: #fff;
  border-radius: 9px; border: 1px solid #858aa4 }
.ev-viewer button:hover { background: #414467 }
.ev-viewer :focus-visible { outline: 3px solid #cfcbff; outline-offset: 2px }
.gallery-bar { display: flex; align-items: center; gap: 10px; padding: 12px 18px }
.gallery-info { margin-right: auto; min-width: 0 }
.gallery-info span { font-size: .84rem; color: #c7c3ff; font-weight: 700 }
.gallery-info strong { display: block; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; margin-top: 3px }
.controls { justify-content: space-between }
.toggle { display: flex; gap: 4px }
.toggle button[aria-pressed=true] { color: #211d45; background: #dfdcff; border-color: #dfdcff }
.ev-canvas { overflow: auto; display: flex; background: #090b16; padding: 4px; margin: 0 4px }
.ev-canvas p { margin: auto; color: white }
.ev-canvas img { display: block; max-height: 100%; max-width: 100%; flex: none; margin: auto; touch-action: pan-y pinch-zoom }
.ev-canvas .actual { max-width: none; max-height: none; touch-action: auto }
@media (max-width: 700px), (max-height: 520px) {
 .ev-viewer { height: 100dvh; width: 100vw; border-radius: 0 }
 .controls span { display: none }
 .gallery-bar { padding: 7px; gap: 5px }
 .ev-viewer button { padding: 0 8px }
}
@media (max-width: 510px) {
 .gallery-bar:not(.controls) { flex-wrap: wrap }
 .gallery-info { width: 100%; padding: 0 4px }
 .gallery-bar:not(.controls) button:last-child { margin-left: auto }
}
</style>
