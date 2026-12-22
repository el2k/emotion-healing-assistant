<template>
  <span class="brand-mark"><AdmIcon name="leaf" :size="size" /></span>
</template>

<script setup>
import AdmIcon from './AdmIcon.vue'
defineProps({ size: { type: Number, default: 20 } })
</script>

<style scoped>
.brand-mark {
  width: var(--mark-size, 36px);
  height: var(--mark-size, 36px);
  flex: none;
  display: inline-grid;
  place-items: center;
  border-radius: 11px;
  background: var(--primary);
  color: white;
}
</style>
