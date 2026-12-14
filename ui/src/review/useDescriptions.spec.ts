import { flushPromises } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { Description, VisionStatus } from '../types'
import { photo } from './fixtures'
import { useDescriptions, waitingKeeps, type DescriptionClient } from './useDescriptions'

const desc = (photo_id: string, over: Partial<Description> = {}): Description => ({
  photo_id,
  status: 'done',
  make: 'Porsche',
  model: '911',
  confidence: 'high',
  caption: 'Porsche o zmierzchu.',
  edited: false,
  vision_model: 'eye:4b',
  error: null,
  ...over,
})
const pendingOf = (id: string) => desc(id, { status: 'pending', caption: null, make: null })

const on: VisionStatus = { available: true, model: 'eye:4b', reason: null }

function client(over: Partial<DescriptionClient> = {}) {
  const base = {
    getVision: vi.fn<DescriptionClient['getVision']>(async () => on),
    listDescriptions: vi.fn<DescriptionClient['listDescriptions']>(async () => []),
    describePhoto: vi.fn<DescriptionClient['describePhoto']>(async (id) => pendingOf(id)),
    describeKeeps: vi.fn<DescriptionClient['describeKeeps']>(async () => ({ queued: 0 })),
    stopDescriptions: vi.fn<DescriptionClient['stopDescriptions']>(async () => ({ stopped: 0 })),
    saveDescription: vi.fn<DescriptionClient['saveDescription']>(async (id, e) =>
      desc(id, { ...e, edited: true }),
    ),
  }
  return Object.assign(base, over)
}

beforeEach(() => {
  vi.useFakeTimers()
})
afterEach(() => {
  vi.useRealTimers()
})

describe('useDescriptions', () => {
  it('polls only while something is pending', async () => {
    const c = client()
    const d = useDescriptions('job', c)
    await d.load()
    await vi.advanceTimersByTimeAsync(10_000)
    expect(c.listDescriptions).toHaveBeenCalledTimes(1)

    await d.describe('a')
    expect(d.byId.value.get('a')?.status).toBe('pending')
    c.listDescriptions.mockResolvedValueOnce([pendingOf('a')]).mockResolvedValueOnce([desc('a')])
    await vi.advanceTimersByTimeAsync(4_000)
    expect(d.byId.value.get('a')?.caption).toBe('Porsche o zmierzchu.')

    await vi.advanceTimersByTimeAsync(20_000)
    expect(c.listDescriptions).toHaveBeenCalledTimes(3)
    d.dispose()
  })

  it('keeps polling after a failed poll', async () => {
    const c = client()
    const d = useDescriptions('job', c)
    await d.load()
    await d.describe('a')
    c.listDescriptions.mockRejectedValueOnce(new Error('503')).mockResolvedValueOnce([desc('a')])
    await vi.advanceTimersByTimeAsync(4_000)
    expect(d.byId.value.get('a')?.status).toBe('done')
    d.dispose()
  })

  it('ignores a poll that started before a newer action', async () => {
    let answer: (list: Description[]) => void = () => {}
    const c = client()
    const d = useDescriptions('job', c)
    await d.load()
    await d.describe('a')
    c.listDescriptions.mockImplementationOnce(() => new Promise((r) => (answer = r)))
    await vi.advanceTimersByTimeAsync(2_000)
    await d.save('a', { make: 'Fiat', model: null, caption: 'Mój tekst' })
    answer([pendingOf('a')])
    await flushPromises()
    expect(d.byId.value.get('a')?.caption).toBe('Mój tekst')
    d.dispose()
  })

  it('stops polling when the view goes away', async () => {
    const c = client()
    const d = useDescriptions('job', c)
    await d.load()
    await d.describe('a')
    d.dispose()
    await vi.advanceTimersByTimeAsync(10_000)
    expect(c.listDescriptions).toHaveBeenCalledTimes(1)
  })

  it('waits for saved decisions before describing the kept photos', async () => {
    const order: string[] = []
    const c = client({
      describeKeeps: vi.fn<DescriptionClient['describeKeeps']>(async () => {
        order.push('describe')
        return { queued: 1 }
      }),
    })
    const d = useDescriptions('job', c, async () => void order.push('saved'))
    await d.load()
    c.listDescriptions.mockResolvedValue([pendingOf('a')])
    await d.describeKeeps()
    expect(order).toEqual(['saved', 'describe'])
    expect(d.pendingCount.value).toBe(1)
    c.listDescriptions.mockResolvedValue([])
    await d.stop()
    expect(d.pendingCount.value).toBe(0)
    d.dispose()
  })

  it('reports failures and a broken status check without throwing', async () => {
    const c = client({
      getVision: vi.fn<DescriptionClient['getVision']>(async () => {
        throw new Error('500')
      }),
      describePhoto: vi.fn<DescriptionClient['describePhoto']>(async () => {
        throw new Error('409: Ollama is not running')
      }),
    })
    const d = useDescriptions('job', c)
    await d.load()
    expect(d.status.value.available).toBe(false)
    await d.describe('a')
    expect(d.error.value).toContain('Ollama is not running')
    expect(d.byId.value.has('a')).toBe(false)
    d.dispose()
  })

  it('notices by itself that the model is back, and stops asking then', async () => {
    const c = client()
    c.getVision.mockResolvedValueOnce({ ...on, available: false, reason: 'Ollama is not running' })
    const d = useDescriptions('job', c)
    await d.load()
    expect(d.status.value.available).toBe(false)
    await vi.advanceTimersByTimeAsync(15_000)
    expect(d.status.value.available).toBe(true)
    const asked = c.getVision.mock.calls.length
    await vi.advanceTimersByTimeAsync(120_000)
    expect(c.getVision).toHaveBeenCalledTimes(asked)
    d.dispose()
  })

  it('does not keep asking when descriptions are turned off', async () => {
    const c = client()
    c.getVision.mockResolvedValue({ available: false, model: null, reason: 'turned off' })
    const d = useDescriptions('job', c)
    await d.load()
    await vi.advanceTimersByTimeAsync(120_000)
    expect(c.getVision).toHaveBeenCalledTimes(1)
    d.dispose()
  })

  it('checks the model while photos wait, so a stopped one is noticed', async () => {
    const c = client()
    const d = useDescriptions('job', c)
    await d.load()
    c.listDescriptions.mockResolvedValue([pendingOf('a')])
    await d.describe('a')
    c.getVision.mockResolvedValue({ ...on, available: false, reason: 'not running' })
    await vi.advanceTimersByTimeAsync(16_000)
    expect(d.status.value.reason).toBe('not running')
    d.dispose()
  })

  it('keeps an unsaved text when another photo is shown, until it is saved', async () => {
    const d = useDescriptions('job', client())
    d.drafts.set('a', { make: '', model: '', caption: 'W połowie' })
    await d.describe('b')
    expect(d.drafts.get('a')?.caption).toBe('W połowie')
    await d.save('a', { make: null, model: null, caption: 'Gotowe' })
    expect(d.drafts.has('a')).toBe(false)
    d.dispose()
  })
})

describe('waitingKeeps', () => {
  it('counts kept photos without a finished or pending description', () => {
    const [a, b, c, e] = [1, 2, 3, 4].map(() => photo({ label: 'keep' })) as [
      ReturnType<typeof photo>, ReturnType<typeof photo>,
      ReturnType<typeof photo>, ReturnType<typeof photo>,
    ] // prettier-ignore
    const rejected = photo({ label: 'reject' })
    const broken = photo({ label: 'keep', status: 'error' })
    const byId = new Map([
      [b.id, desc(b.id)],
      [c.id, pendingOf(c.id)],
      [e.id, desc(e.id, { status: 'error', caption: null })],
    ])
    expect(waitingKeeps([a, b, c, e, rejected, broken], byId)).toBe(2)
  })
})
