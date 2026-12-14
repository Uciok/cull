import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'

import type { Description } from '../types'
import DescriptionPanel from './DescriptionPanel.vue'

const done: Description = {
  photo_id: 'a', status: 'done', make: 'Porsche', model: '911', confidence: 'medium',
  caption: 'Porsche o zmierzchu.', edited: false, vision_model: 'eye:4b', error: null,
} // prettier-ignore
const on = { available: true, model: 'eye:4b', reason: null }
const panel = (description: Description | undefined, status = on, draft?: object) =>
  mount(DescriptionPanel, { props: { description, status, draft: draft as never } })
const button = (w: ReturnType<typeof panel>, text: string) =>
  w.findAll('button').find((b) => b.text() === text)

describe('DescriptionPanel', () => {
  it('offers to describe, and says why when it cannot', async () => {
    const w = panel(undefined)
    await button(w, 'Opisz')!.trigger('click')
    expect(w.emitted('describe')).toHaveLength(1)

    const off = { available: false, model: 'eye:4b', reason: 'Ollama is not running' }
    const w2 = panel(undefined, off as never)
    expect(button(w2, 'Opisz')!.attributes('disabled')).toBeDefined()
    expect(w2.text()).toContain('Ollama is not running')
  })

  it('shows the car with the confidence, and the text', () => {
    const text = panel(done).text()
    expect(text).toContain('Porsche 911')
    expect(text).toContain('średnia pewność')
    expect(text).toContain('Porsche o zmierzchu.')
  })

  it('says it does not know the car instead of guessing', () => {
    expect(panel({ ...done, make: null, model: null, confidence: 'low' }).text()).toContain(
      'nie wiem',
    )
    expect(panel({ ...done, make: null, model: null, confidence: null }).text()).not.toContain(
      'Auto',
    )
  })

  it('shows progress, an error with a retry, and an old text after a failed retry', () => {
    expect(panel({ ...done, status: 'pending', caption: null }).text()).toContain('Opisuję')
    const failed = panel({ ...done, status: 'error', caption: null, error: 'odd format' })
    expect(failed.text()).toContain('odd format')
    expect(button(failed, 'Spróbuj ponownie')).toBeDefined()
    const kept = panel({ ...done, error: 'Ollama is not running' }).text()
    expect(kept).toContain('Porsche o zmierzchu.')
    expect(kept).toContain('Ollama is not running')
  })

  it('edits through a draft and refuses an empty text', async () => {
    const w = panel(done)
    await button(w, 'Edytuj')!.trigger('click')
    const draft = { make: 'Porsche', model: '911', caption: 'Porsche o zmierzchu.' }
    expect(w.emitted('draft')![0]).toEqual([draft])
    await w.setProps({ draft: { ...draft, caption: '  ' } })
    expect(button(w, 'Zapisz')!.attributes('disabled')).toBeDefined()
    await w.setProps({ draft: { make: ' ', model: '', caption: 'Nowy' } })
    await button(w, 'Zapisz')!.trigger('click')
    expect(w.emitted('save')![0]).toEqual([{ make: null, model: null, caption: 'Nowy' }])
  })

  it('asks before replacing a text the user wrote', async () => {
    const w = panel({ ...done, edited: true })
    await button(w, 'Opisz ponownie')!.trigger('click')
    expect(w.emitted('describe')).toBeUndefined()
    await button(w, 'Zastąp mój tekst')!.trigger('click')
    expect(w.emitted('describe')).toHaveLength(1)
  })
})
