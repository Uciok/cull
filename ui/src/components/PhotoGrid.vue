<script setup lang="ts">
import { nextTick, ref, watch } from 'vue'

import { thumbUrl } from '../api'
import { labelClass } from '../labels'
import { coverFrame, type Item } from '../review/items'

const props = defineProps<{ items: Item[]; index: number }>()
const emit = defineEmits<{ select: [number]; open: [number] }>()

const grid = ref<HTMLElement | null>(null)

/** Tiles per row, so the view can turn ↑/↓ into a jump of one row. */
function columns(): number {
  const el = grid.value
  if (!el) return 1
  return getComputedStyle(el).gridTemplateColumns.split(' ').filter(Boolean).length || 1
}
defineExpose({ columns })

watch(
  () => props.index,
  async (i) => {
    await nextTick()
    grid.value?.children[i]?.scrollIntoView({ block: 'nearest' })
  },
)
</script>

<template>
  <section ref="grid" class="grid" data-test="grid">
    <button
      v-for="(item, i) in items"
      :key="item.key"
      class="tile"
      :class="[labelClass(coverFrame(item).label), { current: i === index }]"
      @click="emit('select', i)"
      @dblclick="emit('open', i)"
    >
      <img :src="thumbUrl(coverFrame(item).id)" :alt="coverFrame(item).rel_path" loading="lazy" />
      <span v-if="item.frames.length > 1" class="stack num">×{{ item.frames.length }}</span>
    </button>
  </section>
</template>

<style scoped>
.grid {
  flex: 1;
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(190px, 1fr));
  gap: 14px;
  padding: 20px;
  overflow-y: auto;
  align-content: start;
}
.tile {
  position: relative;
  aspect-ratio: 3 / 2;
  padding: 6px;
  background: var(--panel);
  border: 0;
  border-bottom: 4px solid var(--label);
  border-radius: 2px;
  cursor: pointer;
  display: flex;
  align-items: center;
  justify-content: center;
}
.tile.label-none {
  border-bottom-color: var(--panel);
}
.tile.current {
  outline: 2px solid var(--focus);
  outline-offset: 3px;
}
.tile img {
  max-width: 100%;
  max-height: 100%;
}
.stack {
  position: absolute;
  top: 8px;
  right: 8px;
  padding: 1px 7px;
  border-radius: 999px;
  background: rgb(0 0 0 / 0.65);
  font-size: var(--step--1);
}
</style>
