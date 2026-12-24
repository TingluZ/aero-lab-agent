<template>
  <AuthShell>
    <div class="auth-form">
      <h2>Create your account</h2>
      <p class="sub">Run studies, compare airfoils against a baseline and queue CFD checks.</p>
      <el-form
        ref="formRef"
        :rules="rules"
        :model="form"
        label-width="0px"
        @submit.prevent="register"
      >
        <label for="reg-username">Account name</label>
        <el-form-item prop="username">
          <el-input
            id="reg-username"
            size="large"
            v-model="form.username"
            placeholder="your-account"
            autocomplete="username"
            :prefix-icon="User"
          />
        </el-form-item>
        <label for="reg-password">Password</label>
        <el-form-item prop="password">
          <el-input
            id="reg-password"
            type="password"
            size="large"
            v-model="form.password"
            placeholder="••••••••"
            autocomplete="new-password"
            :prefix-icon="Lock"
            show-password
          />
        </el-form-item>
        <label for="reg-confirm">Confirm password</label>
        <el-form-item prop="confirmPassword">
          <el-input
            id="reg-confirm"
            type="password"
            size="large"
            v-model="form.confirmPassword"
            placeholder="••••••••"
            autocomplete="new-password"
            :prefix-icon="Lock"
            show-password
            @keyup.enter="register"
          />
        </el-form-item>
        <el-button
          class="submit"
          size="large"
          type="primary"
          :loading="loadingValue"
          @click="register"
          >Create account</el-button
        >
      </el-form>
      <p class="switch">Already have an account? <router-link to="/login">Sign in</router-link></p>
    </div>
  </AuthShell>
</template>

<script setup>
import { reactive, ref } from 'vue'
import { User, Lock } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { registerApi } from '@/api/auth'
import router from '@/router'
import AuthShell from '@/components/auth/AuthShell.vue'

const form = reactive({
  username: '',
  password: '',
  confirmPassword: ''
})

const loadingValue = ref(false)

const formRef = ref()

const validatePass = (rule, value, callback) => {
  if (value === '') {
    callback(new Error('Please confirm password'))
  } else {
    if (value !== form.password) {
      callback(new Error("Two inputs don't match!"))
    } else {
      callback()
    }
  }
}

const rules = {
  username: [{ required: true, message: 'Please input username', trigger: 'blur' }],
  password: [{ required: true, message: 'Please input password', trigger: 'blur' }],
  confirmPassword: [
    { required: true, message: 'Please confirm password', trigger: 'blur' },
    { validator: validatePass, trigger: 'blur' }
  ]
}

const register = async () => {
  const valid = await formRef.value.validate().catch(() => false)
  if (!valid) return

  loadingValue.value = true
  try {
    const res = await registerApi(form)
    if (res.code === 200) {
      ElMessage.success('Account created. Sign in to continue.')
      await router.push('/login')
    }
  } finally {
    loadingValue.value = false
  }
}
</script>
