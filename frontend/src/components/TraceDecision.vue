<template>
  <section class="decision" aria-label="本轮决策">
    <div class="identity">
      <b>{{ flow.name || '当前角色' }}</b>
      <span v-if="flow.engine">对话引擎 V{{ flow.engine }}</span>
      <span v-if="flow.stage">{{ stages[flow.stage] || flow.stage }}</span>
    </div>
    <h3>{{ headline }}</h3>
    <div class="limits" v-if="flow.allow_advice != null && reply.route !== 'preference'">
      <span>{{ flow.allow_advice ? '允许建议' : '不给建议' }}</span>
      <span>{{ flow.allow_question ? '允许追问' : '不追问' }}</span>
      <span v-if="flow.one_sentence">单句代写</span>
      <span v-if="flow.question_limited_by_memory">沿用追问偏好</span>
    </div>
    <dl>
      <template v-if="semantic.subject">
        <dt>语境判断</dt><dd>{{ context }}</dd>
      </template>
      <template v-if="reason"><dt>选择依据</dt><dd>{{ reason }}</dd></template>
      <template v-if="flow.delivery || flow.response_focus || flow.fact_limits?.length">
        <dt>回应重点</dt><dd><ResponseFocus :plan="flow" /></dd>
      </template>
      <template v-if="flow.initial_intent && flow.effective_intent && flow.initial_intent !== flow.effective_intent">
        <dt>意图调整</dt><dd>初判为「{{ flow.initial_intent }}」，本轮按「{{ flow.effective_intent }}」回应</dd>
      </template>
      <template v-if="stageReasons[flow.stage_reason]"><dt>关系依据</dt><dd>{{ stageReasons[flow.stage_reason] }}</dd></template>
      <template v-else-if="flow.stage === 'user_distance'"><dt>关系依据</dt><dd>沿用此前的距离要求</dd></template>
      <template v-if="flow.trend">
        <dt>情绪趋势</dt><dd>{{ flow.trend.label }} · 连续 {{ flow.trend.consecutive_neg }} 轮负向表达</dd>
      </template>
      <dt>角色记忆</dt><dd>{{ memorySummary }}</dd>
      <dt>情境示范</dt><dd>{{ demo.count ? '选中 ' + demo.count + ' 组' : '未选用' }}</dd>
      <dt>回复来源</dt><dd>{{ routes[reply.route] || reply.source || '未记录' }}
        <template v-if="reply.model"> · {{ reply.model }}</template>
        <template v-if="reply.rejection"> · {{ rejection[reply.rejection] || '未通过检查' }}</template>
      </dd>
      <template v-if="reply.revision">
        <dt>重写检查</dt>
        <dd>{{ reply.revision.accepted ? '已采用重写' : '重写未采用' }}
          <template v-if="grounding[reply.revision.grounding]"> · {{ grounding[reply.revision.grounding] }}</template>
          <template v-if="reply.revision.duration_ms != null"> · {{ reply.revision.duration_ms }} ms</template>
          <template v-if="reply.revision.tokens != null"> · {{ reply.revision.tokens }} tokens</template>
          <div v-if="revisionReason">{{ revisionReason }}</div>
        </dd>
      </template>
    </dl>
  </section>
</template>

<script setup>
import { computed } from 'vue'
import ResponseFocus from './ResponseFocus.vue'

const props = defineProps({ nodes: { type: Array, required: true } })
const node = key => props.nodes.find(n => n.node_key === key)
const flow = computed(() => node('DIALOG_FLOW')?.detail || {})
const semantic = computed(() => node('SEMANTIC')?.output || {})
const reply = computed(() => node('LLM_REPLY')?.detail || {})
const revisionReason = computed(() => node('LLM_REPLY')?.output?.revision)
const grounding = { personal_trait: '性格推断缺少依据', mental_state: '内心推断缺少依据' }
const demo = computed(() => node('ROLE_DEMO')?.output || {})
const stages = { first_meeting:'初识', familiar:'逐渐熟悉', trust:'用户表达信任', user_distance:'保持距离' }
const subjects = { self:'用户本人', other:'其他人', mixed:'多人事件', quoted:'引述', fictional:'虚构情境', unknown:'主体未确定' }
const relations = { continuation:'延续话题', supplement:'补充细节', correction:'纠正前文', contrast:'转折', new_topic:'新话题' }
const moves = { reflect:'回应感受', space:'留白', notice:'关注细节', side:'表达自身反应', connect:'联系前文', quiet:'简短确认', answer:'直接回应', goodnight:'道晚安' }
const behaviors = { listen:'倾听', help:'提供帮助', chat:'闲聊', repair:'接受纠正', switch_topic:'换话题', close:'结束对话', celebrate:'庆祝', crisis:'安全优先', image:'回应图片' }
const routes = { llm:'模型生成', template_degraded:'降级回复', crisis:'安全回复', image:'图片确认', quiet:'安静陪伴短句', preference:'本地偏好确认', local:'本地回复' }
const rejection = {distance:'称呼超出用户要求的距离', question_not_allowed:'出现了不允许的追问', advice_not_allowed:'出现了不允许的建议', empty_or_repeated:'内容为空、重复或重写未通过'}
const stageReasons = {
  distance_set:'用户提出保持距离', distrust_set:'用户明确表示不信任', distance_revoked:'用户明确撤回距离要求',
  trust_set:'用户主动表达信任', trust_revoked:'用户收回信任', familiar_set:'用户主动表示熟悉',
  distance_priority:'继续尊重之前的距离要求', politeness_no_effect:'礼貌表达不改变关系',
  non_self_source_ignored:'表述不确定，保留原有分寸', repair_revert:'按用户的纠正调整分寸',
}
const reasons = {
  expressed_wish:'用户表达了愿望，尚未说愿望已经实现',
  tentative_outcome:'结果尚属推测，暂不按喜讯庆祝',
  invited_question:'用户明确邀请提问',
  explicit_close:'用户希望结束对话', explicit_quiet:'用户想安静一会儿', explicit_topic_switch:'用户要求转换话题',
  user_correction:'用户修正了前面的说法', explicit_help:'用户明确请求帮助', outgoing_draft:'用户明确要求代写或继续修改发给他人的正文', explicit_listen:'用户希望先听完或暂时不要建议',
  focus_shift:'用户在解释自己更在意的部分', reported_assistance:'用户在讲述他人提供的帮助',
  weighing:'用户提到想做的事和顾虑，尚未请求建议',
  definition_request:'用户在询问概念含义', method_request:'用户在询问具体做法', reported_opinion:'转述他人的意见，不代表本人求助',
  explicit_no_question:'用户不希望被追问', topic_advice_declined:'沿用本话题中拒绝建议的要求',
  memory_context:'消息涉及之前说过的事', possible_irony:'字面情绪和语境可能不一致', continuing_detail:'用户补充了上一轮的细节',
  frustration_overrides_positive_tone:'内容包含受挫经历', semantic_act:'参考了语义分析结果', help_intent:'识别到求助意图',
  positive_share:'用户分享了积极进展', casual_chat:'普通闲聊', emotional_expression:'用户正在表达感受',
  uncertain_keep_topic:'意图尚不明确，先延续话题', high_risk_override:'按安全规则处理，跳过角色生成', image_only:'这一轮只发送了图片',
}
const headline = computed(() => {
  const f = flow.value
  if (reply.value.route === 'preference') return '处理偏好保存请求'
  return [behaviors[f.behavior] || '基础对话', moves[f.move]].filter(Boolean).join(' · ')
})
const reason = computed(() => reply.value.route === 'preference' ? '用户明确提出记住一项偏好' : reasons[flow.value.reason])
const context = computed(() => {
  const s = semantic.value
  return [subjects[s.subject], relations[s.relation], s.possible_irony && '可能反讽或苦笑',
    s.focus_shift && '关注点变化', s.preference_shift && '意愿变化'].filter(Boolean).join(' · ')
})
const memorySummary = computed(() => {
  const m = node('ROLE_MEMORY')?.output || {}
  const write = node('PERSIST')?.output?.memory_write
  const stored = { saved:'已保存偏好', updated:'已更新偏好', unchanged:'偏好未改变', disabled:'未开启偏好保存', event:'已记录事件' }
  const read = m.skipped === 'disabled' ? '未开启读取' : m.skipped ? '' : m.count
    ? '检索到 ' + m.count + ' 条' + (m.preferences ? '，含 ' + m.preferences + ' 条偏好' : '') : '无相关记录'
  const withheld = m.preferences_withheld && !m.skipped ? '未取用称呼与喜好' : ''
  return [read, withheld, stored[write]].filter(Boolean).join(' · ') || '本轮跳过'
})
</script>

<style scoped>
.decision { padding:18px; background:white; border:1px solid #e9e6f4; border-radius:14px; margin-bottom:16px; color:#342e4b }
.identity, .limits { display:flex; align-items:center; flex-wrap:wrap; gap:6px; font-size:12px; color:#70678a }
.identity b { color:#544796; margin-right:4px; font-size:14px }
.identity span, .limits span { padding:4px 8px; background:#f4f1fc; border-radius:6px }
.limits span { background:#eaf6ef; color:#226451 }
h3 { font-size:19px; margin:14px 0 10px }
dl { display:grid; grid-template-columns:5em 1fr; font-size:13px; line-height:1.65; gap:9px 10px; padding-top:14px; border-top:1px solid #eeecf6; margin:16px 0 0 }
dt { color:#786f8d }
dd { margin:0; overflow-wrap:anywhere }
</style>
