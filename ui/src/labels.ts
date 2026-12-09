import type { Label } from './types'

export const LABEL_TEXT: Record<Label, string> = {
  keep: 'Zostaje',
  maybe: 'Może',
  reject: 'Odrzucone',
}

export const labelClass = (label: Label | null) => `label-${label ?? 'none'}`
