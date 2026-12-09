import type { Label, Photo } from '../types'

let n = 0

/** A finished photo; override any field. Capture time is seconds after 12:00:00. */
export function photo(fields: Partial<Photo> & { t?: number | null } = {}): Photo {
  n += 1
  const { t = n, ...rest } = fields
  const label: Label | null = rest.label ?? 'keep'
  return {
    id: `p${n}`,
    job_id: 'job',
    rel_path: `DSC${String(n).padStart(4, '0')}.ARW`,
    status: 'done',
    captured_at: t === null ? null : new Date(Date.UTC(2026, 4, 1, 12, 0, t)).toISOString(),
    metrics: null,
    series_id: null,
    best_in_series: false,
    auto_label: label,
    manual_label: null,
    label,
    reasons: ['ok'],
    error: null,
    ...rest,
  }
}
