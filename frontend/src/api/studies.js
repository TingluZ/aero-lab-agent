import request from '@/utils/request'

export const listStudiesApi = () => request({ url: '/api/studies', method: 'get' })
export const createStudyApi = (data) => request({ url: '/api/studies', method: 'post', data })
export const deleteStudyApi = (id) => request({ url: `/api/studies/${id}`, method: 'delete' })
export const listCasesApi = (studyId) =>
  request({ url: `/api/studies/${studyId}/cases`, method: 'get' })
export const createCaseApi = (studyId, data) =>
  request({ url: `/api/studies/${studyId}/cases`, method: 'post', data })
export const verifyCaseApi = (caseId) =>
  request({ url: `/api/cases/${caseId}/verify`, method: 'post' })
export const listMessagesApi = (studyId) =>
  request({ url: `/api/studies/${studyId}/messages`, method: 'get' })
// The agent may call the LLM several times; allow longer than the default 30 s.
export const chatApi = (studyId, message) =>
  request({
    url: `/api/studies/${studyId}/chat`,
    method: 'post',
    data: { message },
    timeout: 120000
  })
