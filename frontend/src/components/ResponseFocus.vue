<template>
  <div v-if="plan.response_focus || limits.length || plan.delivery" class="response-focus">
    <div v-if="modes[plan.delivery]"><b>接话方式</b> · {{ plan.recipient_draft ? '代写发给收件人的正文' : plan.feasibility ? '回答可行性问题' : modes[plan.delivery] }}</div>
    <div v-if="plan.voice"><b>口吻</b> · {{ plan.voice }}</div>
    <div v-if="plan.approach?.instruction"><b>{{ plan.approach.kind === 'partial_agreement' ? '部分认同，仍有保留' : '角色接法' }}</b> · {{ plan.approach.instruction }}</div>
    <div v-if="plan.response_focus">
      <b>{{ plan.response_focus.scene }}</b> · {{ plan.response_focus.focus }}
      <small v-if="plan.response_focus.cue">
        可用线索：{{ (plan.response_focus.candidates || []).map(key => cues[key] || key).join('、') }}。
        按角色偏好选用「{{ cues[plan.response_focus.cue] || plan.response_focus.cue }}」
      </small>
      <small v-if="!plan.response_focus.matched">未提到更具体的线索，采用保守表达</small>
    </div>
    <div v-if="limits.length"><b>事实边界</b> · {{ limits.join('，') }}</div>
  </div>
</template>

<script setup>
import { computed } from 'vue'

const props = defineProps({ plan: { type: Object, required: true } })
const cues = {
  effort: '投入', choice: '选择', preference: '偏好', relief: '释然',
  joy: '开心', concern: '顾虑', distress: '难受', longing: '想念', memory: '回忆', witness: '旁观经历'
}
const modes = {
  observation: '回应亲身见闻', weighing: '倾听顾虑，保留选择',
  voice: '沿用角色口吻', self_correction: '采用用户改口后的事实',
  standard: '按当前情境接话', restrained: '克制表达', task: '按当前要求回应', draft: '只输出代写正文'
}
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
