<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'

import { getJob } from '../api'
import ExportDialog from '../components/ExportDialog.vue'
import PhotoGrid from '../components/PhotoGrid.vue'
import PhotoLoupe from '../components/PhotoLoupe.vue'
import SidePanel from '../components/SidePanel.vue'
import TopBar from '../components/TopBar.vue'
import { keyToAction } from '../review/keys'
import { useReview } from '../review/useReview'

const props = defineProps<{ id: string }>()

const review = useReview(props.id)
const { photos, items, item, frame, filter, index, frameIndex, mode, error, pending } = review

const folder = ref('')
const loading = ref(true)
const exporting = ref(false)
const grid = ref<InstanceType<typeof PhotoGrid> | null>(null)

const upcoming = computed(() =>
  items.value.slice(index.value + 1, index.value + 3).map((i) => i.frames[0]!),
)

function onKey(e: KeyboardEvent) {
  if (exporting.value) return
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
  try {
    const [job] = await Promise.all([getJob(props.id), review.load()])
    folder.value = job.path
  } catch (e) {
    error.value = `Nie udało się wczytać zdjęć: ${e instanceof Error ? e.message : String(e)}`
  } finally {
    loading.value = false
  }
})
onBeforeUnmount(() => window.removeEventListener('keydown', onKey))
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
      @filter="review.setFilter"
      @export="exporting = true"
    />

    <p v-if="error" class="error" role="alert">
      {{ error }}
      <button @click="error = null">Ukryj</button>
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
        <SidePanel :item="item" :frame="frame" />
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
