import request from '@/utils/request'

export const listStudiesApi = () => request({ url: '/api/studies', method: 'get' })
export const createStudyApi = (data) => request({ url: '/api/studies', method: 'post', data })
export const deleteStudyApi = (id) => request({ url: `/api/studies/${id}`, method: 'delete' })
export const listCasesApi = (studyId) =>
  request({ url: `/api/studies/${studyId}/cases`, method: 'get' })
export const createCaseApi = (studyId, data) =>
  request({ url: `/api/studies/${studyId}/cases`, method: 'post', data })
export const verifyCaseApi = (caseId) => request({ url: `/api/cases/${caseId}/verify`, method: 'post' })
