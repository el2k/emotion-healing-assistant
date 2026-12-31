<template>
  <transition name="drawer">
    <div v-if="show" class="trace-mask" @click.self="$emit('close')">
      <div ref="drawer" class="trace-drawer" role="dialog" aria-label="处理链路" tabindex="-1" @keydown.esc="$emit('close')">
        <div class="tr-head">
          <div>
            <div class="tr-title">处理链路</div>
            <div class="tr-sub">
              本轮回复的判断与执行记录
              <template v-if="data">
                · {{ data.node_count }} 个节点 · 节点累计 {{ data.total_ms }}ms
              </template>
            </div>
          </div>
          <button aria-label="关闭链路" class="tr-close" @click="$emit('close')">✕</button>
        </div>

        <div class="tr-body">
          <div v-if="loading" class="tr-empty">轨迹加载中…（落库为异步，稍等片刻）</div>
          <div v-else-if="error" class="tr-empty tr-err">⚠ {{ error }}</div>
          <template v-else-if="data">
            <!-- 左：节点路径 -->
            <div class="tr-left">
              <button type="button"
                v-for="n in data.nodes" :key="n.order"
                class="tr-node" :class="{ sel: active && active.order === n.order, fail: !n.result }"
                :aria-pressed="active?.order === n.order" @click="selectNode(n)"
              >
                <div class="tr-node-bar" :style="{ height: barHeight(n.duration_ms) + 'px' }"></div>
                <div class="tr-node-main">
                  <div class="tr-node-line1">
                    <span class="tr-type" :class="typeClass(n.node_type)">{{ n.node_type }}</span>
                    <b>{{ nodeTitle(n) }}</b>
                    <span class="tr-ms">{{ n.duration_ms }}ms</span>
                    <span v-if="!n.result" class="tr-fail">失败</span>
                  </div>
                  <div v-if="n.detail && n.detail.model" class="tr-node-line2">
                    模型 {{ n.detail.model }}<template v-if="n.detail.tokens"> · {{ n.detail.tokens }} tokens</template>
                  </div>
                </div>
              </button>
            </div>

            <!-- 右：选中节点详情 -->
            <div class="tr-right" ref="detailsPane">
              <template v-if="active">
                <div class="tr-detail-hd">
                  <b>{{ nodeTitle(active) }}</b>
                  <span class="tr-type" :class="typeClass(active.node_type)">{{ active.node_type }}</span>
                  <span class="tr-ms">{{ active.duration_ms }}ms</span>
                </div>
                <p v-if="active.error" class="tr-detail-err">⚠ {{ active.error }}</p>
                <TraceDecision v-if="hasDecision && active.node_key === 'DIALOG_FLOW'" :nodes="data.nodes" />
                <section v-if="knowledge" class="tr-panel tr-knowledge">
                  <div class="tr-panel-hd">
                    <span>{{ knowledgeLabel[knowledge.status] }}</span>
                    <span>{{ active.input?.intent }}</span>
                  </div>
                  <p>{{ knowledge.reason }}</p>
                  <div v-for="article in knowledge.articles" :key="article.id">
                    <strong>{{ article.title }}</strong>
                    <span v-if="article.section_title"> · {{ article.section_title }}</span>
                    <details><summary>查看引用内容</summary>{{ article.section }}</details>
                  </div>
                  <div v-if="data.knowledge_feedback" class="kb-vote">
                    <span>这条参考资料和你的问题相关吗？</span>
                    <button v-for="v in votes" :key="v.key" type="button" :disabled="voting"
                      :aria-pressed="data.knowledge_feedback.vote === v.key" @click="vote(v.key)">{{ v.label }}</button>
                    <span v-if="voteError" role="alert">{{ voteError }}</span>
                    <small v-else-if="data.knowledge_feedback.vote" role="status">已记录，再点一次可撤回</small>
                  </div>
                </section>
                <div class="tr-panel">
                  <div class="tr-panel-hd">
                    <span>{{ inputLabel(active) }}</span>
                    <button v-if="hasText(active.input)" class="tr-copy" @click="copy(active.input)">复制</button>
                  </div>
                  <!-- LLM 节点的入参是 messages 数组：逐条展示 role + 内容 -->
                  <template v-if="active.node_key === 'LLM_REPLY' && Array.isArray(active.input?.messages)">
                    <div v-if="active.input.truncated" class="tr-msg-mini">上下文超过存储上限，以下为节选。原始消息共 {{ active.input.message_count }} 条。</div>
                    <div v-for="(m, i) in active.input.messages" :key="i" class="tr-msg">
                      <span class="tr-msg-role" :class="m.role">{{ m.role }}</span>
                      <div class="tr-msg-content">{{ m.content }}</div>
                    </div>
                    <div v-if="active.input.user_message" class="tr-msg-mini">用户消息：{{ active.input.user_message }}</div>
                    <div v-if="active.input.model" class="tr-msg-mini">请求模型：{{ active.input.model }}</div>
                  </template>
                  <pre v-else-if="hasText(active.input)" class="tr-json">{{ pretty(active.input) }}</pre>
                  <div v-else class="tr-none">—</div>
                </div>
                <div class="tr-panel">
                  <div class="tr-panel-hd">
                    <span>出参</span>
                    <button v-if="hasText(active.output)" class="tr-copy" @click="copy(active.output)">复制</button>
                  </div>
                  <pre v-if="hasText(active.output)" class="tr-json tr-json-out">{{ pretty(active.output) }}</pre>
                  <div v-else class="tr-none">—</div>
                </div>
                <div v-if="hasText(active.detail)" class="tr-panel">
                  <div class="tr-panel-hd">执行详情</div>
                  <pre class="tr-json">{{ pretty(active.detail) }}</pre>
                </div>
              </template>
              <div v-else class="tr-empty">← 点击左侧节点查看详情</div>
            </div>
          </template>
        </div>

        <div class="tr-foot">
          仅本人和管理员可查看。执行记录可能含有聊天原文和个人画像，复制前请检查隐私。
        </div>
      </div>
    </div>
  </transition>
</template>

<script setup>
import { ref, watch, computed, nextTick } from 'vue'
import TraceDecision from './TraceDecision.vue'
import { api } from '../api'

const props = defineProps({
  show: { type: Boolean, default: false },
  traceId: { type: String, default: '' },
})
defineEmits(['close'])

const loading = ref(false)
const data = ref(null)
const error = ref('')
const active = ref(null)
const detailsPane = ref(null)
const drawer = ref(null)
const decision = computed(() => data.value?.nodes?.find(n => n.node_key === 'DIALOG_FLOW' && n.detail?.persona))
const votes = [{key: 'relevant', label: '相关'}, {key: 'irrelevant', label: '不相关'}]
const voting = ref(false)
const voteError = ref('')
async function vote(value) {
  const current = data.value
  if (voting.value || !current?.knowledge_feedback) return
  voting.value = true
  voteError.value = ''
  try {
    const selected = current.knowledge_feedback.vote === value ? null : value
    const result = await api.put('/chat/trace/' + current.trace_id + '/knowledge-feedback', {vote: selected})
    current.knowledge_feedback = result.data
  } catch {
    if (current === data.value) voteError.value = '提交失败，请稍后重试'
  } finally {
    voting.value = false
  }
}
const knowledgeLabel = { hit: '已选参考资料', miss: '未找到合适资料', skip: '本轮不查知识库' }
const knowledge = computed(() => {
  const n = active.value
  return n?.node_key === 'KNOWLEDGE_RETRIEVAL' && knowledgeLabel[n.output?.status] ? n.output : null
})
const hasDecision = computed(() => Boolean(decision.value))
function selectNode(n) {
  active.value = n
  if (detailsPane.value) detailsPane.value.scrollTop = 0
  nextTick(() => drawer.value?.querySelector('.tr-node.sel')?.scrollIntoView({ block: 'nearest', inline: 'center' }))
}
function nodeTitle(n) {
  if (n.node_key === 'MEMORY') {
    if (n.input?.scope === 'persona_events') return '角色记忆检索'
    if (n.input?.scope === 'persona_demonstrations') return '对话示范筛选'
  }
  if (n.node_key === 'KNOWLEDGE_RETRIEVAL' && data.value?.knowledge_feedback) return '知识库检索 · 评价资料'
  return n.node_name
}

async function load(traceId, signal) {
  voteError.value = ''
  loading.value = true
  error.value = ''
  data.value = null
  active.value = null
  // 异步落库：最多重试 6 次（每次 ~0.7s）
  for (let i = 0; i < 6; i++) {
    try {
      const { data: d } = await api.get(`/chat/trace/${traceId}`, { signal })
      if (signal.aborted) return
      data.value = d
      selectNode(decision.value || d.nodes?.find(n => n.node_key === 'LLM_REPLY') || d.nodes?.[0])
      loading.value = false
      return
    } catch (e) {
      if (signal.aborted) return
      if (e.response?.status !== 404) {
        error.value = e.response?.data?.detail || '轨迹查询失败'
        loading.value = false
        return
      }
      if (i < 5) await new Promise((resolve) => setTimeout(resolve, 700))
      if (signal.aborted) return
    }
  }
  error.value = '轨迹尚未就绪（异步落库中），请稍后再试'
  loading.value = false
}

watch(() => props.show ? props.traceId : '', (traceId, _, onCleanup) => {
  if (!traceId) return
  const controller = new AbortController()
  onCleanup(() => controller.abort())
  nextTick(() => drawer.value?.focus())
  load(traceId, controller.signal)
}, { immediate: true })

function typeClass(t) {
  return {
    LLM: 'is-llm', Emotion: 'is-emo', Intent: 'is-intent', Memory: 'is-mem',
    Flow: 'is-flow', Persist: 'is-persist', Fallback: 'is-fb', Tool: 'is-tool',
    General: 'is-gen',
  }[t] || 'is-gen'
}
function barHeight(ms) {
  const max = Math.max(...(data.value?.nodes || []).map((n) => n.duration_ms), 1)
  return Math.max(6, Math.round(ms / max * 44))
}
function inputLabel(n) {
  return Array.isArray(n.input?.messages) ? '入参 · 首次生成请求' : '入参'
}
function hasText(v) {
  return v !== null && v !== undefined && v !== '' && !(typeof v === 'object' && !Object.keys(v).length)
}
function pretty(v) {
  if (typeof v === 'string') return v
  try { return JSON.stringify(v, null, 2) } catch (e) { return String(v) }
}
async function copy(v) {
  try {
    await navigator.clipboard.writeText(pretty(v))
  } catch (e) { /* 忽略 */ }
}
</script>

<style scoped>
.trace-mask { position: fixed; inset: 0; background: rgba(30, 25, 48, .38); backdrop-filter: blur(2px); display: flex; justify-content: flex-end; z-index: 160; }
.trace-drawer { width: min(880px, 94vw); height: 100%; background: #fbf9fe; display: flex; flex-direction: column; box-shadow: -12px 0 40px rgba(40, 30, 70, .18); }

.tr-head { flex: none; padding: 18px 22px 14px; background: #fff; border-bottom: 1px solid #efeaf8; display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; }
.tr-title { font-size: 17px; font-weight: 700; color: #33284f; }
.tr-sub { font-size: 12px; color: #8b869b; margin-top: 4px; line-height: 1.6; }
.tr-close { border: none; background: #f6f2fc; color: #6f6885; width: 30px; height: 30px; border-radius: 9px; cursor: pointer; font-size: 14px; }
.tr-close:hover { background: #efe8fa; }

.tr-body { flex: 1; display: flex; min-height: 0; }
.tr-left { width: 300px; flex: none; overflow-y: auto; padding: 14px; border-right: 1px solid #f1ecfa; background: #f8f5fd; }
.tr-right { flex: 1; min-width: 0; overflow-y: auto; padding: 16px 18px; }

.tr-node { width:100%; border:0; background:none; text-align:left; font:inherit; display: flex; gap: 9px; padding: 7px 8px; border-radius: 10px; cursor: pointer; margin-bottom: 3px; align-items: stretch; }
.tr-node:hover { background: #f1ecfa; }
.tr-node.sel { background: #ece5fa; }
.tr-node-bar { width: 4px; flex: none; border-radius: 2px; background: #d9d0ef; }
.tr-node.sel .tr-node-bar { background: #7c6fd0; }
.tr-node.fail .tr-node-bar { background: #d9536b; }
.tr-node-main { min-width: 0; flex: 1; }
.tr-node-line1 { display: flex; align-items: center; gap: 7px; flex-wrap: wrap; }
.tr-node-line1 b { font-size: 12.5px; color: #3a3545; font-weight: 600; }
.tr-ms { font-size: 10.5px; color: #9a94ab; font-family: Consolas, monospace; margin-left: auto; }
.tr-node-line2 { font-size: 10.5px; color: #8b869b; margin-top: 3px; font-family: Consolas, monospace; }
.tr-fail { font-size: 10px; color: #d9536b; background: #fdeef0; padding: 0 6px; border-radius: 7px; }

.tr-type { flex: none; font-size: 10px; padding: 1px 7px; border-radius: 7px; font-weight: 600; font-family: Consolas, monospace; }
.tr-type.is-llm { color: #2a7fa8; background: #e8f4fb; }
.tr-type.is-emo { color: #d9536b; background: #fdeef0; }
.tr-type.is-intent { color: #d68a2e; background: #fff4e8; }
.tr-type.is-mem { color: #2f9e6b; background: #e9f8ef; }
.tr-type.is-flow { color: #7c6fd0; background: #f0ecff; }
.tr-type.is-persist { color: #6f6885; background: #f1eef7; }
.tr-type.is-fb { color: #b26a1d; background: #fff4e8; }
.tr-type.is-tool { color: #2e9e8f; background: #e5f7f4; }
.tr-type.is-gen { color: #9a94ab; background: #f6f4f8; }

.tr-detail-hd { display: flex; align-items: center; gap: 10px; margin-bottom: 10px; flex-wrap: wrap; }
.tr-detail-hd b { font-size: 15px; color: #33284f; }
.tr-detail-err { font-size: 12.5px; color: #d9536b; background: #fdeef0; border-radius: 8px; padding: 8px 12px; }

.tr-panel { background: #fff; border: 1px solid #efeaf8; border-radius: 12px; margin-bottom: 12px; overflow: hidden; }
.tr-panel-hd { display: flex; justify-content: space-between; align-items: center; padding: 8px 12px; background: #faf8fe; border-bottom: 1px solid #f1ecfa; font-size: 12px; color: #6f6885; font-weight: 600; }
.tr-copy { border: none; background: #f0ecff; color: #6f63b8; font-size: 10.5px; border-radius: 7px; padding: 3px 9px; cursor: pointer; }
.tr-copy:hover { background: #e4dcf9; }
.tr-json { margin: 0; padding: 12px; font-size: 11.5px; line-height: 1.7; white-space: pre-wrap; word-break: break-word; color: #3a3545; font-family: 'Cascadia Code', Consolas, monospace; max-height: 34vh; overflow-y: auto; }
.tr-knowledge { font-size: 13px; line-height: 1.7; color: #433b54; overflow-wrap: anywhere; }
.tr-knowledge p, .tr-knowledge > div:not(.tr-panel-hd) { margin: 10px 12px; }
.kb-vote { display:flex; flex-wrap:wrap; gap:8px; align-items:center; padding-top:10px; border-top:1px solid #e9e4f1; }
.kb-vote button { background:white; color:#316750; padding:4px 11px; border:1px solid #b6d7ca; border-radius:12px; cursor:pointer; }
.kb-vote button[aria-pressed=true] { background:#26624f; color:white; }
.kb-vote small { color:#71698a; }
.tr-knowledge details { white-space: pre-wrap; margin-top: 5px; }
.tr-knowledge summary { cursor: pointer; color: #28644f; }
.tr-json-out { color: #2f6e4f; background: #fbfefc; }
.tr-none { padding: 16px; text-align: center; color: #b9b3c9; font-size: 12px; }

/* LLM messages 分条展示 */
.tr-msg { display: flex; gap: 9px; padding: 9px 12px; border-bottom: 1px solid #f6f2fc; align-items: flex-start; }
.tr-msg:last-of-type { border-bottom: none; }
.tr-msg-role { flex: none; font-size: 10px; padding: 2px 7px; border-radius: 7px; font-family: Consolas, monospace; margin-top: 2px; font-weight: 600; }
.tr-msg-role.system { color: #7c6fd0; background: #f0ecff; }
.tr-msg-role.user { color: #2a7fa8; background: #e8f4fb; }
.tr-msg-role.assistant { color: #2f9e6b; background: #e9f8ef; }
.tr-msg-content { font-size: 11.5px; line-height: 1.75; color: #3a3545; white-space: pre-wrap; word-break: break-word; max-height: 180px; overflow-y: auto; }
.tr-msg-mini { padding: 6px 12px; font-size: 11px; color: #8b869b; background: #faf8fe; border-top: 1px solid #f1ecfa; }

.tr-empty { padding: 60px 20px; text-align: center; color: #9a94ab; font-size: 13px; width: 100%; }
.tr-err { color: #d9536b; }

.tr-foot { flex: none; padding: 10px 22px; font-size: 11px; color: #9a94ab; background: #fff; border-top: 1px solid #efeaf8; line-height: 1.6; }

@media (max-width: 760px) {
  .trace-drawer { width:100% }
  .tr-body { flex-direction:column }
  .tr-left { display:flex; width:auto; overflow-x:auto; padding:8px; gap:4px; border-bottom:1px solid #eeeaf8 }
  .tr-node { width:160px; flex:none; padding:6px 8px; margin:0 }
  .tr-node-bar, .tr-node-line2, .tr-node-line1 .tr-type { display:none }
  .tr-node-main { width:100% }
  .tr-right { padding:12px }
  .tr-head { padding:14px }
  .tr-close { flex:none }
}
.drawer-enter-active, .drawer-leave-active { transition: opacity .18s ease; }
.drawer-enter-active .trace-drawer, .drawer-leave-active .trace-drawer { transition: transform .22s ease; }
.drawer-enter-from, .drawer-leave-to { opacity: 0; }
.drawer-enter-from .trace-drawer, .drawer-leave-to .trace-drawer { transform: translateX(30px); }
</style>
