// Shapes returned by the backend (backend/app/schemas). Every number the UI shows comes from one
// of these, never from the LLM's text.

export interface ApiResponse<T> {
  code: number
  message: string
  data: T
}

export interface Study {
  id: number
  name: string
  description: string | null
  create_time: string
}

export interface Result {
  source: string // 'thin-airfoil' | 'gnn' | 'openfoam' ...
  cl: number
  cd: number
  l_over_d: number | null
  meta: Record<string, unknown>
  create_time: string
}

// What the worker reports about a running (or finished) OpenFOAM run. Case lists carry this
// summary; GET /api/cases/{id}/convergence adds the histories.
export interface JobProgress {
  stage?: string // meshing | checkMesh | potentialFoam | decomposePar | simpleFoam | ... | done | failed
  iteration?: number
  end?: number | null // current segment's last iteration
  cap?: number // iteration cap
  elapsed_s?: number
  cl_drift?: number | null // the stopping rule: change in windowed mean Cl
  cd_drift?: number | null
  max_cl_drift?: number
  max_cd_drift?: number
  average_window?: number
}

export interface Job {
  id: number
  kind: string
  status: string // queued | running | done | failed
  error: string | null
  attempts: number
  max_iterations?: number | null // null: the server's default cap
  can_continue?: boolean // stopped before it settled, and its solver state is still there
  progress?: JobProgress | null
  update_time?: string
}

// Options for a solver run: a new one with its own cap, or more iterations of the last one.
export type VerifyOptions = { max_iterations: number } | { continue_by: number }

export interface Convergence {
  job_id: number
  status: string
  error: string | null
  progress: JobProgress & {
    residuals?: { it: number[] } & Record<string, (number | null)[]>
    forces?: { it: number[]; cl: number[]; cd: number[] }
  }
}

export type TrustVerdict = 'trusted' | 'doubtful' | 'out_of_envelope'

export interface TrustReason {
  check: string // 'envelope' | 'geometry_family' | 'novelty' | 'ensemble'
  passed: boolean
  value?: number | null
  threshold?: number | null
  detail?: string
}

// Phase 1 cases carry only in_envelope + reasons (strings). The Phase 2 trust gate adds a
// verdict, a score and structured reasons; the UI reads both.
export interface Trust {
  in_envelope?: boolean
  verdict?: TrustVerdict
  score?: number | null
  reasons?: (TrustReason | string)[]
  // drag has its own flag, apart from the (lift) verdict: no source validates it yet
  drag?: { validated: boolean; detail?: string }
}

export interface Case {
  id: number
  study_id: number
  airfoil: string
  aoa_deg: number
  u_inf: number
  status: string
  trust: Trust
  results: Result[]
  jobs: Job[]
}

export interface ToolStep {
  tool: string
  args: Record<string, unknown>
  ok: boolean | null
  error?: string
}

export interface ReportRow {
  case_id: number
  airfoil: string
  aoa_deg: number
  u_inf: number
  reynolds: number
  cl: number
  cd: number
  l_over_d: number | null
  source: string
  in_envelope: boolean
  drag_validated?: boolean
  drag_note?: string | null
}

export interface Message {
  id: number | string
  role: 'user' | 'assistant'
  kind: string // 'text' | 'answer' | 'question' | 'error'
  content: string
  case_ids?: number[]
  model?: string | null
  meta?: {
    latency_s?: number
    grounding?: string
    tool_calls?: number
    steps?: ToolStep[]
    error?: string
  }
  report?: { rows: ReportRow[] } | null
  create_time?: string // ISO time the server stored it (UTC); absent on a message not sent yet
  pending?: boolean
}

// GET /api/cases/{id}/field: the surrogate's flow field resampled on a regular grid.
export interface FieldPayload {
  source: string
  grid: { x0: number; x1: number; y0: number; y1: number; nx: number; ny: number }
  quantities: Record<string, string> // name -> base64 little-endian float32, ny*nx, row-major
  surface: { x: number[]; y: number[]; cp: number[]; side: ('upper' | 'lower')[] }
}
