import { describe, expect, it } from 'vitest'

import { keyToAction, type KeyInput } from './keys'

const key = (k: Partial<KeyInput>): KeyInput => ({
  key: '',
  code: '',
  shiftKey: false,
  metaKey: false,
  ctrlKey: false,
  altKey: false,
  target: null,
  ...k,
})

describe('keyToAction', () => {
  it.each([
    [{ code: 'Digit6', key: '6' }, { type: 'label', label: 'keep', additive: false }],
    [{ code: 'Digit7', key: '7' }, { type: 'label', label: 'maybe', additive: false }],
    [{ code: 'Numpad8', key: '8' }, { type: 'label', label: 'reject', additive: false }],
    [{ code: 'Digit0', key: '0' }, { type: 'label', label: null, additive: false }],
    [{ code: 'Digit6', key: '^', shiftKey: true }, { type: 'label', label: 'keep', additive: true }],
    [{ key: 'ArrowRight' }, { type: 'item', delta: 1 }],
    [{ key: 'ArrowLeft' }, { type: 'item', delta: -1 }],
    [{ key: 'ArrowDown' }, { type: 'frame', delta: 1 }],
    [{ key: 'ArrowUp' }, { type: 'frame', delta: -1 }],
    [{ key: 'e', code: 'KeyE' }, { type: 'mode', mode: 'loupe' }],
    [{ key: 'G', code: 'KeyG', shiftKey: true }, { type: 'mode', mode: 'grid' }],
    [{ key: ' ', code: 'Space' }, { type: 'mode', mode: 'toggle' }],
  ])('%o -> %o', (input, action) => {
    expect(keyToAction(key(input))).toEqual(action)
  })

  it('ignores keys typed into form fields', () => {
    for (const tag of ['input', 'select', 'textarea']) {
      const target = document.createElement(tag)
      expect(keyToAction(key({ code: 'Digit6', key: '6', target }))).toBeNull()
    }
  })

  it('ignores browser shortcuts and unknown keys', () => {
    expect(keyToAction(key({ code: 'KeyR', key: 'r', metaKey: true }))).toBeNull()
    expect(keyToAction(key({ code: 'Digit6', key: '6', ctrlKey: true }))).toBeNull()
    expect(keyToAction(key({ code: 'KeyX', key: 'x' }))).toBeNull()
  })
})
