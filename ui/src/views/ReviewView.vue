<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'

import { getJob } from '../api'
import DescribeDialog from '../components/DescribeDialog.vue'
import DescriptionPanel from '../components/DescriptionPanel.vue'
import ExportDialog from '../components/ExportDialog.vue'
import PhotoGrid from '../components/PhotoGrid.vue'
import PhotoLoupe from '../components/PhotoLoupe.vue'
import SidePanel from '../components/SidePanel.vue'
import TopBar from '../components/TopBar.vue'
import { keyToAction } from '../review/keys'
import { useDescriptions, waitingKeeps, type Draft } from '../review/useDescriptions'
import { useReview } from '../review/useReview'

const props = defineProps<{ id: string }>()

const review = useReview(props.id)
const { photos, items, item, frame, filter, index, frameIndex, mode, error, pending } = review

const descriptions = useDescriptions(props.id, undefined, () => review.settled())
const { byId, status: vision, drafts, pendingCount, error: describeError } = descriptions
const askDescribe = ref(false)
const keepsToDescribe = computed(() => waitingKeeps(photos.value, byId.value))

function setDraft(id: string, draft: Draft | undefined) {
  if (draft) drafts.set(id, draft)
  else drafts.delete(id)
}
function openDescribe() {
  void descriptions.checkVision()
  askDescribe.value = true
}
function startDescribe() {
  askDescribe.value = false
  void descriptions.describeKeeps()
}

const folder = ref('')
const loading = ref(true)
const exporting = ref(false)
const grid = ref<InstanceType<typeof PhotoGrid> | null>(null)

const upcoming = computed(() =>
  items.value.slice(index.value + 1, index.value + 3).map((i) => i.frames[0]!),
)

function onKey(e: KeyboardEvent) {
  if (exporting.value || askDescribe.value) return
  const action = keyToAction(e)
  if (action === null) return
  e.preventDefault()
  if (mode.value === 'grid' && action.type === 'frame') {
    // In the grid ↑/↓ move by one row.
    const next = index.value + action.delta * (grid.value?.columns() ?? 1)
    index.value = Math.min(Math.max(next, 0), Math.max(items.value.length - 1, 0))
    frameIndex.value = 0
    return
  }
  review.apply(action)
}

function openInLoupe(i: number) {
  index.value = i
  frameIndex.value = 0
  mode.value = 'loupe'
}

onMounted(async () => {
  window.addEventListener('keydown', onKey)
  void descriptions.load() // never holds up the photos
  try {
    const [job] = await Promise.all([getJob(props.id), review.load()])
    folder.value = job.path
  } catch (e) {
    error.value = `Nie udało się wczytać zdjęć: ${e instanceof Error ? e.message : String(e)}`
  } finally {
    loading.value = false
  }
})
onBeforeUnmount(() => {
  window.removeEventListener('keydown', onKey)
  descriptions.dispose()
})
</script>

<template>
  <div class="review">
    <TopBar
      :folder="folder"
      :photos="photos"
      :filter="filter"
      :position="index"
      :total="items.length"
      :pending="pending"
      :describing="pendingCount"
      :can-describe="vision.available"
      :describe-hint="vision.reason"
      @filter="review.setFilter"
      @export="exporting = true"
      @describe="openDescribe"
      @stop="descriptions.stop"
    />

    <p v-if="error" class="error" role="alert">
      {{ error }}
      <button @click="error = null">Ukryj</button>
    </p>

    <p v-if="describeError" class="error" role="alert">
      {{ describeError }}
      <button @click="describeError = null">Ukryj</button>
    </p>

    <main class="body">
      <p v-if="loading" class="empty">Wczytuję zdjęcia…</p>
      <p v-else-if="!items.length" class="empty">
        Żadne zdjęcie nie pasuje do filtrów. Zmień filtr w górnym pasku.
      </p>
      <template v-else-if="mode === 'loupe' && item && frame">
        <PhotoLoupe
          :item="item"
          :frame="frame"
          :frame-index="frameIndex"
          :upcoming="upcoming"
          @frame="frameIndex = $event"
        />
        <SidePanel :item="item" :frame="frame">
          <DescriptionPanel
            v-if="frame.status === 'done'"
            :key="frame.id"
            :description="byId.get(frame.id)"
            :status="vision"
            :draft="drafts.get(frame.id)"
            @describe="descriptions.describe(frame.id)"
            @draft="setDraft(frame.id, $event)"
            @save="descriptions.save(frame.id, $event)"
          />
        </SidePanel>
      </template>
      <PhotoGrid
        v-else-if="mode === 'grid'"
        ref="grid"
        :items="items"
        :index="index"
        @select="index = $event"
        @open="openInLoupe"
      />
    </main>

    <DescribeDialog
      v-if="askDescribe"
      :count="keepsToDescribe"
      @close="askDescribe = false"
      @start="startDescribe"
    />
    <ExportDialog v-if="exporting" :run="review.exportNow" @close="exporting = false" />
  </div>
</template>

<style scoped>
.review {
  height: 100vh;
  display: flex;
  flex-direction: column;
}
.body {
  flex: 1;
  min-height: 0;
  display: flex;
}
.empty {
  margin: auto;
  color: var(--muted);
}
.error {
  margin: 0;
  padding: 8px 16px;
  background: #4a1d1a;
  color: var(--text);
  display: flex;
  gap: 12px;
  align-items: center;
}
.error button {
  margin-left: auto;
  background: none;
  border: 1px solid var(--line);
  border-radius: 4px;
  padding: 2px 10px;
  cursor: pointer;
}
</style>
