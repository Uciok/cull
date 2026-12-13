<script setup lang="ts">
import { computed } from 'vue'

import { LABEL_TEXT, labelClass } from '../labels'
import type { Category, Filter } from '../review/items'
import type { Label, Photo } from '../types'

const props = defineProps<{
  folder: string
  photos: Photo[]
  filter: Filter
  position: number
  total: number
  pending: number
  describing: number
  canDescribe: boolean
  describeHint: string | null
}>()
const emit = defineEmits<{ filter: [Filter]; export: []; describe: []; stop: [] }>()

const LABELS: Label[] = ['keep', 'maybe', 'reject']
const CATEGORIES: [Category | 'all', string][] = [
  ['all', 'Każdy powód'],
  ['sharpness', 'Ostrość'],
  ['exposure', 'Ekspozycja'],
  ['eyes', 'Zamknięte oczy'],
  ['series', 'Duplikat w serii'],
  ['error', 'Błąd pliku'],
]

const counts = computed(() => {
  const c: Record<Label, number> = { keep: 0, maybe: 0, reject: 0 }
  for (const p of props.photos) if (p.label) c[p.label] += 1
  return c
})

const setLabel = (label: Label | 'all') =>
  emit('filter', { ...props.filter, label: props.filter.label === label ? 'all' : label })
</script>

<template>
  <header class="bar">
    <RouterLink to="/" class="back" title="Wróć do folderów">‹</RouterLink>
    <h1>{{ folder }}</h1>

    <nav class="labels" aria-label="Filtr decyzji">
      <button
        v-for="l in LABELS"
        :key="l"
        :class="[labelClass(l), { on: filter.label === l }]"
        :aria-pressed="filter.label === l"
        @click="setLabel(l)"
      >
        <span class="dot" />{{ LABEL_TEXT[l] }} <span class="num">{{ counts[l] }}</span>
      </button>
    </nav>

    <select
      :value="filter.category"
      aria-label="Filtr powodu"
      @change="
        emit('filter', {
          ...filter,
          category: ($event.target as HTMLSelectElement).value as Filter['category'],
        })
      "
    >
      <option v-for="[value, text] in CATEGORIES" :key="value" :value="value">{{ text }}</option>
    </select>

    <label class="mine">
      <input
        type="checkbox"
        :checked="filter.changedOnly"
        @change="emit('filter', { ...filter, changedOnly: !filter.changedOnly })"
      />
      Tylko moje zmiany
    </label>

    <span class="position num">{{ total ? position + 1 : 0 }} / {{ total }}</span>
    <span v-if="pending" class="saving">Zapisuję…</span>
    <template v-if="describing">
      <span class="describing num" role="status">Opisuję, zostało {{ describing }}</span>
      <button class="describe" @click="emit('stop')">Zatrzymaj</button>
    </template>
    <button
      v-else
      class="describe"
      :disabled="!canDescribe"
      :title="describeHint ?? undefined"
      @click="emit('describe')"
    >
      Opisz wybrane
    </button>
    <button class="export" @click="emit('export')">Eksportuj do Lightrooma</button>
  </header>
</template>

<style scoped>
.bar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px 16px;
  white-space: nowrap;
  padding: 10px 16px;
  background: var(--panel);
  border-bottom: 1px solid var(--line);
}
.back {
  color: var(--muted);
  text-decoration: none;
  font-size: var(--step-2);
  line-height: 1;
}
h1 {
  font-size: var(--step-1);
  font-weight: 600;
  margin: 0;
  min-width: 6ch;
  flex: 0 1 auto;
  max-width: 28ch;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.labels {
  flex: none;
  display: flex;
  gap: 4px;
}
.labels button {
  display: flex;
  align-items: center;
  gap: 6px;
  background: none;
  border: 1px solid transparent;
  border-radius: 999px;
  padding: 3px 10px;
  cursor: pointer;
  color: var(--muted);
}
.labels button.on {
  border-color: var(--label);
  color: var(--text);
}
.dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--label);
}
select {
  background: var(--panel-raised);
  border: 1px solid var(--line);
  border-radius: 4px;
  padding: 3px 6px;
}
.mine {
  flex: none;
  display: flex;
  gap: 6px;
  align-items: center;
  color: var(--muted);
}
.position {
  margin-left: auto;
  flex: none;
  color: var(--muted);
}
.saving {
  color: var(--muted);
  font-size: var(--step--1);
}
.describe {
  flex: none;
  background: var(--panel-raised);
  border: 1px solid var(--line);
  border-radius: 4px;
  padding: 5px 12px;
  cursor: pointer;
}
.describe:disabled {
  opacity: 0.5;
  cursor: default;
}
.describing {
  color: var(--muted);
}
.export {
  flex: none;
  background: var(--text);
  color: var(--surround);
  border: 0;
  border-radius: 4px;
  padding: 6px 12px;
  font-weight: 600;
  cursor: pointer;
}
</style>
