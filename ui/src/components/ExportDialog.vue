<script setup lang="ts">
import { ref } from 'vue'

import type { ExportResult } from '../types'

const props = defineProps<{ run: () => Promise<ExportResult> }>()
const emit = defineEmits<{ close: [] }>()

const state = ref<'confirm' | 'running' | 'done' | 'failed'>('confirm')
const result = ref<ExportResult | null>(null)
const failure = ref('')

async function start() {
  state.value = 'running'
  try {
    result.value = await props.run()
    state.value = 'done'
  } catch (e) {
    failure.value = e instanceof Error ? e.message : String(e)
    state.value = 'failed'
  }
}
</script>

<template>
  <div class="backdrop" @click.self="emit('close')">
    <div class="dialog" role="dialog" aria-modal="true" aria-labelledby="export-title">
      <h2 id="export-title">Eksport do Lightrooma</h2>

      <template v-if="state === 'confirm' || state === 'running'">
        <p>
          Obok każdego zdjęcia powstanie plik <code>.xmp</code> z Twoją decyzją: zostaje → czerwona
          etykieta, może → żółta. Zrób eksport, zanim zaimportujesz folder do Lightrooma.
        </p>
        <p class="note">
          Istniejące pliki <code>.xmp</code> nie zostaną zmienione, także te z poprzedniego eksportu.
        </p>
        <div class="actions">
          <button @click="emit('close')">Anuluj</button>
          <button class="primary" :disabled="state === 'running'" @click="start">
            {{ state === 'running' ? 'Eksportuję…' : 'Eksportuj' }}
          </button>
        </div>
      </template>

      <template v-else-if="state === 'done' && result">
        <p class="num">
          Zapisano {{ result.written }}
          {{ result.written === 1 ? 'plik' : 'plików' }} <code>.xmp</code>.
        </p>
        <div v-if="result.failed" class="error">
          <p class="num">
            Nie udało się zapisać {{ result.failed }}: sprawdź uprawnienia do folderu i kliknij
            eksport ponownie. Zapisane już pliki zostaną wtedy pominięte.
          </p>
          <ul>
            <li v-for="f in result.files.failed" :key="f.path">{{ f.path }}: {{ f.error }}</li>
          </ul>
        </div>
        <details v-if="result.skipped_exists">
          <summary class="num">Pominięto {{ result.skipped_exists }}: plik .xmp już istniał</summary>
          <p class="note">
            Żeby wyeksportować je ponownie, usuń te pliki <code>.xmp</code> ręcznie i kliknij eksport
            jeszcze raz.
          </p>
          <ul>
            <li v-for="f in result.files.skipped_exists" :key="f">{{ f }}</li>
          </ul>
        </details>
        <details v-if="result.skipped_error">
          <summary class="num">
            Pominięto {{ result.skipped_error }}: nieczytelny plik bez Twojej decyzji
          </summary>
          <ul>
            <li v-for="f in result.files.skipped_error" :key="f">{{ f }}</li>
          </ul>
        </details>
        <div class="actions">
          <button class="primary" @click="emit('close')">Zamknij</button>
        </div>
      </template>

      <template v-else>
        <p class="error">Eksport się nie udał: {{ failure }}</p>
        <div class="actions">
          <button @click="emit('close')">Zamknij</button>
          <button class="primary" @click="start">Spróbuj ponownie</button>
        </div>
      </template>
    </div>
  </div>
</template>

<style scoped>
.backdrop {
  position: fixed;
  inset: 0;
  background: rgb(0 0 0 / 0.55);
  display: grid;
  place-items: center;
  z-index: 10;
}
.dialog {
  width: min(520px, 92vw);
  max-height: 80vh;
  overflow-y: auto;
  background: var(--panel);
  border: 1px solid var(--line);
  border-radius: 6px;
  padding: 20px 24px;
}
h2 {
  margin: 0 0 12px;
  font-size: var(--step-2);
  font-weight: 600;
}
.note {
  color: var(--muted);
}
.actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 16px;
}
button {
  background: var(--panel-raised);
  border: 1px solid var(--line);
  border-radius: 4px;
  padding: 6px 14px;
  cursor: pointer;
}
.primary {
  background: var(--text);
  color: var(--surround);
  border-color: var(--text);
  font-weight: 600;
}
.error {
  color: var(--keep);
}
summary {
  cursor: pointer;
  margin-top: 8px;
}
</style>
