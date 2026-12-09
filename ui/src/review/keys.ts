// Lightroom-like keys. Digits are read from `code` (the physical key): with Shift, `key` is a
// symbol that depends on the keyboard layout ("^" for Shift+6 on US/PL).
import type { Label } from '../types'

export type Action =
  | { type: 'label'; label: Label | null; additive: boolean }
  | { type: 'item'; delta: 1 | -1 }
  | { type: 'frame'; delta: 1 | -1 }
  | { type: 'mode'; mode: 'loupe' | 'grid' | 'toggle' }

export type KeyInput = Pick<
  KeyboardEvent,
  'key' | 'code' | 'shiftKey' | 'metaKey' | 'ctrlKey' | 'altKey' | 'target'
>

const DIGIT_LABELS: Record<string, Label | null> = { '6': 'keep', '7': 'maybe', '8': 'reject', '0': null }

function isFormField(target: EventTarget | null): boolean {
  return (
    target instanceof HTMLInputElement ||
    target instanceof HTMLSelectElement ||
    target instanceof HTMLTextAreaElement
  )
}

export function keyToAction(e: KeyInput): Action | null {
  if (e.metaKey || e.ctrlKey || e.altKey || isFormField(e.target)) return null

  const digit = /^(?:Digit|Numpad)(\d)$/.exec(e.code)?.[1]
  if (digit !== undefined && digit in DIGIT_LABELS) {
    return { type: 'label', label: DIGIT_LABELS[digit]!, additive: e.shiftKey && digit === '6' }
  }
  switch (e.key) {
    case 'ArrowRight':
      return { type: 'item', delta: 1 }
    case 'ArrowLeft':
      return { type: 'item', delta: -1 }
    case 'ArrowDown':
      return { type: 'frame', delta: 1 }
    case 'ArrowUp':
      return { type: 'frame', delta: -1 }
  }
  switch (e.code) {
    case 'KeyE':
      return { type: 'mode', mode: 'loupe' }
    case 'KeyG':
      return { type: 'mode', mode: 'grid' }
    case 'Space':
      return { type: 'mode', mode: 'toggle' }
  }
  return null
}
