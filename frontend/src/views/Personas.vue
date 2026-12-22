<template>
  <div class="persona-page">
    <PageHeading title="角色广场">
      <span class="heading-note">
        <AdmIcon name="masks" :size="17" />
        {{ loading ? '正在展开图鉴' : `${availablePersonas.length} 位角色` }}
      </span>
    </PageHeading>

    <main class="gallery">
      <section class="gallery-intro" aria-labelledby="gallery-title">
        <div class="intro-copy">
          <div class="intro-ornament" aria-hidden="true"><i></i><AdmIcon name="spark" :size="17" /><i></i></div>
          <h2 id="gallery-title">在故事里，<em>遇见懂你的角色。</em></h2>
          <p>从一幅画开始，选择此刻合拍的陪伴。慢慢说，不必急着把情绪整理好。</p>
        </div>
        <div class="intro-signature" aria-hidden="true">
          <span>CHARACTER</span>
          <strong>GALLERY</strong>
          <i></i>
          <small>以画为引 · 以心相逢</small>
        </div>
      </section>

      <section v-if="popular.length && !hasActiveFilters && !loading" class="gallery-section popular-section" aria-labelledby="popular-title">
        <div class="section-heading">
          <div>
            <h3 id="popular-title">此刻，大家都在遇见</h3>
            <p>热门角色 · 从一次轻松的对话开始</p>
          </div>
          <span class="section-index" aria-hidden="true">01 / POPULAR</span>
        </div>

        <div class="hot-row" aria-label="热门角色">
          <button
            v-for="(p, i) in popular"
            :key="p.id"
            class="hot-card"
            :style="{ '--pc': normalizeColor(p.color) }"
            type="button"
            :aria-label="`和热门角色${p.name}开始聊天`"
            :disabled="busy"
            @click="startChat(p)"
          >
            <span class="hot-art">
              <img
                v-if="p.avatar && !failedAvatars.has(p.id)"
                :src="p.avatar"
                :alt="`${p.name}角色立绘`"
                loading="lazy"
                @error="markAvatarFailed(p.id)"
              />
              <span v-else class="art-fallback"><AdmIcon name="masks" :size="34" /><small>{{ p.name }}</small></span>
            </span>
            <span class="hot-shade" aria-hidden="true"></span>
            <span class="hot-rank" aria-hidden="true">{{ padNumber(i + 1) }}</span>
            <span v-if="p.model_3d" class="hot-3d"><AdmIcon name="box" :size="12" />3D</span>
            <span class="hot-copy">
              <strong>{{ p.name }}</strong>
              <small>{{ p.tag }}</small>
            </span>
            <span class="hot-meta">
              <span><AdmIcon name="message" :size="13" />{{ formatCount(p.chat_count) }} 次会话</span>
              <i><AdmIcon name="arrow-right" :size="15" /></i>
            </span>
          </button>
        </div>
      </section>

      <section class="gallery-section collection-section" aria-labelledby="collection-title">
        <div class="section-heading collection-heading">
          <div>
            <h3 id="collection-title">翻开角色图鉴</h3>
            <p>{{ hasActiveFilters ? `找到 ${filtered.length} 位与你筛选条件相符的角色` : '按陪伴方式浏览，也可以搜索名字、作品或性格标签' }}</p>
          </div>
          <span class="section-index" aria-hidden="true">02 / COLLECTION</span>
        </div>

        <div class="filter-panel">
          <div class="category-list" role="group" aria-label="按角色分类筛选">
            <button type="button" :class="{ active: activeCat === '' }" :aria-pressed="activeCat === ''" @click="activeCat = ''">
              全部角色 <span>{{ availablePersonas.length }}</span>
            </button>
            <button
              v-for="c in categories"
              :key="c"
              type="button"
              :class="{ active: activeCat === c }"
              :aria-pressed="activeCat === c"
              @click="activeCat = c"
            >
              {{ c }} <span>{{ categoryCount(c) }}</span>
            </button>
          </div>

          <label class="search-box">
            <span class="sr-only">搜索角色</span>
            <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" aria-hidden="true">
              <circle cx="11" cy="11" r="7"></circle><path d="m20 20-4-4"></path>
            </svg>
            <input v-model="search" type="search" placeholder="搜索角色、作品或标签" autocomplete="off" />
            <button v-if="search" type="button" aria-label="清空搜索" @click="search = ''"><AdmIcon name="close" :size="15" /></button>
          </label>
          <span class="sr-only" aria-live="polite">{{ resultSummary }}</span>
        </div>

        <div v-if="loading" class="gallery-grid skeleton-grid" aria-label="正在加载角色" aria-busy="true">
          <div v-for="i in 6" :key="i" class="persona-card skeleton-card">
            <div class="skeleton-art shimmer"></div>
            <div class="skeleton-body"><i class="shimmer"></i><i class="shimmer"></i><i class="shimmer"></i><i class="shimmer"></i></div>
          </div>
        </div>

        <div v-else-if="loadError" class="state-panel" role="alert">
          <span class="state-icon"><AdmIcon name="image" :size="30" /></span>
          <h4>图鉴暂时没有打开</h4>
          <p>{{ loadError }}</p>
          <button class="state-action" type="button" @click="loadPersonas">重新加载 <AdmIcon name="arrow-right" :size="15" /></button>
        </div>

        <div v-else-if="filtered.length" class="gallery-grid">
          <article
            v-for="(p, index) in filtered"
            :key="p.id"
            class="persona-card"
            :style="{ '--pc': normalizeColor(p.color), '--order': Math.min(index, 8) }"
          >
            <div class="pc-hero">
              <img
                v-if="p.avatar && !failedAvatars.has(p.id)"
                :src="p.avatar"
                :alt="`${p.name}角色立绘`"
                :loading="index < 3 ? 'eager' : 'lazy'"
                @error="markAvatarFailed(p.id)"
              />
              <div v-else class="art-fallback"><AdmIcon name="masks" :size="48" /><small>{{ p.name }}</small></div>
              <div class="pc-light" aria-hidden="true"></div>
              <div class="pc-badges">
                <span class="pc-cat">{{ p.category }}</span>
                <span v-if="p.model_3d" class="pc-3d"><AdmIcon name="box" :size="12" />3D 可互动</span>
              </div>
              <span class="pc-number" aria-hidden="true">No. {{ padNumber(index + 1) }}</span>
            </div>

            <div class="pc-body">
              <div class="pc-title-row">
                <h4>{{ p.name }}</h4>
                <span class="pc-work">{{ p.work }}</span>
              </div>
              <p class="pc-tag">{{ p.tag }}</p>
              <p class="pc-desc">{{ p.desc }}</p>
              <div class="pc-foot">
                <span class="pc-count"><AdmIcon name="message" :size="14" />{{ formatCount(p.chat_count) }} 次会话</span>
                <button
                  class="pc-btn"
                  type="button"
                  :disabled="busy"
                  :aria-label="`和${p.name}开始聊天`"
                  @click="startChat(p)"
                >
                  <span>{{ busyId === p.id ? '正在前往' : (p.model_3d ? '进入互动' : '开始聊天') }}</span>
                  <AdmIcon name="arrow-right" :size="15" />
                </button>
              </div>
            </div>
          </article>
        </div>

        <div v-else class="state-panel empty-state">
          <span class="state-icon"><AdmIcon name="masks" :size="30" /></span>
          <h4>{{ availablePersonas.length ? '这一页还没有相合的角色' : '角色图鉴暂未开放' }}</h4>
          <p>{{ availablePersonas.length ? '换一个关键词或分类，也许会遇见新的陪伴。' : '角色正在准备中，请稍后再来看看。' }}</p>
          <button v-if="hasActiveFilters" class="state-action" type="button" @click="clearFilters">查看全部角色 <AdmIcon name="arrow-right" :size="15" /></button>
        </div>
      </section>

      <aside class="gallery-note" aria-label="角色使用说明">
        <span class="note-icon" aria-hidden="true">
          <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">
            <path d="M12 22s8-3.8 8-10V5l-8-3-8 3v7c0 6.2 8 10 8 10Z"></path><path d="m9 12 2 2 4-4"></path>
          </svg>
        </span>
        <div>
          <strong>温柔相遇，也保有边界</strong>
          <p>角色用于情绪陪伴与健康交流；动漫、游戏角色均为同人演绎，不代表官方立场，不提供色情内容，也不诱导亲密依赖。</p>
        </div>
      </aside>
    </main>

    <transition name="toast">
      <div v-if="toastMsg" class="toast" role="status" aria-live="polite"><AdmIcon name="message" :size="16" />{{ toastMsg }}</div>
    </transition>
  </div>
</template>

<script setup>
import PageHeading from '../components/PageHeading.vue'
import AdmIcon from '../components/AdmIcon.vue'
import { ref, computed, onMounted, onBeforeUnmount } from 'vue'
import { useRouter } from 'vue-router'
import { api } from '../api'

const router = useRouter()
const personas = ref([])
const activeCat = ref('')
const search = ref('')
const loading = ref(true)
const loadError = ref('')
const failedAvatars = ref(new Set())
const toastMsg = ref('')
const busy = ref(false)
const busyId = ref('')
let toastTimer = null

const categories = ['治愈陪伴', '趣味互动', '3D 陪伴', '动漫角色', '游戏角色']

const availablePersonas = computed(() =>
  // 疗愈室专家仅从「心理疗愈室」入口进入。
  personas.value.filter(p => p.category !== '心理疗愈室')
)

const filtered = computed(() => {
  const kw = search.value.trim().toLowerCase()
  return availablePersonas.value.filter(p => {
    if (activeCat.value && p.category !== activeCat.value) return false
    if (!kw) return true
    return [p.name, p.tag, p.work, p.desc, p.category]
      .some(s => String(s || '').toLowerCase().includes(kw))
  })
})

const popular = computed(() =>
  [...availablePersonas.value]
    .sort((a, b) => (Number(b.chat_count) || 0) - (Number(a.chat_count) || 0))
    .slice(0, 6)
)

const hasActiveFilters = computed(() => Boolean(activeCat.value || search.value.trim()))
const resultSummary = computed(() => hasActiveFilters.value
  ? `筛选得到 ${filtered.value.length} 位角色`
  : `共 ${availablePersonas.value.length} 位角色`)

function normalizeColor(color) {
  return /^#[0-9a-f]{6}$/i.test(color || '') ? color : '#8b7653'
}

function padNumber(value) {
  return String(value).padStart(2, '0')
}

function formatCount(value) {
  return Math.max(0, Number(value) || 0).toLocaleString('zh-CN')
}

function categoryCount(category) {
  return availablePersonas.value.filter(p => p.category === category).length
}

function markAvatarFailed(id) {
  failedAvatars.value = new Set([...failedAvatars.value, id])
}

function clearFilters() {
  activeCat.value = ''
  search.value = ''
}

function toast(message) {
  toastMsg.value = message
  clearTimeout(toastTimer)
  toastTimer = setTimeout(() => { toastMsg.value = '' }, 2400)
}

async function loadPersonas() {
  loading.value = true
  loadError.value = ''
  try {
    const { data } = await api.get('/chat/personas')
    personas.value = Array.isArray(data) ? data : []
    failedAvatars.value = new Set()
  } catch (error) {
    personas.value = []
    loadError.value = '角色信息加载失败，请检查网络后重试。'
  } finally {
    loading.value = false
  }
}

async function startChat(persona) {
  if (busy.value) return
  busy.value = true
  busyId.value = persona.id
  try {
    if (persona.model_3d) {
      await router.push('/vrm')
      return
    }
    await api.post('/chat/sessions', { title: `和${persona.name}聊天`, persona_id: persona.id })
    await router.push('/')
  } catch (error) {
    toast(persona.model_3d ? '暂时无法进入互动页，请重试' : '创建对话失败，请重试')
  } finally {
    busy.value = false
    busyId.value = ''
  }
}

onMounted(loadPersonas)
onBeforeUnmount(() => clearTimeout(toastTimer))
</script>

<style scoped>
.persona-page {
  --paper: #f5f2eb;
  --paper-deep: #ece6da;
  --ink: #292f2b;
  --ink-soft: #6c716b;
  --gilt: #aa9060;
  --gilt-light: #d9c9a9;
  --frame: #ded6c7;
  min-height: 100%;
  padding-bottom: 46px;
  color: var(--ink);
  background-color: var(--paper);
  background-image: radial-gradient(ellipse at 48% -12%, rgb(255 255 255 / .9), transparent 48%);
}

:deep(.page-heading) {
  position: relative;
  max-width: none;
  min-height: 72px;
  padding-inline: clamp(22px, 3.5vw, 52px);
  border-bottom-color: rgb(170 144 96 / .22);
  background: rgb(245 242 235 / .88);
  backdrop-filter: blur(16px);
}
:deep(.page-heading h1) { font-family: "Noto Serif SC", "Source Han Serif SC", "Songti SC", "SimSun", serif; font-weight: 600; letter-spacing: .08em; }
.heading-note { display: inline-flex; align-items: center; gap: 7px; color: #777162; font-size: 12px; letter-spacing: .08em; }

.gallery { width: min(1240px, calc(100% - 48px)); margin: 0 auto; }
.gallery-intro { position: relative; display: flex; align-items: center; justify-content: space-between; gap: 36px; padding: 48px 4px 38px; }
.intro-copy { max-width: 760px; }
.intro-ornament { display: flex; align-items: center; gap: 9px; width: 154px; margin-bottom: 15px; color: var(--gilt); }
.intro-ornament i { display: block; width: 54px; height: 1px; background: var(--gilt-light); }
.intro-ornament i:last-child { width: 20px; }
.gallery-intro h2 { font-family: "Noto Serif SC", "Source Han Serif SC", "Songti SC", "SimSun", serif; font-size: clamp(30px, 3.3vw, 46px); font-weight: 500; line-height: 1.35; letter-spacing: .035em; }
.gallery-intro h2 em { display: inline-block; color: #6f765f; font-style: normal; }
.gallery-intro p { max-width: 640px; margin-top: 14px; color: var(--ink-soft); font-size: 14px; line-height: 1.9; letter-spacing: .025em; }
.intro-signature { display: flex; flex: none; flex-direction: column; align-items: flex-end; color: #8b806d; text-align: right; }
.intro-signature span { font-family: Georgia, "Times New Roman", serif; font-size: 11px; letter-spacing: .34em; }
.intro-signature strong { margin-top: 1px; font-family: Georgia, "Times New Roman", serif; font-size: 26px; font-weight: 400; letter-spacing: .12em; }
.intro-signature i { width: 104px; height: 1px; margin: 12px 0 10px; background: var(--gilt-light); }
.intro-signature small { font-family: "Songti SC", "SimSun", serif; font-size: 12px; letter-spacing: .16em; }

.gallery-section { margin-top: 10px; }
.collection-section { margin-top: 44px; }
.section-heading { display: flex; align-items: flex-end; justify-content: space-between; gap: 20px; margin-bottom: 17px; }
.section-heading h3 { font-family: "Noto Serif SC", "Source Han Serif SC", "Songti SC", "SimSun", serif; font-size: 21px; font-weight: 600; letter-spacing: .05em; }
.section-heading p { margin-top: 4px; color: var(--ink-soft); font-size: 12px; }
.section-index { padding-bottom: 3px; color: #938873; font-family: Georgia, "Times New Roman", serif; font-size: 11px; letter-spacing: .14em; white-space: nowrap; }

.hot-row { display: grid; grid-auto-flow: column; grid-auto-columns: minmax(164px, 1fr); gap: 13px; overflow-x: auto; padding: 2px 2px 12px; scroll-snap-type: x proximity; }
.hot-card { position: relative; height: 252px; overflow: hidden; border: 1px solid rgb(217 201 169 / .8); border-radius: 15px; background: #ded8ca; color: #fff; text-align: left; box-shadow: 0 13px 30px -22px rgb(48 42 32 / .65); scroll-snap-align: start; isolation: isolate; transition: transform .28s ease; }
.hot-card::after { content: ""; position: absolute; z-index: 3; inset: 7px; border: 1px solid rgb(255 255 255 / .3); border-radius: 10px; pointer-events: none; }
.hot-card:hover:not(:disabled) { transform: translateY(-5px); }
.hot-card:disabled { cursor: wait; }
.hot-art, .hot-art img, .hot-shade { position: absolute; inset: 0; width: 100%; height: 100%; }
.hot-art img { object-fit: cover; object-position: center 22%; transition: transform .45s ease; }
.hot-card:hover .hot-art img { transform: scale(1.035); }
.hot-shade { z-index: 1; background: linear-gradient(180deg, rgb(21 26 24 / .08) 25%, rgb(21 25 22 / .26) 47%, rgb(20 25 22 / .94) 100%); }
.hot-rank { position: absolute; z-index: 2; top: 13px; left: 15px; padding: 6px 7px 7px; border: 1px solid rgb(255 255 255 / .2); border-radius: 7px; background: rgb(24 30 26 / .34); backdrop-filter: blur(7px); font-family: Georgia, "Times New Roman", serif; font-size: 22px; line-height: 1; text-shadow: 0 1px 8px rgb(0 0 0 / .3); }
.hot-rank::after { content: ""; display: block; width: 18px; height: 1px; margin-top: 7px; background: rgb(255 255 255 / .7); }
.hot-3d { position: absolute; z-index: 2; top: 14px; right: 14px; display: inline-flex; align-items: center; gap: 4px; padding: 3px 7px; border: 1px solid rgb(255 255 255 / .35); border-radius: 20px; background: rgb(29 37 33 / .3); backdrop-filter: blur(8px); font-size: 10px; }
.hot-copy { position: absolute; z-index: 2; right: 16px; bottom: 47px; left: 16px; display: flex; min-width: 0; flex-direction: column; }
.hot-copy strong { overflow: hidden; font-family: "Noto Serif SC", "Songti SC", "SimSun", serif; font-size: 20px; font-weight: 600; letter-spacing: .06em; text-overflow: ellipsis; white-space: nowrap; }
.hot-copy small { overflow: hidden; margin-top: 2px; color: rgb(255 255 255 / .75); font-size: 11px; text-overflow: ellipsis; white-space: nowrap; }
.hot-meta { position: absolute; z-index: 2; right: 15px; bottom: 14px; left: 16px; display: flex; align-items: center; justify-content: space-between; color: rgb(255 255 255 / .76); font-size: 10px; }
.hot-meta > span { display: inline-flex; align-items: center; gap: 5px; }
.hot-meta i { display: grid; width: 24px; height: 24px; place-items: center; border: 1px solid rgb(255 255 255 / .32); border-radius: 50%; color: #fff; }

.filter-panel { display: flex; align-items: center; justify-content: space-between; gap: 18px; margin-bottom: 22px; padding: 12px 14px; border: 1px solid rgb(170 144 96 / .2); border-radius: 13px; background: rgb(255 255 255 / .48); box-shadow: 0 9px 26px -24px rgb(66 55 38 / .7); }
.category-list { display: flex; min-width: 0; flex-wrap: wrap; gap: 4px; }
.category-list button { display: inline-flex; align-items: center; gap: 6px; min-height: 34px; padding: 6px 10px; border: 0; border-radius: 8px; background: transparent; color: #6b6b62; font-size: 12px; white-space: nowrap; transition: background-color .2s ease, color .2s ease; }
.category-list button span { min-width: 18px; color: #756b5d; font-family: Georgia, "Times New Roman", serif; font-size: 11px; text-align: center; }
.category-list button:hover { background: rgb(170 144 96 / .08); color: var(--ink); }
.category-list button.active { background: #465c4e; color: #fff; box-shadow: 0 4px 12px -7px rgb(34 57 44 / .9); }
.category-list button.active span { color: rgb(255 255 255 / .68); }
.search-box { display: flex; flex: 0 0 248px; align-items: center; gap: 8px; min-height: 38px; padding: 0 10px 0 12px; border: 1px solid #d8d1c4; border-radius: 9px; background: rgb(255 255 255 / .78); color: #8c887f; }
.search-box:focus-within { border-color: #9a8a6a; box-shadow: 0 0 0 3px rgb(170 144 96 / .1); }
.search-box input { width: 100%; min-width: 0; border: 0; outline: 0; background: transparent; color: var(--ink); font-size: 12px; }
.search-box input::placeholder { color: #9a978e; }
.search-box input::-webkit-search-cancel-button { display: none; }
.search-box button { display: grid; flex: none; width: 25px; height: 25px; place-items: center; border: 0; border-radius: 50%; background: #eee9df; color: #777268; }

.gallery-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 22px; }
.persona-card { position: relative; min-width: 0; overflow: hidden; border: 1px solid var(--frame); border-radius: 18px; background: #fbfaf6; box-shadow: 0 20px 42px -30px rgb(59 48 31 / .65), 0 2px 5px rgb(59 48 31 / .04); isolation: isolate; animation: card-enter .42s backwards; animation-delay: calc(var(--order, 0) * 38ms); transition: transform .3s ease; }
.persona-card:hover { transform: translateY(-6px); }
.persona-card:has(.pc-btn:focus-visible) { outline: 2px solid #6f7f6f; outline-offset: 4px; }
.pc-hero { position: relative; aspect-ratio: 1 / 1.02; overflow: hidden; margin: 8px 8px 0; border-radius: 12px 12px 7px 7px; background: color-mix(in srgb, var(--pc) 13%, #e9e3d8); }
.pc-hero::after { content: ""; position: absolute; z-index: 2; inset: 8px; border: 1px solid rgb(255 255 255 / .46); border-radius: 7px 7px 4px 4px; pointer-events: none; }
.pc-hero > img { width: 100%; height: 100%; object-fit: cover; object-position: center 24%; transition: transform .5s ease; }
.persona-card:hover .pc-hero > img { transform: scale(1.025); }
.pc-light { position: absolute; inset: 0; background: linear-gradient(180deg, rgb(25 31 27 / .1), transparent 26%, transparent 68%, rgb(27 31 27 / .32)); pointer-events: none; }
.pc-badges { position: absolute; z-index: 3; top: 17px; right: 17px; left: 17px; display: flex; align-items: center; justify-content: space-between; gap: 8px; pointer-events: none; }
.pc-cat, .pc-3d { display: inline-flex; align-items: center; gap: 4px; min-height: 25px; padding: 3px 9px; border: 1px solid rgb(255 255 255 / .42); border-radius: 20px; background: rgb(35 42 37 / .42); backdrop-filter: blur(9px); color: #fff; font-size: 10px; letter-spacing: .05em; }
.pc-3d { margin-left: auto; background: rgb(70 85 71 / .62); }
.pc-cat + .pc-3d { margin-left: 0; }
.pc-number { position: absolute; z-index: 3; right: 17px; bottom: 14px; color: rgb(255 255 255 / .88); font-family: Georgia, "Times New Roman", serif; font-size: 10px; letter-spacing: .12em; text-shadow: 0 1px 5px rgb(0 0 0 / .35); }
.art-fallback { display: flex; align-items: center; justify-content: center; flex-direction: column; gap: 12px; background: color-mix(in srgb, var(--pc, #8b7653) 18%, #eee8dd); color: color-mix(in srgb, var(--pc, #8b7653) 70%, #423c32); }
.art-fallback small { font-family: "Songti SC", "SimSun", serif; font-size: 18px; letter-spacing: .16em; }
.pc-body { display: flex; min-height: 190px; flex-direction: column; padding: 17px 19px 16px; }
.pc-title-row { display: flex; align-items: baseline; gap: 9px; min-width: 0; }
.pc-title-row h4 { flex: none; font-family: "Noto Serif SC", "Source Han Serif SC", "Songti SC", "SimSun", serif; font-size: 22px; font-weight: 600; line-height: 1.35; letter-spacing: .04em; }
.pc-work { overflow: hidden; color: #8a877f; font-size: 11px; text-overflow: ellipsis; white-space: nowrap; }
.pc-tag { margin-top: 2px; color: color-mix(in srgb, var(--pc) 66%, #555c52); font-size: 11px; letter-spacing: .04em; }
.pc-desc { display: -webkit-box; overflow: hidden; min-height: 44px; margin: 11px 0 16px; color: var(--ink-soft); font-size: 12px; line-height: 1.8; -webkit-box-orient: vertical; -webkit-line-clamp: 2; }
.pc-foot { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-top: auto; padding-top: 12px; border-top: 1px solid #ebe5da; }
.pc-count { display: inline-flex; align-items: center; gap: 5px; color: #8c8b83; font-size: 11px; }
.pc-btn { position: static; display: inline-flex; align-items: center; gap: 7px; min-height: 32px; padding: 5px 0 5px 10px; border: 0; background: transparent; color: #435d4d; font-size: 12px; font-weight: 650; letter-spacing: .03em; }
.pc-btn::after { content: ""; position: absolute; z-index: 5; inset: 0; border-radius: 18px; cursor: pointer; }
.pc-btn:disabled::after { cursor: wait; }
.pc-btn:disabled { opacity: .58; }
.pc-btn:focus-visible { outline: none; }
.persona-card:hover .pc-btn { color: #233f30; }

.gallery-note { display: flex; align-items: flex-start; gap: 13px; margin-top: 30px; padding: 18px 20px; border: 1px solid rgb(170 144 96 / .19); border-radius: 13px; background: rgb(255 255 255 / .38); color: var(--ink-soft); }
.note-icon { display: grid; flex: none; width: 36px; height: 36px; place-items: center; border: 1px solid #d7cbb7; border-radius: 50%; color: #7f745d; }
.gallery-note strong { display: block; margin-bottom: 3px; color: #545a50; font-family: "Songti SC", "SimSun", serif; font-size: 14px; font-weight: 600; letter-spacing: .04em; }
.gallery-note p { font-size: 11px; line-height: 1.8; }

.state-panel { display: flex; min-height: 330px; align-items: center; justify-content: center; flex-direction: column; padding: 42px 20px; border: 1px dashed #cfc4b1; border-radius: 18px; background: rgb(255 255 255 / .3); text-align: center; }
.state-icon { display: grid; width: 62px; height: 62px; margin-bottom: 16px; place-items: center; border: 1px solid #d8ccb8; border-radius: 50%; color: #8b7c63; }
.state-panel h4 { font-family: "Songti SC", "SimSun", serif; font-size: 19px; font-weight: 600; }
.state-panel p { max-width: 420px; margin-top: 7px; color: var(--ink-soft); font-size: 12px; }
.state-action { display: inline-flex; align-items: center; gap: 7px; min-height: 36px; margin-top: 18px; padding: 7px 14px; border: 1px solid #c8bda9; border-radius: 8px; background: #f9f7f1; color: #4b5d50; font-size: 12px; }

.skeleton-card { animation: none; }
.skeleton-art { aspect-ratio: 1 / 1.02; margin: 8px 8px 0; border-radius: 12px 12px 7px 7px; background: #e5dfd4; }
.skeleton-body { display: flex; min-height: 190px; flex-direction: column; gap: 11px; padding: 20px; }
.skeleton-body i { display: block; width: 58%; height: 13px; border-radius: 4px; background: #e5dfd4; }
.skeleton-body i:first-child { width: 38%; height: 22px; }
.skeleton-body i:nth-child(3) { width: 92%; margin-top: 5px; }
.skeleton-body i:last-child { width: 100%; height: 34px; margin-top: auto; }
.shimmer { position: relative; overflow: hidden; }
.shimmer::after { content: ""; position: absolute; inset: 0; background: linear-gradient(100deg, transparent 20%, rgb(255 255 255 / .55) 48%, transparent 76%); transform: translateX(-100%); animation: shimmer 1.5s infinite; }

.toast { position: fixed; z-index: 200; bottom: 34px; left: 50%; display: flex; align-items: center; gap: 8px; padding: 11px 18px; border: 1px solid rgb(217 201 169 / .35); border-radius: 10px; background: rgb(39 47 41 / .95); box-shadow: 0 12px 30px rgb(25 31 27 / .22); color: #fff; font-size: 12px; transform: translateX(-50%); backdrop-filter: blur(12px); }
.toast-enter-active, .toast-leave-active { transition: opacity .22s ease, transform .22s ease; }
.toast-enter-from, .toast-leave-to { opacity: 0; transform: translate(-50%, 8px); }
.sr-only { position: absolute; overflow: hidden; width: 1px; height: 1px; padding: 0; border: 0; margin: -1px; clip: rect(0, 0, 0, 0); white-space: nowrap; }

@keyframes card-enter { from { opacity: 0; transform: translateY(10px); } to { opacity: 1; transform: translateY(0); } }
@keyframes shimmer { to { transform: translateX(100%); } }

@media (min-width: 1500px) {
  .gallery-grid { grid-template-columns: repeat(4, minmax(0, 1fr)); }
  .pc-body { min-height: 196px; }
}
@media (max-width: 1100px) {
  .intro-signature { display: none; }
  .filter-panel { align-items: stretch; flex-direction: column; }
  .search-box { flex-basis: auto; width: min(100%, 360px); }
  .hot-row { grid-auto-columns: 188px; }
}
@media (max-width: 1050px) {
  .gallery-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (max-width: 680px) {
  .persona-page { padding-bottom: 30px; }
  .gallery { width: min(100% - 28px, 560px); }
  .gallery-intro { padding: 30px 2px 28px; }
  .gallery-intro h2 { font-size: clamp(27px, 8vw, 36px); }
  .gallery-intro p { font-size: 13px; }
  .collection-section { margin-top: 32px; }
  .section-heading { align-items: flex-start; }
  .section-index { display: none; }
  .section-heading h3 { font-size: 19px; }
  .filter-panel { padding: 10px; }
  .category-list { flex-wrap: nowrap; overflow-x: auto; padding: 0 14px 7px 0; scroll-padding-inline: 4px; scroll-snap-type: x proximity; scrollbar-color: #c8bda9 transparent; scrollbar-width: thin; }
  .category-list button { flex: none; scroll-snap-align: start; }
  .search-box { order: -1; width: 100%; }
  .gallery-grid { gap: 14px; }
  .hot-row { grid-auto-columns: 174px; }
  .hot-card { height: 238px; }
}
@media (max-width: 520px) {
  .gallery-grid { grid-template-columns: 1fr; }
  .pc-hero { aspect-ratio: 1 / .94; }
  .pc-body { min-height: 182px; }
  .gallery-note { padding: 15px; }
}
@media (prefers-reduced-motion: reduce) {
  .persona-card, .hot-card, .hot-art img, .pc-hero > img, .toast-enter-active, .toast-leave-active { transition: none; animation: none; }
  .shimmer::after { animation: none; }
}
</style>
