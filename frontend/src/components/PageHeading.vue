<template>
  <header class="page-heading">
    <div>
      <RouterLink v-if="backTo" :to="backTo" class="page-back">
        <AdmIcon name="arrow-left" :size="16" /> {{ backLabel }}
      </RouterLink>
      <h1 v-if="title">{{ title }}</h1>
    </div>
    <div v-if="$slots.default" class="page-actions"><slot /></div>
  </header>
</template>

<script setup>
import AdmIcon from './AdmIcon.vue'

defineProps({
  title: { type: String, required: true },
  backTo: { type: String, default: '' },
  backLabel: { type: String, default: '返回' },
})
</script>

<style scoped>
.page-heading {
  min-height: 78px; display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between;
  gap: 9px 20px; padding: 15px clamp(14px, 3vw, 30px);
  background: var(--card); border-bottom: 1px solid var(--border); color: var(--text);
}
h1 { font-size: clamp(18px, 2.4vw, 26px); font-weight: 750; line-height: 1.25; }
.page-back { display: inline-flex; align-items: center; gap: 5px; color: var(--primary-ink); font-size: 12px; margin-bottom: 6px; }
.page-actions { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
@media (max-width: 540px) { .page-heading { min-height: 60px; padding-block: 10px; } }
</style>
