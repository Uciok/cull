import { describe, expect, it, vi } from 'vitest'
import { nextTick } from 'vue'

import type { OverrideChange, Photo } from '../types'
import { photo } from './fixtures'
import { useReview, type ReviewClient } from './useReview'

interface Deferred {
  changes: OverrideChange[]
  resolve: (p: Photo[]) => void
  reject: (e: Error) => void
}

function fakeClient(photos: Photo[]) {
  const calls: Deferred[] = []
  const client: ReviewClient = {
    loadAllPhotos: vi.fn<ReviewClient['loadAllPhotos']>(async () => photos.map((p) => ({ ...p }))),
    applyOverrides: vi.fn<ReviewClient['applyOverrides']>(
      (changes: OverrideChange[]) =>
        new Promise<Photo[]>((resolve, reject) => calls.push({ changes, resolve, reject })),
    ),
    exportJob: vi.fn<ReviewClient['exportJob']>(),
  }
  return { client, calls }
}

const flush = async () => {
  for (let i = 0; i < 5; i++) await nextTick()
  await new Promise((r) => setTimeout(r, 0))
}

const serverEcho = (c: Deferred, all: Photo[]) =>
  c.changes.map((ch) => {
    const p = all.find((x) => x.id === ch.photo_id)!
    return { ...p, manual_label: ch.label, label: ch.label ?? p.auto_label }
  })

describe('useReview', () => {
  it('sends fast decisions one at a time, in order', async () => {
    const all = [photo(), photo(), photo()]
    const { client, calls } = fakeClient(all)
    const r = useReview('job', client)
    await r.load()

    r.apply({ type: 'label', label: 'keep', additive: false })
    r.apply({ type: 'label', label: 'maybe', additive: false })
    r.apply({ type: 'label', label: 'reject', additive: false })
    await flush()

    expect(calls).toHaveLength(1) // the second waits for the first
    expect(r.photos.value.map((p) => p.label)).toEqual(['keep', 'maybe', 'reject']) // optimistic
    calls[0]!.resolve(serverEcho(calls[0]!, all))
    await flush()
    expect(calls).toHaveLength(2)
    calls[1]!.resolve(serverEcho(calls[1]!, all))
    await flush()
    calls[2]!.resolve(serverEcho(calls[2]!, all))
    await flush()

    expect(calls.map((c) => c.changes)).toEqual([
      [{ photo_id: all[0]!.id, label: 'keep' }],
      [{ photo_id: all[1]!.id, label: 'maybe' }],
      [{ photo_id: all[2]!.id, label: 'reject' }],
    ])
    expect(r.pending.value).toBe(0)
    expect(r.error.value).toBeNull()
  })

  it('a failed save rolls back only its own change and shows an error', async () => {
    const all = [photo({ label: 'maybe' }), photo({ label: 'maybe' })]
    const { client, calls } = fakeClient(all)
    const r = useReview('job', client)
    await r.load()

    r.apply({ type: 'label', label: 'keep', additive: false }) // photo 0, will fail
    r.apply({ type: 'label', label: 'reject', additive: false }) // photo 1, succeeds
    await flush()
    calls[0]!.reject(new Error('network down'))
    await flush()
    calls[1]!.resolve(serverEcho(calls[1]!, all))
    await flush()

    expect(r.photos.value.map((p) => p.label)).toEqual(['maybe', 'reject'])
    expect(r.error.value).toContain('network down')
  })

  it('a label advances to the next item in loupe and wraps nothing past the end', async () => {
    const { client } = fakeClient([photo(), photo()])
    const r = useReview('job', client)
    await r.load()
    expect(r.index.value).toBe(0)
    r.apply({ type: 'label', label: 'keep', additive: false })
    expect(r.index.value).toBe(1)
    r.apply({ type: 'label', label: 'keep', additive: false })
    expect(r.index.value).toBe(1)
  })

  it('0 clears my decision and stays on the same photo', async () => {
    const { client } = fakeClient([photo(), photo()])
    const r = useReview('job', client)
    await r.load()
    r.apply({ type: 'label', label: null, additive: false })
    expect(r.index.value).toBe(0)
  })

  it('keep on a burst frame demotes the other keeper in the same save', async () => {
    const best = photo({ series_id: 1, best_in_series: true, label: 'keep' })
    const other = photo({ series_id: 1, label: 'maybe' })
    const { client, calls } = fakeClient([best, other])
    const r = useReview('job', client)
    await r.load()
    r.apply({ type: 'frame', delta: 1 })
    r.apply({ type: 'label', label: 'keep', additive: false })
    await flush()
    expect(calls[0]!.changes).toEqual([
      { photo_id: other.id, label: 'keep' },
      { photo_id: best.id, label: 'maybe' },
    ])
  })
})
