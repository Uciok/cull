<script setup lang="ts">
import { computed } from 'vue'

import { LABEL_TEXT, labelClass } from '../labels'
import type { Item } from '../review/items'
import type { Photo } from '../types'

const props = defineProps<{ item: Item; frame: Photo }>()

const name = computed(() => props.frame.rel_path.split('/').pop())
const burstSpan = computed(() => {
  const times = props.item.frames
    .map((f) => (f.captured_at ? Date.parse(f.captured_at) : NaN))
    .filter((t) => !Number.isNaN(t))
  if (times.length < 2) return null
  return ((Math.max(...times) - Math.min(...times)) / 1000).toFixed(1).replace('.', ',')
})
const fmt = (n: number, digits = 1) => n.toFixed(digits).replace('.', ',')
</script>

<template>
  <aside class="side">
    <p class="name">{{ name }}</p>

    <p class="decision" :class="labelClass(frame.label)">
      <span class="swatch" />
      <strong>{{ frame.label ? LABEL_TEXT[frame.label] : 'Bez decyzji' }}</strong>
      <span v-if="frame.manual_label" class="by">Twoja decyzja</span>
      <span v-else class="by">automat</span>
    </p>
    <p v-if="frame.manual_label && frame.auto_label" class="auto">
      Automat: {{ LABEL_TEXT[frame.auto_label] }}
    </p>

    <ul class="reasons">
      <li v-for="r in frame.reasons" :key="r">{{ r === 'ok' ? 'Bez zastrzeżeń' : r }}</li>
    </ul>

    <dl v-if="frame.metrics" class="metrics num">
      <dt>Ostrość</dt>
      <dd>{{ fmt(frame.metrics.sharpness) }}</dd>
      <dt>Prześwietlenia</dt>
      <dd>{{ fmt(frame.metrics.highlights * 100) }}%</dd>
      <dt>Niedoświetlenia</dt>
      <dd>{{ fmt(frame.metrics.shadows * 100) }}%</dd>
      <dt>Twarze</dt>
      <dd>{{ frame.metrics.faces }}</dd>
      <dt>Zamknięte oczy</dt>
      <dd>{{ frame.metrics.eyes_closed }}</dd>
    </dl>
    <p v-if="frame.error" class="error">{{ frame.error }}</p>

    <p v-if="item.frames.length > 1" class="burst num">
      Seria: {{ item.frames.length }} klatek<template v-if="burstSpan"> w {{ burstSpan }} s</template>
    </p>

    <slot />
  </aside>
</template>

<style scoped>
.side {
  width: 260px;
  flex: none;
  padding: 16px;
  background: var(--panel);
  border-left: 1px solid var(--line);
  overflow-y: auto;
}
.name {
  margin: 0 0 12px;
  color: var(--muted);
  word-break: break-all;
}
.decision {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 0;
  font-size: var(--step-1);
}
.swatch {
  width: 12px;
  height: 12px;
  border-radius: 2px;
  background: var(--label);
  outline: 1px solid var(--line);
}
.by,
.auto {
  color: var(--muted);
  font-size: var(--step--1);
}
.auto {
  margin: 4px 0 0 20px;
}
.reasons {
  margin: 16px 0;
  padding-left: 18px;
}
.metrics {
  display: grid;
  grid-template-columns: 1fr auto;
  gap: 4px 12px;
  margin: 0;
}
dt {
  color: var(--muted);
}
dd {
  margin: 0;
  text-align: right;
}
.burst {
  margin-top: 16px;
  color: var(--muted);
}
.error {
  color: var(--keep);
}
</style>
