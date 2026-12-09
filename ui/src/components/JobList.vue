<script setup lang="ts">
import type { Job } from '../types'

defineProps<{ jobs: Job[] }>()

const STATUS: Record<Job['status'], string> = {
  queued: 'w kolejce',
  scanning: 'szukam zdjęć',
  analyzing: 'analizuję',
  finalizing: 'grupuję serie',
  done: 'gotowe',
  failed: 'błąd',
}
const date = (iso: string) =>
  new Date(iso).toLocaleString('pl-PL', { dateStyle: 'medium', timeStyle: 'short' })
</script>

<template>
  <section aria-labelledby="jobs-title">
    <h2 id="jobs-title">Ostatnie analizy</h2>
    <p v-if="!jobs.length" class="none">
      Jeszcze nic nie przeanalizowano. Wybierz folder po lewej.
    </p>
    <ul>
      <li v-for="job in jobs" :key="job.id">
        <RouterLink v-if="job.status === 'done'" :to="`/jobs/${job.id}`" class="name">
          {{ job.path }}
        </RouterLink>
        <span v-else class="name">{{ job.path }}</span>

        <span class="when">{{ date(job.created_at) }}</span>

        <span v-if="job.status === 'failed'" class="failed" :title="job.error ?? ''">
          {{ STATUS.failed }}
        </span>
        <span v-else-if="job.status !== 'done'" class="progress num">
          {{ STATUS[job.status] }} {{ job.done }}/{{ job.total }}
          <progress :value="job.done" :max="job.total || 1" />
        </span>
        <span v-else class="count num">{{ job.total }} zdj.</span>
      </li>
    </ul>
  </section>
</template>

<style scoped>
h2 {
  margin: 0 0 12px;
  font-size: var(--step-1);
  font-weight: 600;
}
ul {
  list-style: none;
  margin: 0;
  padding: 0;
}
li {
  display: grid;
  grid-template-columns: 1fr auto;
  gap: 2px 12px;
  padding: 10px 0;
  border-bottom: 1px solid var(--line);
}
.name {
  color: var(--text);
  font-weight: 600;
}
.when,
.count,
.none {
  color: var(--muted);
}
.when {
  grid-column: 1;
  font-size: var(--step--1);
}
.progress,
.count,
.failed {
  grid-column: 2;
  grid-row: 1 / span 2;
  align-self: center;
  text-align: right;
}
.progress progress {
  display: block;
  width: 120px;
  accent-color: var(--text);
}
.failed {
  color: var(--keep);
}
</style>
