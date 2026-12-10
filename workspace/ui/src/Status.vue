<script setup>
import { labels } from './shared.js'
defineProps({ value: String })
</script>
<template>
  <span class="status" :data-state="value"><i></i>{{ labels[value] || value }}</span>
</template>
