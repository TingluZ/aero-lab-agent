// Guest sessions that survive logging out (decision 0030). Each "Try as guest" on the server makes a
// new account, so the browser keeps the guest's token and resumes that guest instead: its studies
// come back and its daily message count carries on.
import { ElMessageBox } from 'element-plus'
import router from '@/router'
import { guestCheckApi } from '@/api/auth'
import { deleteStudyApi, listStudiesApi } from '@/api/studies'
import { getGuestToken, logout, removeGuestToken } from './auth'

// What became of the guest saved in this browser: 'none' (nothing saved), 'gone' (expired or
// deleted, and now forgotten), 'unknown' (the server didn't answer), or the guest's user record.
export async function checkSavedGuest() {
  const token = getGuestToken()
  if (!token) return { state: 'none' }
  try {
    const res = await guestCheckApi(token)
    if (res.code === 200 && res.data?.role === 'guest')
      return { state: 'ok', token, user: res.data }
    if (res.code === 401 || res.code === 403 || res.code === 404) {
      removeGuestToken()
      return { state: 'gone' }
    }
  } catch (err) {
    if (err?.response?.status === 401) {
      removeGuestToken()
      return { state: 'gone' }
    }
  }
  return { state: 'unknown' }
}

// Log out. A guest first chooses whether their studies stay for the next "Try as guest" in this
// browser or are deleted, which matters on a shared computer. Closing the dialog stays signed in.
export async function signOut(isGuest) {
  if (isGuest) {
    let choice
    try {
      await ElMessageBox.confirm(
        'Your guest studies stay on the server until the guest session expires, and "Try as guest" ' +
          'in this browser brings them back. On a shared computer, delete them so the next person ' +
          "can't see them.",
        'Log out of the guest session',
        {
          confirmButtonText: 'Keep my studies',
          cancelButtonText: 'Delete my studies',
          distinguishCancelAndClose: true,
          type: 'info'
        }
      )
      choice = 'keep'
    } catch (action) {
      if (action !== 'cancel') return // closed: stay signed in
      choice = 'delete'
    }
    if (choice === 'delete' && !(await deleteAllStudies())) return
  }
  logout()
  router.push('/login')
}

async function deleteAllStudies() {
  try {
    const res = await listStudiesApi()
    if (res.code !== 200) return false
    for (const study of res.data) {
      const gone = await deleteStudyApi(study.id)
      if (gone.code !== 200) return false // request.js already showed why; stay signed in
    }
    return true
  } catch {
    return false
  }
}
