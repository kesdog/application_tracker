<script setup lang="ts">
import { onMounted, ref, useId, watchEffect } from 'vue'
import { t } from '../../i18n'
import { useDragScroll } from '../../composables/useDragScroll'

const props = defineProps<{ label: string; target?: string }>()
const root = ref<HTMLElement | null>(null)
const viewport = ref<HTMLElement | null>(null)
const hintId = useId()
const { overflowing } = useDragScroll(viewport)
onMounted(() => {
  if (props.target) viewport.value = root.value?.querySelector<HTMLElement>(props.target) ?? null
})
watchEffect(() => {
  const element = viewport.value
  if (!element) return
  element.classList.add('at-scroll-viewport')
  element.tabIndex = 0
  element.setAttribute('role', 'region')
  element.setAttribute('aria-label', props.label)
  element.setAttribute('aria-describedby', hintId)
})
</script>

<template>
  <div ref="root" class="scroll-region" :class="{ 'is-overflowing': overflowing }">
    <p :id="hintId" class="scroll-hint" :class="{ 'sr-only': !overflowing }"><i class="pi pi-arrows-h" aria-hidden="true" />{{ t('Swipe or drag to see more columns') }}</p>
    <slot v-if="target" />
    <div v-else ref="viewport" class="at-scroll-viewport"><slot /></div>
  </div>
</template>

<style scoped>
.scroll-region { min-width:0; max-width:100%; }
.scroll-hint { display:flex; align-items:center; gap:10px; margin:0; padding:12px 20px; color:var(--at-text-muted); font-size:13px; line-height:1.5; }
.scroll-hint:not(.sr-only) { border-bottom:1px solid var(--at-border); }
.scroll-hint.sr-only { padding:0; }
.scroll-region :deep(table) { min-width:40rem; }
.scroll-region :deep(.at-scroll-viewport) { max-width:100%; overflow-x:auto; overscroll-behavior-x:contain; scrollbar-color:var(--at-text-muted) var(--at-surface-muted); }
.is-overflowing :deep(.at-scroll-viewport) { cursor:grab; }
.scroll-region :deep(.at-scroll-viewport.is-dragging), .scroll-region :deep(.at-scroll-viewport.is-dragging *) { cursor:grabbing; user-select:none; }
.scroll-region :deep(.at-scroll-viewport:focus-visible) { outline-offset:-3px; }
</style>
