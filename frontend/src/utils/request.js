import axios from 'axios'
import { getToken, logout } from './auth'
import { ElMessage } from 'element-plus'
import router from '@/router'

const service = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL || '',
  timeout: 30000 //30s
})

// Request Interceptor Configuration 请求拦截器的配置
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

// Returned Interceptor Configuration 返回的拦截器配置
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
    } else if (!err.config?.quiet) {
      ElMessage.error('Internet error, check backend')
    }
    return Promise.reject(err)
  }
)

export default service
