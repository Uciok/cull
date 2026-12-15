// Mirrors of the API schemas (src/cull/api/schemas.py).

export type Label = 'keep' | 'maybe' | 'reject'

export interface Metrics {
  sharpness: number
  highlights: number
  shadows: number
  faces: number
  eyes_closed: number
  face_sharpness: number | null
}

export interface Photo {
  id: string
  job_id: string
  rel_path: string
  status: 'pending' | 'done' | 'error'
  captured_at: string | null
  metrics: Metrics | null
  series_id: number | null
  best_in_series: boolean
  auto_label: Label | null
  manual_label: Label | null
  label: Label | null // manual if set, else automatic
  reasons: string[]
  error: string | null
}

export type JobStatus = 'queued' | 'scanning' | 'analyzing' | 'finalizing' | 'done' | 'failed'

export interface Job {
  id: string
  path: string
  status: JobStatus
  total: number
  done: number
  error: string | null
  created_at: string
  finished_at: string | null
}

export interface JobDetail extends Job {
  counts: Record<Label, number>
}

export interface Folder {
  name: string
  path: string
  photos: number
  complete: boolean // false: counting stopped early, `photos` is a lower bound
  analysable?: boolean // false for a whole top folder (the home folder)
}

export interface FolderList {
  path: string
  folders: Folder[]
  analysable?: boolean
}

export interface OverrideChange {
  photo_id: string
  label: Label | null
}

export interface ExportResult {
  written: number
  skipped_exists: number
  skipped_error: number
  failed: number
  files: {
    written: string[]
    skipped_exists: string[]
    skipped_error: string[]
    failed: { path: string; error: string }[]
  }
}

export interface VisionStatus {
  available: boolean
  model: string | null
  reason: string | null
}

export interface Description {
  photo_id: string
  status: 'pending' | 'done' | 'error'
  make: string | null
  model: string | null
  confidence: 'low' | 'medium' | 'high' | null // null: no car in the photo
  caption: string | null
  edited: boolean
  vision_model: string | null
  error: string | null
}

export interface DescriptionEdit {
  make: string | null
  model: string | null
  caption: string
}
