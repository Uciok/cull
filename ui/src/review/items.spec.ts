import { describe, expect, it } from 'vitest'

import { photo } from './fixtures'
import {
  applyFilter,
  coverFrame,
  groupItems,
  nextIndexAfterChange,
  reasonCategory,
  type Filter,
} from './items'

const ALL: Filter = { label: 'all', category: 'all', changedOnly: false }
const ids = (items: { frames: { id: string }[] }[]) => items.map((i) => i.frames.map((f) => f.id))

describe('groupItems', () => {
  it('groups a burst into one item, best first', () => {
    const a = photo({ t: 1, series_id: 1, label: 'maybe' })
    const b = photo({ t: 2, series_id: 1, best_in_series: true })
    const c = photo({ t: 3, series_id: 1, label: 'maybe' })
    const single = photo({ t: 5 })
    expect(ids(groupItems([single, c, a, b]))).toEqual([[b.id, a.id, c.id], [single.id]])
  })

  it('orders photos without capture time last and never groups them', () => {
    const late = photo({ t: null, rel_path: 'B.ARW' })
    const early = photo({ t: null, rel_path: 'A.ARW' })
    const timed = photo({ t: 9 })
    expect(ids(groupItems([late, timed, early]))).toEqual([[timed.id], [early.id], [late.id]])
  })
})

describe('reasonCategory', () => {
  it.each([
    ['sharpness 9.1 < 10.0', 'sharpness'],
    ['highlights 7.0% > 5.0%', 'exposure'],
    ['shadows 41.2% > 30.0%', 'exposure'],
    ['eyes closed 1/3', 'eyes'],
    ['series: best is DSC1', 'series'],
    ['error: unreadable', 'error'],
    ['manual: keep', 'manual'],
    ['ok', 'ok'],
  ])('%s -> %s', (reason, category) => {
    expect(reasonCategory(reason)).toBe(category)
  })
})

describe('applyFilter', () => {
  const keeper = photo({ series_id: 7, best_in_series: true })
  const dup = photo({ series_id: 7, label: 'maybe', reasons: ['series: best is X'] })
  const rejected = photo({ label: 'reject', reasons: ['sharpness 2.0 < 10.0'] })
  const items = groupItems([keeper, dup, rejected])

  it('label filter keeps bursts with a matching frame and only matching frames', () => {
    expect(ids(applyFilter(items, { ...ALL, label: 'maybe' }))).toEqual([[dup.id]])
    expect(ids(applyFilter(items, { ...ALL, label: 'keep' }))).toEqual([[keeper.id]])
  })

  it('category filter matches any reason of a frame', () => {
    expect(ids(applyFilter(items, { ...ALL, category: 'sharpness' }))).toEqual([[rejected.id]])
  })

  it('changedOnly keeps frames with a manual label', () => {
    const mine = photo({ manual_label: 'reject', label: 'reject' })
    expect(ids(applyFilter(groupItems([mine, rejected]), { ...ALL, changedOnly: true }))).toEqual([
      [mine.id],
    ])
  })
})

describe('coverFrame', () => {
  it('is the keeper, else the first frame', () => {
    const a = photo({ series_id: 3, label: 'maybe', best_in_series: true })
    const b = photo({ series_id: 3, label: 'keep' })
    expect(coverFrame(groupItems([a, b])[0]!).id).toBe(b.id)
    const c = photo({ series_id: 4, label: 'maybe', best_in_series: true })
    const d = photo({ series_id: 4, label: 'reject' })
    expect(coverFrame(groupItems([c, d])[0]!).id).toBe(c.id)
  })
})

describe('nextIndexAfterChange', () => {
  it('moves to the item that followed one that left the filtered list', () => {
    const [a, b, c] = [photo(), photo(), photo()]
    const before = applyFilter(groupItems([a, b, c]), { ...ALL, label: 'keep' })
    const bAfter = { ...b, label: 'maybe' as const, manual_label: 'maybe' as const }
    const after = applyFilter(groupItems([a, bAfter, c]), { ...ALL, label: 'keep' })
    expect(nextIndexAfterChange(before, after, 1)).toBe(1) // c, not back to 0
  })

  it('stays on an item that is still listed', () => {
    const [a, b] = [photo(), photo()]
    const items = groupItems([a, b])
    expect(nextIndexAfterChange(items, items, 1)).toBe(1)
  })

  it('falls back to the last item when nothing follows', () => {
    const [a, b] = [photo(), photo()]
    const before = groupItems([a, b])
    const after = groupItems([a])
    expect(nextIndexAfterChange(before, after, 1)).toBe(0)
    expect(nextIndexAfterChange(before, [], 0)).toBe(0)
  })
})
