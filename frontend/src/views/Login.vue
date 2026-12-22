<template>
  <div class="login-page">
    <div class="login-card">
      <aside class="login-story">
        <div class="login-brand"><BrandMark /><span>治愈小窝</span></div>
        <div class="story-copy">
          <h1>给情绪留一点空间</h1>
          <p>想说的话可以慢慢说，心情也可以一点点记下来。</p>
        </div>
      </aside>
      <div class="form-wrap">
        <h2>{{ mode === 'login' ? '登录' : '创建账号' }}</h2>
        <div class="tabs">
          <button type="button" :aria-pressed="mode === 'login'" :disabled="loading" @click="switchMode('login')">登录</button>
          <button type="button" :aria-pressed="mode === 'register'" :disabled="loading" @click="switchMode('register')">注册</button>
        </div>

        <form @submit.prevent="submit">
          <div class="field">
            <label for="login-phone">手机号</label>
            <input id="login-phone" v-model.trim="form.phone" type="tel" autocomplete="username" placeholder="请输入手机号" required />
          </div>
          <div v-if="mode === 'register'" class="field">
            <label for="login-name">昵称</label>
            <input id="login-name" v-model.trim="form.nickname" autocomplete="nickname" placeholder="怎么称呼你？" />
          </div>
          <div class="field">
            <label for="login-password">密码</label>
            <input id="login-password" v-model="form.password" type="password" :autocomplete="mode === 'login' ? 'current-password' : 'new-password'" placeholder="请输入密码" required />
          </div>

          <p v-if="error" class="error" role="alert">{{ error }}</p>

          <button class="ui-button primary primary-btn" type="submit" :disabled="loading">
            {{ loading ? '请稍候…' : (mode === 'login' ? '登录治愈小窝' : '创建账号') }}
          </button>
        </form>

      </div>
    </div>
  </div>
</template>

<script setup>
import { reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '../stores/auth'
import BrandMark from '../components/BrandMark.vue'

const router = useRouter()
const route = useRoute()
const auth = useAuthStore()
const mode = ref('login')
const loading = ref(false)
const error = ref('')
const form = reactive({ phone: '', nickname: '', password: '' })

function switchMode(next) {
  mode.value = next
  error.value = ''
}

async function submit() {
  error.value = ''
  if (!form.phone || !form.password) {
    error.value = '请填写手机号和密码'
    return
  }
  if (form.password.length < 6) {
    error.value = '密码至少 6 位'
    return
  }
  loading.value = true
  try {
    if (mode.value === 'login') {
      await auth.login(form.phone, form.password)
    } else {
      await auth.register({ phone: form.phone, password: form.password, nickname: form.nickname })
    }
    const next = route.query.next
    const target = typeof next === 'string' && /^\/(?![\/\\])/.test(next) ? router.resolve(next) : null
    await router.replace(target && target.name !== 'login' ? target.fullPath : auth.isAdmin ? '/admin' : '/')
  } catch (e) {
    error.value = e.response?.data?.detail || '操作失败，请重试'
  } finally {
    loading.value = false
  }
}
</script>

<style scoped>
.login-page {
  min-height: 100dvh; display: grid; place-items: center; padding: 24px;
}
.login-card {
  width: min(920px, 100%); min-height: 515px;
  display: grid; grid-template-columns: 1fr 1fr; overflow: hidden;
  background: var(--card); border: 1px solid var(--border); border-radius: 22px; box-shadow: var(--shadow);
}
.login-story {
  display: flex; flex-direction: column; justify-content: space-between; gap: 52px; padding: 32px;
  color: #f3f8ef; background: radial-gradient(ellipse at 85% 90%, #59836a 0, transparent 65%), #1e4b3b;
}
.login-brand { display: flex; align-items: center; gap: 10px; font-weight: 750; }
.login-brand .brand-mark { background: #e7f1e9; color: #1e4b3b; }
.story-copy { max-width: 276px; padding-bottom: 13px; }
.story-copy h1 { font-size: clamp(30px, 4vw, 45px); line-height: 1.15; letter-spacing: -.045em; }
.story-copy p { margin-top: 16px; color: #e3eee5; font-size: 14px; }
.form-wrap { display: flex; flex-direction: column; justify-content: center; padding: clamp(24px, 4.3vw, 56px); }
.form-wrap h2 { margin-bottom: 20px; font-size: 26px; }
.tabs { display: flex; gap: 3px; margin-bottom: 20px; padding: 3px; border-radius: 10px; background: var(--surface-hover); }
.tabs button {
  flex: 1; padding: 7px 0; border: 0; background: transparent; border-radius: 7px;
  color: var(--text-soft); font-size: 13px; font-weight: 650;
}
.tabs button[aria-pressed="true"] { background: var(--card); color: var(--primary-ink); box-shadow: var(--shadow); }

.field { margin-bottom: 16px; }
.field label { display: block; font-size: 13px; color: var(--text-soft); margin-bottom: 6px; }
.field input {
  width: 100%; padding: 11px 13px; border: 1px solid var(--border);
  border-radius: 9px; font-size: 16px; background: var(--card);
}
.field input:focus { outline: none; border-color: var(--primary); }

.primary-btn {
  width: 100%; padding: 10px; font-size: 14px; margin-top: 6px;
}
.primary-btn:disabled { opacity: .6; cursor: not-allowed; }

.error { color: var(--danger); font-size: 13px; margin: 8px 0; }
@media (max-width: 650px) {
  .login-page { padding: 12px; }
  .login-card { max-width: 440px; min-height: auto; grid-template-columns: minmax(0, 1fr); }
  .login-story { padding: 19px; gap: 22px; }
  .story-copy { padding: 0; }
  .story-copy h1 { font-size: 25px; }
  .story-copy p { margin-top: 7px; }
}
</style>
