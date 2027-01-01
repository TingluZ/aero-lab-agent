import axios from 'axios'
import { getToken, logout } from './auth'
import { ElMessage } from 'element-plus'
import router from '@/router'

const service = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL || '',
  timeout: 30000 // 30 s; slow calls (chat, new cases, warm-up) set their own
})

// Adds the sign-in token to every request
service.interceptors.request.use(
  (config) => {
    const token = getToken()
    if (token) {
      config.headers.Authorization = `Bearer ${token}`
    }

    return config
  },
  (err) => Promise.reject(err)
)

// Unwraps responses and shows one error message per failed request
service.interceptors.response.use(
  (res) => {
    const data = res.data
    // `quiet` requests (e.g. a field that may not exist) handle their own failures
    if (data.code !== 200 && res.config.quiet) return Promise.reject(data)
    if (data.code !== 200) {
      ElMessage.error(data.message || 'Request failed')
      if (data.code === 401) {
        logout()
        router.push('/login')
        return Promise.reject(data)
      }
    }
    return data
  },
  (err) => {
    if (err.response) {
      const httpCode = err.response.status
      if (httpCode === 401) {
        ElMessage.error('Login session has expired. Please log in again.')
        logout()
        router.push('/login')
        return Promise.reject(err)
      } else if (!err.config?.quiet) {
        ElMessage.error(err.response.data?.message || 'Request failed')
      }
    } else if (err.code === 'ECONNABORTED' && !err.config?.quiet) {
      ElMessage.error('The server took too long to answer. Please try again.')
    } else if (!err.config?.quiet) {
      ElMessage.error('Internet error, check backend')
    }
    return Promise.reject(err)
  }
)

export default service
