// Review items: a burst (photos sharing a series_id) is one item, anything else is a single.
import type { Label, Photo } from '../types'

export interface Item {
  key: string
  frames: Photo[]
}

export type Category = 'sharpness' | 'exposure' | 'eyes' | 'series' | 'error' | 'manual' | 'ok'

export interface Filter {
  label: Label | 'all'
  category: Category | 'all'
  changedOnly: boolean
}

const time = (p: Photo) => (p.captured_at === null ? Infinity : Date.parse(p.captured_at))

function byTimeThenPath(a: Photo, b: Photo): number {
  const ta = time(a)
  const tb = time(b)
  if (ta !== tb) return ta < tb ? -1 : 1
  return a.rel_path < b.rel_path ? -1 : a.rel_path > b.rel_path ? 1 : 0
}

/** Bursts become one item (automatic best frame first); items follow capture time, untimed last. */
export function groupItems(photos: Photo[]): Item[] {
  const bursts = new Map<number, Photo[]>()
  const items: Item[] = []
  for (const p of photos) {
    if (p.series_id === null) {
      items.push({ key: p.id, frames: [p] })
    } else {
      const frames = bursts.get(p.series_id) ?? []
      frames.push(p)
      bursts.set(p.series_id, frames)
    }
  }
  for (const [id, frames] of bursts) {
    frames.sort(byTimeThenPath)
    items.push({ key: `series-${id}`, frames })
  }
  const first = (item: Item) => [...item.frames].sort(byTimeThenPath)[0]!
  items.sort((a, b) => byTimeThenPath(first(a), first(b)))
  for (const item of items) {
    // automatic best frame first; the rest keep time order
    item.frames.sort((a, b) => Number(b.best_in_series) - Number(a.best_in_series))
  }
  return items
}

export function reasonCategory(reason: string): Category {
  if (reason.startsWith('sharpness')) return 'sharpness'
  if (reason.startsWith('highlights') || reason.startsWith('shadows')) return 'exposure'
  if (reason.startsWith('eyes closed')) return 'eyes'
  if (reason.startsWith('series:')) return 'series'
  if (reason.startsWith('error:')) return 'error'
  if (reason.startsWith('manual:')) return 'manual'
  return 'ok'
}

function matches(p: Photo, f: Filter): boolean {
  if (f.label !== 'all' && p.label !== f.label) return false
  if (f.category !== 'all' && !p.reasons.some((r) => reasonCategory(r) === f.category)) return false
  if (f.changedOnly && p.manual_label === null) return false
  return true
}

/** Filters apply to frames; a burst stays when at least one frame matches. */
export function applyFilter(items: Item[], f: Filter): Item[] {
  return items
    .map((item) => ({ key: item.key, frames: item.frames.filter((p) => matches(p, f)) }))
    .filter((item) => item.frames.length > 0)
}

/** The burst's current keeper if it has one, else its first frame. */
export function coverFrame(item: Item): Photo {
  return item.frames.find((p) => p.label === 'keep') ?? item.frames[0]!
}

/**
 * Where the cursor goes after a change re-filtered the list: stay on the same item if it is
 * still listed, else on the first later item that is, else on the last item.
 */
export function nextIndexAfterChange(before: Item[], after: Item[], index: number): number {
  const position = new Map(after.map((item, i) => [item.key, i]))
  for (let i = index; i < before.length; i++) {
    const found = position.get(before[i]!.key)
    if (found !== undefined) return found
  }
  return Math.max(0, after.length - 1)
}
