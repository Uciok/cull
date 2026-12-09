// Review state for one job: photos, filtered items, cursor, and decisions saved in order.
import { computed, ref, type Ref } from 'vue'

import * as api from '../api'
import type { ExportResult, OverrideChange, Photo } from '../types'
import { decide } from './burst'
import { applyFilter, groupItems, nextIndexAfterChange, type Filter, type Item } from './items'
import type { Action } from './keys'

export interface ReviewClient {
  loadAllPhotos(jobId: string): Promise<Photo[]>
  applyOverrides(changes: OverrideChange[]): Promise<Photo[]>
  exportJob(jobId: string): Promise<ExportResult>
}

export type Mode = 'loupe' | 'grid'

const errorText = (e: unknown) => (e instanceof Error ? e.message : String(e))

export function useReview(jobId: string, client: ReviewClient = api) {
  const photos: Ref<Photo[]> = ref([])
  const filter = ref<Filter>({ label: 'all', category: 'all', changedOnly: false })
  const index = ref(0)
  const frameIndex = ref(0)
  const mode = ref<Mode>('loupe')
  const error = ref<string | null>(null)
  const pending = ref(0)

  const items = computed<Item[]>(() => applyFilter(groupItems(photos.value), filter.value))
  const item = computed<Item | undefined>(() => items.value[index.value])
  const frame = computed<Photo | undefined>(() => item.value?.frames[frameIndex.value])

  // Each optimistic edit bumps a photo's version. A late server answer or a rollback only
  // touches photos nobody has edited since, so out-of-order results never undo newer choices.
  const versions = new Map<string, number>()
  // What the server last confirmed for each photo: the only safe state to roll back to.
  const confirmed = new Map<string, Photo>()
  let queue: Promise<unknown> = Promise.resolve()

  const remember = (list: Photo[]) => {
    for (const p of list) confirmed.set(p.id, p)
  }

  async function load(): Promise<void> {
    photos.value = await client.loadAllPhotos(jobId)
    remember(photos.value)
    index.value = 0
    frameIndex.value = 0
  }

  function replace(updated: Photo[], expected?: Map<string, number>): void {
    const byId = new Map(updated.map((p) => [p.id, p]))
    photos.value = photos.value.map((p) => {
      const next = byId.get(p.id)
      if (next === undefined) return p
      if (expected !== undefined && versions.get(p.id) !== expected.get(p.id)) return p
      return next
    })
  }

  function save(changes: OverrideChange[]): void {
    const touched = photos.value.filter((p) => changes.some((c) => c.photo_id === p.id))
    const optimistic = touched.map((p) => {
      const label = changes.find((c) => c.photo_id === p.id)!.label
      return { ...p, manual_label: label, label: label ?? p.auto_label }
    })
    const mine = new Map<string, number>()
    for (const p of touched) {
      const v = (versions.get(p.id) ?? 0) + 1
      versions.set(p.id, v)
      mine.set(p.id, v)
    }
    replace(optimistic)

    pending.value += 1
    queue = queue
      .then(async () => {
        const saved = await client.applyOverrides(changes)
        remember(saved)
        replace(saved, mine)
      })
      .catch((e: unknown) => {
        replace(
          touched.map((p) => confirmed.get(p.id) ?? p),
          mine,
        )
        error.value = `Nie zapisano decyzji: ${errorText(e)}`
      })
      .finally(() => {
        pending.value -= 1
      })
  }

  function decideCurrent(action: Extract<Action, { type: 'label' }>): void {
    const current = item.value
    const target = frame.value
    if (current === undefined || target === undefined) return
    const beforeItems = items.value
    const at = index.value
    // The burst rule looks at the whole burst, including frames the filter hides.
    const burst =
      target.series_id === null
        ? current
        : { key: current.key, frames: photos.value.filter((p) => p.series_id === target.series_id) }
    save(decide(burst, target, action.label, { additive: action.additive }))

    const after = items.value
    const stillThere = after.findIndex((i) => i.key === current.key)
    if (mode.value === 'loupe' && action.label !== null) {
      // 6/7/8 move on; 0 (clear) stays on the photo
      index.value =
        stillThere >= 0
          ? Math.min(stillThere + 1, after.length - 1)
          : nextIndexAfterChange(beforeItems, after, at)
      frameIndex.value = 0
    } else {
      index.value = stillThere >= 0 ? stillThere : nextIndexAfterChange(beforeItems, after, at)
      const frames = items.value[index.value]?.frames.length ?? 1
      frameIndex.value = Math.min(frameIndex.value, frames - 1)
    }
    index.value = Math.max(0, index.value)
  }

  function apply(action: Action): void {
    switch (action.type) {
      case 'label':
        decideCurrent(action)
        return
      case 'item':
        index.value = Math.min(Math.max(index.value + action.delta, 0), items.value.length - 1)
        index.value = Math.max(0, index.value)
        frameIndex.value = 0
        return
      case 'frame': {
        const frames = item.value?.frames.length ?? 1
        frameIndex.value = Math.min(Math.max(frameIndex.value + action.delta, 0), frames - 1)
        return
      }
      case 'mode':
        mode.value = action.mode === 'toggle' ? (mode.value === 'loupe' ? 'grid' : 'loupe') : action.mode
    }
  }

  function setFilter(next: Filter): void {
    filter.value = next
    index.value = 0
    frameIndex.value = 0
  }

  /** Export only after every queued decision is saved: sidecars are never rewritten. */
  async function exportNow(): Promise<ExportResult> {
    await queue
    return client.exportJob(jobId)
  }

  return {
    photos,
    items,
    item,
    frame,
    filter,
    index,
    frameIndex,
    mode,
    error,
    pending,
    load,
    apply,
    setFilter,
    exportNow,
    /** Resolves once every queued decision has been saved or rolled back. */
    settled: () => queue,
  }
}
