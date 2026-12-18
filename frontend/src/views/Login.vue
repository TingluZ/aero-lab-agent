<template>
  <div class="login-container">
    <div class="login-box">
      <h1 style="text-align: center">aero-lab-agent</h1>
      <div style="margin-top: 5px; margin-bottom: 30px">
        Airfoil aerodynamics: a surrogate first, CFD when it can't be trusted
      </div>
      <el-form ref="formRef" :rules="rules" :model="form" label-width="0px" style="width: 100%">
        <el-form-item prop="username">
          <el-input
            size="large"
            v-model="form.username"
            placeholder="Please enter account name"
            :prefix-icon="User"
          />
        </el-form-item>
        <el-form-item prop="password">
          <el-input
            type="password"
            size="large"
            v-model="form.password"
            placeholder="Please enter password"
            :prefix-icon="Lock"
            show-password
          />
        </el-form-item>
        <div>
          <el-button
            size="large"
            type="primary"
            style="width: 100%"
            @click="login"
            :loading="loadingValue"
            >Login</el-button
          >
          <div style="text-align: right; margin-top: 20px">
            No account? Please
            <router-link style="color: var(--el-color-primary)" to="/register"
              >register
            </router-link>
          </div>
        </div>
      </el-form>
    </div>
  </div>
</template>

<style scoped>
.login-container {
  height: 100vh;
  display: flex;
  justify-content: center;
  align-items: center;
}
.login-box {
  width: 450px;
  border-radius: 8px;
  box-shadow: 0 20px 60px rgba(0, 0, 0, 0.5);
  padding: 30px;
  text-align: center;
  background-color: var(--panel);
  border: 1px solid var(--line-2);
}
</style>

<script setup>
import router from '@/router'
import { reactive, ref } from 'vue'
import { User, Lock } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { loginApi } from '@/api/auth'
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
      ElMessage.success('Login successfully')
      await router.push('/studio')
    }
  } finally {
    loadingValue.value = false
  }
}
</script>
