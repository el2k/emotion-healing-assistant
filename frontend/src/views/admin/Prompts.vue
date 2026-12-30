<template>
  <div class="adm-page">
    <div class="a-head">
      <div>
        <h1>提示词管理</h1>
        <p>共 {{ personaIndex.length }} 张角色卡 · 每次保存自动备份，下轮对话生效</p>
      </div>
      <div class="a-head-actions">
        <span v-if="file.updated_at" class="src-time">源文件更新于 {{ timeText(file.updated_at) }}</span>
        <button class="a-btn ghost" :disabled="loading" @click="load()">刷新</button>
      </div>
    </div>

    <p v-if="loadError" class="md-error" role="alert">{{ loadError }}</p>
    <div class="p-tabs">
      <button v-for="t in tabs" :key="t.id" class="p-tab" :class="{ on: tab === t.id }"
              @click="tab = t.id">{{ t.label }}</button>
    </div>

    <!-- ============ Tab 1: 角色提示词（单角色：左编辑 / 右实时渲染） ============ -->
    <div v-show="tab === 'personas'" class="p-flex">
      <div class="p-side card-lite">
        <input v-model="search" class="p-search" placeholder="搜索角色…" />
        <div v-for="(items, cat) in groupedPersonas" :key="cat" class="p-group">
          <div class="p-cat">{{ cat }}</div>
          <button v-for="p in items" :key="p.id" class="p-item"
                  :class="{ on: current && current.readonly.id === p.id }"
                  @click="openPersona(p.id)">
            <img :src="'/uploads/personas/' + p.id + '.jpg'" alt="" loading="lazy" />
            <span class="p-name">{{ p.name }}</span>
            <span v-if="p.heal_target" class="p-heal">{{ p.heal_target }}</span>
          </button>
        </div>
      </div>

      <div v-if="current" class="p-editor card-lite">
        <div class="pe-head">
          <div class="pe-title">
            <span class="pe-emoji">{{ titleEmoji }}</span>
            <b>{{ titleName }}</b>
            <span class="mdc-id">{{ current.readonly.id }}</span>
            <span class="mdc-cat">{{ current.readonly.category }}</span>
            <span v-if="current.readonly.heal_target" class="mdc-heal">{{ current.readonly.heal_target }}</span>
            <span v-if="current.readonly.model_3d" class="mdc-3d">3D</span>
          </div>
          <div class="pe-actions">
            <span class="save-state" :class="{ warn: personaMd !== personaDraft }">
              {{ checking ? '校验中' : personaError ? '请修正' : personaMd === personaDraft ? '已同步' : '未保存' }}
            </span>
            <button class="a-btn ghost" :disabled="saving || personaMd === personaDraft" @click="personaMd = personaDraft">放弃修改</button>
            <button class="a-btn" :disabled="loading || saving || checking || !!personaError || !dirty" @click="savePersona">
              {{ saving ? '校验保存中…' : '保存并生效' }}
            </button>
          </div>
        </div>

        <p v-if="personaError" class="md-error">⚠ {{ personaError }}</p>

        <nav class="sections" aria-label="编辑分区">
          <button v-for="(label, key) in sections" :key="key" :class="{active: section === key}"
                  :disabled="section === 'raw' && (checking || !!personaError) && key !== 'raw'"
                  @click="section = key">{{ label }}</button>
        </nav>
        <div class="studio">
          <fieldset class="form" :disabled="saving || loading">
            <template v-if="section === 'profile'">
              <label v-for="[key, label] in profile" :key="key">
                {{ label }}
                <textarea rows="2" :value="valueOf(key)" @input="setField(key, $event.target.value)"></textarea>
              </label>
              <details>
                <summary>展示资料 · 名称、标签与简介</summary>
                <label v-for="[key,label] in identity" :key="key">{{ label }}
                  <input :value="valueOf(key)" @input="setField(key, $event.target.value)" />
                </label>
              </details>
            </template>
            <template v-if="section === 'dialogue'">
              <h3>新会话开场</h3>
              <p>每次显示其中一句，不写入聊天记录。</p>
              <label v-for="(line,i) in linesOf('greetings')" :key="'g'+i">开场 {{ i+1 }}
                <textarea rows="2" :value="line" @input="editLine('greetings', i, $event.target.value)"></textarea>
              </label>
              <h3>对话示范</h3>
              <p>优先保留第一题做横向对照。第二题体现角色自己的生活场景。</p>
              <div v-for="(pair,i) in pairs" :key="i" class="pair">
                <label>用户 · {{ i+1 }}
                  <input :value="pair[0]" @input="editPair(i, 0, $event.target.value)" />
                </label>
                <label>{{ titleName }} 的回应
                  <textarea rows="2" :value="pair[1]" @input="editPair(i, 1, $event.target.value)"></textarea>
                </label>
              </div>
              <p v-if="!pairs.length">旧版角色卡，可在源码中补齐新版字段。</p>
            </template>
            <template v-if="section === 'behavior'">
              <h3>倾听方式的优先级</h3>
              <p>第三版引擎综合当前语义、人格倾向和上次回应进行选择。越靠前的方式越受偏好，用户明确意愿优先。第二版回退时按顺序执行。</p>
              <div v-for="(step, i) in linesOf('rhythm')" :key="i" class="move">
                <span>{{ i + 1 }}</span>
                <select :value="step" :aria-label="'第'+(i+1)+'步'" @change="swapStep(i, $event.target.value)">
                  <option v-for="(label,key) in moves" :key="key" :value="key"
                          :disabled="(i === 0 && key === 'connect') || (step === 'connect' && key === linesOf('rhythm')[0])">{{ label }}</option>
                </select>
              </div>
              <label v-for="[key,label] in banks" :key="key">
                {{ label }} <small>每行一句</small>
                <textarea :rows="Math.max(3, linesOf(key).length+1)" :value="linesOf(key).join('\n')"
                          @input="setField(key, $event.target.value.split('\n'))"></textarea>
              </label>
            </template>
            <template v-if="section === 'engine'">
              <h3>对话推演</h3>
              <p>每行一条用户消息，最多 6 轮。使用当前草稿的倾听偏好和本地规则，不调用大模型，不读取或写入用户记忆。</p>
              <textarea v-model="sample" rows="5" aria-label="推演消息"></textarea>
              <button type="button" class="a-btn run" :disabled="simulating || checking || !!personaError" @click="simulate()">
                {{ simulating ? '推演中…' : '推演对话' }}
              </button>
              <button type="button" class="a-btn compare-focus" :disabled="simulating || checking || !!personaError" @click="simulate(true)">
                对比全部角色
              </button>
              <p v-if="simulationError" role="alert">{{ simulationError }}</p>
              <template v-if="simulation">
                <h3>人格档案 · 第三版</h3>
                <p>只读资料 · {{ simulation.examples }} 组多轮示范。编辑人物设定可调整基础提示词。</p>
                <div class="steps"><span v-for="v in simulation.values" :key="v">{{ v }}</span></div>
                <b>优先留意</b><p>{{ simulation.focus }}</p>
                <div class="scores">
                  <div v-for="(name,key) in dimensions" :key="key">
                    {{ name }} <span>{{ Math.round(simulation.traits[key]*100) }}</span>
                    <progress :value="simulation.traits[key]" max="1"></progress>
                  </div>
                </div>
                <details><summary>关系与边界</summary>
                  <div v-for="(name,key) in stages" :key="key"><b>{{ name }}</b><p>{{ simulation.stages[key] }}</p></div>
                </details>
              </template>
            </template>
            <template v-if="section === 'raw'">
              <p>技术字段只读。示范用全角竖线「｜」分隔用户原话与角色回应。</p>
              <textarea v-model="personaMd" class="source" spellcheck="false" aria-label="角色卡 Markdown"></textarea>
            </template>
          </fieldset>

          <aside v-if="section === 'engine'" class="preview replay">
            <div class="strip"><b>{{ titleName }} · 行为决策</b><small>本地推演</small></div>
            <p v-if="!simulation">输入几轮对话后点击推演，查看每轮的行为和权限。</p>
            <div v-for="(row, i) in simulation?.results" :key="i" class="result">
              <small>第 {{ i+1 }} 轮</small>
              <div class="question">{{ row.message }}</div>
              <b>{{ behaviors[row.behavior] || row.behavior }} {{ moves[row.move] || otherMoves[row.move] || '' }}</b>
              <div class="steps">
                <span v-if="row.stage">{{ stages[row.stage] }}</span>
                <span v-if="row.subject">{{ subjects[row.subject] }}</span>
                <span v-if="row.irony">可能有反讽或掩饰</span>
                <span>{{ row.advice ? '允许建议' : '不给建议' }}</span>
                <span>{{ row.question ? '允许提问' : '不追问' }}</span>
              </div>
              <ResponseFocus :plan="row" />
              <section v-if="row.comparison?.length" class="focus-list">
                <b>同一句话，各自关注什么 · {{ row.comparison.length }} 人</b>
                <input v-model="comparisonSearch" type="search" aria-label="筛选对比角色" placeholder="按角色名或 ID 筛选" />
                <small v-if="!compared(row.comparison).length">没有匹配的角色</small>
                <div v-for="person in compared(row.comparison)" :key="person.id" :class="{ selected: person.id === current.readonly.id }">
                  <strong>{{ person.name }}</strong>
                  <span>{{ person.approach?.instruction || person.focus || person.voice || moves[person.move] || otherMoves[person.move] || '沿用共同策略' }}</span>
                </div>
                <small>仅比较本地规则。当前角色用草稿，其他角色用已保存的设置。</small>
              </section>
              <details v-if="row.context"><summary>本轮表达指令</summary><p>{{ row.context }}</p></details>
            </div>
          </aside>
          <aside v-else class="preview">
            <div class="strip">
              <b>角色预览</b>
              <button @click="showSys = !showSys">{{ showSys ? '返回对照' : '查看系统提示词' }}</button>
            </div>
            <template v-if="showSys">
              <p>当前草稿的基础提示词与守则。会话历史、策略和匹配示范在每轮另行加入。</p>
              <pre class="sys-body">{{ checking ? '正在校验…' : sysPrompt || '请先修正草稿' }}</pre>
            </template>
            <template v-else>
              <div class="intro">
                <img :src="'/uploads/personas/' + current.readonly.id + '.jpg'" alt="" />
                <div><b>{{ titleName }}</b><p>{{ valueOf('tag') }}</p></div>
              </div>
              <div class="strip" v-if="linesOf('greetings').length">
                <small>开场白</small>
                <button @click="greeting = (greeting + 1) % linesOf('greetings').length">换一句 ↻</button>
              </div>
              <div class="bubble">{{ linesOf('greetings')[greeting] || valueOf('desc') }}</div>
              <div class="steps" v-if="linesOf('rhythm').length">
                <span v-for="(m,i) in linesOf('rhythm')" :key="i">{{ moves[m] || m }}</span>
              </div>
              <template v-if="pairs.length">
                <div class="strip compare">
                  <b>同题对照</b>
                  <select v-model="compareId" aria-label="对照角色">
                    <option v-for="p in personaIndex.filter(p => p.id !== current.readonly.id)" :key="p.id" :value="p.id">{{ p.name }}</option>
                  </select>
                </div>
                <div class="question">{{ pairs[0][0] }}</div>
                <small>{{ titleName }} · 当前草稿</small>
                <div class="bubble">{{ pairs[0][1] }}</div>
                <small>{{ other?.name }} · 已发布</small>
                <div class="bubble">{{ otherAnswer || '该角色没有相同题目' }}</div>
                <p>对照展示卡内示范，不调用模型。</p>
              </template>
            </template>
          </aside>
        </div>
      </div>
      <div v-else class="a-empty" style="padding:40px">← 从左侧选择一个角色开始编辑</div>
    </div>

    <!-- ============ Tab 2: 安全守则（只读） ============ -->
    <div v-show="tab === 'guards'" class="p-guards">
      <div class="card-lite">
        <div class="pg-hd">
          <b>🔒 全局安全底线</b>
          <span class="a-tag">只读 · 追加到每个角色的系统提示词末尾</span>
        </div>
        <pre class="pg-body">{{ guards.global }}</pre>
      </div>
      <div class="card-lite">
        <div class="pg-hd">
          <b>🩺 心理疗愈室 · 专业守则</b>
          <span class="a-tag">只读 · 仅疗愈室 7 位陪伴角色附加</span>
        </div>
        <pre class="pg-body">{{ guards.heal }}</pre>
      </div>
      <p class="pg-note">
        两段守则为产品安全护栏（危机识别、12356 转介、不做诊断、不谈药物），
        刻意不开放在线编辑，防止误改导致危机处置失效；如需调整请在代码评审后修改
        <code>personas.py</code> 中的 <code>_GLOBAL_GUARD</code> 与 <code>_HEAL_GUARD</code> 并重启服务。
      </p>
    </div>

    <!-- ============ Tab 3: 历史版本 ============ -->
    <div v-show="tab === 'backups'" class="card-lite">
      <div class="a-card-hd">
        <h3>历史版本 <span class="sub">每次保存自动备份，滚动保留 50 份；恢复前会先备份当前版本</span></h3>
        <span class="a-tag">{{ backups.length }} 份</span>
      </div>
      <div class="bk-table">
        <div class="bk-head"><span>备份文件</span><span>时间</span><span>大小</span><span>操作</span></div>
        <div v-for="b in backups" :key="b.name" class="bk-row">
          <span class="bk-name">{{ b.name }}</span>
          <span>{{ timeText(b.updated_at) }}</span>
          <span>{{ (b.size / 1024).toFixed(1) }} KB</span>
          <button class="mini-btn" :disabled="saving" @click="restore(b.name)">恢复此版本</button>
        </div>
        <div v-if="!backups.length" class="a-empty">还没有备份（首次编辑后自动产生）</div>
      </div>
    </div>
  </div>
</template>

<script setup>
import ResponseFocus from '../../components/ResponseFocus.vue'
import { computed, onMounted, onBeforeUnmount, ref, watch } from 'vue'
import { onBeforeRouteLeave } from 'vue-router'
import { api } from '../../api'

const tabs = [{ id: 'personas', label: '角色卡' }, { id: 'guards', label: '安全守则' }, { id: 'backups', label: '历史版本' }]
const sections = {profile: '人物设定', dialogue: '开场与示范', behavior: '行为偏好', engine: '人格与推演', raw: 'Markdown'}
const profile = [['personality','核心动机与反差'], ['relationship','与用户的关系'], ['speech','说话方式'], ['cares','关注的细节'], ['boundary','相处分寸'], ['scenario','虚构场景']]
const identity = [['name','角色名'],['emoji','表情'],['tag','标签'],['desc','简介'],['color','主题色']]
const banks = [['catchphrases','重复时省略的开场'],['voice.pos','分享好消息'],['voice.neg','倾诉低落'],['voice.neu','普通问候']]
const moves = { reflect:'回应感受', space:'留白', notice:'抓细节', side:'直接反应', connect:'联系前文' }
const tab = ref('personas'), section = ref('profile')
const file = ref({}), guards = ref({}), backups = ref([]), personaIndex = ref([])
const search = ref(''), current = ref(null), compareId = ref('yui'), greeting = ref(0)
const personaMd = ref(''), personaDraft = ref(''), personaError = ref(''), loadError = ref('')
const sysPrompt = ref(''), showSys = ref(false)
const saving = ref(false), loading = ref(false), checking = ref(false)
const dirty = computed(() => personaMd.value !== personaDraft.value)
const other = computed(() => personaIndex.value.find(p => p.id === compareId.value))
const otherAnswer = computed(() => other.value?.examples?.map(x => x.split('｜')).find(x => x[0] === pairs.value[0]?.[0])?.[1])

// 表单只替换当前字段，保留源码中其他字段与未完成的输入。解析和最终校验交给服务端。
const blocks = computed(() => {
  const fields = {}
  const pattern = /^(?:## (.*)|- ([\w.]+):[ \t]?(.*)((?:\n  - [^\n]*)*))/gm
  for (const match of personaMd.value.matchAll(pattern)) {
    const [, name, key, value, children] = match
    const lines = children ? children.split('\n').slice(1).map(s => s.slice(4)) : []
    fields[key || 'name'] = { index: match.index, length: match[0].length, value: name ?? value, lines }
  }
  return fields
})
const valueOf = key => blocks.value[key]?.value ?? ''
const linesOf = key => blocks.value[key]?.lines.length ? blocks.value[key].lines : valueOf(key) ? [valueOf(key)] : []
const titleName = computed(() => valueOf('name'))
const titleEmoji = computed(() => valueOf('emoji'))
const pairs = computed(() => linesOf('examples').map(line => line.split('｜')))
function setField(key,value) {
  const block = blocks.value[key]
  const body = Array.isArray(value) ? value.map(v => '\n  - ' + v).join('') : ' ' + value.replace(/[\r\n]+/g, ' ')
  const line = key === 'name' ? '##' + body : '- ' + key + ':' + body
  const md = personaMd.value
  personaMd.value = block ? md.slice(0,block.index) + line + md.slice(block.index+block.length) : md.trimEnd()+'\n'+line+'\n'
}
function editLine(key,i,val) {
  const rows = [...linesOf(key)]
  rows[i] = val.replace(/[\r\n]+/g,' ')
  setField(key,rows)
}
function editPair(i,j,val) {
  const row = [...pairs.value[i]]
  row[j] = val.replaceAll('｜','|')
  editLine('examples',i,row.join('｜'))
}
function swapStep(i,val) {
  const steps = [...linesOf('rhythm')]
  const j = steps.indexOf(val)
  if (j >= 0) steps[j] = steps[i]
  steps[i] = val
  setField('rhythm',steps)
}
const canLeave = () => !saving.value && (!dirty.value || confirm('放弃这个角色尚未保存的修改？'))
onBeforeRouteLeave(canLeave)
function beforeUnload(e) {
  if (dirty.value) { e.preventDefault(); e.returnValue = '' }
}
onBeforeUnmount(() => window.removeEventListener('beforeunload', beforeUnload))
onMounted(() => { window.addEventListener('beforeunload', beforeUnload); load() })

watch(personaMd, (md, _, invalidate) => {
  personaError.value = ''
  checking.value = false
  if (!dirty.value) {
    sysPrompt.value = current.value?.system_prompt || ''
    return
  }
  checking.value = true
  sysPrompt.value = ''
  let stale = false
  const pid = current.value.readonly.id
  const timer = setTimeout(async () => {
    try {
      const {data} = await api.post('/admin/prompts/persona/'+pid+'/preview', {markdown:md})
      if (!stale) sysPrompt.value = data.system_prompt
    } catch (e) {
      if (!stale) personaError.value = formatErr(e, '预览失败，请重试')
    } finally {
      if (!stale) checking.value = false
    }
  }, 280)
  invalidate(() => { stale = true; clearTimeout(timer) })
}, {flush:'sync'})

async function openPersona(pid, force=false) {
  if (!force && (loading.value || current.value?.readonly.id === pid || !canLeave())) return
  loading.value = true
  loadError.value = ''
  try {
    const {data} = await api.get('/admin/prompts/persona/'+pid+'/markdown')
    current.value = data
    personaDraft.value = data.markdown
    personaMd.value = data.markdown
    sysPrompt.value = data.system_prompt
    personaError.value = ''
    greeting.value = 0
    if (compareId.value === pid) compareId.value = pid === 'nuan' ? 'yui' : 'nuan'
  } catch (e) { loadError.value = formatErr(e,'无法加载角色') }
  finally { loading.value = false }
}
async function load(force=false) {
  if (!force && !canLeave()) return
  loading.value = true
  try {
    const {data} = await api.get('/admin/prompts/overview')
    file.value = data.file
    guards.value = data.guards
    backups.value = data.backups
    personaIndex.value = data.personas
    await openPersona(current.value?.readonly.id || data.personas[0].id, true)
  } catch (e) { loadError.value = formatErr(e,'无法读取角色库') }
  finally { loading.value = false }
}
async function savePersona() {
  if (!current.value || checking.value || personaError.value || !dirty.value) return
  saving.value = true
  try {
    const {data} = await api.put('/admin/prompts/persona/'+current.value.readonly.id+'/markdown', {markdown:personaMd.value})
    personaDraft.value = personaMd.value
    current.value.system_prompt = data.system_prompt
    await load(true)
  } catch (e) { loadError.value = formatErr(e,'保存失败') }
  finally { saving.value = false }
}
async function restore(name) {
  if (!canLeave() || !confirm('将恢复整个角色库至 '+name+'，当前版本会先自动备份。继续吗？')) return
  saving.value = true
  try {
    await api.post('/admin/prompts/restore', {filename:name})
    await load(true)
    tab.value = 'personas'
  } catch(e) { loadError.value = formatErr(e,'恢复失败') }
  finally { saving.value = false }
}
function formatErr(e, fallback) {
  const d = e.response?.data || {}
  const base = d.detail || fallback
  return d.error_type ? `${base}（${d.error_type}${d.request_id ? ' · ' + d.request_id : ''}）` : base
}

const dimensions = {extraversion:'外向', agreeableness:'亲和', emotional_sensitivity:'情绪敏感', openness:'开放', conscientiousness:'责任感', proactivity:'主动', humor:'幽默', directness:'直接', restraint:'克制', curiosity:'好奇'}
const stages = {first_meeting:'初识', familiar:'逐渐熟悉', trust:'用户表达信任', user_distance:'保持距离'}
const subjects = { self:'用户本人', other:'其他人', mixed:'多人事件', quoted:'转述', fictional:'虚构', unknown:'主体未确定' }
const behaviors = {listen:'倾听', help:'求助', chat:'闲聊', repair:'纠正', switch_topic:'换话题', close:'结束', celebrate:'庆祝', crisis:'安全优先'}
const otherMoves = {quiet:'安静陪伴',goodnight:'晚安',answer:'直接回应'}
const sample = ref('同事把我做的方案拿去汇报了，我很委屈。\n先别给建议，就想说说。\n现在帮我写一句回复。')
const simulation = ref(null), simulationError = ref(''), simulating = ref(false)
const comparisonSearch = ref('')
function compared(people) {
  const query = comparisonSearch.value.trim().toLowerCase()
  return query ? people.filter(p => (p.name + ' ' + p.id).toLowerCase().includes(query)) : people
}
let simulationId = 0
watch([sample, personaMd, section], ([value], [last]) => {
  simulationId++
  simulation.value = null
  simulationError.value = ''
  simulating.value = false
  if (value === last && section.value === 'engine' && !dirty.value) simulate()
})
async function simulate(compareFocus = false) {
  comparisonSearch.value = ''
  const id = ++simulationId
  const messages = sample.value.split('\n').map(s=>s.trim()).filter(Boolean)
  simulationError.value = ''
  if (!messages.length || messages.length > 6) { simulationError.value = '请填写 1 到 6 条消息'; return }
  simulating.value = true
  try {
    const { data } = await api.post('/admin/prompts/persona/'+current.value.readonly.id+'/simulate',
      { messages, markdown:personaMd.value, compare_focus:compareFocus, compare_all:compareFocus })
    if (id === simulationId) simulation.value = data
  } catch(e) {
    if (id === simulationId) simulationError.value = formatErr(e, '推演失败')
  } finally { if (id === simulationId) simulating.value = false }
}
const groupedPersonas = computed(() => {
  const kw = search.value.trim().toLowerCase()
  const groups = {}
  for (const p of personaIndex.value) {
    if (kw && !(p.name.toLowerCase().includes(kw) || p.id.includes(kw) || (p.tag || '').toLowerCase().includes(kw))) continue
    ;(groups[p.category] = groups[p.category] || []).push(p)
  }
  return groups
})

function timeText(iso) {
  if (!iso) return '—'
  const d = new Date(iso)
  const diffMin = Math.floor((Date.now() - d) / 60000)
  if (diffMin < 1) return '刚刚'
  if (diffMin < 60) return `${diffMin} 分钟前`
  if (diffMin < 1440) return `${Math.floor(diffMin / 60)} 小时前`
  return d.toLocaleString('zh-CN', { month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit' })
}

</script>

<style scoped>
.p-tabs { display: flex; gap: 8px; margin-bottom: 18px; flex-wrap: wrap; }
.p-tab { border: 1px solid #e6dff5; background: #fff; color: #6f6885; border-radius: 20px; padding: 8px 20px; font-size: 13px; cursor: pointer; transition: all .15s; }
.p-tab:hover { border-color: #d9c8f5; }
.p-tab.on { background: var(--primary, #7c6fd0); color: #fff; border-color: var(--primary, #7c6fd0); box-shadow: 0 4px 12px rgba(124, 111, 208, .28); }

.src-time { font-size: 12px; color: #9a94ab; }

.p-flex { display: flex; gap: 16px; align-items: flex-start; }
.card-lite { background: #fff; border: 1px solid #efeaf8; border-radius: 16px; padding: 16px; }

/* 角色侧栏 */
.p-side { width: clamp(170px,16vw,230px); padding:12px; flex: none; max-height: 80vh; overflow-y: auto; position: sticky; top: 76px; }
.p-search { width: 100%; border: 1px solid #e6dff5; border-radius: 9px; padding: 8px 12px; font-size: 13px; outline: none; margin-bottom: 10px; }
.p-search:focus { border-color: #7c6fd0; }
.p-cat { font-size: 11px; color: #9a94ab; padding: 10px 6px 4px; letter-spacing: .5px; }
.p-item { display: flex; align-items: center; gap: 8px; width: 100%; text-align: left; border: none; background: transparent; padding: 7px 10px; border-radius: 9px; cursor: pointer; font-size: 13px; color: #4a4360; }
.p-item:hover { background: #f6f2fc; }
.p-item.on { background: #f0ecff; color: #5f54a3; font-weight: 600; }

.p-name { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.p-heal { flex: none; font-size: 10px; color: #2f9e6b; background: #e9f8ef; padding: 1px 6px; border-radius: 8px; }

/* 单角色编辑器 */
.p-editor { flex: 1; min-width: 0; }
.pe-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px; gap: 12px; flex-wrap: wrap; }
.pe-title { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.pe-title b { font-size: 16px; color: #33284f; }
.pe-emoji { font-size: 20px; }
.pe-actions { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.save-state { font-size: 11.5px; color: #2f9e6b; background: #e9f8ef; padding: 3px 10px; border-radius: 10px; }
.save-state.warn { color: #d68a2e; background: #fff4e8; }
.md-error { color: #d9536b; font-size: 12.5px; background: #fdeef0; border: 1px solid #f4ccd4; border-radius: 10px; padding: 9px 14px; margin: 0 0 10px; white-space: pre-wrap; }


.p-side .p-item.on { background:#e6f4ee;color:#165b47 }
.p-item img,.intro img { width:32px;height:32px;border-radius:50%;object-fit:cover;object-position:50% 20%;background:#f3f3f3 }
.mdc-id,.mdc-cat,.mdc-heal,.mdc-3d { font-size:12px;color:#67588a;background:#f3f0fa;padding:3px 8px;border-radius:7px }
.p-editor { padding:20px; container-type:inline-size }
.sections { display:flex;gap:20px;border-bottom:1px solid #e8e6ee;flex-wrap:wrap;margin:4px 0 18px }
.sections button,.strip button { cursor:pointer; border:none; background:none; font-size:13px; color:#666078; padding:10px 1px }
.sections button.active { font-weight:650;color:#205e4b;box-shadow:0 2px #205e4b }
.studio { display:grid;grid-template-columns:minmax(0,1.26fr) minmax(268px,1fr);gap:22px;align-items:start }
.form { padding:0;min-width:0;border:0 }
.form label,summary { display:block;font-size:13px;font-weight:600;color:#363348;margin-bottom:14px }
summary { cursor:pointer; display:list-item }
.run { margin:12px 0 }
.compare-focus { margin-left: 8px }
.focus-list { margin:14px 0; border:1px solid #d9e6df; border-radius:10px; padding:12px; background:white; font-size:13px; line-height:1.6 }
.focus-list { max-height:360px; overflow:auto }
.focus-list input { width:100%; box-sizing:border-box; margin-top:8px; padding:8px; border:1px solid #d9e6df; border-radius:8px }
.focus-list .selected { background:#eff8f4 }
.focus-list > div { display:grid; grid-template-columns:6em 1fr; gap:8px; padding:8px 0; border-bottom:1px solid #edf2ef }
.focus-list strong { color:#28644f }
.focus-list small { display:block; margin-top:8px; color:#60736a }
.replay { padding-top:18px }
.result { padding:6px 0; border-top:1px solid #dfe7e4 }
.result p { white-space:pre-line }
.scores { display:grid; grid-template-columns:1fr 1fr; gap:14px 22px; margin:14px 0 22px; font-size:13px }
.scores span { float:right; color:#226c56 }
.scores progress { display:block; accent-color:#307c63; width:100%; height:9px; margin-top:5px }
.form h3 { font-size:15px;color:#33284f;margin:8px 0 }
.form small { margin-left:5px;color:#756f81;font-weight:400 }
.form input,.form textarea,.studio select { display:block; width:100%; background:#fff; color:#343342; border:1px solid #dedde7; border-radius:9px; padding:9px 11px; font-family:inherit; font-size:14px; font-weight:400; line-height:1.65; margin-top:6px; resize:vertical; box-sizing:border-box }
.form textarea { min-height:78px }
.form .source { min-height:65vh; font:13px/1.8 Consolas,monospace }
.studio :is(input,textarea,select):focus { outline:3px solid #e4f4ee;border-color:#43886d }
.studio p { margin:0 0 12px;font-size:12px;color:#686777;line-height:1.65 }
.move,.steps,.intro,.strip { display:flex;align-items:center;gap:10px }
.move { margin:0 0 12px;color:#21624e }
.move span { background:#e6f4ee;border-radius:50%;font-size:13px;padding:5px 10px }
.move select { margin:0 }
.pair { padding:12px 12px 1px;background:#f7f7fb;border-radius:12px;margin-bottom:10px }
.preview { background:#f5f8f6;border:1px solid #e0ebe5;border-radius:15px;padding:10px 17px;position:sticky;top:80px;font-size:14px;color:#24473c;overflow-wrap:anywhere }
.strip { justify-content:space-between;margin-bottom:6px }
.strip button { color:#21624e }
.preview .intro { margin:8px 0 }
.intro img { width:48px;height:48px }
.intro b { font-size:17px }
.intro p { margin:0 }
.preview small { color:#587065;font-size:12px }
.steps { flex-wrap:wrap;gap:5px;margin:12px 0 20px }
.steps span { background:#e4eee9;padding:4px 7px;font-size:12px;border-radius:5px }
.steps span + span::before { content:'› ';color:#598372 }
.bubble,.question { padding:10px 12px;border-radius:3px 13px 13px;background:white;line-height:1.65;font-size:14px;margin:5px 0 12px;color:#263f36;box-shadow:0 1px 3px #1538280d }
.question { margin:12px 0 12px auto;width:fit-content;background:#276450;color:white;border-radius:13px 3px 13px 13px }
.compare { border-top:1px solid #dde7e0;padding-top:13px }
.compare select { width:auto;max-width:55%;margin:0;padding:4px 8px;font-size:13px }
.sys-body { padding:12px;background:#fff;white-space:pre-wrap;word-break:break-word;font-size:13px;line-height:1.9;max-height:60vh;overflow:auto }
@container (max-width:650px) { .studio { grid-template-columns:1fr }.preview{position:static}.sections{gap:10px} }
@media(max-width:800px) { .p-flex {flex-direction:column}.p-side,.p-editor {width:100%;box-sizing:border-box}.p-side{position:static;max-height:180px}.p-editor{padding:12px}.bk-table{overflow:auto}.bk-row,.bk-head{min-width:520px} }
/* 守则 */
.p-guards { display: flex; flex-direction: column; gap: 16px; }
.pg-hd { display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px; flex-wrap: wrap; gap: 8px; }
.pg-hd b { font-size: 14px; color: #33284f; }
.pg-body { background: #f8f5fd; border: 1px dashed #d9c8f5; border-radius: 12px; padding: 14px 18px; font-size: 12.5px; line-height: 2; color: #4a4360; white-space: pre-wrap; }
.pg-note { font-size: 12px; color: #9a94ab; line-height: 1.8; }
.pg-note code { background: #f0ecff; color: #5f54a3; padding: 1px 6px; border-radius: 6px; font-size: 11px; }

/* 备份 */
.bk-table { display: flex; flex-direction: column; }
.bk-head, .bk-row { display: grid; grid-template-columns: 1.8fr 1fr 0.6fr 100px; gap: 12px; padding: 9px 10px; font-size: 12.5px; align-items: center; }
.bk-head { color: #9a94ab; font-size: 11.5px; border-bottom: 1px solid #f1ecfa; }
.bk-row { border-bottom: 1px solid #f8f5fd; color: #4a4360; }
.bk-name { font-family: Consolas, monospace; font-size: 11.5px; color: #5f54a3; }
.mini-btn { border: 1px solid #e6dff5; background: #fdfcff; color: #6f63b8; border-radius: 7px; padding: 5px 10px; font-size: 11.5px; cursor: pointer; justify-self: end; }
.mini-btn:hover { border-color: #7c6fd0; }
</style>
