import type { Label, OverrideChange, Photo } from '../types'
import type { Item } from './items'

/**
 * The changes one decision key produces. A burst should end with one keeper, so a plain keep
 * demotes the burst's other keepers to maybe; `additive` (Shift+6) keeps several. Every other
 * decision, including clearing (null), touches only the current frame.
 */
export function decide(
  item: Item,
  frame: Photo,
  label: Label | null,
  opts: { additive: boolean },
): OverrideChange[] {
  const changes: OverrideChange[] = [{ photo_id: frame.id, label }]
  if (label === 'keep' && !opts.additive) {
    for (const other of item.frames) {
      if (other.id !== frame.id && other.label === 'keep') {
        changes.push({ photo_id: other.id, label: 'maybe' })
      }
    }
  }
  return changes
}
