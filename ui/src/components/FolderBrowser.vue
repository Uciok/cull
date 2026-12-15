<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import { listFolders, resolveFolder } from '../api'
import type { FolderList } from '../types'

const emit = defineEmits<{ analyse: [path: string] }>()

const list = ref<FolderList | null>(null)
const error = ref<string | null>(null)
const busy = ref(false)

const crumbs = computed(() => {
  const parts = list.value?.path ? list.value.path.split('/') : []
  return parts.map((name, i) => ({ name, path: parts.slice(0, i + 1).join('/') }))
})
const current = computed(() => list.value?.folders ?? [])

async function open(path: string) {
  busy.value = true
  error.value = null
  try {
    list.value = await listFolders(path)
  } catch (e) {
    error.value = `Nie udało się otworzyć folderu: ${e instanceof Error ? e.message : String(e)}`
  } finally {
    busy.value = false
  }
}

const pasted = ref('')
const pasteError = ref<string | null>(null)
async function openPasted() {
  if (!pasted.value.trim()) return
  pasteError.value = null
  try {
    const { path } = await resolveFolder(pasted.value)
    pasted.value = ''
    await open(path)
  } catch (e) {
    pasteError.value = e instanceof Error ? e.message.replace(/^\d+: /, '') : String(e)
  }
}

onMounted(async () => {
  await open('')
  // A single top folder (the home folder in compose): no point stopping at it.
  const only = list.value?.path === '' && list.value.folders.length === 1 ? list.value.folders[0] : null
  if (only) await open(only.path)
})
</script>

<template>
  <section class="browser" aria-labelledby="browser-title">
    <h2 id="browser-title">Wybierz folder z sesji</h2>
    <form class="paste" @submit.prevent="openPasted">
      <input
        v-model="pasted"
        type="text"
        aria-label="Wklej ścieżkę folderu"
        placeholder="Wklej ścieżkę z Findera (Option + prawy przycisk → Kopiuj jako ścieżkę)"
        @keydown.enter.prevent="openPasted"
      />
      <button type="submit">Otwórz</button>
    </form>
    <p v-if="pasteError" class="error" role="alert">{{ pasteError }}</p>

    <nav class="crumbs" aria-label="Ścieżka">
      <button @click="open('')">Zdjęcia</button>
      <template v-for="c in crumbs" :key="c.path">
        <span aria-hidden="true">/</span>
        <button @click="open(c.path)">{{ c.name }}</button>
      </template>
    </nav>

    <p v-if="error" class="error" role="alert">{{ error }}</p>

    <div v-if="list?.path && list.analysable !== false" class="here">
      <span>Ten folder</span>
      <button class="primary" :disabled="busy" @click="emit('analyse', list.path)">
        Analizuj ten folder
      </button>
    </div>

    <p v-if="busy" class="loading" role="status">Wczytuję foldery…</p>
    <ul class="folders" :aria-busy="busy">
      <li v-for="f in current" :key="f.path">
        <button class="open" @click="open(f.path)">{{ f.name }}</button>
        <span
          class="count num"
          :title="f.complete ? undefined : 'Folder jest duży: policzono tylko część. Analiza obejmie wszystkie zdjęcia.'"
          >{{ f.complete ? f.photos : f.photos ? `${f.photos}+` : '?' }} zdj.</span
        >
        <button
          v-if="f.analysable !== false && (f.photos || !f.complete)"
          class="analyse" @click="emit('analyse', f.path)">
          Analizuj
        </button>
      </li>
      <li v-if="list && !busy && !current.length" class="none">Brak podfolderów.</li>
    </ul>
  </section>
</template>

<style scoped>
.browser {
  background: var(--panel);
  border: 1px solid var(--line);
  border-radius: 6px;
  padding: 20px;
}
h2 {
  margin: 0 0 12px;
  font-size: var(--step-1);
  font-weight: 600;
}
.loading {
  color: var(--muted);
  margin: 8px 0;
}
.paste {
  display: flex;
  gap: 8px;
  margin-bottom: 12px;
}
.paste input {
  flex: 1;
  min-width: 0;
  padding: 6px 8px;
  color: var(--text);
  background: var(--panel-raised);
  border: 1px solid var(--line);
  border-radius: 4px;
  font: inherit;
}
.crumbs {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  color: var(--muted);
  margin-bottom: 12px;
}
.crumbs button {
  background: none;
  border: 0;
  padding: 0;
  color: var(--text);
  cursor: pointer;
  text-decoration: underline;
  text-underline-offset: 3px;
}
.here {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 10px 0;
  border-bottom: 1px solid var(--line);
  margin-bottom: 4px;
}
.folders {
  list-style: none;
  margin: 0;
  padding: 0;
}
.folders li {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 6px 0;
  border-bottom: 1px solid var(--line);
}
.open {
  flex: 1;
  text-align: left;
  background: none;
  border: 0;
  padding: 4px 0;
  cursor: pointer;
}
.open::before {
  content: '▸ ';
  color: var(--muted);
}
.count {
  color: var(--muted);
}
.analyse,
.primary {
  border-radius: 4px;
  padding: 4px 12px;
  cursor: pointer;
}
.analyse {
  background: var(--panel-raised);
  border: 1px solid var(--line);
}
.primary {
  background: var(--text);
  color: var(--surround);
  border: 0;
  font-weight: 600;
}
.none {
  color: var(--muted);
}
.error {
  color: var(--keep);
}
</style>
