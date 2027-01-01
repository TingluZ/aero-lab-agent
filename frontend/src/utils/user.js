// only for page setup
import { ref } from 'vue'
import { getUserInfo, setGuestToken, setToken, setUserInfo } from './auth'

const userInfo = ref(getUserInfo()) // Responsive Object, can update the latest value at any time

export function useUser() {
  function saveLoginData(data) {
    setToken(data.token)
    if (data.user?.role === 'guest') setGuestToken(data.token)
    setUserInfo(data.user)
    userInfo.value = data.user
  }
  function updateUser(user) {
    setUserInfo(user)
    userInfo.value = user
  }

  function reloadUser() {
    userInfo.value = getUserInfo()
  }

  return {
    userInfo,
    saveLoginData,
    updateUser,
    reloadUser
  }
}
