<template>
  <div style="width: 50%">
    <el-card>
      <template #header>
        <div style="font-size: 16px; font-weight: bold">
          <span>User Information</span>
        </div>
      </template>

      <el-form
        ref="formRef"
        :rules="rules"
        :model="form"
        label-width="100px"
        style="width: 100%; padding-right: 50px"
        v-loading="loading"
      >
        <el-form-item>
          <el-upload
            class="avatar-uploader"
            :http-request="handleFileUpload"
            :show-file-list="false"
            accept="image/jpeg, image/jpg, image/gif, image/webp, image/png"
            :before-upload="beforeAvatarUpload"
          >
            <img v-if="form.avatar" :src="apiAsset(form.avatar)" class="avatar" />
            <el-icon v-else class="avatar-uploader-icon"><Plus /></el-icon>
          </el-upload>
        </el-form-item>
        <el-form-item label="User Name">
          <el-input disabled v-model="form.username" placeholder="Please input user name" />
        </el-form-item>
        <el-form-item label="Name" prop="name">
          <el-input v-model="form.name" placeholder="Please input user name" />
        </el-form-item>
        <el-form-item label="Role">
          <el-input disabled v-model="form.role" />
        </el-form-item>
        <el-form-item label="Email" prop="email">
          <el-input v-model="form.email" />
        </el-form-item>
        <el-form-item label="Phone" prop="phone">
          <el-input v-model="form.phone" />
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
import { getUserInfo, updateUserInfo } from '@/api/user'
import { uploadFileApi } from '@/api/file'
import { ref, reactive, onMounted } from 'vue'
import { apiAsset } from '@/utils/asset'
import { useUser } from '@/utils/user'
import { ElMessage } from 'element-plus'

const { updateUser } = useUser()
const loading = ref(false)
const submitting = ref(false)
const formRef = ref()
const form = reactive({
  username: '',
  name: '',
  role: '',
  email: '',
  phone: '',
  avatar: ''
})

const rules = {
  name: [{ required: true, message: 'Please input name', trigger: 'blur' }],
  email: [{ type: 'email', message: 'Wrong email format', trigger: 'blur' }],
  phone: [
    { pattern: /^(?:0|\+44)(?:\s*\d){9,10}$/, message: 'Wrong phone format', trigger: 'blur' }
  ]
}

const beforeAvatarUpload = (file) => {
  const imageTypes = ['image/jpeg', 'image/jpg', 'image/gif', 'image/webp', 'image/png']
  if (!imageTypes.includes(file.type)) {
    ElMessage.error('Only accept image')
    return false
  }
  if (file.size / 1024 / 1024 > 2) {
    ElMessage.error('Image size cannot exceed 2M')
    return false
  }
  return true
}

const handleFileUpload = async ({ file }) => {
  try {
    const res = await uploadFileApi(file)
    if (res.code === 200) {
      form.avatar = res.data?.url
    }
  } catch {}
}

const loadUserInfo = async () => {
  loading.value = true
  try {
    const res = await getUserInfo()
    if (res.code === 200) {
      Object.assign(form, res.data)
    }
  } finally {
    loading.value = false
  }
}

const handleSubmit = async () => {
  const valid = await formRef.value.validate().catch(() => false)
  if (!valid) return

  submitting.value = true

  try {
    const res = await updateUserInfo(form)
    if (res.code === 200) {
      updateUser(res.data)
      ElMessage.success('Update success')
    }
  } finally {
    submitting.value = false
  }
}

onMounted(() => {
  loadUserInfo()
})
</script>

<style scoped>
.avatar-uploader .avatar {
  width: 130px;
  height: 130px;
  display: block;
}
</style>
<style>
.avatar-uploader .el-upload {
  border: 1px dashed var(--el-border-color);
  border-radius: 6px;
  cursor: pointer;
  position: relative;
  overflow: hidden;
  transition: var(--el-transition-duration-fast);
}
.avatar-uploader .el-upload:hover {
  border-color: var(--el-color-primary);
}
.el-icon.avatar-uploader-icon {
  font-size: 28px;
  color: #8c939d;
  width: 178px;
  height: 178px;
  text-align: center;
}
</style>
