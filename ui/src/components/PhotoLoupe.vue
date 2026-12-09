<script setup lang="ts">
import { computed, watchEffect } from 'vue'

import { previewUrl, thumbUrl } from '../api'
import { labelClass } from '../labels'
import type { Item } from '../review/items'
import type { Photo } from '../types'

const props = defineProps<{ item: Item; frame: Photo; frameIndex: number; upcoming: Photo[] }>()
const emit = defineEmits<{ frame: [number] }>()

const src = computed(() => previewUrl(props.frame.id))

// Prefetch the next previews so moving on is instant.
watchEffect(() => {
  for (const p of props.upcoming) new Image().src = previewUrl(p.id)
})
</script>

<template>
  <section class="loupe">
    <figure class="stage">
      <!-- The mat around the photo takes the decision's colour, like Lightroom's label frame. -->
      <div class="mat" :class="labelClass(frame.label)">
        <img :src="src" :alt="frame.rel_path" />
      </div>
    </figure>

    <ol v-if="item.frames.length > 1" class="strip" aria-label="Klatki serii">
      <li
        v-for="(f, i) in item.frames"
        :key="f.id"
        :class="[labelClass(f.label), { current: i === frameIndex }]"
      >
        <button :aria-label="`Klatka ${i + 1}`" @click="emit('frame', i)">
          <img :src="thumbUrl(f.id)" alt="" loading="lazy" />
        </button>
      </li>
    </ol>

    <p class="keys">
      6 zostaje · 7 może · 8 odrzuć · 0 cofnij moją decyzję · ←/→ kolejne · ↑/↓ klatka serii ·
      Shift+6 dodatkowa klatka z serii · G siatka
    </p>
  </section>
</template>

<style scoped>
.loupe {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: 20px;
  gap: 14px;
}
.stage {
  flex: 1;
  min-height: 0;
  margin: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 100%;
}
.mat {
  padding: 10px;
  background: var(--label);
  border-radius: 2px;
  max-height: 100%;
  display: flex;
  transition: background-color 120ms ease-out;
}
.mat.label-none {
  background: var(--panel);
}
.mat img {
  display: block;
  max-width: 100%;
  max-height: calc(100vh - 230px);
  object-fit: contain;
}
.strip {
  display: flex;
  gap: 6px;
  list-style: none;
  margin: 0;
  padding: 0;
  max-width: 100%;
  overflow-x: auto;
}
.strip button {
  display: block;
  padding: 0;
  border: 0;
  background: none;
  cursor: pointer;
  border-bottom: 3px solid var(--label);
  opacity: 0.6;
}
.strip li.current button {
  opacity: 1;
  outline: 2px solid var(--focus);
  outline-offset: 2px;
}
.strip img {
  display: block;
  height: 56px;
}
.keys {
  margin: 0;
  color: var(--muted);
  font-size: var(--step--1);
  text-align: center;
}
</style>
