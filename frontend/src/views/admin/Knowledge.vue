<template>
  <div class="adm-page">
    <div class="a-head">
      <div>
        <h1>知识库管理</h1>
        <p>心理科普文章维护 · 用户端知识库与聊天参考检索实时读库，保存即生效</p>
      </div>
      <div class="a-head-actions">
        <div class="a-search"><input v-model="q" class="a-input" placeholder="搜索标题 / 摘要 / 正文 / 标签" @keyup.enter="search" /></div>
        <button class="a-btn ghost" :disabled="loading" @click="search">搜索</button>
        <button class="a-btn" @click="openCreate">+ 新增文章</button>
      </div>
    </div>

    <!-- KPI -->
    <div class="a-kpis">
      <div class="a-kpi" style="--kpi-tint:#f0ecff;--kpi-color:#7c6fd0">
        <div class="k-top"><span class="k-ico">◈</span>文章总数</div>
        <div class="k-num">{{ summary.total_articles || 0 }}</div>
        <div class="k-foot">当前筛选命中 {{ total }} 篇</div>
      </div>
      <div class="a-kpi" style="--kpi-tint:#e9f8ef;--kpi-color:#2f9e6b">
        <div class="k-top"><span class="k-ico">▤</span>分类数</div>
        <div class="k-num">{{ summary.total_categories || 0 }}</div>
        <div class="k-foot">内置 6 类，可自定义新分类</div>
      </div>
      <div class="a-kpi" style="--kpi-tint:#fff4e8;--kpi-color:#d68a2e">
        <div class="k-top"><span class="k-ico">◉</span>累计阅读</div>
        <div class="k-num">{{ (summary.total_views || 0).toLocaleString() }}</div>
        <div class="k-foot">用户端详情页计数</div>
      </div>
      <div class="a-kpi" style="--kpi-tint:#fdf1f5;--kpi-color:#d9536b">
        <div class="k-top"><span class="k-ico">◔</span>平均阅读时长</div>
        <div class="k-num">{{ summary.avg_read_minutes || 0 }}<small> 分钟</small></div>
        <div class="k-foot">按文章 read_minutes 均值</div>
      </div>
    </div>

    <!-- 文章列表 -->
    <div class="a-card">
      <div class="a-card-hd">
        <div class="cat-chips">
          <button class="chip" :class="{ on: !cat }" @click="pickCat('')">全部 <span>{{ summary.total_articles || 0 }}</span></button>
          <button v-for="c in categories" :key="c.name" class="chip" :class="{ on: cat === c.name }"
                  @click="pickCat(c.name)">{{ c.name }} <span>{{ c.count }}</span></button>
        </div>
        <span class="a-tag">保存即生效</span>
      </div>
      <div class="a-card-bd" style="padding-top: 10px">
        <div class="a-table-wrap">
          <table class="a-table">
            <thead>
              <tr><th>文章</th><th>分类</th><th>标签</th><th>阅读</th><th>创建时间</th><th>操作</th></tr>
            </thead>
            <tbody>
              <tr v-for="a in items" :key="a.id">
                <td style="max-width: 460px">
                  <div class="cell-main kb-title">{{ a.title }}</div>
                  <div class="cell-sub kb-summary">{{ a.summary || '（无摘要）' }}</div>
                </td>
                <td><span class="a-tag blue">{{ a.category }}</span></td>
                <td style="max-width: 200px">
                  <div class="kb-tags">
                    <span v-for="t in a.tags.slice(0, 3)" :key="t" class="a-tag">{{ t }}</span>
                    <span v-if="a.tags.length > 3" class="a-tag off">+{{ a.tags.length - 3 }}</span>
                    <span v-if="!a.tags.length" class="cell-sub">—</span>
                  </div>
                </td>
                <td class="cell-sub">{{ a.views }} 次 · 约 {{ a.read_minutes }} 分钟</td>
                <td class="cell-sub">{{ fmtTime(a.created_at) }}</td>
                <td class="actions">
                  <button class="a-btn mini ghost" @click="openEdit(a)">编辑</button>
                  <button class="a-btn mini danger" @click="askDelete(a)">删除</button>
                </td>
              </tr>
              <tr v-if="!items.length">
                <td colspan="6">
                  <div class="a-empty"><span class="e-ico"><AdmIcon name="book" :size="26" /></span>{{ q || cat ? '没有匹配的文章' : '知识库为空，点击右上角新增' }}</div>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <div class="a-pager">
          <span class="pg-info">共 {{ total }} 条 · 第 {{ page }} 页</span>
          <button :disabled="page <= 1" @click="goPage(page - 1)">上一页</button>
          <button :disabled="items.length < 20" @click="goPage(page + 1)">下一页</button>
        </div>
      </div>
    </div>

    <!-- 编辑抽屉 -->
    <div v-if="editor.show" class="a-mask" @click.self="editor.show = false">
      <div class="a-drawer" style="width: 680px">
        <div class="a-drawer-hd">
          <h3>{{ editor.isEdit ? '编辑文章' : '新增文章' }}</h3>
          <div class="ed-tabs">
            <button class="chip" :class="{ on: editor.tab === 'edit' }" @click="editor.tab = 'edit'">编辑</button>
            <button class="chip" :class="{ on: editor.tab === 'preview' }" @click="editor.tab = 'preview'">预览</button>
          </div>
          <button class="x-btn" title="关闭" @click="editor.show = false">✕</button>
        </div>

        <div v-if="editor.tab === 'edit'" class="a-drawer-bd">
          <div class="f-row">
            <label>标题 <i class="req">*</i></label>
            <input v-model="editor.title" class="a-input" maxlength="120" placeholder="文章标题（120 字以内）" />
            <span class="f-count">{{ editor.title.length }}/120</span>
          </div>
          <div class="f-row">
            <label>分类 <i class="req">*</i></label>
            <input v-model="editor.category" class="a-input" list="kb-cat-options" maxlength="32"
                   placeholder="选择内置分类或输入新分类" />
            <datalist id="kb-cat-options">
              <option v-for="c in categories" :key="c.name" :value="c.name" />
            </datalist>
          </div>
          <div class="f-row">
            <label>标签</label>
            <input v-model="editor.tags" class="a-input" maxlength="200" placeholder="逗号分隔，如：呼吸,焦虑,练习（影响聊天检索命中）" />
          </div>
          <div class="f-row">
            <label>摘要</label>
            <textarea v-model="editor.summary" class="a-input f-area" rows="2" maxlength="300"
                      placeholder="列表页与详情页展示的一句话导读"></textarea>
            <span class="f-count">{{ editor.summary.length }}/300</span>
          </div>
          <div class="f-row f-pair">
            <div class="f-half">
              <label>阅读时长（分钟）</label>
              <input v-model.number="editor.read_minutes" class="a-input" type="number" min="1" max="120" />
            </div>
            <div class="f-half">
              <label>参考来源</label>
              <input v-model="editor.source" class="a-input" maxlength="200" placeholder="如：参考 WHO / APA 公众科普方向" />
            </div>
          </div>
          <div class="f-row">
            <label>正文 <i class="req">*</i></label>
            <textarea v-model="editor.content" class="a-input f-area f-content" rows="14"
                      placeholder="markdown-lite 格式：&#10;## 小节标题&#10;- 列表项&#10;普通段落"></textarea>
            <span class="f-tip">「## 小节」会用于聊天参考检索的段落截取；内容为心理科普，不构成诊疗建议。</span>
          </div>
          <p v-if="editor.error" class="f-err">{{ editor.error }}</p>
        </div>

        <div v-else class="a-drawer-bd">
          <div class="kb-preview">
            <div class="pv-meta">
              <span class="a-tag blue">{{ editor.category || '未分类' }}</span>
              <span class="cell-sub">约 {{ editor.read_minutes || 3 }} 分钟</span>
            </div>
            <h2 class="pv-title">{{ editor.title || '（未填写标题）' }}</h2>
            <p v-if="editor.summary" class="pv-summary">{{ editor.summary }}</p>
            <template v-for="(b, i) in previewBlocks" :key="i">
              <h3 v-if="b.kind === 'h'">{{ b.text }}</h3>
              <li v-else-if="b.kind === 'li'">{{ b.text }}</li>
              <p v-else>{{ b.text }}</p>
            </template>
            <div v-if="!previewBlocks.length" class="a-empty">正文为空</div>
            <div v-if="editorTags.length" class="pv-tags"><span v-for="t in editorTags" :key="t" class="a-tag">#{{ t }}</span></div>
            <div v-if="editor.source" class="pv-source">参考来源：{{ editor.source }}</div>
          </div>
        </div>

        <div class="ed-foot">
          <button class="a-btn ghost" @click="editor.show = false">取消</button>
          <button class="a-btn" :disabled="saving" @click="save">{{ saving ? '保存中…' : '保存' }}</button>
        </div>
      </div>
    </div>

    <!-- 删除确认 -->
    <div v-if="delTarget" class="a-modal-mask">
      <div class="a-modal">
        <h4>删除文章</h4>
        <p>确定删除「{{ delTarget.title }}」吗？用户端与聊天参考检索将立即不再命中该文，操作不可恢复。</p>
        <p v-if="(summary.total_articles || 0) <= 1" class="del-warn">这是最后一篇文章：清空后下次重启会自动重新导入内置文章。</p>
        <div class="a-modal-ft">
          <button class="a-btn ghost" @click="delTarget = null">取消</button>
          <button class="a-btn danger" :disabled="saving" @click="doDelete">确认删除</button>
        </div>
      </div>
    </div>

    <transition name="fade"><div v-if="toastMsg" class="a-toast">{{ toastMsg }}</div></transition>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { api } from '../../api'
import AdmIcon from '../../components/AdmIcon.vue'

const loading = ref(false)
const saving = ref(false)
const items = ref([])
const categories = ref([])
const summary = ref({})
const total = ref(0)
const page = ref(1)
const q = ref('')
const cat = ref('')
const delTarget = ref(null)
const toastMsg = ref('')

const editor = reactive({
  show: false, isEdit: false, id: 0, tab: 'edit',
  title: '', category: '', tags: '', summary: '', content: '', source: '',
  read_minutes: 3, error: '',
})

const editorTags = computed(() => editor.tags.split(',').map((t) => t.trim()).filter(Boolean))

/* markdown-lite 渲染：与用户端 KnowledgeDetail.vue 保持一致 */
const previewBlocks = computed(() => {
  const out = []
  for (const raw of (editor.content || '').split('\n')) {
    const line = raw.trim()
    if (!line) continue
    if (line.startsWith('## ')) out.push({ kind: 'h', text: line.slice(3) })
    else if (line.startsWith('- ')) out.push({ kind: 'li', text: line.slice(2) })
    else out.push({ kind: 'p', text: line })
  }
  return out
})

const fmtTime = (s) => (s ? new Date(s).toLocaleString('zh-CN', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' }) : '—')
function toast(m) { toastMsg.value = m; setTimeout(() => { toastMsg.value = '' }, 2200) }

async function load() {
  loading.value = true
  try {
    const { data } = await api.get('/admin/knowledge', {
      params: { q: q.value, category: cat.value, page: page.value, page_size: 20 },
    })
    items.value = data.items || []
    categories.value = data.categories || []
    summary.value = data.summary || {}
    total.value = data.total || 0
  } catch (e) {
    alert(e.response?.data?.detail || '加载失败')
  } finally { loading.value = false }
}

function search() { page.value = 1; load() }
function pickCat(c) { cat.value = c; page.value = 1; load() }
function goPage(p) { page.value = p; load() }

function openCreate() {
  Object.assign(editor, {
    show: true, isEdit: false, id: 0, tab: 'edit',
    title: '', category: cat.value || '', tags: '', summary: '', content: '', source: '',
    read_minutes: 3, error: '',
  })
}

async function openEdit(a) {
  try {
    const { data } = await api.get(`/admin/knowledge/${a.id}`)
    Object.assign(editor, {
      show: true, isEdit: true, id: data.id, tab: 'edit',
      title: data.title, category: data.category, tags: data.tags,
      summary: data.summary, content: data.content, source: data.source,
      read_minutes: data.read_minutes, error: '',
    })
  } catch (e) {
    alert(e.response?.data?.detail || '读取文章失败')
  }
}

async function save() {
  editor.error = ''
  if (!editor.title.trim()) { editor.error = '请填写标题'; editor.tab = 'edit'; return }
  if (!editor.category.trim()) { editor.error = '请填写分类'; editor.tab = 'edit'; return }
  if (!editor.content.trim()) { editor.error = '请填写正文'; editor.tab = 'edit'; return }
  const payload = {
    title: editor.title.trim(), category: editor.category.trim(),
    tags: editorTags.value.join(','), summary: editor.summary.trim(),
    content: editor.content, source: editor.source.trim(),
    read_minutes: Math.min(120, Math.max(1, Number(editor.read_minutes) || 3)),
  }
  saving.value = true
  try {
    if (editor.isEdit) await api.put(`/admin/knowledge/${editor.id}`, payload)
    else await api.post('/admin/knowledge', payload)
    editor.show = false
    toast(editor.isEdit ? '已保存，前台与聊天检索即时生效' : '文章已创建')
    await load()
  } catch (e) {
    editor.error = e.response?.data?.detail || '保存失败'
    editor.tab = 'edit'
  } finally { saving.value = false }
}

function askDelete(a) { delTarget.value = a }
async function doDelete() {
  const a = delTarget.value
  delTarget.value = null
  saving.value = true
  try {
    const { data } = await api.delete(`/admin/knowledge/${a.id}`)
    toast(data.note || '文章已删除')
    await load()
  } catch (e) {
    alert(e.response?.data?.detail || '删除失败')
  } finally { saving.value = false }
}

onMounted(load)
</script>

<style scoped>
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