<template>
  <div v-if="plan.response_focus || limits.length" class="response-focus">
    <div v-if="plan.response_focus">
      <b>{{ plan.response_focus.scene }}</b> · {{ plan.response_focus.focus }}
      <small v-if="!plan.response_focus.matched">未提到更具体的线索，采用保守表达</small>
    </div>
    <div v-if="limits.length"><b>事实边界</b> · {{ limits.join('，') }}</div>
  </div>
</template>

<script setup>
import { computed } from 'vue'

const props = defineProps({ plan: { type: Object, required: true } })
const labels = {
  other: '区分他人经历与用户感受',
  similar: '相似不等于同一对象',
  pending: '意向不等于完成',
  uncertain: '保留猜测的不确定性',
  choice: '保留用户明确表达的选择',
  self_correction: '用户自行改口，助手无需认错',
  corrected: '采用最新更正'
}
const limits = computed(() => (props.plan.fact_limits || []).map(key => labels[key]).filter(Boolean))
</script>

<style scoped>
.response-focus { display: grid; gap: 4px; line-height: 1.6; overflow-wrap: anywhere; }
.response-focus small { display: block; opacity: .8; }
</style>
