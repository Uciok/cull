<script setup lang="ts">
import { computed, nextTick, ref } from 'vue'

import type { Draft } from '../review/useDescriptions'
import type { Description, DescriptionEdit, VisionStatus } from '../types'

const props = defineProps<{
  description: Description | undefined
  status: VisionStatus
  draft: Draft | undefined
}>()
const emit = defineEmits<{
  describe: []
  draft: [Draft | undefined]
  save: [DescriptionEdit]
}>()

const CONFIDENCE = { low: 'niska pewność', medium: 'średnia pewność', high: 'wysoka pewność' }

const car = computed(() => {
  const d = props.description
  if (!d) return null
  const name = [d.make, d.model].filter(Boolean).join(' ')
  if (name) return name
  return d.confidence === 'low' && !d.edited ? 'nie wiem' : null
})
const confidence = computed(() => {
  const d = props.description
  return d?.make && d.confidence && !d.edited ? CONFIDENCE[d.confidence] : null
})

const copied = ref<'yes' | 'failed' | null>(null)
async function copy() {
  try {
    await navigator.clipboard.writeText(props.description?.caption ?? '')
    copied.value = 'yes'
  } catch {
    copied.value = 'failed'
  }
  setTimeout(() => (copied.value = null), 2000)
}

const replacing = ref(false)
function again() {
  if (props.description?.edited && !replacing.value) {
    replacing.value = true
    return
  }
  replacing.value = false
  emit('describe')
}

const captionField = ref<HTMLTextAreaElement | null>(null)
async function edit() {
  const d = props.description
  emit('draft', { make: d?.make ?? '', model: d?.model ?? '', caption: d?.caption ?? '' })
  // Otherwise the first digits typed would go to the review as decisions (6/7/8).
  await nextTick()
  captionField.value?.focus()
}
function change(field: keyof Draft, e: Event) {
  if (props.draft)
    emit('draft', { ...props.draft, [field]: (e.target as HTMLInputElement).value })
}
function save() {
  if (!props.draft) return
  const { make, model, caption } = props.draft
  emit('save', { make: make.trim() || null, model: model.trim() || null, caption: caption.trim() })
}
</script>

<template>
  <section class="description" aria-label="Opis zdjęcia">
    <form v-if="draft" @submit.prevent="save">
      <label>Marka <input :value="draft.make" maxlength="80" @input="change('make', $event)" /></label>
      <label>Model <input :value="draft.model" maxlength="80" @input="change('model', $event)" /></label>
      <label>
        Opis
        <textarea ref="captionField" :value="draft.caption" rows="7" maxlength="2200" @input="change('caption', $event)" />
      </label>
      <div class="actions">
        <button type="submit" :disabled="!draft.caption.trim()" @click.prevent="save">Zapisz</button>
        <button type="button" @click="emit('draft', undefined)">Anuluj</button>
      </div>
    </form>

    <template v-else>
      <template v-if="description?.caption">
        <p v-if="car" class="car">
          Auto: <strong>{{ car }}</strong>
          <span v-if="confidence" class="muted">{{ confidence }}</span>
        </p>
        <p class="caption">{{ description.caption }}</p>
      </template>
      <p v-if="description?.status === 'pending'" class="muted" role="status">Opisuję…</p>
      <p v-else-if="description?.error" class="error">Opis się nie udał: {{ description.error }}</p>

      <div v-if="description?.status !== 'pending'" class="actions">
        <template v-if="description?.caption">
          <button @click="copy">
            {{ copied === 'yes' ? 'Skopiowano' : copied === 'failed' ? 'Nie skopiowano' : 'Kopiuj' }}
          </button>
          <button @click="edit">Edytuj</button>
        </template>
        <button :disabled="!status.available" @click="again">
          {{
            replacing
              ? 'Zastąp mój tekst'
              : description?.caption
                ? 'Opisz ponownie'
                : description?.status === 'error'
                  ? 'Spróbuj ponownie'
                  : 'Opisz'
          }}
        </button>
      </div>
      <p v-if="!status.available && status.reason" class="muted small">
        Opisy niedostępne: {{ status.reason }}
      </p>
    </template>
  </section>
</template>

<style scoped>
.description {
  margin-top: 16px;
  padding-top: 16px;
  border-top: 1px solid var(--line);
}
p {
  margin: 0 0 8px;
}
.caption {
  white-space: pre-wrap;
}
.muted {
  color: var(--muted);
}
.small {
  margin-top: 8px;
  font-size: var(--step--1);
}
.error {
  color: var(--keep);
}
.actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
button {
  background: var(--panel-raised);
  border: 1px solid var(--line);
  border-radius: 4px;
  padding: 4px 10px;
  cursor: pointer;
}
button:disabled {
  opacity: 0.5;
  cursor: default;
}
label {
  display: block;
  margin-bottom: 8px;
  color: var(--muted);
}
input,
textarea {
  display: block;
  width: 100%;
  box-sizing: border-box;
  margin-top: 2px;
  padding: 6px;
  color: var(--text);
  background: var(--panel-raised);
  border: 1px solid var(--line);
  border-radius: 4px;
  font: inherit;
  resize: vertical;
}
</style>
