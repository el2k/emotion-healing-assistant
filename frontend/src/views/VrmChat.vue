<template>
  <div class="vrm-page">
    <header class="topbar">
      <router-link to="/" class="back">← 返回聊天</router-link>
      <div class="tb-title">
        <img v-if="yui.avatar" :src="yui.avatar" class="tb-ava" alt="" />
        <span>🎀 3D 陪伴 · {{ yui.name || '柚子' }}</span>
      </div>
      <label class="tts">
        <input v-model="ttsOn" type="checkbox" />
        语音朗读
      </label>
    </header>

    <div class="vrm-body">
      <!-- 左：3D 舞台 -->
      <section class="stage card">
        <div class="stage-canvas">
          <VrmGirl ref="girlEl" :close-up="closeUp" @poke="onPoke" @model-ready="modelFile = $event" />
          <transition name="fade">
            <div v-if="caption" class="caption">{{ caption }}</div>
          </transition>
          <div v-if="modelFile" class="camera-controls" role="group" aria-label="3D 镜头">
            <button type="button" :aria-pressed="closeUp" @click="closeUp = true">近景</button>
            <button type="button" :aria-pressed="!closeUp" @click="closeUp = false">全身</button>
          </div>
        </div>
        <div class="stage-actions">
          <button v-for="a in actions" :key="a.anim" class="act-btn"
                  @click="play(a.anim, a.text)">🫳 {{ a.label }}</button>
        </div>
        <div v-if="modelFile === 'alice-chan-uniform.vrm'" class="model-credit">
          <a href="https://github.com/yuna0x0/AliceChan/releases/tag/v1.0.4" target="_blank" rel="noopener noreferrer">Alice Chan 制服版 · edisonlee55</a>
          <a href="https://creativecommons.org/licenses/by-sa/4.0/" target="_blank" rel="noopener noreferrer">CC BY-SA 4.0</a>
        </div>
      </section>

      <!-- 右：聊天 -->
      <section class="chat card">
        <div ref="msgBox" class="msgs">
          <div v-for="m in messages" :key="m.key" class="msg" :class="m.role">
            <img v-if="m.role === 'assistant' && yui.avatar" :src="yui.avatar" class="m-ava" alt="" />
            <div class="bubble">
              <div class="b-text">{{ m.content }}</div>
              <div v-if="m.role === 'user' && m.emotion" class="b-emo">{{ emoIcon(m.emotion) }} {{ m.emotion }}</div>
              <div v-if="m.action" class="action-chip" @click="doAction(m.action)">
                {{ m.action.label }}<span v-if="m.action.article_ref"> ›</span>
              </div>
            </div>
          </div>
          <div v-if="typing" class="msg assistant">
            <img v-if="yui.avatar" :src="yui.avatar" class="m-ava" alt="" />
            <div class="bubble typing"><span></span><span></span><span></span></div>
          </div>
          <p v-if="error" role="alert">{{ error }}</p>
          <div v-if="crisis" class="crisis">⚠️ {{ crisis }}</div>
          <div v-if="!messages.length && !typing" class="hello">
            <div class="h-ava">{{ yui.emoji || '🎀' }}</div>
            <p>呀呼～我是柚子！<br />今天想跟柚子聊点什么呢？</p>
          </div>
        </div>

        <div class="chips">
          <button v-for="c in quick" :key="c" :disabled="typing || !sessionId" @click="send(c)">{{ c }}</button>
        </div>

        <div class="input-row">
          <input v-model="draft" placeholder="跟柚子说点什么…（回车发送）"
                 :disabled="typing || !sessionId" @keydown.enter="sendOnEnter" />
          <button class="send" :disabled="typing || !sessionId || !draft.trim()" @click="send()">
            {{ typing ? '回复中…' : '发送' }}
          </button>
        </div>
      </section>
    </div>
  </div>
</template>

<script setup>
import { nextTick, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import VrmGirl from '../components/VrmGirl.vue'
import { api } from '../api'
import { sendMessage } from '../api/chat'

const girlEl = ref(null)
const closeUp = ref(true)
const modelFile = ref('')
const yui = reactive({ name: '柚子', emoji: '🎀', avatar: '' })
const messages = ref([])
const draft = ref('')
const typing = ref(false)
const sessionId = ref(null)
const error = ref('')
let sendController
const caption = ref('')
const crisis = ref('')
const ttsOn = ref(true)
const msgBox = ref(null)
let capTimer = null

const actions = [
  { label: '打招呼', anim: 'wave', text: '柚子元气满满地朝你挥手：呀呼～今天也辛苦啦！' },
  { label: '点点头', anim: 'nod', text: '柚子认真地点了点头。' },
  { label: '开心跳', anim: 'jump', text: '柚子原地蹦了两下，马尾也跟着飞起来！' },
  { label: '摸摸头', anim: 'pat', text: '柚子眯起眼睛蹭了蹭你的手心，好感度 +1' },
  { label: '转个圈', anim: 'spin', text: '柚子拎着裙摆转了个圈～' },
]
const quick = ['今天好累呀', '我有点emo了', '和你聊天真开心！', '陪我深呼吸一下']

/* 情绪 → 动作 + 台词 */
const REACT = {
  喜悦: ['jump', '柚子开心地蹦了起来：呀呼！'],
  期待: ['clap', '柚子搓了搓手：快说快说，柚子洗耳恭听！'],
  感恩: ['clap', '柚子轻轻拍了拍手心，眼睛弯成了月牙。'],
  平静: ['wave', '柚子朝你挥挥手，就这么安静陪着也很好。'],
  悲伤: ['sad', '柚子放轻了动作，慢慢凑近你身边。'],
  低落: ['sad', '柚子托着腮，陪你安静坐了一会儿。'],
  孤独: ['sad', '柚子握住你的手：柚子在呢，不走。'],
  委屈: ['anxious', '柚子皱起小眉头，替你感到不平。'],
  焦虑: ['anxious', '柚子放缓呼吸，示意你跟它一起深呼吸。'],
  愤怒: ['stomp', '柚子跺了跺小皮鞋：抱抱，我们慢慢说。'],
  恐惧: ['scared', '柚子缩了缩肩膀，悄悄站到你身前。'],
  中性: ['nod', '柚子点点头，听你说。'],
}
const HIGH = ['protect', '柚子神情认真起来，双手向前：别怕，你并不孤单——全国心理援助热线 12356，随时有人愿意听你说。']

const emoIcon = (e) => ({
  喜悦: '😊', 平静: '🙂', 感恩: '💗', 期待: '✨', 悲伤: '💧', 焦虑: '🌀',
  愤怒: '⚡', 恐惧: '😨', 孤独: '🌙', 委屈: '🥺', 低落: '🌧', 中性: '☁️',
}[e] || '☁️')

function showCaption(text) {
  caption.value = text
  clearTimeout(capTimer)
  capTimer = setTimeout(() => { caption.value = '' }, 3200)
}

function play(anim, text) {
  girlEl.value?.playAnim(anim)
  if (text) showCaption(text)
}

function onPoke() {
  showCaption('柚子被戳了一下，缩了缩脖子：唔？戳柚子干嘛啦～')
}

const router = useRouter()

function doAction(a) {
  if (a.kind === 'heal') { router.push('/heal'); return }
  if (a.article_ref) { router.push(`/knowledge/${a.article_ref.id}`); return }
  if (a.kind === 'crisis') { router.push('/knowledge'); return }
  showCaption(a.detail || '跟着柚子的节奏，慢慢来～')
}

function react(emotion, highRisk) {
  const [anim, text] = highRisk ? HIGH : (REACT[emotion] || REACT.中性)
  girlEl.value?.playAnim(anim)
  showCaption(text)
}

async function loadYui() {
  try {
    const { data } = await api.get('/chat/personas')
    const p = data.find((x) => x.id === 'yui')
    if (p) Object.assign(yui, p)
  } catch (e) { /* 忽略 */ }
}

async function loadSession() {
  const { data } = await api.get('/chat/sessions')
  let id = data.find((s) => s.persona_id === 'yui')?.id
  if (!id) {
    const { data: created } = await api.post('/chat/sessions',
      { title: '和柚子的3D时光', persona_id: 'yui' })
    id = created.id
  }
  const { data: msgs } = await api.get(`/chat/sessions/${id}/messages`)
  messages.value = msgs.map((m, i) => ({
    key: `${m.id}-${i}`, role: m.role, content: m.content,
    emotion: m.role === 'user' ? m.emotion_type : '', action: m.action,
  }))
  sessionId.value = id
  scrollToBottom()
}

async function send(preset) {
  const text = (preset || draft.value).trim()
  if (!text || typing.value || !sessionId.value) return
  const controller = new AbortController()
  sendController = controller
  if (!preset) draft.value = ''
  error.value = ''
  const pending = { key: 'pending', role: 'user', content: text }
  messages.value.push(pending)
  typing.value = true
  scrollToBottom()
  try {
    const data = await sendMessage(sessionId.value, { content: text }, controller.signal)
    if (controller.signal.aborted) return
    messages.value = messages.value.filter((m) => m.key !== pending.key)
    messages.value.push({
      key: `u-${data.user_message.id}`, role: 'user', content: text,
      emotion: data.emotion.emotion_type,
    }, {
      key: `a-${data.reply.id}`, role: 'assistant', content: data.reply.content,
      action: data.action,
    })
    const risky = Boolean(data.emotion.high_risk?.length)
    react(data.emotion.emotion_type, risky)
    crisis.value = risky ? '如果你现在很难受，请记得：全国心理援助热线 12356（24小时）。你不需要独自扛。' : ''
    girlEl.value?.speak(data.reply.content, ttsOn.value)
  } catch (err) {
    if (controller.signal.aborted) return
    messages.value = messages.value.filter((m) => m.key !== pending.key)
    if (!draft.value.trim()) draft.value = text
    const detail = err.response?.data?.detail
    error.value = typeof detail === 'string' ? detail : '发送失败，请重试'
  } finally {
    typing.value = false
  }
  scrollToBottom()
}

function scrollToBottom() {
  nextTick(() => { msgBox.value?.scrollTo({ top: msgBox.value.scrollHeight, behavior: 'smooth' }) })
}

function sendOnEnter(event) {
  if (event.isComposing || event.keyCode === 229) return
  event.preventDefault()
  void send()
}

onMounted(async () => {
  void loadYui()
  try {
    await loadSession()
  } catch {
    sessionId.value = null
    error.value = '加载聊天失败，请刷新重试'
    return
  }
  girlEl.value?.playAnim('wave')
  showCaption('柚子朝你挥挥手：呀呼～你来啦！')
})
onBeforeUnmount(() => {
  sendController?.abort()
  clearTimeout(capTimer)
})
</script>

<style scoped>
.vrm-page { min-height: 100vh; background: var(--bg); }
.topbar {
  display: flex; align-items: center; gap: 16px; padding: 12px 24px;
  background: #fff; border-bottom: 1px solid var(--border); position: sticky; top: 0; z-index: 10;
}
.back { font-size: 14px; }
.tb-title { display: flex; align-items: center; gap: 10px; font-size: 16px; font-weight: 700; color: var(--primary); flex: 1; }
.tb-ava { width: 30px; height: 30px; border-radius: 50%; object-fit: cover; }
.tts { font-size: 13px; color: var(--text-soft); display: flex; align-items: center; gap: 6px; cursor: pointer; }
.tts input { accent-color: var(--primary); }

.vrm-body {
  display: grid; grid-template-columns: 1.15fr 1fr; gap: 16px;
  padding: 18px 24px 30px; max-width: 1280px; margin: 0 auto;
  align-items: stretch;
}
@media (max-width: 900px) { .vrm-body { grid-template-columns: 1fr; } }

.stage { padding: 0; overflow: hidden; display: flex; flex-direction: column; }
.stage-canvas {
  position: relative; height: clamp(370px, 55vh, 520px);
  background: linear-gradient(180deg, #eef4ff 0%, #fdf0f5 70%, #fff 100%);
}
.caption {
  position: absolute; top: 14px; left: 50%; transform: translateX(-50%);
  background: rgba(255, 255, 255, .92); border: 1px solid var(--border);
  padding: 8px 16px; border-radius: 20px; font-size: 13px; color: #4a4360;
  box-shadow: 0 6px 18px rgba(90, 70, 150, .12); max-width: 86%;
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
}
.stage-actions { display: flex; gap: 8px; padding: 12px 14px 4px; flex-wrap: wrap; }
.act-btn {
  flex: 1; min-width: 76px; border: 1px solid #e6dff5; background: #fbfaff;
  border-radius: 10px; padding: 8px 10px; font-size: 13px; transition: all .15s;
}
.act-btn:hover { border-color: var(--primary); color: var(--primary); background: var(--primary-soft); }
.camera-controls {
  position: absolute; right: 12px; bottom: 10px; display: flex; gap: 2px;
  padding: 3px; border: 1px solid var(--border); border-radius: 12px; background: #fffffff0;
}
.camera-controls button {
  border: 0; background: transparent; color: var(--text-soft); padding: 5px 9px;
  border-radius: 8px; font-size: 12px; cursor: pointer;
}
.camera-controls button[aria-pressed='true'] { background: var(--primary-soft); color: var(--primary); }
.model-credit { display: flex; flex-wrap: wrap; gap: 6px 12px; padding: 8px 16px 12px; font-size: 12px; }
.model-credit a { color: var(--text-soft); text-decoration: underline; text-underline-offset: 2px; }

.chat { display: flex; flex-direction: column; min-height: 560px; }
.msgs { flex: 1; overflow-y: auto; padding: 18px; display: flex; flex-direction: column; gap: 12px; }
.msg { display: flex; gap: 8px; align-items: flex-start; }
.msg.user { justify-content: flex-end; }
.m-ava { width: 30px; height: 30px; border-radius: 50%; object-fit: cover; flex: none; margin-top: 2px; }
.bubble {
  max-width: 78%; padding: 10px 14px; border-radius: 14px; font-size: 14px; line-height: 1.65;
}
.msg.assistant .bubble { background: #fff; border: 1px solid var(--border); border-top-left-radius: 4px; }
.msg.user .bubble { background: var(--primary); color: #fff; border-top-right-radius: 4px; }
.b-emo { font-size: 11.5px; margin-top: 5px; opacity: .85; text-align: right; }
.action-chip {
  display: inline-flex; align-items: center; gap: 4px; margin-top: 8px;
  font-size: 12px; color: #5f54a3; background: #f3efff;
  border: 1px solid #e4ddf8; padding: 5px 11px; border-radius: 16px; cursor: pointer;
}
.action-chip:hover { background: #e9e2ff; }
.typing { display: flex; gap: 4px; align-items: center; padding: 14px 16px; }
.typing span {
  width: 7px; height: 7px; border-radius: 50%; background: #c9c0e6; animation: tp 1s infinite;
}
.typing span:nth-child(2) { animation-delay: .18s; }
.typing span:nth-child(3) { animation-delay: .36s; }
@keyframes tp { 0%, 100% { transform: translateY(0); opacity: .5; } 50% { transform: translateY(-4px); opacity: 1; } }

.hello { text-align: center; color: var(--text-soft); padding: 30px 0; font-size: 14px; }
.h-ava { font-size: 40px; margin-bottom: 10px; }

.crisis {
  background: #fdeef0; color: #d9536b; border: 1px solid #f3c2cb;
  font-size: 12.5px; padding: 9px 12px; border-radius: 10px; line-height: 1.6;
}

.chips { display: flex; gap: 8px; padding: 10px 16px 0; flex-wrap: wrap; }
.chips button {
  border: 1px dashed #d9d0ef; background: #faf8ff; color: #6f63b8;
  border-radius: 20px; padding: 5px 12px; font-size: 12.5px;
}
.chips button:hover { background: var(--primary-soft); }
.chips button:disabled { opacity: .5; }

.input-row { display: flex; gap: 10px; padding: 12px 16px 16px; }
.input-row input {
  flex: 1; border: 1px solid var(--border); border-radius: 12px;
  padding: 11px 14px; font-size: 14px; outline: none; background: #fbfaff;
}
.input-row input:focus { border-color: var(--primary); background: #fff; }
.send {
  border: none; background: var(--primary); color: #fff; border-radius: 12px;
  padding: 0 22px; font-size: 14px;
}
.send:disabled { opacity: .55; }
.fade-enter-active, .fade-leave-active { transition: opacity .25s; }
.fade-enter-from, .fade-leave-to { opacity: 0; }
</style>
