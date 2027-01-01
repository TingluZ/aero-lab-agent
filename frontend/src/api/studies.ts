import type { AxiosRequestConfig } from 'axios'
import request from '@/utils/request'
import type {
  ApiResponse,
  Case,
  Convergence,
  FieldPayload,
  Job,
  Message,
  Study,
  VerifyOptions
} from '@/types/api'

// The axios interceptor unwraps the HTTP response, so each call resolves to the JSON envelope.
// `quiet`: the caller handles failure itself, so request.js shows no error toast.
type Config = AxiosRequestConfig & { quiet?: boolean }
const call = <T>(config: Config) => request(config) as unknown as Promise<ApiResponse<T>>

export const listStudiesApi = (quiet = false) =>
  call<Study[]>({ url: '/api/studies', method: 'get', quiet })
export const createStudyApi = (data: { name: string; description?: string }) =>
  call<Study>({ url: '/api/studies', method: 'post', data })
export const deleteStudyApi = (id: number) =>
  call<null>({ url: `/api/studies/${id}`, method: 'delete' })
// `quiet` for background polling and retries: a dropped request shouldn't toast every few seconds
export const listCasesApi = (studyId: number, quiet = false) =>
  call<Case[]>({ url: `/api/studies/${studyId}/cases`, method: 'get', quiet })
// A new airfoil takes about 20 s on a warm server and can pass two minutes on a fresh one, so
// this waits as long as the server does (Cloud Run --timeout 300), like chatApi below.
export const createCaseApi = (
  studyId: number,
  data: { airfoil: string; aoa_deg: number; u_inf: number }
) => call<Case>({ url: `/api/studies/${studyId}/cases`, method: 'post', data, timeout: 300000 })
export const verifyCaseApi = (caseId: number, options?: VerifyOptions) =>
  call<Job>({ url: `/api/cases/${caseId}/verify`, method: 'post', data: options })
export const listMessagesApi = (studyId: number, quiet = false) =>
  call<Message[]>({ url: `/api/studies/${studyId}/messages`, method: 'get', quiet })
// The agent may call the LLM several times and the surrogate on new airfoils; a first answer on a
// fresh server can pass two minutes. Wait as long as the server does (Cloud Run --timeout 300).
export const chatApi = (studyId: number, message: string) =>
  call<Message>({
    url: `/api/studies/${studyId}/chat`,
    method: 'post',
    data: { message },
    timeout: 300000
  })
// Fire and forget: gets the server's surrogate ready for the starter prompts (POST /api/warm).
// It can take a minute on a fresh server, and failing it only means a slower first answer.
export const warmApi = () =>
  call<{ state: string; prepared: number }>({
    url: '/api/warm',
    method: 'post',
    timeout: 300000,
    quiet: true
  }).catch(() => null)
// 404 (no field for this case, e.g. a thin-airfoil prediction) is a normal answer here, so the
// global error toast is skipped and the caller gets null.
export const getFieldApi = (caseId: number, source = 'gnn') =>
  call<FieldPayload>({
    url: `/api/cases/${caseId}/field`,
    method: 'get',
    params: { source },
    quiet: true
  }).catch(() => null)
// The newest OpenFOAM run of a case with its residual and Cl/Cd histories; null when none.
export const getConvergenceApi = (caseId: number) =>
  call<Convergence>({ url: `/api/cases/${caseId}/convergence`, method: 'get', quiet: true }).catch(
    () => null
  )
