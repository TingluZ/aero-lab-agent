import request from '@/utils/request'

//login request
export function loginApi(data) {
  return request({
    url: '/api/auth/login',
    method: 'post',
    data
  })
}

//register request
export function registerApi(data) {
  return request({
    url: '/api/auth/register',
    method: 'post',
    data
  })
}

// what the sign-in page shows: open sign-up, guest access, the bot check's site key
export function authConfigApi() {
  return request({ url: '/api/auth/config', method: 'get', quiet: true })
}

// start a guest session (surrogate only, daily limits)
export function guestLoginApi(data) {
  return request({ url: '/api/auth/guest', method: 'post', data })
}

// check a guest token saved in this browser: the guest it belongs to, if it still exists
export function guestCheckApi(token) {
  return request({
    url: '/api/user/me',
    method: 'get',
    headers: { Authorization: `Bearer ${token}` },
    probe: true
  })
}
