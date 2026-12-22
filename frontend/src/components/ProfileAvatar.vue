<template>
  <span class="profile-avatar" aria-hidden="true">
    <img v-if="src && failed !== src" :src="src" alt="" @error="failed = src" />
    <span v-else-if="text">{{ text }}</span>
    <AdmIcon v-else :name="icon" :size="iconSize" />
  </span>
</template>

<script setup>
import { ref, watch } from 'vue'
import AdmIcon from './AdmIcon.vue'

const props = defineProps({
  src: { type: String, default: '' },
  text: { type: String, default: '' },
  icon: { type: String, default: 'leaf' },
  iconSize: { type: Number, default: 16 },
})
const failed = ref('')
watch(() => props.src, () => { failed.value = '' })
</script>

<style scoped>
.profile-avatar { display: inline-grid; place-items: center; overflow: hidden; flex: none; background: var(--primary-soft); color: var(--primary-ink); }
img { display: block; width: 100%; height: 100%; object-fit: cover; }
</style>
