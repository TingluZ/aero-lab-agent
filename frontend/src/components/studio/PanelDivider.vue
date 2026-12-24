<!-- A draggable divider between two panels. Emits how far it moved since the drag began; the
     parent owns the size. Double-click resets; arrow keys move it when focused. -->
<template>
  <div
    :class="['divider', axis, { active }]"
    role="separator"
    tabindex="0"
    :aria-orientation="axis === 'x' ? 'vertical' : 'horizontal'"
    :aria-label="label"
    :title="`${label}: drag to resize, double-click to reset`"
    @pointerdown="down"
    @pointermove="move"
    @pointerup="active = false"
    @lostpointercapture="active = false"
    @dblclick="emit('reset')"
    @keydown="key"
  />
</template>

<script setup lang="ts">
import { ref } from 'vue'

const props = defineProps<{ axis: 'x' | 'y'; label: string }>()
const emit = defineEmits<{ start: []; move: [delta: number]; reset: [] }>()
const active = ref(false)
let origin = 0
const at = (ev: PointerEvent) => (props.axis === 'x' ? ev.clientX : ev.clientY)

function down(ev: PointerEvent) {
  if (ev.button !== 0) return
  ev.preventDefault() // no text selection while dragging
  const el = ev.currentTarget as HTMLElement
  el.setPointerCapture(ev.pointerId)
  el.focus({ preventScroll: true })
  origin = at(ev)
  active.value = true
  emit('start')
}
function move(ev: PointerEvent) {
  if (active.value) emit('move', at(ev) - origin)
}
function key(ev: KeyboardEvent) {
  const [back, forward] =
    props.axis === 'x' ? ['ArrowLeft', 'ArrowRight'] : ['ArrowUp', 'ArrowDown']
  if (ev.key !== back && ev.key !== forward) return
  ev.preventDefault()
  emit('start')
  emit('move', ev.key === back ? -16 : 16)
}
</script>

<style scoped>
.divider {
  position: absolute;
  z-index: 5;
  touch-action: none;
  outline: none;
}
.divider::after {
  content: '';
  position: absolute;
  background: transparent;
  transition: background 0.12s;
}
.divider:hover::after,
.divider:focus-visible::after,
.divider.active::after {
  background: var(--accent);
}
.x {
  width: 9px;
  margin-left: -5px;
  cursor: col-resize;
}
.x::after {
  inset: 0 3.5px;
}
.y {
  height: 9px;
  margin-bottom: -5px;
  cursor: row-resize;
}
.y::after {
  inset: 3.5px 0;
}
</style>
