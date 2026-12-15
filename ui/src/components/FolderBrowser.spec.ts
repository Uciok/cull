import { flushPromises, mount } from '@vue/test-utils'
import { describe, expect, it, vi } from 'vitest'

import type { FolderList } from '../types'

let answer: (list: FolderList) => void = () => {}
const listFolders = vi.fn<(path: string) => Promise<FolderList>>(
  () => new Promise((resolve) => (answer = resolve)),
)
const resolveFolder = vi.fn<(p: string) => Promise<{ path: string }>>()
vi.mock('../api', () => ({
  listFolders: (path: string) => listFolders(path),
  resolveFolder: (p: string) => resolveFolder(p),
}))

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
    expect(rows[3]).toContain('? zdj.')
    expect(rows.map((r) => r.includes('Analizuj'))).toEqual([true, true, false, true])
  })

  it('opens a pasted Finder path, and says why when it cannot', async () => {
    const { default: FolderBrowser } = await import('./FolderBrowser.vue')
    const w = mount(FolderBrowser)
    answer(root)
    await flushPromises()
    resolveFolder.mockResolvedValueOnce({ path: 'Mac/Desktop/Sesja' })
    const field = w.find('input[type="text"]')
    await field.setValue("'/Users/me/Desktop/Sesja'")
    await field.trigger('keydown', { key: 'Enter' })
    await flushPromises()
    expect(resolveFolder).toHaveBeenCalledWith("'/Users/me/Desktop/Sesja'")
    expect(listFolders).toHaveBeenLastCalledWith('Mac/Desktop/Sesja')

    resolveFolder.mockRejectedValueOnce(new Error('404: nie ma takiego folderu'))
    await field.setValue('/Users/me/Nope')
    await w.find('form').trigger('submit')
    await flushPromises()
    expect(w.text()).toContain('nie ma takiego folderu')
  })

  it('opens the only top folder at once (the home folder)', async () => {
    const { default: FolderBrowser } = await import('./FolderBrowser.vue')
    mount(FolderBrowser)
    answer({ path: '', folders: [{ name: 'Mac', path: 'Mac', photos: 0, complete: false }] })
    await flushPromises()
    expect(listFolders).toHaveBeenLastCalledWith('Mac')
  })

  it('never offers to analyse the whole home folder', async () => {
    const { default: FolderBrowser } = await import('./FolderBrowser.vue')
    const w = mount(FolderBrowser)
    answer({
      path: 'Mac',
      analysable: false,
      folders: [{ name: 'Desktop', path: 'Mac/Desktop', photos: 3, complete: true, analysable: true }],
    })
    await flushPromises()
    expect(w.text()).not.toContain('Analizuj ten folder')
    expect(w.findAll('li')[0]!.text()).toContain('Analizuj')

    await w.findAll('button').find((b) => b.text() === 'Zdjęcia')!.trigger('click')
    answer({
      path: '',
      analysable: false,
      folders: [{ name: 'Mac', path: 'Mac', photos: 0, complete: false, analysable: false }],
    })
    await flushPromises()
    expect(w.findAll('li')[0]!.text()).not.toContain('Analizuj')
  })
})
