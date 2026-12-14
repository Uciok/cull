// Photo descriptions of one job. Kept apart from useReview, so a slow model or a failed poll
// can never disturb the saving of decisions.
import { computed, reactive, ref } from 'vue'

import * as api from '../api'
import type { Description, DescriptionEdit, Photo, VisionStatus } from '../types'

export interface DescriptionClient {
  getVision(): Promise<VisionStatus>
  listDescriptions(jobId: string): Promise<Description[]>
  describePhoto(id: string): Promise<Description>
  describeKeeps(jobId: string): Promise<{ queued: number }>
  stopDescriptions(jobId: string): Promise<{ stopped: number }>
  saveDescription(id: string, edit: DescriptionEdit): Promise<Description>
}

export interface Draft {
  make: string
  model: string
  caption: string
}

const POLL_MS = 2000
const CHECK_MS = 15_000
const errorText = (e: unknown) => (e instanceof Error ? e.message : String(e))

/** Kept photos "Opisz wybrane" would describe: mirrors the API's own choice. */
export function waitingKeeps(photos: Photo[], byId: ReadonlyMap<string, Description>): number {
  return photos.filter((p) => {
    if (p.label !== 'keep' || p.status !== 'done') return false
    const d = byId.get(p.id)
    return d === undefined || d.status === 'error'
  }).length
}

export function useDescriptions(
  jobId: string,
  client: DescriptionClient = api,
  decisionsSaved: () => Promise<unknown> = async () => undefined,
) {
  const byId = ref<Map<string, Description>>(new Map())
  const status = ref<VisionStatus>({ available: false, model: null, reason: null })
  const error = ref<string | null>(null)
  // Texts being edited. Polls never touch them, and they survive moving to another photo.
  const drafts = reactive(new Map<string, Draft>())
  const pendingCount = computed(
    () => [...byId.value.values()].filter((d) => d.status === 'pending').length,
  )

  let timer: ReturnType<typeof setTimeout> | undefined
  let checkTimer: ReturnType<typeof setTimeout> | undefined
  let disposed = false
  // Bumped by every action: an answer to an older poll must not undo a newer action.
  let version = 0

  const put = (d: Description) => {
    version += 1
    byId.value = new Map(byId.value).set(d.photo_id, d)
  }

  async function refresh(): Promise<void> {
    const mine = version
    const list = await client.listDescriptions(jobId)
    if (mine === version) byId.value = new Map(list.map((d) => [d.photo_id, d]))
  }

  function schedule(): void {
    clearTimeout(timer)
    if (disposed || pendingCount.value === 0) return
    timer = setTimeout(async () => {
      try {
        await refresh()
      } catch {
        // The next poll tries again; the review itself is not affected.
      }
      schedule()
    }, POLL_MS)
  }

  let answered = false // the last check got an answer, as opposed to a failed request
  async function checkVision(): Promise<void> {
    try {
      status.value = await client.getVision()
      answered = true
    } catch (e) {
      answered = false
      status.value = { available: false, model: null, reason: errorText(e) }
    }
  }

  // Ask again while the model is away (it may come back) or photos wait for it (it may stop).
  function scheduleCheck(): void {
    clearTimeout(checkTimer)
    const away = !status.value.available && status.value.reason !== null && !turnedOff()
    if (disposed || !(away || pendingCount.value > 0)) return
    checkTimer = setTimeout(async () => {
      await checkVision()
      scheduleCheck()
    }, CHECK_MS)
  }
  const turnedOff = () => answered && status.value.model === null

  async function run(what: string, action: () => Promise<void>): Promise<void> {
    error.value = null
    try {
      await action()
    } catch (e) {
      error.value = `${what}: ${errorText(e)}`
      await checkVision()
    }
    schedule()
    scheduleCheck()
  }

  return {
    byId,
    status,
    error,
    drafts,
    pendingCount,
    checkVision,
    load: () =>
      run('Nie udało się wczytać opisów', async () => {
        await Promise.all([checkVision(), refresh()])
      }),
    describe: (id: string) =>
      run('Nie udało się opisać zdjęcia', async () => put(await client.describePhoto(id))),
    describeKeeps: () =>
      run('Nie udało się opisać wybranych', async () => {
        await decisionsSaved() // the API describes what is saved as kept
        await client.describeKeeps(jobId)
        version += 1
        await refresh()
      }),
    stop: () =>
      run('Nie udało się zatrzymać', async () => {
        await client.stopDescriptions(jobId)
        version += 1
        await refresh()
      }),
    save: (id: string, edit: DescriptionEdit) =>
      run('Nie zapisano opisu', async () => {
        put(await client.saveDescription(id, edit))
        drafts.delete(id)
      }),
    dispose: () => {
      disposed = true
      clearTimeout(timer)
      clearTimeout(checkTimer)
    },
  }
}
