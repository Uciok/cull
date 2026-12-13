<script setup lang="ts">
defineProps<{ count: number }>()
const emit = defineEmits<{ close: []; start: [] }>()
</script>

<template>
  <div class="backdrop" @click.self="emit('close')" @keydown.esc="emit('close')">
    <div class="dialog" role="dialog" aria-modal="true" aria-labelledby="describe-title">
      <h2 id="describe-title">Opisz wybrane</h2>
      <p v-if="count" class="num">
        Zdjęcia oznaczone jako „zostaje”, które nie mają jeszcze opisu: <strong>{{ count }}</strong
        >. Powstają po kolei w tle, każde zwykle zajmuje od kilku do kilkudziesięciu sekund. Możesz
        dalej przeglądać i w każdej chwili zatrzymać.
      </p>
      <p v-else>Wszystkie zdjęcia oznaczone jako „zostaje” mają już opis.</p>
      <div class="actions">
        <button @click="emit('close')">{{ count ? 'Anuluj' : 'Zamknij' }}</button>
        <button v-if="count" class="primary" @click="emit('start')">Opisz</button>
      </div>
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
  width: min(460px, 92vw);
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
</style>
