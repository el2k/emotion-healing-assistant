<template>
  <div class="chat-page">
    <!-- 侧边栏 -->
    <aside class="sidebar">
      <div class="brand">
        <span class="logo">☾</span>
        <span class="title">治愈小窝</span>
      </div>

      <div class="nav-links">
        <router-link to="/forum">🌱 社区</router-link>
        <router-link to="/personas">🎭 角色</router-link>
        <router-link to="/vrm">🎀 3D</router-link>
        <router-link to="/knowledge">📖 知识</router-link>
        <router-link to="/heal">🩺 疗愈</router-link>
        <router-link to="/fortune">🔮 测测</router-link>
      </div>

      <button class="new-btn" :disabled="typing || sessionBusy || loadingHistory" @click="newSession">＋ 新的倾诉</button>

      <div class="session-list">
        <div
          v-for="s in sessions"
          :key="s.id"
          class="session-item"
          :class="{ active: currentId === s.id }"
          @click="openSession(s.id)"
        >
          <div class="s-main">
            <div class="s-title">
              <img v-if="personasMap[s.persona_id]?.avatar" :src="personasMap[s.persona_id].avatar" class="s-ava" alt="" />
              <template v-else>{{ personasMap[s.persona_id]?.emoji }}</template>
              {{ s.title }}
            </div>
            <div class="s-time">{{ timeText(s.updated_at) }}</div>
          </div>
          <button class="s-del" title="删除对话" :disabled="typing || sessionBusy || loadingHistory" @click.stop="removeSession(s)">✕</button>
        </div>
        <div v-if="!sessions.length" class="empty">还没有对话，开始第一段吧</div>
      </div>

      <div class="sidebar-foot">
        <div class="user" @click="toggleUser">
          <div class="avatar" :class="{ 'avatar-img-wrap': isImg(auth.avatar) }">
            <img v-if="isImg(auth.avatar)" :src="auth.avatar" class="avatar-img" alt="头像" />
            <template v-else>{{ auth.avatar || auth.nickname?.[0] || '友' }}</template>
          </div>
          <div class="u-meta">
            <div class="u-name">{{ auth.nickname }}</div>
            <div class="u-role">{{ auth.isAdmin ? '管理员' : '倾诉者' }}</div>
          </div>
        </div>
        <div v-if="userMenu" class="user-menu card">
          <div class="um-points">
            <span>🎁 积分 <b>{{ points.balance.toLocaleString() }}</b></span>
            <a v-if="!points.claimed_today" @click.prevent="quickClaim">领 {{ points.daily_amount }}</a>
            <span v-else class="claimed">今日已领 ✓</span>
          </div>
          <router-link to="/account">👤 个人信息</router-link>
          <router-link to="/profile">📊 我的情绪档案</router-link>
          <router-link v-if="auth.isAdmin" to="/admin">🛠 进入管理平台</router-link>
          <a @click.prevent="logout">退出登录</a>
        </div>
      </div>
    </aside>

    <!-- 主区 -->
    <main class="chat-main">
      <header class="chat-header">
        <div>
          <div class="chat-title">
            <span v-if="currentPersona" class="persona-chip">
              <img v-if="currentPersona.avatar" :src="currentPersona.avatar" class="chip-ava" alt="" />
              <template v-else>{{ currentPersona.emoji }}</template>
              {{ currentPersona.name }}
            </span>
            <template v-if="editingTitle">
              <input ref="titleInput" v-model="titleDraft" class="title-edit" maxlength="100"
                     @keydown.enter.prevent="saveTitle" @keydown.esc="editingTitle = false"
                     @blur="saveTitle" />
            </template>
            <template v-else>
              {{ currentSession?.title || '新的对话' }}
              <button v-if="currentId" class="title-edit-btn" title="修改会话名称"
                      @click="startEditTitle">✎</button>
            </template>
          </div>
          <div class="chat-sub">每一次倾诉，都有人温柔回应</div>
        </div>
        <div class="header-right">
          <div v-if="lastEmotion" class="emotion-badge" :class="lastEmotion.polarity">
            <span>{{ emotionIcon(lastEmotion.type) }}</span> {{ lastEmotion.type }}
          </div>
          <select v-if="llmModels.length" v-model="selectedModel" class="model-select"
                  title="选择回复使用的 AI 模型" @change="changeModel">
            <option v-for="m in llmModels" :key="m.id" :value="m.id">{{ m.name }}</option>
          </select>
          <button class="stream-toggle" :class="{ on: streaming }"
                  :title="streaming ? '流式回复：逐字显示' : '整段回复：一次显示'"
                  @click="toggleStreaming">
            {{ streaming ? '⚡ 流式' : '📝 整段' }}
          </button>
          <router-link to="/profile" class="profile-link">情绪档案</router-link>
          <router-link to="/account" class="profile-link">个人信息</router-link>
        </div>
      </header>

      <div ref="msgBox" class="messages">
        <!-- 危机提示横幅（后端识别到高危信号时出现） -->
        <div v-if="crisisBanner" class="crisis-banner">
          <b>⚠️ 我们很担心你</b>
          <p>{{ crisisBanner }}</p>
          <a href="tel:12356">拨打 12356（24 小时心理援助热线）</a>
          <button class="cb-close" @click="crisisBanner = ''">知道了</button>
        </div>
        <!-- 每日情绪推送卡片 -->
        <div v-if="daily && !dailyDismissed" class="daily-card">
          <div class="daily-head">
            <span class="daily-title">🌤 今日情绪小结 · {{ daily.date }}</span>
            <button class="daily-close" @click="dailyDismissed = true">✕</button>
          </div>
          <p class="daily-text">{{ daily.push_text }}</p>
          <p class="daily-tip">💡 {{ daily.tip }}</p>
        </div>

        <div v-if="!messages.length && !daily" class="welcome">
          <div class="w-emoji">🌿</div>
          <p>你好呀，我是你的治愈小窝。</p>
          <p class="w-sub">无论开心、难过还是迷茫，都可以放心说给我听。</p>
        </div>

        <div v-for="m in messages" :key="m.id" class="msg-row" :class="m.role">
          <div class="bubble">
            <img v-if="m.msg_type === 'image' && m.image_url" :src="m.image_url"
                 class="b-img" alt="图片" @click="preview = m.image_url" />
            <div v-if="m.content" class="b-text">{{ m.content }}<span v-if="m.streaming" class="cursor-inline"></span></div>
            <div v-if="m.role === 'user' && m.emotion_type" class="b-tags">
              <span class="tag emo clickable" title="点击校准情绪" @click="openCalibrate(m)">
                {{ emotionIcon(m.emotion_type) }} {{ m.emotion_type }}
                <span class="calib-edit">✎</span>
              </span>
              <span v-if="m.emotion_source === 'user_calibrated'" class="calib-done">已校准</span>
            </div>
            <div v-if="m.action" class="action-card" @click="doAction(m.action)">
              <div class="ac-main">
                <b>{{ m.action.label }}</b>
                <span v-if="m.action.detail">{{ m.action.detail }}</span>
              </div>
              <span class="ac-go">{{ actionGo(m.action) }}</span>
            </div>
            <div v-if="m.role === 'assistant' && m.trace_id" class="b-trace"
                 title="查看这条回复的处理链路（模型怎么一步步回复你的）"
                 @click="openTrace(m.trace_id)">🔬 处理链路</div>
          </div>
        </div>

        <div v-if="typing && !messages.some((m) => m.streaming)" class="msg-row assistant">
          <div class="bubble typing"><span></span><span></span><span></span></div>
        </div>
      </div>

      <footer class="composer">
        <button class="icon-btn" title="发送图片" @click="pickImage" :disabled="!canSend">🖼</button>
        <button class="icon-btn" :class="{ recording }" title="语音输入"
                @click="toggleVoice" :disabled="typing">{{ recording ? '🔴' : '🎤' }}</button>
        <textarea
          v-model="draft"
          rows="2"
          :placeholder="recording ? '正在聆听…请说话' : '把心里话放在这里…（回车发送）'"
          @keydown.enter.exact="sendOnEnter"
        ></textarea>
        <button class="send-btn" @click="send" :disabled="!canSend || !draft.trim()">
          {{ typing ? '…' : '发送' }}
        </button>
        <input ref="fileInput" type="file" accept="image/*" hidden @change="onFileChange" />
      </footer>
    </main>

    <!-- 图片预览 -->
    <div v-if="preview" class="img-modal" @click="preview = ''">
      <img :src="preview" alt="预览" />
    </div>

    <!-- 轻提示 -->
    <transition name="fade">
      <div v-if="toastMsg" class="toast">{{ toastMsg }}</div>
    </transition>

    <!-- 情绪校准弹窗 -->
    <div v-if="showCalib" class="calib-mask" @click.self="showCalib = false">
      <div class="calib-modal card">
        <h4>这条消息更接近哪种情绪？</h4>
        <p class="calib-sub">
          系统判断为「{{ calibOriginal }}」，如果不太准，点选更贴近你感受的：
        </p>
        <div class="calib-grid">
          <button v-for="e in emotionTypes" :key="e"
                  :class="{ cur: e === calibOriginal }"
                  :disabled="calibSaving"
                  @click="doCalibrate(e)">
            {{ emotionIcon(e) }} {{ e }}
          </button>
        </div>
        <p class="calib-note">你的校准会记录到个人档案，并让后续识别更懂你。</p>
      </div>
    </div>

    <!-- Agent 处理链路抽屉 -->
    <TraceDrawer :show="traceShow" :trace-id="traceId" @close="traceShow = false" />
  </div>
</template>

<script setup>
import { ref, computed, nextTick, onMounted, onBeforeUnmount } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '../stores/auth'
import { api } from '../api'
import { sendMessage, streamMessage } from '../api/chat'
import TraceDrawer from '../components/TraceDrawer.vue'

const router = useRouter()
const auth = useAuthStore()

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
let historyRequest = 0
let sessionListRequest = 0
let sendController
const messages = ref([])
const draft = ref('')
const typing = ref(false)
const canSend = computed(() =>
  !!currentId.value && !typing.value && !sessionBusy.value && !loadingHistory.value)
const lastEmotion = ref(null)
const userMenu = ref(false)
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
const currentPersona = computed(() =>
  currentSession.value ? personasMap.value[currentSession.value.persona_id] : null)
const emotionTypes = ['喜悦', '平静', '感恩', '期待', '悲伤', '焦虑', '愤怒', '恐惧', '孤独', '委屈', '低落', '中性']
const editingTitle = ref(false)
const titleDraft = ref('')
const titleInput = ref(null)

function isImg(v) { return !!v && (v.startsWith('/uploads/') || v.startsWith('http') || v.startsWith('data:')) }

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

function timeText(t) {
  if (!t) return ''
  const d = new Date(t)
  return `${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

function emotionIcon(t) {
  return ({ 喜悦: '😊', 平静: '😌', 感恩: '🥰', 期待: '✨', 悲伤: '🥺',
   焦虑: '😰', 愤怒: '😠', 恐惧: '😨', 孤独: '🫂', 委屈: '😢', 低落: '🌧️', 中性: '🌤️' })[t] || '🌤️'
}

function toggleUser() { userMenu.value = !userMenu.value }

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
  } catch (error) {
    toast(error.response?.data?.detail || '创建会话失败，请重试')
  } finally {
    sessionBusy.value = false
  }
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
  draft.value = ''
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

function logout() {
  auth.logout()
  router.push('/login')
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
.chat-page { display: flex; height: 100vh; overflow: hidden; }
.sidebar {
  width: 268px; flex-shrink: 0; background: #fff;
  border-right: 1px solid var(--border);
  display: flex; flex-direction: column; padding: 16px 12px;
}
.brand { display: flex; align-items: center; gap: 8px; padding: 4px 8px 14px; }
.brand .logo { font-size: 24px; }
.brand .title { font-weight: 700; font-size: 17px; color: var(--primary); }
.nav-links { display: grid; grid-template-columns: repeat(3, 1fr); gap: 6px; padding: 0 4px 12px; }
.nav-links a { text-align: center; font-size: 12.5px; padding: 7px 0; border-radius: 9px; background: #faf8ff; color: var(--text-soft); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.nav-links a:hover { background: var(--primary-soft); color: var(--primary); }
.new-btn {
  border: 1px dashed var(--primary); background: var(--primary-soft);
  color: var(--primary); border-radius: 10px; padding: 10px; font-size: 14px;
  margin-bottom: 14px; transition: all .2s;
}
.new-btn:hover { background: var(--primary); color: #fff; }
.session-list { flex: 1; overflow-y: auto; }
.session-item {
  display: flex; align-items: center; padding: 10px; border-radius: 10px;
  margin-bottom: 4px; cursor: pointer; transition: background .15s;
}
.session-item:hover { background: #faf8ff; }
.session-item:hover .s-del { opacity: 1; }
.session-item.active { background: var(--primary-soft); }
.s-main { flex: 1; min-width: 0; }
.s-title { font-size: 14px; font-weight: 500; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; display: flex; align-items: center; gap: 5px; }
.s-ava { width: 18px; height: 18px; border-radius: 50%; object-fit: cover; flex: none; }
.s-time { font-size: 12px; color: var(--text-soft); margin-top: 2px; }
.s-del {
  opacity: 0; border: none; background: transparent; color: var(--text-soft);
  font-size: 13px; padding: 4px 6px; border-radius: 6px; transition: all .15s;
}
.s-del:hover { background: #fdeef0; color: #e0556d; }
.empty { color: var(--text-soft); font-size: 13px; text-align: center; padding: 20px 0; }

.sidebar-foot { border-top: 1px solid var(--border); padding-top: 12px; position: relative; }
.user { display: flex; align-items: center; gap: 10px; padding: 6px 8px; cursor: pointer; border-radius: 10px; }
.user:hover { background: #faf8ff; }
.avatar { width: 34px; height: 34px; border-radius: 50%;
  background: linear-gradient(135deg, var(--primary), var(--accent));
  color: #fff; display: flex; align-items: center; justify-content: center; font-weight: 600;
  flex: none; overflow: hidden; }
.avatar-img-wrap { background: #f0ecff; }
.avatar-img { width: 100%; height: 100%; object-fit: cover; display: block; }
.u-name { font-size: 14px; font-weight: 600; }
.u-role { font-size: 12px; color: var(--text-soft); }
.user-menu { position: absolute; bottom: 60px; left: 8px; right: 8px; padding: 8px; z-index: 20; }
.user-menu a { display: block; padding: 9px; border-radius: 8px; font-size: 14px; }
.user-menu a:hover { background: var(--primary-soft); }
.um-points {
  display: flex; align-items: center; justify-content: space-between;
  padding: 9px 10px; margin-bottom: 4px; border-radius: 8px;
  background: var(--primary-soft); font-size: 13px; color: #5f54a3;
}
.um-points b { font-weight: 800; color: var(--primary); }
.um-points a { display: inline; padding: 3px 10px; font-size: 12px; background: var(--primary); color: #fff !important; border-radius: 12px; }
.um-points .claimed { font-size: 11.5px; color: #9a8fc0; }

.chat-main { flex: 1; display: flex; flex-direction: column; min-width: 0; }
.chat-header {
  padding: 16px 24px; background: #fff; border-bottom: 1px solid var(--border);
  display: flex; align-items: center; justify-content: space-between;
}
.chat-title { font-size: 16px; font-weight: 600; display: flex; align-items: center; gap: 6px; }

.stream-toggle { border: 1px solid #e6dff5; background: #fdfcff; color: var(--text-soft); border-radius: 14px; padding: 4px 12px; font-size: 12px; cursor: pointer; transition: all .15s; }
.model-select { border: 1px solid #e6dff5; background: #fdfcff; color: var(--text-soft); border-radius: 14px; padding: 4px 8px; font-size: 12px; outline: none; cursor: pointer; max-width: 132px; }
.model-select:hover { border-color: var(--primary); color: var(--primary); }
.stream-toggle.on { border-color: var(--primary); color: var(--primary); background: var(--primary-soft); }

/* 流式回复光标 */
.b-text .cursor-inline { display: inline-block; width: 2px; height: 1em; background: var(--primary); margin-left: 2px; vertical-align: text-bottom; animation: blink .8s infinite; }
@keyframes blink { 0%, 100% { opacity: 1; } 50% { opacity: 0; } }
.title-edit {
  font-size: 15px; font-weight: 600; color: var(--text);
  border: 1px solid var(--primary); border-radius: 8px;
  padding: 4px 10px; outline: none; width: 240px;
  background: #fff; box-shadow: 0 0 0 3px rgba(124, 92, 255, .1);
}
.title-edit-btn {
  border: none; background: transparent; color: var(--text-soft);
  font-size: 13px; cursor: pointer; padding: 2px 6px; border-radius: 6px;
  opacity: .5; transition: all .15s;
}
.title-edit-btn:hover { opacity: 1; background: var(--primary-soft); color: var(--primary); }
.persona-chip { display: inline-flex; align-items: center; gap: 5px; font-size: 12px; font-weight: 600; color: #fff;
  background: linear-gradient(135deg, var(--primary), var(--accent)); padding: 2px 10px 2px 3px;
  border-radius: 14px; margin-right: 8px; vertical-align: middle; }
.chip-ava { width: 20px; height: 20px; border-radius: 50%; object-fit: cover; border: 1.5px solid rgba(255,255,255,.85); }
.chat-sub { font-size: 12px; color: var(--text-soft); }
.header-right { display: flex; align-items: center; gap: 12px; }
.emotion-badge { padding: 6px 14px; border-radius: 20px; font-size: 13px; font-weight: 600; }
.emotion-badge.positive { background: #e7f7ec; color: #2f9e6b; }
.emotion-badge.negative { background: #fdeef0; color: #e0556d; }
.emotion-badge.neutral { background: #f0f0f6; color: #7b7890; }
.profile-link { font-size: 13px; padding: 6px 12px; border: 1px solid var(--border); border-radius: 20px; }

.messages { flex: 1; overflow-y: auto; padding: 24px; }

.daily-card {
  background: linear-gradient(135deg, #f3eeff, #fff2f5);
  border: 1px solid var(--border); border-radius: 14px; padding: 16px 18px;
  margin-bottom: 20px;
}
.crisis-banner {
  background: #fdeef0; border: 1px solid #f3c2cb; border-radius: 14px;
  padding: 14px 18px; margin-bottom: 20px; color: #a83b52; font-size: 13.5px;
}
.crisis-banner b { font-size: 14px; }
.crisis-banner p { margin: 6px 0; line-height: 1.8; color: #8f4a5c; }
.crisis-banner a {
  display: inline-block; background: #d9536b; color: #fff !important;
  padding: 7px 16px; border-radius: 18px; font-size: 13px; font-weight: 600;
}
.cb-close {
  float: right; border: none; background: rgba(255,255,255,.7); color: #a85464;
  padding: 3px 12px; border-radius: 12px; font-size: 12px; cursor: pointer;
}
.daily-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px; }
.daily-title { font-size: 14px; font-weight: 600; color: var(--primary); }
.daily-close { border: none; background: transparent; color: var(--text-soft); cursor: pointer; }
.daily-text { font-size: 14px; line-height: 1.7; }
.daily-tip { font-size: 13px; color: var(--text-soft); margin-top: 8px; }

.welcome { text-align: center; padding: 60px 0; color: var(--text-soft); }
.welcome .w-emoji { font-size: 40px; }
.welcome p { margin-top: 8px; }
.welcome .w-sub { font-size: 14px; }

.msg-row { display: flex; margin-bottom: 16px; }
.msg-row.user { justify-content: flex-end; }
.msg-row.assistant { justify-content: flex-start; }
.bubble { max-width: 68%; padding: 12px 16px; border-radius: 16px; font-size: 15px; word-break: break-word; }
.msg-row.user .bubble { background: linear-gradient(135deg, var(--primary), #9b8cf0); color: #fff; border-bottom-right-radius: 4px; }
.msg-row.assistant .bubble { background: #fff; border: 1px solid var(--border); border-bottom-left-radius: 4px; }
.b-trace {
  display: inline-flex; align-items: center; gap: 4px; margin-top: 7px; padding: 3px 10px;
  border-radius: 10px; font-size: 11px; color: #6f63b8; background: #f6f2fc;
  border: 1px solid #ebe3f8; cursor: pointer; user-select: none; transition: all .15s;
}
.b-trace:hover { background: #efe8fa; color: #453a92; }
.b-img { max-width: 240px; border-radius: 10px; margin-bottom: 6px; cursor: zoom-in; display: block; }
.b-text { white-space: pre-wrap; }
.b-tags { margin-top: 8px; display: flex; align-items: center; gap: 8px; }
.tag.emo { font-size: 12px; opacity: .95; }
.tag.emo.clickable { cursor: pointer; border-bottom: 1px dashed rgba(255,255,255,.6); padding-bottom: 1px; }
.tag.emo.clickable:hover { opacity: 1; }
.calib-edit { font-size: 10px; margin-left: 3px; }
.calib-done { font-size: 11px; background: rgba(255,255,255,.28); padding: 1px 7px; border-radius: 8px; }

.action-card {
  margin-top: 10px; display: flex; align-items: center; justify-content: space-between; gap: 10px;
  background: linear-gradient(135deg, #f3efff, #fdf1f5); border: 1px solid #e4ddf8;
  border-radius: 12px; padding: 10px 14px; cursor: pointer; transition: transform .15s, box-shadow .15s;
  max-width: 340px;
}
.action-card:hover { transform: translateY(-1px); box-shadow: 0 6px 16px rgba(124,111,208,.16); }
.ac-main b { display: block; font-size: 13px; color: #5f54a3; }
.ac-main span { font-size: 12px; color: var(--text-soft); line-height: 1.6; margin-top: 2px; display: block; }
.ac-go { font-size: 12px; color: var(--primary); flex: none; }

.calib-mask { position: fixed; inset: 0; background: rgba(30,25,45,.45); display: flex;
  align-items: center; justify-content: center; z-index: 150; padding: 20px; }
.calib-modal { width: 460px; max-width: 100%; padding: 22px 24px; }
.calib-modal h4 { font-size: 16px; margin-bottom: 6px; }
.calib-sub { font-size: 13px; color: var(--text-soft); margin-bottom: 14px; }
.calib-grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 8px; }
.calib-grid button {
  border: 1px solid var(--border); background: #fbfaff; border-radius: 10px;
  padding: 10px 4px; font-size: 13px; transition: all .15s;
}
.calib-grid button:hover { background: var(--primary-soft); border-color: var(--primary); }
.calib-grid button.cur { background: var(--primary); color: #fff; border-color: var(--primary); }
.calib-grid button:disabled { opacity: .6; }
.calib-note { font-size: 12px; color: var(--text-soft); margin-top: 14px; text-align: center; }

.typing { display: flex; gap: 4px; padding: 14px 16px; }
.typing span { width: 6px; height: 6px; border-radius: 50%; background: var(--text-soft); animation: blink 1.2s infinite; }
.typing span:nth-child(2) { animation-delay: .2s; }
.typing span:nth-child(3) { animation-delay: .4s; }
@keyframes blink { 0%,100% { opacity: .2; } 50% { opacity: 1; } }

.composer { display: flex; gap: 8px; padding: 14px 24px; background: #fff; border-top: 1px solid var(--border); align-items: flex-end; }
.icon-btn {
  width: 42px; height: 42px; flex-shrink: 0; border: 1px solid var(--border);
  background: #fbfaff; border-radius: 12px; font-size: 18px; transition: all .15s;
}
.icon-btn:hover { background: var(--primary-soft); }
.icon-btn.recording { background: #fdeef0; border-color: #e0556d; animation: pulse 1s infinite; }
@keyframes pulse { 0%,100% { box-shadow: 0 0 0 0 rgba(224,85,109,.4);} 50% { box-shadow: 0 0 0 6px rgba(224,85,109,0);} }
.composer textarea {
  flex: 1; resize: none; border: 1px solid var(--border); border-radius: 12px;
  padding: 11px 13px; font-size: 15px; background: #fbfaff;
}
.composer textarea:focus { outline: none; border-color: var(--primary); }
.send-btn { align-self: stretch; padding: 0 22px; border: none; border-radius: 12px; background: var(--primary); color: #fff; font-size: 15px; }
.send-btn:disabled { opacity: .5; cursor: not-allowed; }

.img-modal { position: fixed; inset: 0; background: rgba(30,25,45,.8); display: flex; align-items: center; justify-content: center; z-index: 100; cursor: zoom-out; }
.img-modal img { max-width: 90%; max-height: 90%; border-radius: 12px; }

.toast {
  position: fixed; bottom: 90px; left: 50%; transform: translateX(-50%);
  background: rgba(58,53,69,.92); color: #fff; padding: 10px 18px;
  border-radius: 20px; font-size: 13px; z-index: 200;
}
.fade-enter-active, .fade-leave-active { transition: opacity .25s; }
.fade-enter-from, .fade-leave-to { opacity: 0; }
</style>
