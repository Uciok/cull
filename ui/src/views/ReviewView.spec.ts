import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { photo } from '../review/fixtures'
import type { OverrideChange, Photo } from '../types'

const best = photo({ series_id: 1, best_in_series: true, label: 'keep' })
const second = photo({ series_id: 1, label: 'maybe' })
const third = photo({ series_id: 1, label: 'maybe' })
const single = photo({ label: 'reject', reasons: ['sharpness 2.0 < 10.0'] })

const applyOverrides = vi.fn<(c: OverrideChange[]) => Promise<Photo[]>>(async () => [])

vi.mock('../api', () => ({
  loadAllPhotos: vi.fn<() => Promise<Photo[]>>(async () => [best, second, third, single].map((p) => ({ ...p }))),
  applyOverrides: (c: OverrideChange[]) => applyOverrides(c),
  exportJob: vi.fn<() => Promise<unknown>>(),
  getJob: vi.fn<() => Promise<unknown>>(async () => ({
    id: 'job', path: 'Wesele', status: 'done', total: 4, done: 4, error: null,
    created_at: '', finished_at: null, counts: { keep: 1, maybe: 2, reject: 1 },
  })),  // prettier-ignore
  getVision: vi.fn<() => Promise<unknown>>(async () => ({ available: true, model: 'eye:4b', reason: null })),
  listDescriptions: vi.fn<() => Promise<unknown>>(async () => [
    {
      photo_id: best.id, status: 'done', make: 'Porsche', model: '911', confidence: 'high',
      caption: 'Opis pierwszego', edited: false, vision_model: 'eye:4b', error: null,
    },
  ]),  // prettier-ignore
  thumbUrl: (id: string) => `/thumb/${id}`,
  previewUrl: (id: string) => `/preview/${id}`,
}))

const press = async (code: string, key: string, shiftKey = false) => {
  window.dispatchEvent(new KeyboardEvent('keydown', { code, key, shiftKey }))
  await flushPromises()
}

afterEach(() => applyOverrides.mockClear())

describe('ReviewView', () => {
  it('reviews a burst as one item and saves the burst rule in one call', async () => {
    const { default: ReviewView } = await import('./ReviewView.vue')
    const wrapper = mount(ReviewView, { props: { id: 'job' }, attachTo: document.body })
    await flushPromises()

    expect(wrapper.text()).toContain('1 / 2')

    await press('', 'ArrowDown') // second frame of the burst
    await press('Digit6', '6')

    expect(applyOverrides).toHaveBeenCalledWith([
      { photo_id: second.id, label: 'keep' },
      { photo_id: best.id, label: 'maybe' },
    ])
    expect(wrapper.text()).toContain('2 / 2')

    await press('KeyG', 'g')
    expect(wrapper.find('[data-test="grid"]').exists()).toBe(true)
    expect(wrapper.text()).toContain('×3')
    wrapper.unmount()
  })

  it('shows the description of the photo on screen and ignores digits typed into it', async () => {
    const { default: ReviewView } = await import('./ReviewView.vue')
    const wrapper = mount(ReviewView, { props: { id: 'job' }, attachTo: document.body })
    await flushPromises()
    expect(wrapper.text()).toContain('Opis pierwszego')

    await wrapper.findAll('button').find((b) => b.text() === 'Edytuj')!.trigger('click')
    await flushPromises()
    const field = wrapper.find('textarea').element
    expect(document.activeElement).toBe(field) // typing at once must land in the text
    field.dispatchEvent(
      new KeyboardEvent('keydown', { code: 'Digit8', key: '8', bubbles: true }),
    )
    await flushPromises()
    expect(applyOverrides).not.toHaveBeenCalled()

    await press('', 'ArrowDown')
    expect(wrapper.text()).not.toContain('Opis pierwszego')
    expect(wrapper.find('textarea').exists()).toBe(false)
    wrapper.unmount()
  })
})
