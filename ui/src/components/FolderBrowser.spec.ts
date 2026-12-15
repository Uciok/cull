import { flushPromises, mount } from '@vue/test-utils'
import { describe, expect, it, vi } from 'vitest'

import type { FolderList } from '../types'

let answer: (list: FolderList) => void = () => {}
const listFolders = vi.fn<(path: string) => Promise<FolderList>>(
  () => new Promise((resolve) => (answer = resolve)),
)
vi.mock('../api', () => ({ listFolders: (path: string) => listFolders(path) }))

const root: FolderList = {
  path: '',
  folders: [
    { name: 'Sesja', path: 'Sesja', photos: 12, complete: true },
    { name: 'Projekty', path: 'Projekty', photos: 21, complete: false },
    { name: 'Puste', path: 'Puste', photos: 0, complete: true },
    { name: 'Kod', path: 'Kod', photos: 0, complete: false },
  ],
}

describe('FolderBrowser', () => {
  it('says it is loading, so a slow folder never looks dead', async () => {
    const { default: FolderBrowser } = await import('./FolderBrowser.vue')
    const w = mount(FolderBrowser)
    await w.vm.$nextTick()
    expect(w.text()).toContain('Wczytuję foldery…')
    answer(root)
    await flushPromises()
    expect(w.text()).not.toContain('Wczytuję')

    await w.findAll('button').find((b) => b.text() === 'Zdjęcia')!.trigger('click')
    expect(w.text()).toContain('Wczytuję foldery…')
    expect(listFolders).toHaveBeenLastCalledWith('')
  })

  it('shows a cut-short count as a lower bound and still offers to analyse it', async () => {
    const { default: FolderBrowser } = await import('./FolderBrowser.vue')
    const w = mount(FolderBrowser)
    answer(root)
    await flushPromises()
    const rows = w.findAll('li').map((li) => li.text())
    expect(rows[0]).toContain('12 zdj.')
    expect(rows[1]).toContain('21+ zdj.')
    expect(rows.map((r) => r.includes('Analizuj'))).toEqual([true, true, false, true])
  })
})
