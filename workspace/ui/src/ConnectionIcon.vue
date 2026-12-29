<script setup>
import { Github, Cable } from 'lucide-vue-next'
defineProps({ kind: String, size: { type: Number, default: 32 } })
</script>

<template>
  <Github v-if="kind === 'github'" :size="size" fill="currentColor" :stroke-width="1.65" aria-hidden="true" />
  <svg v-else-if="kind === 'gitlab'" :width="size" :height="size" viewBox="0 0 32 32" aria-hidden="true">
    <path fill="#e24329" d="M2 16 6 3q.4-1 1 0l4 10h10l4-10q.6-1 1 0l4 13-14 13Z"/>
    <path fill="#fc6d26" d="M2 16 4 13h7l5 16L1 19Zm28 0-2-3h-7l-5 16 15-10Z"/>
    <path fill="#fca326" d="M1 19 4 13l12 16Zm30 0-3-6-12 16Z"/>
  </svg>
  <svg v-else-if="kind === 'git'" :width="size" :height="size" viewBox="0 0 32 32" aria-hidden="true">
    <rect x="5" y="5" width="22" height="22" rx="2.3" transform="rotate(45 16 16)" fill="#e44930"/>
    <path d="m10.5 5 12 12M16 10.5V23" stroke="white" stroke-width="2.3"/>
    <g fill="white"><circle cx="16" cy="10.5" r="2.5"/><circle cx="22.5" cy="17" r="2.5"/><circle cx="16" cy="23" r="2.5"/></g>
  </svg>
  <svg v-else-if="kind === 'gitea'" :width="size" :height="size" viewBox="0 0 32 32" aria-hidden="true">
    <path d="M10 9C0 4-1 16 10 18" fill="none" stroke="#569333" stroke-width="3"/>
    <path d="M6 7h25l-3 15q-1 4-5 4H14q-4 0-5-4Z" fill="#69a839"/>
    <ellipse cx="18.5" cy="7" rx="12.5" ry="2.1" fill="#477723"/>
    <g transform="rotate(30 18 17)">
      <rect x="12" y="11" width="12" height="12" rx="2" fill="white"/>
      <path d="M16 6v14m0-6 4 2v4" stroke="#578838" stroke-width="1.4" fill="none"/>
      <g fill="#578838"><circle cx="16" cy="20" r="1.3"/><circle cx="20" cy="20" r="1.3"/></g>
    </g>
  </svg>
  <svg v-else-if="kind === 'forgejo'" :width="size" :height="size" viewBox="0 0 32 32" aria-hidden="true">
    <g fill="none" stroke-width="3.3">
      <path d="M8 23V12q0-6 7-6h5" stroke="#cf6023"/>
      <path d="M8 23q0-7 7-7h5" stroke="#ed9722"/>
      <circle cx="24" cy="6" r="3.5" stroke="#cf6023"/><circle cx="24" cy="16" r="3.5" stroke="#ed9722"/>
      <circle cx="8" cy="26" r="3.5" stroke="#cf6023"/>
    </g>
  </svg>
  <svg v-else-if="kind === 'jira'" :width="size" :height="size" viewBox="0 0 32 32" aria-hidden="true">
    <path fill="#2684ff" d="M13 3h15q1 0 1 1v15a7 7 0 0 1-7-7v-2h-2a7 7 0 0 1-7-7Z"/>
    <path fill="#1265da" d="M7 10h14q1 0 1 1v14a7 7 0 0 1-7-7v-1h-1a7 7 0 0 1-7-7Z"/>
    <path fill="#0950b6" d="M1 17h13q1 0 1 1v13a7 7 0 0 1-7-7 7 7 0 0 1-7-7Z"/>
  </svg>
  <Cable v-else :size="size" aria-hidden="true" />
</template>
