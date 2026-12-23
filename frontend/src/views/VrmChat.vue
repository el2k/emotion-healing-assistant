<template>
  <div class="vrm-page">
    <header class="vrm-header">
      <h1>3D 陪伴</h1>
      <div class="settings">
        <label><input v-model="ambientMotion" type="checkbox" /> 自然小动作</label>
        <label><input v-model="ttsOn" type="checkbox" /> 语音朗读</label>
      </div>
    </header>

    <div class="vrm-body">
      <!-- 左：3D 舞台 -->
      <section class="stage card">
        <div class="wardrobe" role="group" aria-label="切换 3D 形象">
          <span>形象</span>
          <button v-for="look in looks" :key="look.file" type="button"
                  :aria-pressed="(modelFile || selected) === look.file" @click="chooseLook(look.file)">
            <img v-if="look.portrait" :src="look.portrait" alt="" />
            {{ look.name }}
          </button>
        </div>
        <div v-if="failed" class="load-warning" role="status">
          所选形象加载失败，已使用备用形象。
          <button type="button" @click="chooseLook(selected)">重试</button>
        </div>
        <div class="stage-canvas">
          <VrmGirl :key="loadId" ref="girlEl" :model-files="modelFiles" :close-up="closeUp"
                   :listening="typing" :ambient-motion="ambientMotion"
                   @poke="onPoke" @model-ready="onModelReady" @motion-change="playing = $event" />
          <transition name="fade">
            <div v-if="caption" class="caption" role="status">{{ caption }}</div>
          </transition>
          <div v-if="modelFile" class="camera-controls" role="group" aria-label="3D 镜头">
            <button type="button" :aria-pressed="closeUp" @click="closeUp = true">近景</button>
            <button type="button" :aria-pressed="!closeUp" @click="closeUp = false">全身</button>
          </div>
        </div>
        <div class="stage-actions">
          <button v-for="a in actions" :key="a.anim" class="act-btn" type="button"
                  :class="{ playing: playing === a.anim }"
                  :disabled="!modelFile" @click="play(a.anim, a.text)">{{ a.label }}</button>
        </div>
        <div v-if="modelFile && modelFile !== 'procedural'" class="model-credit">
          <template v-if="modelFile === classic || modelFile === summer">
            <span v-if="modelFile === summer">晴夏改编自</span>
            <a href="https://github.com/yuna0x0/AliceChan/releases/tag/v1.0.4" target="_blank" rel="noopener noreferrer">Alice Chan 制服版 · edisonlee55</a>
            <a href="https://creativecommons.org/licenses/by-sa/4.0/" target="_blank" rel="noopener noreferrer">CC BY-SA 4.0</a>
          </template>
          <a :href="motionCredits" target="_blank" rel="noopener noreferrer">动作素材鸣谢</a>
        </div>
      </section>

      <!-- 右：聊天 -->
      <section class="chat card">
        <header class="companion">
          <ProfileAvatar class="companion-avatar" :src="yui.avatar" :icon-size="20" />
          <div><h2>{{ yui.name || '柚子' }}</h2><p>当前对话</p></div>
        </header>
        <div ref="msgBox" class="msgs">
          <div v-for="m in messages" :key="m.key" class="msg" :class="m.role">
            <ProfileAvatar v-if="m.role === 'assistant'" :src="yui.avatar" class="m-ava" />
            <div class="bubble">
              <div class="b-text">{{ m.content }}</div>
              <button v-if="m.role === 'assistant' && m.trace_id" type="button" class="open-trace" @click="traceId = m.trace_id">处理链路</button>
              <div v-if="m.role === 'user' && m.emotion" class="b-emo">{{ emoIcon(m.emotion) }} {{ m.emotion }}</div>
              <button v-if="m.action" class="action-chip" type="button" @click="doAction(m.action)">
                {{ m.action.label }}<span v-if="m.action.article_ref"> ›</span>
              </button>
            </div>
          </div>
          <div v-if="typing" class="msg assistant">
            <ProfileAvatar :src="yui.avatar" class="m-ava" />
            <div class="bubble typing"><span></span><span></span><span></span></div>
          </div>
          <p v-if="error" role="alert">{{ error }}</p>
          <div v-if="crisis" class="crisis">⚠️ {{ crisis }}</div>
          <div v-if="!messages.length && !typing" class="hello">
            <strong>{{ yui.greetings?.length ? yui.greetings[sessionId % yui.greetings.length] : '今天想聊些什么？' }}</strong>
            <p>发一条消息，或者选个话题开始。</p>
          </div>
        </div>

        <div class="chips">
          <button v-for="c in quick" :key="c" :disabled="typing || !sessionId" @click="send(c)">{{ c }}</button>
        </div>

        <form class="input-row" @submit.prevent="send()">
          <input v-model="draft" aria-label="给柚子的消息" placeholder="写下你想和柚子聊的内容…"
                 :disabled="typing || !sessionId" />
          <button class="ui-button primary" type="submit" :disabled="typing || !sessionId || !draft.trim()">
            {{ typing ? '回复中…' : '发送' }} <AdmIcon name="send" :size="15" />
          </button>
        </form>
      </section>
    </div>
  </div>
  <TraceDrawer :show="Boolean(traceId)" :trace-id="traceId" @close="traceId = ''" />
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import VrmGirl from '../components/VrmGirl.vue'
import AdmIcon from '../components/AdmIcon.vue'
import ProfileAvatar from '../components/ProfileAvatar.vue'
import { api } from '../api'
import { sendMessage } from '../api/chat'

import TraceDrawer from '../components/TraceDrawer.vue'

const traceId = ref('')
const girlEl = ref(null)
const motionCredits = `${import.meta.env.BASE_URL}motions/CREDITS.txt`
const closeUp = ref(true)
const modelFile = ref('')
const classic = 'alice-chan-uniform.vrm'
const summer = 'yui-summer.vrm'
const custom = 'avatar.vrm'
const storageKey = 'eh_vrm_model'
const modelsUrl = `${import.meta.env.BASE_URL}models/`
const builtInLooks = [
  { file: classic, name: '初遇', portrait: modelsUrl + 'classic.webp' },
  { file: summer, name: '晴夏', portrait: modelsUrl + 'summer.webp' },
]
const hasCustom = ref(false)
const looks = computed(() => hasCustom.value
  ? [...builtInLooks, { file: custom, name: '自定义' }]
  : builtInLooks)
const saved = localStorage.getItem(storageKey)
const selected = ref([classic, summer, custom].includes(saved) ? saved : '')
const loadId = ref(0)
const failed = computed(() => Boolean(modelFile.value && selected.value && modelFile.value !== selected.value))
const modelFiles = computed(() => [...new Set([
  selected.value || custom, ...builtInLooks.map(look => look.file), 'twist-sample.vrm',
])])

function chooseLook(file) {
  if (file === selected.value && !failed.value) return
  selected.value = file
  if (file === modelFile.value) {
    localStorage.setItem(storageKey, file)
    return
  }
  modelFile.value = ''
  playing.value = null
  clearTimeout(capTimer)
  caption.value = ''
  loadId.value++
}

function onModelReady(file) {
  modelFile.value = file
  if (file === custom) hasCustom.value = true
  if (!selected.value && [classic, summer, custom].includes(file)) selected.value = file
  if (loadId.value && !failed.value) localStorage.setItem(storageKey, file)
}

// 用户可在部署后放入 avatar.vrm。SPA 回退的 HTML 不算模型。
onMounted(async () => {
  // 首次访问和已选自定义形象时，加载器会直接尝试该文件。
  if (!selected.value || selected.value === custom) return
  try {
    const response = await fetch(modelsUrl + custom, { method: 'HEAD' })
    if (response.ok && !response.headers.get('content-type')?.includes('text/html')) {
      hasCustom.value = true
    }
  } catch { /* 自定义模型为可选资源 */ }
})
const playing = ref(null)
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
const ambientMotion = ref(localStorage.getItem('eh_vrm_ambient') !== '0')
watch(ambientMotion, value => localStorage.setItem('eh_vrm_ambient', value ? '1' : '0'))
const msgBox = ref(null)
let capTimer = null

const actions = [
  { label: '打招呼', anim: 'wave', text: '柚子元气满满地朝你挥手：呀呼～今天也辛苦啦！' },
  { label: '比个耶', anim: 'peace' },
  { label: '捂嘴笑', anim: 'giggle' },
  { label: '轻快舞步', anim: 'swayStep' },
  { label: '伸个懒腰', anim: 'stretch' },
  { label: '踮踮脚', anim: 'heelRock' },
  { label: '点点头', anim: 'nod', text: '柚子认真地点了点头。' },
  { label: '拍手', anim: 'clap' },
  { label: '开心跳', anim: 'jump', text: '柚子轻快地蹦了两下，头发也跟着晃起来！' },
  { label: '摸摸头', anim: 'pat', text: '柚子笑着低下头，轻轻往你的手心靠了靠。' },
  { label: '转个圈', anim: 'spin', text: '柚子转了个圈，稳稳站好。' },
]
const quick = ['今天好累呀', '我有点emo了', '和你聊天真开心！', '陪我深呼吸一下']

/* 情绪 → 动作 + 台词 */
const REACT = {
  喜悦: ['smile', '柚子笑着点了点头。'],
  期待: ['smile', '柚子笑了笑，等你接着说。'],
  感恩: ['smile', '柚子轻轻笑了。'],
  平静: ['nod'],
  悲伤: ['sad', '柚子放轻了动作。'],
  低落: ['sad'],
  孤独: ['sad'],
  委屈: ['sad'],
  焦虑: ['nod', '柚子慢慢点了点头。'],
  愤怒: ['nod'],
  恐惧: ['protect'],
  中性: ['nod'],
}
const HIGH = ['protect', '柚子神情认真起来，双手向前：别怕，你并不孤单——全国心理援助热线 12356，随时有人愿意听你说。']
const BEHAVIOR_REACT = {
  listen: ['nod', '柚子安静地点了点头。'],
  help: ['nod'],
  repair: ['nod', '柚子轻轻点头，按你说的事实重新理解。'],
  switch_topic: ['smile'],
  close: [null, '柚子收住动作，轻轻和你道别。'],
  chat: ['smile'],
}
let joyfulReplies = 0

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

function react(emotion, highRisk, flow) {
  const behavior = flow?.behavior
  const behaviorReact = behavior === 'celebrate'
    ? [flow?.motion === 'clap' ? 'clap' : 'smile', '柚子真心替你开心。']
    : BEHAVIOR_REACT[behavior]
  const [anim, text] = highRisk ? HIGH : behaviorReact
    || (emotion === '喜悦' && joyfulReplies++ % 3 === 1 ? ['giggle'] : (REACT[emotion] || REACT.中性))
  if (anim) girlEl.value?.playAnim(anim)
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
    key: `${m.id}-${i}`, role: m.role, content: m.content, trace_id: m.trace_id,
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
      action: data.action, trace_id: data.reply.trace_id || data.trace_id,
    })
    const risky = Boolean(data.emotion.high_risk?.length)
    react(data.emotion.emotion_type, risky, data.flow)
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
.open-trace { display:block; background:none; border:0; padding:5px 0 0; font-size:11px; cursor:pointer; color:var(--primary-ink) }
.vrm-page { min-height: 100%; background: var(--bg); padding: 22px clamp(13px, 3vw, 34px) 30px; }
.vrm-header {
  max-width: 1240px; min-height: 52px; margin: 0 auto 14px; display: flex;
  align-items: center; justify-content: space-between; gap: 12px;
}
.vrm-header h1 { font-size: clamp(21px, 3vw, 29px); line-height: 1.2; }
.settings { display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 6px 14px; font-size: 12px; color: var(--text-soft); }
.settings label { display: inline-flex; align-items: center; gap: 6px; cursor: pointer; }
.settings input { accent-color: var(--primary); }
.vrm-body { max-width: 1240px; margin: 0 auto; display: grid; grid-template-columns: minmax(0, 1.08fr) minmax(0, 1fr); gap: 15px; }
.stage, .chat { display: flex; flex-direction: column; min-width: 0; overflow: hidden; }
.wardrobe { display: flex; flex-wrap: wrap; align-items: center; gap: 7px; padding: 9px 12px; color: var(--text-soft); font-size: 12px; }
.wardrobe span { margin-right: 4px; }
.wardrobe button {
  display: inline-flex; align-items: center; gap: 7px; color: var(--text); font-size: 13px;
  border: 1px solid var(--border); background: var(--card); border-radius: 20px; padding: 3px 13px; min-height: 36px;
}
.wardrobe button:has(img) { padding-left: 4px; }
.wardrobe img { width: 28px; height: 28px; border-radius: 50%; }
.wardrobe button[aria-pressed="true"] { background: var(--primary-soft); color: var(--primary-ink); border-color: var(--primary); font-weight: 650; }
.load-warning { font-size: 12px; padding: 0 12px 8px; color: var(--text-soft); }
.load-warning button { border: 0; background: none; color: var(--primary-ink); text-decoration: underline; }
.stage-canvas {
  position: relative; height: clamp(340px, 53vh, 515px); overflow: hidden;
  background: radial-gradient(ellipse at 50% 45%, #fbf8f1 10%, transparent 68%), linear-gradient(#e2ede4, #eff2e9);
}
.caption {
  position: absolute; top: 12px; inset-inline: 10px; margin-inline: auto; width: fit-content;
  border: 1px solid var(--border); border-radius: 12px; color: var(--text);
  background: rgb(255 255 255 / .93); padding: 6px 11px; font-size: 12px; text-align: center; pointer-events: none;
}
.camera-controls {
  position: absolute; right: 10px; bottom: 10px; display: flex; gap: 3px;
  border: 1px solid var(--border); background: rgb(255 255 255 / .94); border-radius: 10px; padding: 3px;
}
.camera-controls button { border: 0; background: transparent; color: var(--text-soft); border-radius: 7px; padding: 4px 8px; font-size: 12px; }
.camera-controls button[aria-pressed="true"] { background: var(--primary-soft); color: var(--primary-ink); font-weight: 650; }
.stage-actions { display: flex; gap: 6px; flex-wrap: wrap; padding: 11px 11px 7px; border-top: 1px solid var(--border); }
.act-btn { border: 1px solid var(--border); background: var(--card); color: var(--primary-ink); border-radius: 8px; padding: 5px 9px; font-size: 12px; }
.act-btn:is(.playing, :hover):not(:disabled) { background: var(--primary-soft); border-color: var(--border-strong); }
.act-btn:disabled { opacity: .45; }
.model-credit { display: flex; flex-wrap: wrap; gap: 4px 10px; padding: 3px 12px 10px; font-size: 10px; }
.model-credit a { color: var(--text-soft); text-decoration: underline; text-underline-offset: 2px; }
.chat { height: clamp(490px, 73vh, 695px); }
.companion { display: flex; align-items: center; gap: 9px; padding: 13px; border-bottom: 1px solid var(--border); }
.companion-avatar { width: 35px; height: 35px; border-radius: 9px; }
.companion h2 { font-size: 14px; line-height: 1.3; }
.companion p { color: var(--text-soft); font-size: 11px; }
.msgs { flex: 1; min-height: 0; overflow-y: auto; padding: 15px; display: flex; flex-direction: column; gap: 12px; }
.msg { display: flex; gap: 8px; align-items: flex-start; }
.msg.user { justify-content: flex-end; }
.m-ava { width: 28px; height: 28px; border-radius: 8px; object-fit: cover; flex: none; }
.bubble { max-width: 86%; padding: 8px 12px; border-radius: 4px 12px 12px 12px; background: var(--bg); font-size: 14px; line-height: 1.65; }
.msg.user .bubble { background: var(--primary-soft); border-radius: 12px 4px 12px 12px; }
.b-text { white-space: pre-wrap; overflow-wrap: anywhere; }
.b-emo { color: var(--text-soft); font-size: 11px; margin-top: 3px; }
.action-chip, .chips button { border: 1px solid var(--border); border-radius: 7px; padding: 4px 7px; background: var(--card); color: var(--primary-ink); font-size: 11px; }
.action-chip { margin-top: 7px; }
.action-chip:hover, .chips button:hover:not(:disabled) { background: var(--primary-soft); }
.chips button:disabled { opacity: .55; }
.typing { display: flex; gap: 4px; padding: 14px; }
.typing span { width: 5px; height: 5px; border-radius: 50%; background: var(--primary); animation: tp 1s infinite alternate; }
.typing span:nth-child(2) { animation-delay: .18s; }
.typing span:nth-child(3) { animation-delay: .36s; }
@keyframes tp { from { transform: translateY(0); opacity: .55; } to { transform: translateY(-3px); opacity: 1; } }
.hello { padding: 18px 0; margin: auto 0; text-align: center; }
.hello strong { font-size: 17px; }
.hello p { color: var(--text-soft); font-size: 12px; margin-top: 4px; }
.crisis, .msgs [role="alert"] { background: #fff1ec; color: #843b3b; border: 1px solid #edd5cb; border-radius: 8px; padding: 8px; font-size: 12px; }
.chips { display: flex; gap: 5px; flex-wrap: wrap; padding: 8px 10px 0; border-top: 1px solid var(--border); }
.input-row { display: flex; gap: 6px; padding: 8px 10px 11px; }
.input-row input { min-width: 0; flex: 1; border: 1px solid var(--border-strong); border-radius: 8px; padding: 7px 9px; color: var(--text); font-size: 14px; }
.fade-enter-active, .fade-leave-active { transition: opacity .2s; }
.fade-enter-from, .fade-leave-to { opacity: 0; }
@media (max-width: 1040px) {
  .vrm-body { grid-template-columns: minmax(0, 750px); justify-content: center; }
  .chat { height: 510px; }
}
@media (max-width: 540px) {
  .vrm-page { padding: 10px 9px 20px; }
  .vrm-header { margin: 0 3px 6px; min-height: 45px; }
  .settings { gap: 4px 9px; }
  .stage-canvas { height: clamp(260px, 47vh, 370px); }
  .vrm-body { gap: 11px; }
  .input-row input { font-size: 16px; }
}
@media (prefers-reduced-motion: reduce) { .typing span, .fade-enter-active, .fade-leave-active { animation: none; transition: none; } }
</style>
