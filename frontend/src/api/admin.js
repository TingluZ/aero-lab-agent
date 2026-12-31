import request from '@/utils/request'

// estimated spend for a month ("2026-12"; default this month), admin only
export function getCostsApi(month) {
  return request({ url: '/api/admin/costs', method: 'get', params: month ? { month } : {} })
}
