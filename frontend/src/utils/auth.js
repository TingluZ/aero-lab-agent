// store token and user information, get token and user info, delete token
const TOKEN_KEY = 'token'
const USER_KEY = 'userInfo'
// A guest's token, kept through logging out so "Try as guest" in this browser resumes the same
// guest: its studies come back and its daily message count carries on (decision 0030)
const GUEST_KEY = 'guestToken'

export function getToken() {
  return localStorage.getItem(TOKEN_KEY)
}

export function setToken(token) {
  localStorage.setItem(TOKEN_KEY, token)
}

export function removeToken() {
  localStorage.removeItem(TOKEN_KEY)
}

export function getUserInfo() {
  const str = localStorage.getItem(USER_KEY)
  return str ? JSON.parse(str) : null
}

export function setUserInfo(userInfo) {
  localStorage.setItem(USER_KEY, JSON.stringify(userInfo))
}

export function removeUserInfo() {
  localStorage.removeItem(USER_KEY)
}

export function getGuestToken() {
  return localStorage.getItem(GUEST_KEY)
}

export function setGuestToken(token) {
  localStorage.setItem(GUEST_KEY, token)
}

export function removeGuestToken() {
  localStorage.removeItem(GUEST_KEY)
}

// logout: the saved guest token stays, so this browser can resume that guest later
export function logout() {
  removeToken()
  removeUserInfo()
}

// the server refused the token: log out, and forget the saved guest if that was the one refused
export function expireSession() {
  if (getGuestToken() && getGuestToken() === getToken()) removeGuestToken()
  logout()
}
