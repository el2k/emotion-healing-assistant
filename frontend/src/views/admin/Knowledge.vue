<template>
  <div class="adm-page">
    <div class="a-head">
      <div>
        <h1>知识库管理</h1>
        <p>长文供用户阅读与聊天参考，场景卡只用于聊天。草稿通过审核后生效。</p>
      </div>
      <div class="a-head-actions">
        <button class="a-btn ghost" @click="showImport">批量导入</button>
        <button class="a-btn ghost" @click="openCreate('article')">＋ 新增长文</button>
        <button class="a-btn" @click="openCreate('scene')">＋ 新增场景卡</button>
      </div>
    </div>

    <div class="a-kpis">
      <div v-for="k in counters" :key="k.key" class="a-kpi" :style="{ '--kpi-color': k.color, '--kpi-tint': k.tint }">
        <div class="k-top"><span class="k-ico">{{ k.icon }}</span>{{ k.name }}</div>
        <div class="k-num">{{ (summary[k.key] || 0).toLocaleString() }}</div>
        <div class="k-foot">{{ k.note }}</div>
      </div>
    </div>
    <KnowledgeSearch :key="epoch" />
    <KnowledgeInsights @review="openEdit($event, 'history')" />
    <div class="a-card">
      <div class="a-card-hd kb-tools">
        <input class="a-input" type="search" v-model="q" aria-label="搜索内容" placeholder="标题、正文、标签或标识" @keyup.enter="search" />
        <select class="a-input" aria-label="内容类型" v-model="kind" @change="search">
          <option value="">全部类型</option><option value="article">长文</option><option value="scene">场景卡</option>
        </select>
        <select class="a-input" aria-label="审核状态" v-model="state" @change="search">
          <option value="">全部状态</option><option value="draft">有草稿</option><option value="published">已启用</option><option value="disabled">已停用</option>
        </select>
        <button class="a-btn ghost" @click="search">搜索</button>
      </div>
      <div class="a-card-bd">
        <div class="cat-chips">
          <button class="chip" :class="{ on: !cat }" @click="pickCat('')">全部分类</button>
          <button v-for="c in categories" :key="c.name" class="chip" :class="{ on: cat === c.name }" @click="pickCat(c.name)">{{ c.name }} <span>{{ c.count }}</span></button>
        </div>
        <div class="a-table-wrap">
          <table class="a-table">
            <thead><tr><th>标题 / 摘要</th><th>类型与分类</th><th>审核状态</th><th>来源</th><th>阅读</th><th>操作</th></tr></thead>
            <tbody>
              <tr v-for="a in items" :key="a.id">
                <td style="max-width:340px"><div class="cell-main kb-title" :title="a.title">{{ a.title }}</div>
                  <div class="cell-sub kb-summary">{{ a.summary || a.tags.join(' · ') || '暂无摘要' }}</div></td>
                <td><span class="a-tag" :class="{blue:a.kind==='article'}">{{ a.kind==='scene' ? '场景卡' : '长文' }}</span> {{ a.category }}</td>
                <td><span class="a-tag" :class="{ off: !a.live_revision, blue:a.status==='draft' }">{{ statusLabel(a) }}</span>
                  <div class="cell-sub" v-if="a.status==='draft' && a.live_revision">v{{ a.live_revision }} 仍在使用</div></td>
                <td><span :title="a.source">{{ a.source_url ? '已附链接' : a.source ? '仅文字' : '待补充' }}</span></td>
                <td>{{ a.kind==='scene' ? '—' : a.views }}</td>
                <td><div class="actions">
                  <button class="a-btn mini ghost" @click="openEdit(a)">{{ a.status==='draft' ? '审核' : '编辑' }}</button>
                  <button class="a-btn mini ghost" @click="openEdit(a,'history')">版本</button>
                </div></td>
              </tr>
              <tr v-if="!items.length"><td colspan="6"><div class="a-empty">{{ loading ? '加载中…' : '没有匹配的内容' }}</div></td></tr>
            </tbody>
          </table>
        </div>
        <div class="a-pager">
          <span class="pg-info">共 {{ total }} 条 · 第 {{ page }} 页</span>
          <button :disabled="page <= 1" @click="goPage(page - 1)">上一页</button>
          <button :disabled="page * 20 >= total" @click="goPage(page + 1)">下一页</button>
        </div>
      </div>
    </div>

    <Teleport to="body">
    <div v-if="editor.show" class="a-mask" @click.self="close">
      <div class="a-drawer kb-drawer" role="dialog" aria-modal="true">
        <div class="a-drawer-hd">
          <h3>{{ editor.isEdit ? '管理' : '新增' }}{{ isScene ? '场景卡' : '长文' }}</h3>
          <div class="ed-tabs">
            <button class="chip" :class="{ on: editor.tab==='edit' }" @click="editor.tab='edit'">编辑</button>
            <button class="chip" :class="{ on: editor.tab==='preview' }" @click="editor.tab='preview'">预览与审核</button>
            <button v-if="editor.isEdit" class="chip" :class="{ on: editor.tab==='history' }" @click="editor.tab='history'">版本</button>
          </div>
          <button class="x-btn" @click="close" aria-label="关闭编辑">✕</button>
        </div>
        <div v-if="editor.isEdit" class="kb-version">{{ statusLabel(editor) }} · {{ editor.live_revision ? '当前启用 v'+editor.live_revision : '尚未启用' }} · {{ editor.stable_key }}</div>
        <div v-if="editor.tab==='edit'" class="a-drawer-bd">
          <div class="f-row" v-for="field in fields" :key="field.key">
            <label :for="'kb-'+field.key">{{ field.label }}<i v-if="field.required" class="req"> *</i></label>
            <textarea v-if="field.rows" v-model="editor[field.key]" class="a-input f-area" :id="'kb-'+field.key"
                      :placeholder="field.hint" :maxlength="field.max" :rows="field.rows"></textarea>
            <input v-else v-model="editor[field.key]" class="a-input" :id="'kb-'+field.key" :list="field.key==='category'?'kb-categories':undefined"
                   :placeholder="field.hint" :maxlength="field.max" />
          </div>
          <datalist id="kb-categories"><option v-for="c in categories" :key="c.name" :value="c.name" /></datalist>
          <div v-if="!isScene" class="f-row">
            <label for="kb-minutes">阅读时长（分钟）</label>
            <input id="kb-minutes" v-model.number="editor.read_minutes" class="a-input" type="number" min="1" max="120" />
          </div>
        </div>
        <div v-else-if="editor.tab==='preview'" class="a-drawer-bd">
          <KnowledgeSearch v-if="editor.status==='draft' && !dirty" :draft-id="editor.id" />
          <p v-if="dirty" class="kb-version">当前有未保存的修改。请先存为草稿，再试搜或审核。</p>
          <div class="kb-preview">
            <span class="a-tag blue">{{ editor.category || '未分类' }}</span>
            <h2 class="pv-title">{{ editor.title || '未填写标题' }}</h2>
            <p v-if="editor.summary" class="pv-summary">{{ editor.summary }}</p>
            <template v-if="isScene">
              <p>触发词 · {{ editor.triggers }}</p><p>排除词 · {{ editor.excludes }}</p><h3>具体做法</h3>
            </template>
            <template v-for="(b,i) in previewBlocks" :key="i">
              <h3 v-if="b.kind==='h'">{{ b.text }}</h3><li v-else-if="b.kind==='li'">{{ b.text }}</li><p v-else>{{ b.text }}</p>
            </template>
            <template v-if="isScene">
              <h3>示例</h3><p>{{ editor.example }}</p><h3>必要提醒</h3><p>{{ editor.caution }}</p>
              <p :class="{ 'f-err': sceneSize > 420 }">聊天引用约 {{ sceneSize }} / 420 字</p>
            </template>
            <div class="pv-source">参考来源 · {{ editor.source || '待补充' }}
              <a v-if="/^https?:\/\//.test(editor.source_url)" :href="editor.source_url" target="_blank" rel="noopener noreferrer">核查原文 ↗</a>
            </div>
          </div>
          <label v-if="editor.status==='draft' && !dirty" class="kb-check">
            <input v-model="checked" type="checkbox" /> 已核对来源、适用范围和必要提醒，确认此版本可以启用
          </label>
        </div>
        <div v-else class="a-drawer-bd">
          <p class="f-tip">恢复后生成待审核草稿。当前启用版本和历史记录均保留。</p>
          <details class="kb-history" v-for="h in history" :key="h.number">
            <summary>v{{ h.number }} · {{ actions[h.action] }} · {{ h.document.title }} <small>{{ fmtTime(h.created_at) }}</small></summary>
            <p v-if="h.actor_id">操作人 ID {{ h.actor_id }}</p>
            <dl><template v-for="field in fields" :key="field.key">
              <dt>{{ field.label }}</dt><dd>{{ h.document[field.key] || h.document.scene?.[field.key] || '—' }}</dd>
            </template></dl>
            <button v-if="h.number!==editor.revision || editor.status==='disabled'" class="a-btn ghost" :disabled="saving || dirty" @click="review('restore',h.number)">恢复为草稿</button>
          </details>
        </div>
        <p v-if="editor.error" class="f-err kb-error">{{ editor.error }}</p>
        <div class="ed-foot">
          <button v-if="editor.live_revision" class="a-btn ghost danger" :disabled="saving || dirty" @click="review('disable')">停用</button>
          <button v-else-if="editor.isEdit && history.every(h=>!['publish','legacy','sync_enable','sync_disable'].includes(h.action))" class="a-btn ghost danger" :disabled="saving || dirty" @click="discard">删除草稿</button>
          <button class="a-btn ghost" @click="close">关闭</button>
          <button v-if="editor.tab==='preview' && !dirty && editor.status==='draft'" class="a-btn" :disabled="!checked || saving" @click="review('publish')">审核并启用</button>
          <button v-else-if="editor.tab!=='history'" class="a-btn" :disabled="saving || !dirty" @click="save">保存草稿</button>
        </div>
      </div>
    </div>
    <div v-if="batch.show" class="a-mask" @click.self="batch.show=false">
      <div class="a-drawer kb-drawer" role="dialog" aria-modal="true">
        <div class="a-drawer-hd"><h3>批量导入</h3><button class="x-btn" @click="batch.show=false">✕</button></div>
        <div class="a-drawer-bd">
          <p class="f-tip">选择 JSON 文件或粘贴数组，每次最多 100 条。stable_key 为稳定标识。只新增草稿，同名、同标识有改动和批内重复项均不覆盖。</p>
          <div class="kb-upload">
            <input aria-label="读取 JSON 文件" type="file" accept=".json,application/json" @change="readFile" />
            <button class="chip" @click="batch.text=sample">填入场景卡示例</button>
          </div>
          <textarea v-model="batch.text" class="a-input f-area kb-json" rows="12" aria-label="导入数据" placeholder="粘贴 JSON 数组"></textarea>
          <p v-if="batch.error" class="f-err">{{ batch.error }}</p>
          <div v-if="batch.report">
            <p class="kb-version">新增 {{ additions }} · 跳过 {{ count('skip') }} · 冲突 {{ count('conflict') }}</p>
            <div v-for="(r,i) in batch.report.items" :key="i" class="kb-import-row">
              <span class="a-tag" :class="{ off:r.outcome!=='add' }">{{ outcomes[r.outcome] }}</span>
              <span>{{ r.title }} · {{ r.stable_key }}</span>
            </div>
          </div>
        </div>
        <div class="ed-foot">
          <button class="a-btn ghost" :disabled="saving" @click="runImport(false)">预览导入</button>
          <button class="a-btn" :disabled="saving || !additions" @click="runImport(true)">确认新增 {{ additions }} 条草稿</button>
        </div>
      </div>
    </div>
    <transition name="fade"><div v-if="toastMsg" class="a-toast">{{ toastMsg }}</div></transition>
    </Teleport>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { api } from '../../api'
import KnowledgeInsights from '../../components/KnowledgeInsights.vue'
import KnowledgeSearch from '../../components/KnowledgeSearch.vue'

const counters = [
  {key:'total_articles',name:'全部内容',icon:'◈',color:'#7c6fd0',tint:'#f0ecff',note:'含长文与场景卡'},
  {key:'live',name:'已启用',icon:'✓',color:'#2f9e6b',tint:'#e9f8ef',note:'聊天可引用'},
  {key:'drafts',name:'待审核草稿',icon:'▤',color:'#d68a2e',tint:'#fff4e8',note:'含已启用内容的修订'},
  {key:'scenes',name:'场景卡',icon:'◉',color:'#d9536b',tint:'#fdf1f5',note:'不显示在用户文章列表'},
]
const actions = { sync_enable:'同步启用', sync_disable:'同步停用', legacy:'迁移前版本', draft:'保存草稿', publish:'审核启用', disable:'停用', restore:'恢复草稿' }
const statusLabel = a => ({draft:'草稿',published:'已启用',disabled:'已停用'}[a.status] + ' v' + a.revision)
const loading = ref(false), saving = ref(false), epoch = ref(0)
const items = ref([]), categories = ref([]), summary = ref({}), total = ref(0), page = ref(1)
const q = ref(''), cat = ref(''), state = ref(''), kind = ref(''), toastMsg = ref('')
const editor = reactive({ show:false }), history = ref([]), snapshot = ref(''), checked = ref(false)
const isScene = computed(()=>editor.kind==='scene')
const fields = computed(()=>[
  {key:'title',label:'标题',max:120,required:true},
  {key:'category',label:'分类',max:32,required:true,hint:'选择已有分类或直接填写'},
  {key:'tags',label:'标签',max:200,hint:'用逗号分隔'},
  {key:'summary',label:isScene.value?'适用场景':'摘要',max:300,rows:2},
  ...(isScene.value ? [
    {key:'triggers',label:'触发词',max:400,required:true,hint:'至少两个字，多个短语用逗号分隔'},
    {key:'excludes',label:'排除词',max:300,hint:'同时出现这些短语时跳过，至少两个字'},
  ] : []),
  {key:'content',label:isScene.value?'具体做法':'正文',required:true,rows:isScene.value?4:12,
    hint:isScene.value?'说明用户可以尝试的一个动作':'以 ## 开头标记小节。步骤和使用限制合计超过 420 字时不引用。'},
  ...(isScene.value ? [
    {key:'example',label:'示例',max:300,rows:2},
    {key:'caution',label:'必要提醒',max:300,rows:2},
  ] : []),
  {key:'source',label:'参考来源',max:200,hint:'审核前需填写来源名称'},
  {key:'source_url',label:'来源链接',max:500,hint:isScene.value?'场景卡启用前必须填写 https://…':'https://…'},
])
const sceneSize = computed(()=>Array.from('做法：'+editor.content+'\n示例：'+editor.example+'\n提醒：'+editor.caution).length)
const previewBlocks = computed(()=> (editor.content || '').split('\n').map(l=>l.trim()).filter(Boolean).map(line=>{
  if (line.startsWith('## ')) return {kind:'h',text:line.slice(3)}
  if (line.startsWith('- ')) return {kind:'li',text:line.slice(2)}
  return {kind:'p',text:line}
}))
const fmtTime = s => s ? new Date(s).toLocaleString('zh-CN') : ''
function toast(m) { toastMsg.value=m; setTimeout(()=>{toastMsg.value=''},2500) }
function message(e) {
  const d=e.response?.data?.detail
  if (Array.isArray(d)) return d.map(i=>i.loc.slice(1).join('.')+' '+i.msg).join(' / ')
  return d || e.message || '请求失败'
}
let loadId=0
async function load() {
  const id=++loadId
  loading.value=true
  try {
    const {data}=await api.get('/admin/knowledge',{params:{q:q.value,category:cat.value,page:page.value,kind:kind.value,state:state.value}})
    if(id!==loadId) return
    items.value=data.items
    categories.value=data.categories
    summary.value=data.summary
    total.value=data.total
    if(!items.value.length && page.value>1) goPage(page.value-1)
  } catch(e){ toast(message(e)) }
  finally { if(id===loadId) loading.value=false }
}
function search(){page.value=1;load()}
function pickCat(c){cat.value=c;search()}
function goPage(p){page.value=p;load()}
function payload() {
  const {kind,title,category,tags,summary,content,source,source_url,read_minutes,triggers,excludes,example,caution}=editor
  return {kind,title,category,tags,summary,content,source,source_url,read_minutes,
    scene:isScene.value?{triggers,excludes,example,caution}:null}
}
const dirty = computed(()=>JSON.stringify(payload())!==snapshot.value)
watch(dirty,()=>{checked.value=false})
function close(){
  if(!saving.value && (!dirty.value || confirm('放弃尚未保存的修改？'))) editor.show=false
}
function setEditor(data,tab) {
  Object.assign(editor,{id:0,revision:0,live_revision:0,status:'',title:'',category:cat.value,tags:'',summary:'',
    content:'',source:'',source_url:'',read_minutes:3,triggers:'',excludes:'',example:'',caution:''},
    data,data.scene || {},{show:true,tab,isEdit:!!data.id,error:''})
  snapshot.value=JSON.stringify(payload())
  checked.value=false
}
function openCreate(type){history.value=[];setEditor({kind:type},'edit')}
async function openEdit(a,tab) {
  try {
    const base='/admin/knowledge/'+a.id
    const [doc,versions]=await Promise.all([api.get(base),api.get(base+'/history')])
    history.value=versions.data.items
    setEditor(doc.data,tab || (doc.data.status==='draft'?'preview':'edit'))
  } catch(e){toast(message(e))}
}
async function change(request,notice,preview=false){
  if(saving.value) return
  saving.value=true
  editor.error=''
  try {
    const {data}=await request()
    epoch.value++
    if(preview) await openEdit(data,'preview')
    else editor.show=false
    toast(data.snapshot_warning || notice)
    await load()
  } catch(e){editor.error=message(e)}
  finally{saving.value=false}
}
function save(){
  if(!editor.title.trim() || !editor.category.trim() || !editor.content.trim()){
    editor.error='请填写标题、分类和正文';editor.tab='edit';return
  }
  const path='/admin/knowledge'
  return change(()=>editor.isEdit ? api.put(path+'/'+editor.id,{...payload(),revision:editor.revision}) : api.post(path,payload()),'已保存草稿，可在审核前试搜',true)
}
function review(action,number){
  if(action==='disable' && !confirm('停用后聊天和阅读入口将不再使用此内容，确认停用？')) return
  if(action==='restore' && !confirm('将 v'+number+' 恢复为新草稿，当前版本保留在历史中。继续？')) return
  return change(()=>api.post('/admin/knowledge/'+editor.id+'/review',{revision:editor.revision,action,number}),
    {publish:'已审核启用',disable:'已停用',restore:'已恢复为草稿'}[action],action==='restore')
}
function discard(){
  if(confirm('永久删除这条从未发布的草稿及其历史？')) return change(()=>api.delete('/admin/knowledge/'+editor.id),'已删除草稿')
}
const batch=reactive({show:false,text:'',report:null,error:''})
const outcomes={add:'新增',skip:'一致，跳过',conflict:'冲突，保留原条目'}
const count=key=>batch.report?.items.filter(i=>i.outcome===key).length || 0
const additions=computed(()=>count('add'))
const sample=JSON.stringify([{stable_key:'example-meeting-01',kind:'scene',title:'准备一次会议',category:'工作沟通',
  tags:'会议,准备',summary:'需要理清会议目标时',content:'先写下希望会议结束时明确的一件事。',source:'',source_url:'',
  scene:{triggers:'会议准备,准备开会',excludes:'取消会议,不想开会',example:'今天需要确定由谁跟进。',caution:'已取消的会议无需安排。'}}],null,2)
watch(()=>batch.text,()=>{batch.report=null;batch.error=''})
function showImport(){Object.assign(batch,{show:true,text:'',report:null,error:''})}
async function readFile(event){
  const file=event.target.files[0]
  if(!file) return
  try {batch.text=await file.text()} catch {batch.error='文件读取失败'}
}
async function runImport(apply){
  saving.value=true
  batch.error=''
  const raw=batch.text
  try {
    const items=JSON.parse(raw)
    const {data}=await api.post('/admin/knowledge/import',{items,token:apply?batch.report.token:undefined})
    if(apply){
      batch.show=false
      toast('已新增 '+data.applied+' 条草稿')
      search()
    } else if(raw===batch.text) batch.report=data
  } catch(e){batch.error=e instanceof SyntaxError?'JSON 格式不正确，请检查逗号和引号':message(e);batch.report=null}
  finally{saving.value=false}
}
onMounted(load)
</script>

<style scoped>
.adm-page > .kb-probe { margin-bottom:0 }
.cat-chips { margin-bottom:12px }
.kb-drawer .a-drawer-bd { overscroll-behavior:contain }
.kb-drawer .a-drawer-bd > * { flex-shrink:0 }
.kb-tools { display:flex; flex-wrap:wrap; gap:10px }
.kb-tools input { flex:1; min-width:160px }
.kb-tools select { width:auto }
.kb-drawer { width:min(720px,100vw) }
.kb-version,.kb-error { padding:10px 20px; font-size:12px; overflow-wrap:anywhere; background:#f6f5fd; color:#61568b }
.kb-check,.kb-upload { display:flex; flex-wrap:wrap; align-items:center; gap:8px; font-size:13px; margin:16px 0 }
.kb-history { border-bottom:1px solid #eee9fa; padding:14px 0; font-size:13px; line-height:1.7; overflow-wrap:anywhere }
.kb-history summary { cursor:pointer; color:#504284; font-weight:600 }
.kb-history dt { color:#746e8a; margin:8px 0 0 }
.kb-history dd { white-space:pre-wrap; margin:0 }
.kb-history small { color:#837b99 }
.kb-json { width:100%; font-family:Consolas,monospace; resize:vertical }
.kb-import-row { display:flex; align-items:center; gap:8px; padding:10px 0; font-size:13px; overflow-wrap:anywhere }
.ed-foot,.a-drawer-hd { flex-wrap:wrap }
@media(max-width:700px){
  .adm-page .a-kpis { grid-template-columns:repeat(2,minmax(0,1fr)); gap:8px }
  .a-kpi { padding:12px 10px }
  .a-kpi .k-top { font-size:12px; gap:4px }
  .a-kpi .k-foot,.a-kpi .k-ico,.a-table thead { display:none }
  .a-table,.a-table tbody { display:block }
  .a-table tr { display:flex; flex-wrap:wrap; align-items:center; padding:10px 0; border-top:1px solid #eee9fa }
  .a-table td { border:0; padding:4px; min-width:0; font-size:12px }
  .a-table td:first-child,.a-table td:last-child { flex-basis:100% }
  .a-head-actions { gap:6px }
  .kb-tools input { flex-basis:100% }
  .kb-tools select { flex:1; padding:6px; min-width:90px; font-size:12px }
  .ed-foot { padding:10px }
  .ed-tabs { order:3; width:100%; margin-top:8px }
  .kb-upload input { max-width:100% }
}

.a-kpi .k-num small { font-size: 13px; color: #b9b3c9; font-weight: 500; }
.e-ico { display: flex; justify-content: center; color: #b3a9d6; }

/* 分类筛选 */
.cat-chips { display: flex; gap: 6px; flex-wrap: wrap; }
.chip {
  border: 1px solid #e6dff5; background: #fff; color: #7a7290; border-radius: 9px;
  padding: 5px 12px; font-size: 12.5px; cursor: pointer; transition: all .15s;
}
.chip span { font-size: 11px; opacity: .75; margin-left: 3px; }
.chip:hover { border-color: #7c6fd0; color: #7c6fd0; }
.chip.on { background: #f0ecff; color: #7c6fd0; border-color: #d9c8f5; font-weight: 600; }

.kb-title { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.kb-summary { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; max-width: 440px; }
.kb-tags { display: flex; gap: 4px; flex-wrap: wrap; }
.actions { display: flex; gap: 6px; }

/* 编辑抽屉 */
.ed-tabs { display: flex; gap: 6px; margin-left: auto; margin-right: 12px; }
.f-row { position: relative; display: flex; flex-direction: column; gap: 6px; }
.f-row label { font-size: 12.5px; color: #6f6885; font-weight: 600; }
.f-row .req { color: #d9536b; font-style: normal; }
.f-row .a-input { width: 100%; }
.f-count { position: absolute; right: 2px; top: 0; font-size: 10.5px; color: #b9b3c9; }
.f-area { resize: vertical; line-height: 1.7; font-family: inherit; }
.f-content { font-family: Consolas, 'Courier New', monospace; font-size: 12.5px; min-height: 260px; }
.f-tip { font-size: 11px; color: #b9b3c9; line-height: 1.6; }
.f-pair { flex-direction: row; gap: 12px; }
.f-half { flex: 1; display: flex; flex-direction: column; gap: 6px; min-width: 0; }
.f-half label { font-size: 12.5px; color: #6f6885; font-weight: 600; }
.f-err { color: #d9536b; font-size: 12.5px; }
.ed-foot {
  flex: none; display: flex; justify-content: flex-end; gap: 10px;
  padding: 14px 20px; background: #fff; border-top: 1px solid #f0ebf9;
}

/* 预览（与用户端详情页观感对齐） */
.kb-preview { background: #fff; border: 1px solid #efeaf8; border-radius: 12px; padding: 22px 24px; }
.pv-meta { display: flex; align-items: center; gap: 10px; }
.pv-title { font-size: 20px; line-height: 1.45; margin: 12px 0 8px; color: #3a3545; }
.pv-summary { font-size: 13px; color: #8b869b; line-height: 1.8; padding-bottom: 12px; border-bottom: 1px solid #f1ecfa; }
.kb-preview h3 { font-size: 15.5px; margin: 18px 0 8px; color: #4a4360; }
.kb-preview p { font-size: 13.5px; line-height: 1.95; color: #3a3545; margin-bottom: 10px; }
.kb-preview li { font-size: 13.5px; line-height: 1.9; color: #3a3545; margin: 0 0 8px 18px; }
.pv-tags { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 16px; }
.pv-source { font-size: 12px; color: #9a94ab; margin-top: 12px; line-height: 1.7; }

.del-warn { color: #b7791f; margin-top: 8px; }
.fade-enter-active, .fade-leave-active { transition: opacity .2s; }
.fade-enter-from, .fade-leave-to { opacity: 0; }
</style>