<template>
  <div>
    <el-card>
      <template #header>
        <div style="font-size: 16px; font-weight: bold">
          <span>User Management</span>
        </div>
      </template>
      <div style="margin-bottom: 10px">
        <el-input
          placeholder="Search by user name or name"
          v-model="params.keywords"
          style="width: 240px; margin-right: 8px"
          clearable
          @keyup.enter="handleSearch"
          @clear="handleSearch"
        ></el-input>
        <el-button type="primary" :icon="Search" @click="handleSearch">Search</el-button>
        <el-button type="success" :icon="Plus" @click="handleCreate">Add</el-button>
      </div>

      <el-table
        :header-cell-style="{ backgroundColor: 'var(--panel-2)', color: 'var(--text)' }"
        :data="tableData"
        style="width: 100%"
        v-loading="loading"
      >
        <el-table-column prop="username" label="User Name" />
        <el-table-column prop="name" label="Name" />
        <el-table-column prop="avatar" label="Avatar">
          <template #default="{ row }">
            <div style="min-height: 50px">
              <img
                v-if="row.avatar"
                style="display: block; width: 50px; height: 50px; border-radius: 50%"
                :src="apiAsset(row.avatar)"
                alt=""
              />
            </div>
          </template>
        </el-table-column>
        <el-table-column prop="email" label="Email" />
        <el-table-column prop="phone" label="Phone" />
        <el-table-column prop="role" label="Role" width="100"> </el-table-column>
        <el-table-column label="Last active" width="150">
          <template #default="{ row }">{{ when(row.last_seen) }}</template>
        </el-table-column>
        <el-table-column prop="status" label="Status" width="100">
          <template #default="{ row }">
            <el-tag :type="row.status === 1 ? 'success' : 'danger'">
              {{ row.status === 1 ? 'Normal' : 'Deactivated' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="Action" width="180">
          <template #default="{ row }">
            <el-button type="primary" text bg @click="handleEdit(row)">Edit</el-button>
            <el-button type="danger" text bg @click="handleDelete(row)">Delete</el-button>
          </template>
        </el-table-column>
      </el-table>

      <div style="margin-top: 10px; display: flex; justify-content: flex-end">
        <el-pagination
          v-model:current-page="params.page"
          v-model:page-size="params.pageSize"
          :total="total"
          background
          layout="total, prev, pager, next"
          @current-change="load"
        />
      </div>
    </el-card>
    <el-dialog v-model="dialogVisible" :title="form.id ? 'Edit' : 'Add'" width="800">
      <el-form
        ref="formRef"
        :rules="rules"
        :model="form"
        label-width="100px"
        style="width: 100%; padding-right: 30px; padding-top: 16px"
        v-loading="loading"
      >
        <el-form-item label="User Name" prop="username">
          <el-input
            :disabled="!!form.id"
            v-model="form.username"
            placeholer="Please input user name"
          />
        </el-form-item>
        <el-form-item label="Password" prop="password">
          <el-input
            type="password"
            show-password
            v-model="form.password"
            placeholer="Please input password"
          />
        </el-form-item>
        <el-form-item label="Name" prop="name">
          <el-input v-model="form.name" placeholer="Please input name" />
        </el-form-item>
        <el-form-item label="Role" prop="role">
          <el-select v-model="form.role">
            <el-option label="user" value="user"></el-option>
            <el-option label="admin" value="admin"></el-option>
          </el-select>
        </el-form-item>
        <el-form-item label="Email" prop="email">
          <el-input v-model="form.email" placeholer="Please input email" />
        </el-form-item>
        <el-form-item label="Phone" prop="phone">
          <el-input v-model="form.phone" placeholer="Please input phone number" />
        </el-form-item>
        <el-form-item label="Status">
          <el-radio-group v-model="form.status">
            <el-radio :value="1">Normal</el-radio>
            <el-radio :value="0">Deactivated</el-radio>
          </el-radio-group>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button>Cancel</el-button>
        <el-button type="primary" :loading="formLoading" @click="handleSave">Confirm</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { createUserApi, getUserPageList, updateUserApi, deleteUserApi } from '@/api/user'
import { ref, reactive, onMounted } from 'vue'
import { apiAsset } from '@/utils/asset'
import { when } from '@/utils/when'
import { Search, Plus } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'

const params = reactive({
  page: 1,
  pageSize: 10,
  keywords: ''
})
const loading = ref(false)
const tableData = ref([])
const total = ref(0)
const dialogVisible = ref(false)
const formRef = ref()
const form = reactive({
  username: '',
  name: '',
  role: 'user',
  email: '',
  phone: '',
  avatar: '',
  status: 1
})

const formLoading = ref(false)

const rules = {
  username: [{ required: true, message: 'Please input user name', trigger: 'blur' }],
  password: [
    { required: true, message: 'Please input password', trigger: 'blur' },
    { min: 8, max: 128, message: 'Passwords are 8 to 128 characters.', trigger: 'blur' }
  ],
  name: [{ required: true, message: 'Please input name', trigger: 'blur' }],
  email: [{ type: 'email', message: 'Wrong email format', trigger: 'blur' }],
  phone: [
    { pattern: /^(?:0|\+44)(?:\s*\d){9,10}$/, message: 'Wrong phone format', trigger: 'blur' }
  ]
}

const resetForm = () => {
  Object.assign(form, {
    id: null,
    username: '',
    name: '',
    role: 'user',
    email: '',
    phone: '',
    avatar: '',
    status: 1
  })
}

// Load one page of users
const load = async () => {
  loading.value = true
  try {
    const res = await getUserPageList({
      page: params.page,
      page_size: params.pageSize,
      keywords: params.keywords
    })
    if (res.code === 200) {
      tableData.value = res.data?.list
      total.value = res.data?.total
    }
  } finally {
    loading.value = false
  }
}

const handleCreate = () => {
  resetForm()
  dialogVisible.value = true
}

const handleSearch = async () => {
  params.page = 1
  load()
}

const handleSave = async () => {
  const valid = await formRef.value.validate().catch(() => false)
  if (!valid) return

  formLoading.value = true
  try {
    const res = form.id ? await updateUserApi(form.id, form) : await createUserApi(form)
    if (res.code === 200) {
      dialogVisible.value = false
      ElMessage.success('Edit success.')
      load()
    }
  } finally {
    formLoading.value = false
  }
}

const handleEdit = (row) => {
  resetForm()
  Object.assign(form, {
    id: row.id,
    username: row.username,
    name: row.name,
    role: row.role,
    email: row.email,
    phone: row.phone,
    avatar: row.avatar,
    status: row.status
  })
  dialogVisible.value = true
}

const handleDelete = (row) => {
  ElMessageBox.confirm(`Confirm to delete this user [${row.username}] ?`, 'Confirm delete', {
    type: 'warning'
  })
    .then(async () => {
      const res = await deleteUserApi(row.id)
      if (res.code === 200) {
        ElMessage.success('Successfully delete user.')
        load()
      }
    })
    .catch(() => {})
}

onMounted(() => {
  load()
})
</script>
