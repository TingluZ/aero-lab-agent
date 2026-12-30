<template>
  <AuthShell>
    <div class="auth-form">
      <h2>Sign in to the workstation</h2>
      <p class="sub">Pick up your studies, cases and solver checks where you left them.</p>
      <el-form ref="formRef" :rules="rules" :model="form" label-width="0px" @submit.prevent="login">
        <label for="login-username">Account name</label>
        <el-form-item prop="username">
          <el-input
            id="login-username"
            size="large"
            v-model="form.username"
            placeholder="your-account"
            autocomplete="username"
            :prefix-icon="User"
          />
        </el-form-item>
        <label for="login-password">Password</label>
        <el-form-item prop="password">
          <el-input
            id="login-password"
            type="password"
            size="large"
            v-model="form.password"
            placeholder="••••••••"
            autocomplete="current-password"
            :prefix-icon="Lock"
            show-password
            @keyup.enter="login"
          />
        </el-form-item>
        <el-button class="submit" size="large" type="primary" :loading="loadingValue" @click="login"
          >Sign in</el-button
        >
      </el-form>
      <template v-if="config?.guest_enabled">
        <div class="or"><span>or</span></div>
        <div v-if="config.turnstile_site_key" ref="turnstileEl" class="turnstile" />
        <el-button
          class="guest"
          size="large"
          :loading="guestLoading"
          :disabled="!!config.turnstile_site_key && !turnstileToken"
          @click="tryAsGuest"
          >Try as guest</el-button
        >
        <p class="note">
          Guests can send {{ config.guest_chat_per_day }} messages a day to the agent and its
          surrogate model; OpenFOAM runs need an account. Guest studies are private and deleted
          after {{ config.guest_retention_days }} days. To enforce the daily limits, the server
          keeps a scrambled form of your network address that changes every day, never the address
          itself.
        </p>
      </template>
      <p v-if="config?.signup_open" class="switch">
        New to AeroLab? <router-link to="/register">Create an account</router-link>
      </p>
      <p v-else-if="config" class="switch">Need an account? To get one, {{ config.contact }}.</p>
    </div>
  </AuthShell>
</template>

<script setup>
import router from '@/router'
import { nextTick, onMounted, reactive, ref } from 'vue'
import { User, Lock } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { authConfigApi, guestLoginApi, loginApi } from '@/api/auth'
import AuthShell from '@/components/auth/AuthShell.vue'
import { useUser } from '@/utils/user'

const { saveLoginData } = useUser()

const formRef = ref()

const form = reactive({
  username: '',
  password: ''
})

const loadingValue = ref(false)

const rules = {
  username: [{ required: true, message: 'Please input username', trigger: 'blur' }],
  password: [{ required: true, message: 'Please input password', trigger: 'blur' }]
}

// What this deployment offers: open sign-up or not, guest access, the bot check
const config = ref(null)
const guestLoading = ref(false)
const turnstileEl = ref()
const turnstileToken = ref('')

const TURNSTILE_SRC = 'https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit'

function loadTurnstile() {
  if (window.turnstile) return Promise.resolve(window.turnstile)
  return new Promise((resolve, reject) => {
    const script = document.createElement('script')
    script.src = TURNSTILE_SRC
    script.async = true
    script.onload = () => resolve(window.turnstile)
    script.onerror = reject
    document.head.appendChild(script)
  })
}

onMounted(async () => {
  const res = await authConfigApi().catch(() => null)
  if (res?.code !== 200) return
  config.value = res.data
  if (res.data.guest_enabled && res.data.turnstile_site_key) {
    await nextTick()
    const turnstile = await loadTurnstile().catch(() => null)
    if (!turnstile || !turnstileEl.value) return
    turnstile.render(turnstileEl.value, {
      sitekey: res.data.turnstile_site_key,
      theme: 'dark',
      callback: (token) => (turnstileToken.value = token),
      'expired-callback': () => (turnstileToken.value = '')
    })
  }
})

const tryAsGuest = async () => {
  guestLoading.value = true
  try {
    const res = await guestLoginApi({ turnstile_token: turnstileToken.value || null })
    if (res.code === 200) {
      saveLoginData(res.data)
      await router.push('/studio')
    } else if (window.turnstile) {
      window.turnstile.reset() // a token is single-use
      turnstileToken.value = ''
    }
  } finally {
    guestLoading.value = false
  }
}

const login = async () => {
  const valid = await formRef.value.validate().catch(() => false)
  if (!valid) return

  loadingValue.value = true
  try {
    const res = await loginApi(form)
    if (res.code === 200) {
      saveLoginData(res.data)
      ElMessage.success('Signed in')
      await router.push('/studio')
    }
  } finally {
    loadingValue.value = false
  }
}
</script>
