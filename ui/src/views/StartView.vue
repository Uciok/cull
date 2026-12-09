<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'

import { createJob, getJob, listJobs } from '../api'
import FolderBrowser from '../components/FolderBrowser.vue'
import JobList from '../components/JobList.vue'
import type { Job } from '../types'

const router = useRouter()
const jobs = ref<Job[]>([])
const error = ref<string | null>(null)
const waitingFor = ref<string | null>(null) // job started here: open its review when done
let timer: ReturnType<typeof setInterval> | undefined

async function refresh() {
  try {
    jobs.value = await listJobs()
    if (waitingFor.value) {
      const job = await getJob(waitingFor.value)
      if (job.status === 'done') await router.push(`/jobs/${job.id}`)
    }
  } catch (e) {
    error.value = `Brak połączenia z serwerem: ${e instanceof Error ? e.message : String(e)}`
  }
}

async function analyse(path: string) {
  error.value = null
  try {
    const { id } = await createJob(path)
    waitingFor.value = id
    await refresh()
  } catch (e) {
    error.value = `Nie udało się uruchomić analizy: ${e instanceof Error ? e.message : String(e)}`
  }
}

onMounted(() => {
  refresh()
  timer = setInterval(refresh, 2000)
})
onBeforeUnmount(() => clearInterval(timer))
</script>

<template>
  <main class="start">
    <header>
      <h1>cull</h1>
      <p>
        Zgraj kartę, przeanalizuj folder, wybierz zdjęcia klawiaturą i wyeksportuj decyzje.
        Dopiero potem zaimportuj folder do Lightrooma: zdjęcia przyjdą z gotowymi etykietami.
      </p>
    </header>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
    <div class="columns">
      <FolderBrowser @analyse="analyse" />
      <JobList :jobs="jobs" />
    </div>
  </main>
</template>

<style scoped>
.start {
  max-width: 1080px;
  margin: 0 auto;
  padding: 40px 24px;
}
header {
  margin-bottom: 28px;
}
h1 {
  font-size: var(--step-3);
  font-weight: 700;
  letter-spacing: -0.02em;
  margin: 0 0 8px;
}
header p {
  margin: 0;
  max-width: 62ch;
  color: var(--muted);
}
.columns {
  display: grid;
  grid-template-columns: minmax(0, 3fr) minmax(0, 2fr);
  gap: 32px;
  align-items: start;
}
@media (max-width: 760px) {
  .columns {
    grid-template-columns: 1fr;
  }
}
.error {
  color: var(--keep);
}
</style>
