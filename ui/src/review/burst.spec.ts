import { describe, expect, it } from 'vitest'

import { decide } from './burst'
import { photo } from './fixtures'
import { groupItems } from './items'

describe('decide (burst rule)', () => {
  const best = photo({ series_id: 1, best_in_series: true, label: 'keep' })
  const other = photo({ series_id: 1, label: 'maybe' })
  const alsoKept = photo({ series_id: 1, label: 'keep', manual_label: 'keep' })
  const rejected = photo({ series_id: 1, label: 'reject' })
  const item = groupItems([best, other, alsoKept, rejected])[0]!

  it('6 keeps the frame and demotes the other keepers of the burst to maybe', () => {
    expect(decide(item, other, 'keep', { additive: false })).toEqual([
      { photo_id: other.id, label: 'keep' },
      { photo_id: best.id, label: 'maybe' },
      { photo_id: alsoKept.id, label: 'maybe' },
    ])
  })

  it('shift+6 keeps the frame without touching the others', () => {
    expect(decide(item, other, 'keep', { additive: true })).toEqual([
      { photo_id: other.id, label: 'keep' },
    ])
  })

  it('7, 8 and 0 change only the current frame', () => {
    expect(decide(item, best, 'reject', { additive: false })).toEqual([
      { photo_id: best.id, label: 'reject' },
    ])
    expect(decide(item, alsoKept, null, { additive: false })).toEqual([
      { photo_id: alsoKept.id, label: null },
    ])
  })

  it('6 on a single photo emits one change', () => {
    const single = photo({ label: 'maybe' })
    expect(decide(groupItems([single])[0]!, single, 'keep', { additive: false })).toEqual([
      { photo_id: single.id, label: 'keep' },
    ])
  })
})
