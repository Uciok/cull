// Thin typed client. In the browser everything goes through /api (nginx in compose, the Vite
// proxy in development), so the UI and the API share one origin and need no CORS.
import type {
  Description,
  DescriptionEdit,
  ExportResult,
  FolderList,
  Job,
  JobDetail,
  OverrideChange,
  Photo,
  VisionStatus,
} from './types'

export const BASE = '/api'
export const PAGE_SIZE = 500 // the API's maximum page

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly detail: string,
  ) {
    super(`${status}: ${detail}`)
    this.name = 'ApiError'
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, init)
  if (!res.ok) {
    let detail = res.statusText
    try {
      const body = (await res.json()) as { detail?: unknown }
      if (typeof body.detail === 'string') detail = body.detail
      else if (body.detail !== undefined) detail = JSON.stringify(body.detail)
    } catch {
      // not JSON: keep the status text
    }
    throw new ApiError(res.status, detail)
  }
  return (await res.json()) as T
}

function post<T>(path: string, body?: unknown): Promise<T> {
  return request<T>(path, {
    method: 'POST',
    headers: body === undefined ? undefined : { 'content-type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
}

export const listFolders = (path: string) =>
  request<FolderList>(`/folders?path=${encodeURIComponent(path)}`)

export const resolveFolder = (hostPath: string) =>
  request<{ path: string }>(`/folders/resolve?host_path=${encodeURIComponent(hostPath)}`)

export const listJobs = () => request<Job[]>('/jobs')
export const getJob = (id: string) => request<JobDetail>(`/jobs/${id}`)
export const createJob = (path: string) => post<{ id: string }>('/jobs', { path })
export const exportJob = (id: string) => post<ExportResult>(`/jobs/${id}/export`)
export const applyOverrides = (changes: OverrideChange[]) =>
  post<Photo[]>('/overrides', { changes })

export const getVision = () => request<VisionStatus>('/vision')
export const listDescriptions = (jobId: string) =>
  request<Description[]>(`/jobs/${jobId}/descriptions`)
export const describePhoto = (id: string) => post<Description>(`/photos/${id}/description`)
export const describeKeeps = (jobId: string) =>
  post<{ queued: number }>(`/jobs/${jobId}/descriptions`)
export const stopDescriptions = (jobId: string) =>
  request<{ stopped: number }>(`/jobs/${jobId}/descriptions`, { method: 'DELETE' })
export const saveDescription = (id: string, edit: DescriptionEdit) =>
  request<Description>(`/photos/${id}/description`, {
    method: 'PATCH',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify(edit),
  })

/** Every photo of a job in capture order, fetched page by page. */
export async function loadAllPhotos(jobId: string): Promise<Photo[]> {
  const all: Photo[] = []
  for (let offset = 0; ; offset += PAGE_SIZE) {
    const page = await request<Photo[]>(
      `/photos?job_id=${jobId}&order=captured&limit=${PAGE_SIZE}&offset=${offset}`,
    )
    all.push(...page)
    if (page.length < PAGE_SIZE) return all
  }
}

export const thumbUrl = (id: string) => `${BASE}/photos/${id}/thumbnail`
export const previewUrl = (id: string) => `${BASE}/photos/${id}/preview`
