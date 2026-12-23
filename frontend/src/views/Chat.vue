<template>
  <div class="chat-page">
    <aside class="desktop-history">
      <ConversationList v-bind="historyProps" @create="newSession" @open="openSession" @remove="removeSession" />
    </aside>
    <dialog ref="historyDialog" class="history-dialog" aria-label="会话历史" @click.self="historyDialog.close()">
      <ConversationList v-bind="historyProps" dismissible @create="createFromHistory"
                        @open="openFromHistory" @remove="removeSession" @close="historyDialog.close()" />
    </dialog>

    <main class="chat-main">
      <header class="chat-header">
        <button class="ui-icon-button show-history" type="button" aria-label="打开会话历史" @click="historyDialog.showModal()">
          <AdmIcon name="history" :size="20" />
        </button>
        <div class="chat-heading">
          <small>{{ currentPersona?.name || '对话' }}</small>
          <div class="chat-title">
            <input v-if="editingTitle" ref="titleInput" v-model="titleDraft" class="title-edit"
                   aria-label="会话名称" maxlength="100" @keydown.enter.prevent="saveTitle"
                   @keydown.esc="editingTitle = false" @blur="saveTitle" />
            <template v-else>
              <h1>{{ currentSession?.title || '新的对话' }}</h1>
              <button v-if="currentId" class="ui-icon-button" type="button" aria-label="修改会话名称" @click="startEditTitle">
                <AdmIcon name="edit" :size="15" />
              </button>
            </template>
          </div>
        </div>
        <div class="header-right">
          <div v-if="lastEmotion" class="emotion-badge" :class="lastEmotion.polarity">
            {{ emotionIcon(lastEmotion.type) }} {{ lastEmotion.type }}
          </div>
          <details class="chat-options">
            <summary class="ui-icon-button" title="对话设置" aria-label="对话设置"><AdmIcon name="sliders" :size="19" /></summary>
            <div class="options-panel card">
              <label v-if="llmModels.length" class="option">
                回复模型
                <select v-model="selectedModel" @change="changeModel">
                  <option v-for="m in llmModels" :key="m.id" :value="m.id">{{ m.name }}</option>
                </select>
              </label>
              <label class="option">
                逐字显示回复
                <input type="checkbox" :checked="streaming" @change="toggleStreaming" />
              </label>
              <div v-if="currentPersona" class="option">
                角色记忆
                <button class="ui-button" type="button" :disabled="typing" @click="showMemories">查看与管理</button>
              </div>
              <div class="option points-option">
                <span>积分 <b>{{ points.balance.toLocaleString() }}</b></span>
                <button v-if="!points.claimed_today" class="ui-button" type="button" @click="quickClaim">领取 {{ points.daily_amount }}</button>
                <span v-else>今日已领</span>
              </div>
            </div>
          </details>
        </div>
      </header>

      <div ref="msgBox" class="messages">
        <div class="conversation">
          <div v-if="crisisBanner" class="crisis-banner" role="alert">
            <strong>我们很担心你</strong>
            <p>{{ crisisBanner }}</p>
            <a href="tel:12356">拨打 12356（24 小时心理援助热线）</a>
            <button type="button" class="ui-button" @click="crisisBanner = ''">知道了</button>
          </div>
          <div v-if="daily?.count && !dailyDismissed" class="daily-card">
            <div class="daily-head">
              <strong>今日情绪小结 <time>{{ daily.date }}</time></strong>
              <button class="ui-icon-button" type="button" aria-label="关闭情绪小结" @click="dailyDismissed = true"><AdmIcon name="close" :size="15" /></button>
            </div>
            <p>{{ daily.push_text }}</p>
            <p class="daily-tip">{{ daily.tip }}</p>
          </div>
          <p v-if="initializing || loadingHistory" class="history-status" role="status">正在加载对话…</p>
          <section v-else-if="!messages.length && !typing" class="welcome" aria-labelledby="welcome-heading">
            <div class="welcome-hero">
              <BrandMark :size="27" />
              <h2 id="welcome-heading">{{ currentPersona?.name ? `和${currentPersona.name}聊聊` : '今天感觉怎么样？' }}</h2>
              <p>{{ openingLine || '可以从今天发生的一件小事说起。' }}</p>
            </div>
            <div class="starter-grid">
              <button v-for="prompt in starters" :key="prompt.label" class="starter" type="button" @click="useStarter(prompt.text)">
                <span class="starter-icon"><AdmIcon :name="prompt.icon" :size="18" /></span>
                <span>{{ prompt.label }}</span>
                <AdmIcon name="arrow-right" :size="15" class="starter-arrow" />
              </button>
            </div>
          </section>

          <div v-for="m in messages" :key="m.id" class="msg-row" :class="m.role">
            <ProfileAvatar v-if="m.role === 'assistant'" class="speaker-icon" :src="currentPersona?.avatar" />
            <div class="message-content">
              <span class="speaker">{{ m.role === 'assistant' ? currentPersona?.name || '治愈小窝' : '你' }}</span>
              <div class="bubble">
                <button v-if="m.msg_type === 'image' && m.image_url" class="message-image" type="button" aria-label="预览图片" @click="preview = m.image_url">
                  <img :src="m.image_url" alt="聊天图片" />
                </button>
                <div v-if="m.content" class="b-text">{{ m.content }}<span v-if="m.streaming" class="cursor-inline"></span></div>
                <div v-if="m.role === 'user' && m.emotion_type" class="b-tags">
                  <button class="tag" type="button" :disabled="m.id <= 0" title="校准情绪" @click="openCalibrate(m)">
                    {{ emotionIcon(m.emotion_type) }} {{ m.emotion_type }} <AdmIcon name="edit" :size="12" />
                  </button>
                  <span v-if="m.emotion_source === 'user_calibrated'">已校准</span>
                </div>
                <button v-if="m.action" class="action-card" type="button" @click="doAction(m.action)">
                  <span><b>{{ m.action.label }}</b><small v-if="m.action.detail">{{ m.action.detail }}</small></span>
                  <span class="ac-go">{{ actionGo(m.action) }}</span>
                </button>
                <button v-if="m.role === 'assistant' && m.trace_id" class="b-trace" type="button" @click="openTrace(m.trace_id)">
                  <AdmIcon name="layers" :size="13" /> 处理链路
                </button>
              </div>
            </div>
          </div>
          <p v-if="typing && !messages.some(m => m.streaming)" class="reply-status" role="status">正在回复<span aria-hidden="true">…</span></p>
        </div>
      </div>

      <footer class="composer">
        <form class="composer-box" @submit.prevent="send">
          <textarea ref="draftInput" v-model="draft" rows="2" aria-label="消息"
                    :placeholder="recording ? '正在聆听…请说话' : '写下你想聊的内容…'" @keydown.enter.exact="sendOnEnter"></textarea>
          <div class="composer-bar">
            <button type="button" class="ui-icon-button" aria-label="发送图片" title="发送图片" :disabled="!canSend" @click="pickImage"><AdmIcon name="image" :size="19" /></button>
            <button type="button" class="ui-icon-button" :class="{ recording }" :aria-pressed="recording"
                    aria-label="语音输入" title="语音输入" :disabled="typing" @click="toggleVoice"><AdmIcon name="mic" :size="19" /></button>
            <span class="composer-tip">Enter 发送 · Shift + Enter 换行</span>
            <button type="submit" class="ui-button primary send-btn" :disabled="!canSend || !draft.trim()">
              {{ typing ? '回复中' : '发送' }} <AdmIcon name="send" :size="16" />
            </button>
          </div>
          <input ref="fileInput" type="file" accept="image/*" hidden @change="onFileChange" />
        </form>
      </footer>
    </main>

    <div v-if="preview" class="img-modal" role="dialog" aria-label="图片预览" @click="preview = ''">
      <button class="ui-icon-button" type="button" aria-label="关闭图片预览"><AdmIcon name="close" :size="22" /></button>
      <img :src="preview" alt="预览" />
    </div>
    <div v-if="toastMsg" class="toast" role="status">{{ toastMsg }}</div>
    <div v-if="showCalib" class="calib-mask" @click.self="showCalib = false">
      <section class="calib-modal card" role="dialog" aria-labelledby="calib-heading">
        <div class="daily-head">
          <h2 id="calib-heading">校准情绪</h2>
          <button class="ui-icon-button" type="button" aria-label="关闭校准" @click="showCalib = false"><AdmIcon name="close" /></button>
        </div>
        <p>系统识别为「{{ calibOriginal }}」。哪一种更接近你的感受？</p>
        <div class="calib-grid">
          <button v-for="e in emotionTypes" :key="e" type="button" class="ui-button" :class="{ primary: e === calibOriginal }"
                  :disabled="calibSaving" @click="doCalibrate(e)">{{ emotionIcon(e) }} {{ e }}</button>
        </div>
      </section>
    </div>
    <dialog ref="memoryDialog" class="role-memory" aria-labelledby="memory-title" @close="memoryItems = []">
      <div class="daily-head">
        <h2 id="memory-title">{{ memoryName }}的角色记忆</h2>
        <button class="ui-icon-button" type="button" aria-label="关闭记忆" @click="memoryDialog.close()"><AdmIcon name="close" /></button>
      </div>
      <p v-if="canSavePreferences">发送“记住，叫我小鹿”或“记住，我喜欢无糖茶”，可以把称呼和喜好留给这个角色。</p>
      <p>这里只展示角色的独立记忆。删除记忆不会删除原始消息、画像或个人维基。</p>
      <p v-if="memoryStatus" role="status">{{ memoryStatus }}</p>
      <div v-for="item in memoryItems" :key="item.event_id" class="memory-entry">
        <div><small>{{ item.topic }}</small><div>{{ item.fact }}</div></div>
        <button class="ui-button" type="button" :disabled="removingMemory" @click="forgetMemory(item)">删除</button>
      </div>
    </dialog>
    <TraceDrawer :show="traceShow" :trace-id="traceId" @close="traceShow = false" />
  </div>
</template>

<script setup>
import { ref, computed, nextTick, onMounted, onBeforeUnmount } from 'vue'
import { useRouter } from 'vue-router'
import { api } from '../api'
import { sendMessage, streamMessage } from '../api/chat'
import TraceDrawer from '../components/TraceDrawer.vue'
import AdmIcon from '../components/AdmIcon.vue'
import BrandMark from '../components/BrandMark.vue'
import ConversationList from '../components/ConversationList.vue'
import ProfileAvatar from '../components/ProfileAvatar.vue'

const router = useRouter()

const sessions = ref([])
const points = ref({ balance: 0, claimed_today: false, daily_amount: 100 })

/* ========== AI 模型选择（用户可在聊天页切换） ========== */
const llmModels = ref([])
const selectedModel = ref('')

async function loadModels() {
  try {
    const { data } = await api.get('/chat/models')
    if (data.enabled) {
      llmModels.value = data.models || []
      selectedModel.value = data.current || ''
    } else {
      llmModels.value = []
    }
  } catch (e) { /* 忽略 */ }
}

async function changeModel() {
  try {
    await api.post('/chat/model', { model: selectedModel.value })
    const m = llmModels.value.find((x) => x.id === selectedModel.value)
    toast(`已切换为 ${m?.name || selectedModel.value}`)
  } catch (e) {
    toast(e.response?.data?.detail || '模型切换失败')
    loadModels()
  }
}

async function loadPoints() {
  try {
    const { data } = await api.get('/points/me')
    points.value = data
  } catch (e) { /* 忽略 */ }
}

async function quickClaim() {
  try {
    const { data } = await api.post('/points/claim')
    toast(data.message)
  } catch (e) {
    toast(e.response?.data?.detail || '今天已经领过啦')
  }
  loadPoints()
}
const currentId = ref(null)
const currentSession = computed(() =>
  sessions.value.find((session) => session.id === currentId.value) || null)
const sessionBusy = ref(false)
const loadingHistory = ref(false)
const initializing = ref(true)
const historyDialog = ref(null)
const draftInput = ref(null)
let historyRequest = 0
let sessionListRequest = 0
let sendController
const messages = ref([])
const draft = ref('')
const typing = ref(false)
const canSend = computed(() =>
  !initializing.value && !typing.value && !sessionBusy.value && !loadingHistory.value)
const lastEmotion = ref(null)
const msgBox = ref(null)
const daily = ref(null)
const dailyDismissed = ref(false)
const preview = ref('')
const crisisBanner = ref('')

const CRISIS_TEXT = '如果你此刻有伤害自己的念头，请一定告诉身边可信的人。全国心理援助热线 12356 全年 24 小时免费匿名，专业人员会认真听你说完。你不需要独自扛。'

/* ========== Agent 处理链路（LLM 透明化） ========== */
const traceShow = ref(false)
const traceId = ref('')
function openTrace(tid) {
  traceId.value = tid
  traceShow.value = true
}

/* 行动卡片：工具 / 知识文章 / 疗愈室 / 热线 */
function actionGo(a) {
  if (a.kind === 'heal') return '进入 ›'
  if (a.kind === 'crisis') return '查看 ›'
  return a.article_ref ? '阅读 ›' : '跟我做 ›'
}

function doAction(a) {
  // 疗愈室优先进入专属页；工具/热线优先文章；无引用时展示步骤提示
  if (a.kind === 'heal') { router.push('/heal'); return }
  if (a.article_ref) { router.push(`/knowledge/${a.article_ref.id}`); return }
  if (a.kind === 'crisis') { router.push('/knowledge'); return }
  toast(a.detail || '跟着节奏慢慢来就好')
}
const fileInput = ref(null)
const recording = ref(false)
const showCalib = ref(false)
const calibTarget = ref(null)
const calibOriginal = ref('')
const calibSaving = ref(false)
const personasMap = ref({})
const historyProps = computed(() => ({
  sessions: sessions.value, personas: personasMap.value, currentId: currentId.value,
  busy: !canSend.value, loading: initializing.value,
}))
const currentPersona = computed(() =>
  currentSession.value ? personasMap.value[currentSession.value.persona_id] : null)
const memoryDialog = ref(null), memoryItems = ref([]), memoryName = ref('')
const canSavePreferences = ref(false), removingMemory = ref(false), memoryStatus = ref('')
let memoryRequest = 0
async function showMemories(event) {
  const person = currentPersona.value
  const request = ++memoryRequest
  event.currentTarget.closest('details').open = false
  memoryName.value = person.name
  memoryItems.value = []
  canSavePreferences.value = false
  memoryStatus.value = '正在读取…'
  memoryDialog.value.showModal()
  try {
    const { data } = await api.get('/chat/persona-events', {params:{persona_id:person.id}})
    if (request !== memoryRequest || !memoryDialog.value?.open) return
    memoryItems.value = data.items
    canSavePreferences.value = data.can_save_preferences
    memoryStatus.value = data.items.length ? '' : '这个角色还没有独立记忆。'
  } catch { memoryStatus.value = '读取失败，请稍后重试。' }
}
async function forgetMemory(item) {
  if (!confirm('删除这条角色记忆？原始消息仍会保留。')) return
  removingMemory.value = true
  try {
    await api.delete('/chat/persona-events/' + item.event_id)
    memoryItems.value = memoryItems.value.filter(m => m.event_id !== item.event_id)
    memoryStatus.value = '已删除这条角色记忆。'
  } catch { memoryStatus.value = '删除失败，请重试。' }
  finally { removingMemory.value = false }
}
const openingLine = computed(() => {
  const lines = currentPersona.value?.greetings
  return lines?.length ? lines[Number(currentSession.value.id) % lines.length] : ''
})
const emotionTypes = ['喜悦', '平静', '感恩', '期待', '悲伤', '焦虑', '愤怒', '恐惧', '孤独', '委屈', '低落', '中性']
const editingTitle = ref(false)
const titleDraft = ref('')
const titleInput = ref(null)

const starters = [
  { icon: 'message', label: '聊聊我的一天', text: '想和你聊聊我今天发生的事。' },
  { icon: 'heart', label: '梳理现在的情绪', text: '我有些说不清自己的感受，能陪我一起梳理吗？' },
  { icon: 'leaf', label: '做个短暂的放松练习', text: '我想做一个简单的放松练习。' },
  { icon: 'spark', label: '记下一件开心的小事', text: '今天有件让我开心的小事，想和你分享。' },
]

function useStarter(text) {
  if (!draft.value.trim()) draft.value = text
  draftInput.value?.focus()
}

function startEditTitle() {
  if (!currentSession.value) return
  titleDraft.value = currentSession.value.title || ''
  editingTitle.value = true
  nextTick(() => titleInput.value?.focus())
}

async function saveTitle() {
  if (!editingTitle.value) return
  editingTitle.value = false
  const t = titleDraft.value.trim()
  if (!t || !currentId.value) return
  if (t === currentSession.value?.title) return
  try {
    const id = currentId.value
    const { data } = await api.put(`/chat/sessions/${id}`, { title: t })
    const s = sessions.value.find((x) => x.id === id)
    if (s) s.title = data.title
    toast('会话名称已更新')
  } catch (e) {
    toast(e.response?.data?.detail || '重命名失败')
  }
}
let recognition = null

function polarityOf(t) {
  if (['喜悦', '平静', '感恩', '期待'].includes(t)) return 'positive'
  if (t === '中性') return 'neutral'
  return 'negative'
}

function openCalibrate(m) {
  if (m.id <= 0) return
  calibTarget.value = m
  calibOriginal.value = m.emotion_type || '中性'
  showCalib.value = true
}

async function doCalibrate(type) {
  if (!calibTarget.value || calibSaving.value) return
  const target = calibTarget.value
  calibSaving.value = true
  try {
    const { data } = await api.post('/emotion/calibrate', {
      message_id: target.id, emotion_type: type,
    })
    const m = messages.value.find((x) => x.id === target.id)
    if (m) {
      m.emotion_type = data.corrected
      m.emotion_source = 'user_calibrated'
      if (m === latestUserMessage()) updateEmotion(m.emotion_type, polarityOf(m.emotion_type))
    }
    toast(data.calibrated ? `已校准为「${data.corrected}」，谢谢你的反馈` : '情绪已确认')
    showCalib.value = false
  } catch (e) {
    toast(e.response?.data?.detail || '校准失败，请重试')
  } finally {
    calibSaving.value = false
  }
}

function emotionIcon(t) {
  return ({ 喜悦: '😊', 平静: '😌', 感恩: '🥰', 期待: '✨', 悲伤: '🥺',
   焦虑: '😰', 愤怒: '😠', 恐惧: '😨', 孤独: '🫂', 委屈: '😢', 低落: '🌧️', 中性: '🌤️' })[t] || '🌤️'
}

async function loadSessions() {
  const request = ++sessionListRequest
  const { data } = await api.get('/chat/sessions')
  if (request === sessionListRequest) sessions.value = data
}

function latestUserMessage() {
  return [...messages.value].reverse().find((m) => m.role === 'user' && m.emotion_type)
}

function updateEmotion(type, polarity) {
  lastEmotion.value = type ? { type, polarity } : null
}

function showSession(id, history = []) {
  currentId.value = id
  messages.value = history
  editingTitle.value = false
  showCalib.value = false
  traceShow.value = false
  const last = latestUserMessage()
  updateEmotion(last?.emotion_type, polarityOf(last?.emotion_type))
  crisisBanner.value = last?.high_risk?.length ? CRISIS_TEXT : ''
  scrollDown()
}

async function openSession(id, duringMutation = false) {
  if (typing.value || (sessionBusy.value && !duringMutation) || (id === currentId.value && !loadingHistory.value)) return
  const request = ++historyRequest
  loadingHistory.value = true
  try {
    const { data } = await api.get(`/chat/sessions/${id}/messages`)
    if (request === historyRequest) showSession(id, data)
  } catch (error) {
    if (request === historyRequest) toast(error.response?.data?.detail || '加载会话失败，请重试')
  } finally {
    if (request === historyRequest) loadingHistory.value = false
  }
}

async function newSession() {
  if (typing.value || sessionBusy.value || loadingHistory.value) return
  sessionBusy.value = true
  try {
    const { data } = await api.post('/chat/sessions', { title: '新的对话' })
    sessions.value = [data, ...sessions.value]
    showSession(data.id)
    void refreshSessions()
    return data.id
  } catch (error) {
    toast(error.response?.data?.detail || '创建会话失败，请重试')
  } finally {
    sessionBusy.value = false
  }
}

async function createFromHistory() {
  if (await newSession()) historyDialog.value?.close()
}

async function openFromHistory(id) {
  await openSession(id)
  if (currentId.value === id) historyDialog.value?.close()
}

async function removeSession(s) {
  if (typing.value || sessionBusy.value || loadingHistory.value) return
  if (!confirm(`确定删除对话「${s.title}」吗？删除后不可恢复。`)) return
  sessionBusy.value = true
  try {
    await api.delete(`/chat/sessions/${s.id}`)
    sessionListRequest++
    sessions.value = sessions.value.filter(({ id }) => id !== s.id)
    if (currentId.value === s.id) {
      showSession(null)
      if (sessions.value.length) await openSession(sessions.value[0].id, true)
    }
  } catch (error) {
    toast(error.response?.data?.detail || '删除会话失败，请重试')
  } finally {
    sessionBusy.value = false
  }
}

async function refreshSessions() {
  try {
    await loadSessions()
  } catch {
    // 会话列表更新失败时保留当前消息。
  }
}

const pendingUserId = -1
const pendingReplyId = -2
const streaming = ref(localStorage.getItem('eh_streaming') !== '0')

function toggleStreaming() {
  streaming.value = !streaming.value
  localStorage.setItem('eh_streaming', streaming.value ? '1' : '0')
  toast(streaming.value ? '已切换为流式回复（逐字显示）' : '已切换为整段回复')
}

async function send() {
  const content = draft.value.trim()
  if (!content || !canSend.value) return
  if (!currentId.value && !await newSession()) return
  if (draft.value.trim() === content) draft.value = ''
  await submitMessage(async () => ({ content, model: selectedModel.value || undefined }), content)
}

function sendOnEnter(event) {
  if (event.isComposing || event.keyCode === 229) return
  event.preventDefault()
  void send()
}

async function submitMessage(prepare, content = '') {
  const id = currentId.value
  const controller = new AbortController()
  sendController = controller
  typing.value = true
  const previousEmotion = lastEmotion.value
  let meta
  try {
    const payload = await prepare(controller.signal)
    const pending = { ...payload, id: pendingUserId, role: 'user' }
    messages.value.push(pending)
    scrollDown()
    const result = streaming.value && payload.msg_type !== 'image'
      ? await streamMessage(id, payload, (event) => {
          if (event.type === 'meta') {
            meta = event
            Object.assign(messages.value.find((m) => m.id === pendingUserId), event.user_message)
            updateEmotion(event.emotion.emotion_type, event.emotion.polarity)
            if (event.emotion.high_risk?.length) crisisBanner.value = CRISIS_TEXT
          } else if (event.type === 'chunk' || event.type === 'replace') {
            const reply = messages.value.find((m) => m.id === pendingReplyId)
            if (reply) reply.content = event.type === 'replace' ? event.content : reply.content + event.content
            else messages.value.push({
              id: pendingReplyId, role: 'assistant', content: event.content, streaming: true,
            })
          }
          scrollDown()
        }, controller.signal)
      : await sendMessage(id, payload, controller.signal)
    const emotion = result.emotion || meta?.emotion
    const userMessage = result.user_message || {
      ...meta?.user_message, id: result.user_message_id,
    }
    if (controller.signal.aborted) return
    messages.value = messages.value.filter((m) => m.id > 0)
    messages.value.push({ ...userMessage, high_risk: emotion?.high_risk || [] }, {
      ...result.reply, action: result.action ?? meta?.action, flow: result.flow ?? meta?.flow,
    })
    updateEmotion(emotion?.emotion_type, emotion?.polarity)
    crisisBanner.value = emotion?.high_risk?.length ? CRISIS_TEXT : ''
    void loadDaily()
    await refreshSessions()
  } catch (error) {
    if (controller.signal.aborted) return
    messages.value = messages.value.filter((m) => m.id > 0)
    lastEmotion.value = previousEmotion
    if (content && !draft.value.trim()) draft.value = content
    const detail = error.response?.data?.detail
    toast(typeof detail === 'string' ? detail : (content ? '发送失败，请重试' : '图片发送失败，请重试'))
  } finally {
    if (!controller.signal.aborted) {
      typing.value = false
      void loadPoints()
      scrollDown()
    }
  }
}

function pickImage() { fileInput.value?.click() }

async function onFileChange(e) {
  const file = e.target.files?.[0]
  e.target.value = ''
  if (!file || !canSend.value) return
  if (!currentId.value && !await newSession()) return
  await submitMessage(async (signal) => {
    const form = new FormData()
    form.append('file', file)
    const { data } = await api.post('/chat/upload', form, { signal })
    return { content: '', msg_type: 'image', image_url: data.url }
  })
}

function toggleVoice() {
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition
  if (!SR) { toast('当前浏览器不支持语音输入，请用 Chrome/Edge'); return }
  if (recording.value) { recognition?.stop(); return }
  recognition = new SR()
  recognition.lang = 'zh-CN'
  recognition.interimResults = true
  recognition.continuous = false
  const base = draft.value
  recognition.onresult = (ev) => {
    let text = ''
    for (let i = ev.resultIndex; i < ev.results.length; i++) text += ev.results[i][0].transcript
    draft.value = base + text
  }
  recognition.onstart = () => { recording.value = true }
  recognition.onerror = () => { recording.value = false; toast('语音识别出错，请重试') }
  recognition.onend = () => { recording.value = false }
  recognition.start()
}

let toastTimer = null
const toastMsg = ref('')
function toast(msg) {
  toastMsg.value = msg
  clearTimeout(toastTimer)
  toastTimer = setTimeout(() => { toastMsg.value = '' }, 2600)
}

function scrollDown() {
  nextTick(() => { if (msgBox.value) msgBox.value.scrollTop = msgBox.value.scrollHeight })
}

async function loadDaily() {
  try {
    const { data } = await api.get('/emotion/daily')
    daily.value = data
  } catch (e) { /* 忽略 */ }
}

onMounted(async () => {
  loadDaily()
  loadPoints()
  loadModels()
  try {
    const { data } = await api.get('/chat/personas')
    const m = {}
    data.forEach((p) => { m[p.id] = p })
    personasMap.value = m
  } catch (e) { /* 忽略 */ }
  try {
    await loadSessions()
    if (!currentId.value && sessions.value.length) await openSession(sessions.value[0].id)
  } catch {
    toast('加载会话列表失败，请刷新重试')
  } finally {
    initializing.value = false
  }
})
onBeforeUnmount(() => {
  historyRequest++
  sessionListRequest++
  sendController?.abort()
  recognition?.stop()
  clearTimeout(toastTimer)
})
</script>

<style scoped>
.chat-page { height: 100%; display: grid; grid-template-columns: 214px minmax(0, 1fr); overflow: hidden; background: var(--card); }
.desktop-history { min-height: 0; border-right: 1px solid var(--border); background: #fbfcf9; }
.show-history, .history-dialog { display: none; }
.chat-main { min-width: 0; min-height: 0; display: grid; grid-template-rows: auto minmax(0, 1fr) auto; }
.chat-header {
  min-height: 72px; display: flex; align-items: center; gap: 12px;
  padding: 10px clamp(16px, 3vw, 34px); border-bottom: 1px solid var(--border);
}
.chat-heading { min-width: 0; flex: 1; }
.chat-heading > small { display: block; color: var(--text-soft); font-size: 11px; }
.chat-title { display: flex; gap: 4px; align-items: center; min-width: 0; }
.chat-title h1 { font-size: 16px; line-height: 1.35; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.chat-title button { width: 30px; height: 28px; }
.title-edit { max-width: 100%; width: 245px; border: 1px solid var(--border); border-radius: 7px; padding: 3px 8px; font-size: 14px; }
.header-right { display: flex; align-items: center; gap: 8px; flex: none; }
.emotion-badge { font-size: 12px; font-weight: 650; background: var(--surface-hover); padding: 4px 9px; border-radius: 20px; }
.emotion-badge.positive { color: var(--primary-ink); background: var(--primary-soft); }
.emotion-badge.negative { color: #8f4040; background: #faeee9; }
.chat-options { position: relative; }
.chat-options summary { cursor: pointer; list-style: none; }
.chat-options summary::-webkit-details-marker { display: none; }
.options-panel { position: absolute; right: 0; top: 43px; width: 250px; padding: 9px 13px; z-index: 14; box-shadow: 0 10px 32px rgb(27 52 44 / .12); }
.option { display: flex; min-height: 38px; align-items: center; justify-content: space-between; gap: 12px; font-size: 13px; }
.option + .option { border-top: 1px solid var(--border); }
.option input { accent-color: var(--primary); }
.option select { max-width: 145px; padding: 4px; border: 1px solid var(--border); border-radius: 6px; color: var(--text); background: var(--card); }
.option button { min-height: 29px; padding: 3px 8px; }
.role-memory { width:min(460px,92vw); margin:auto; border:1px solid var(--border); border-radius:20px; background:var(--card,#fff); color:var(--text); padding:22px; max-height:78dvh; }
.role-memory::backdrop { background:rgb(20 40 33 / .38) }
.role-memory h2 { font-size:19px }
.role-memory p { font-size:13px; line-height:1.7; margin:10px 0; color:var(--text-soft) }
.memory-entry { display:flex; align-items:center; justify-content:space-between; gap:12px; padding:12px 0; border-top:1px solid var(--border); font-size:14px; overflow-wrap:anywhere }
.memory-entry small { color:var(--primary-ink); line-height:2 }
.memory-entry button { flex:none; font-size:12px }
.points-option { color: var(--text-soft); }
.messages { overflow-y: auto; overscroll-behavior: contain; }
.conversation { max-width: 838px; margin: 0 auto; padding: 26px 24px 15px; }
.history-status, .reply-status { color: var(--text-soft); font-size: 13px; padding: 18px 4px; }
.welcome { padding-top: clamp(18px, 6.5vh, 75px); }
.welcome-hero {
  border-radius: 18px; padding: clamp(23px, 3.5vw, 46px);
  background: radial-gradient(ellipse at 90% 10%, #d7e9da 0, transparent 66%), #eef3ed;
  border: 1px solid #e5ebe2;
}
.welcome-hero .brand-mark { --mark-size: 48px; border-radius: 14px; }
.welcome h2 { font-size: clamp(23px, 3vw, 37px); letter-spacing: -.04em; line-height: 1.25; margin-top: 16px; font-weight: 750; }
.welcome p { margin-top: 9px; color: var(--text-soft); font-size: 14px; }
.starter-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; margin-top: 15px; }
.starter {
  border: 1px solid var(--border); border-radius: 11px; min-height: 57px;
  background: var(--card); color: var(--text); font-size: 13px; font-weight: 620;
  padding: 8px 12px 8px 9px; display: flex; align-items: center; gap: 9px; text-align: left;
}
.starter:hover { background: var(--bg); border-color: var(--border-strong); }
.starter-icon, .speaker-icon { width: 32px; height: 32px; flex: none; display: grid; place-items: center; border-radius: 8px; background: var(--primary-soft); color: var(--primary-ink); }
.starter-arrow { margin-left: auto; color: var(--text-soft); flex: none; }
.daily-card, .crisis-banner { border: 1px solid var(--border); background: var(--bg); padding: 11px 16px; border-radius: 11px; margin-bottom: 19px; font-size: 13px; }
.daily-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.daily-head button { width: 28px; height: 28px; }
.daily-head time, .daily-tip { color: var(--text-soft); font-size: 12px; }
.daily-head time { margin-left: 5px; font-weight: 400; }
.daily-tip { margin-top: 4px; }
.crisis-banner { color: #813b3b; background: #fff4ee; border-color: #eed3c9; }
.crisis-banner p { margin: 5px 0 8px; }
.crisis-banner a { color: inherit; text-decoration: underline; margin-right: 10px; }
.msg-row { display: flex; align-items: flex-start; gap: 10px; margin: 0 0 20px; }
.msg-row.user { justify-content: flex-end; }
.speaker-icon { overflow: hidden; margin-top: 1px; }
.message-content { min-width: 0; max-width: min(86%, 700px); }
.speaker { display: block; color: var(--text-soft); font-size: 11px; font-weight: 650; margin: 0 4px 5px; }
.user .speaker { text-align: right; }
.bubble { font-size: 14px; line-height: 1.75; padding: 10px 14px; border-radius: 4px 12px 12px 12px; color: var(--text); background: #f5f7f4; }
.user .bubble { border-radius: 12px 4px 12px 12px; background: var(--primary-soft); }
.b-text { white-space: pre-wrap; overflow-wrap: anywhere; }
.message-image { border: 0; background: transparent; display: block; max-width: 100%; cursor: zoom-in; }
.message-image img { display: block; max-width: min(240px, 100%); max-height: 300px; border-radius: 8px; object-fit: contain; }
.b-tags { display: flex; align-items: center; gap: 8px; margin-top: 6px; font-size: 11px; color: var(--text-soft); }
.tag, .b-trace { display: inline-flex; align-items: center; gap: 5px; border: 1px solid var(--border); border-radius: 7px; padding: 2px 7px; background: var(--card); color: var(--primary-ink); font-size: 11px; }
.b-trace { margin-top: 7px; }
.action-card {
  display: flex; align-items: center; justify-content: space-between; gap: 12px;
  max-width: 100%; padding: 8px 10px; margin-top: 8px; text-align: left;
  border: 1px solid var(--border); border-radius: 8px; background: var(--card); color: var(--primary-ink);
}
.action-card small { display: block; color: var(--text-soft); }
.ac-go { font-size: 11px; flex: none; }
.cursor-inline { display: inline-block; width: 2px; height: 1em; margin-left: 2px; vertical-align: text-bottom; background: var(--primary); animation: blink .9s steps(2, jump-none) infinite; }
@keyframes blink { 50% { opacity: 0; } }
.composer { padding: 9px 24px max(18px, env(safe-area-inset-bottom)); }
.composer-box { max-width: 790px; margin: 0 auto; background: var(--card); border: 1px solid var(--border-strong); border-radius: 14px; padding: 9px; box-shadow: var(--shadow); }
.composer-box:focus-within { border-color: var(--primary); }
.composer textarea { display: block; width: 100%; resize: none; border: 0; padding: 6px; font-size: 14px; color: var(--text); background: transparent; }
.composer textarea:focus { outline: none; }
.composer-bar { display: flex; align-items: center; gap: 3px; }
.composer-tip { color: var(--text-soft); font-size: 11px; padding-left: 6px; }
.send-btn { margin-left: auto; }
.recording { background: #faeee9; color: var(--danger); }
.calib-mask, .img-modal { position: fixed; inset: 0; z-index: 110; display: grid; place-items: center; background: rgb(20 37 31 / .58); padding: 16px; }
.img-modal img { max-width: 100%; max-height: 90vh; border-radius: 10px; object-fit: contain; }
.img-modal button { position: absolute; top: 12px; right: 12px; color: white; }
.calib-modal { width: min(460px, 100%); padding: 18px; }
.calib-modal h2 { font-size: 16px; }
.calib-modal p { margin: 6px 0 12px; color: var(--text-soft); font-size: 13px; }
.calib-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 7px; }
.toast { position: fixed; bottom: 28px; left: 50%; transform: translateX(-50%); z-index: 170; width: max-content; max-width: 92vw; background: var(--text); color: white; padding: 8px 14px; border-radius: 9px; font-size: 13px; }
@media (max-width: 1060px) {
  .chat-page { grid-template-columns: minmax(0, 1fr); }
  .desktop-history { display: none; }
  .show-history { display: inline-grid; }
  .history-dialog[open] { display: block; margin: 0; width: min(325px, 85vw); height: 100dvh; max-height: none; padding: 0; border: 0; color: var(--text); background: #fbfcf9; }
  .history-dialog::backdrop { background: rgb(15 32 28 / .35); }
}
@media (max-width: 540px) {
  .chat-header { min-height: 59px; padding: 6px 10px; gap: 6px; }
  .conversation { padding: 15px 13px 10px; }
  .welcome { padding-top: 7px; }
  .starter-grid { gap: 7px; }
  .starter { padding: 7px; font-size: 12px; gap: 6px; min-height: 48px; }
  .starter-icon { width: 25px; height: 25px; }
  .starter-arrow { display: none; }
  .composer { padding: 5px 10px max(9px, env(safe-area-inset-bottom)); }
  .composer-tip { display: none; }
  .composer textarea { font-size: 16px; }
}
@media (prefers-reduced-motion: reduce) {
  .cursor-inline { animation: none; }
}
</style>
