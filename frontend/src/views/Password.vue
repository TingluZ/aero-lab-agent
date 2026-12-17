<template>
  <div style="width: 50%">
    <el-card>
      <template #header>
        <div style="font-size: 16px; font-weight: bold">
          <span>Change password</span>
        </div>
      </template>

      <el-form
        ref="formRef"
        :rules="rules"
        :model="form"
        label-width="150px"
        style="width: 100%; padding-right: 50px"
      >
        <el-form-item label="Old password" prop="oldPassword">
          <el-input
            type="password"
            show-password
            v-model="form.oldPassword"
            placeholder="Please input old password"
          />
        </el-form-item>
        <el-form-item label="New password" prop="newPassword">
          <el-input
            type="password"
            show-password
            v-model="form.newPassword"
            placeholder="Please input new password"
          />
        </el-form-item>
        <el-form-item label="Confirm password" prop="confirmPassword">
          <el-input
            type="password"
            show-password
            v-model="form.confirmPassword"
            placeholder="Please confirm password"
          />
        </el-form-item>
        <el-form-item>
          <el-button type="primary" :loading="submitting" @click="handleSubmit"
            >Save changes</el-button
          >
        </el-form-item>
      </el-form>
    </el-card>
  </div>
</template>

<script setup>
import { updatePassword } from '@/api/user'
import router from '@/router'
import { logout } from '@/utils/auth'
import { ElMessage } from 'element-plus'
import { ref, reactive } from 'vue'

const submitting = ref(false)
const formRef = ref()
const form = reactive({
  oldPassword: '',
  newPassword: '',
  confirmPassword: ''
})

const validatePass = (rule, value, callback) => {
  if (value === '') {
    callback(new Error('Please confirm password'))
  } else {
    if (value !== form.newPassword) {
      callback(new Error("Two inputs don't match!"))
    } else {
      callback()
    }
  }
}

const rules = {
  oldPassword: [{ required: true, message: 'Please input old password', trigger: 'blur' }],
  newPassword: [{ required: true, message: 'Please input new password', trigger: 'blur' }],
  confirmPassword: [
    { validator: validatePass, message: 'Please confirm new password', trigger: 'blur' }
  ]
}

const handleSubmit = async () => {
  const valid = await formRef.value.validate().catch(() => false)
  if (!valid) return

  submitting.value = true

  try {
    const res = await updatePassword({
      old_password: form.oldPassword,
      new_password: form.newPassword
    })
    if (res.code === 200) {
      ElMessage.success('Successfully change password')
      logout()
      await router.push('/login')
    }
  } finally {
    submitting.value = false
  }
}
</script>
