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
      <p class="switch">
        New to AeroLab? <router-link to="/register">Create an account</router-link>
      </p>
    </div>
  </AuthShell>
</template>

<script setup>
import router from '@/router'
import { reactive, ref } from 'vue'
import { User, Lock } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { loginApi } from '@/api/auth'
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
