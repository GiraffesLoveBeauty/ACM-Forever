<script setup>
import { computed, ref, watch } from 'vue';
import { useRouter } from 'vue-router';

const props = defineProps({ visible: Boolean });
const router = useRouter();
const track = ref();
const button = ref();
const dragging = ref(false);
const storageKey = 'acm.forum.ball-position.v1';
const dragThreshold = 6;
const clamp = (value) => Math.min(1, Math.max(0, value));

function readPosition() {
  try {
    const saved = JSON.parse(localStorage.getItem(storageKey));
    if (Number.isFinite(saved?.x) && Number.isFinite(saved?.y)) {
      return { x: clamp(saved.x), y: clamp(saved.y) };
    }
  } catch {
    // Storage can be unavailable, or the saved position can be invalid.
  }
  return { x: 1, y: 1 };
}

const position = ref(readPosition());
const buttonStyle = computed(() => ({
  left: `${position.value.x * 100}%`,
  top: `${position.value.y * 100}%`,
}));

let gesture = null;

function startDrag(event) {
  if (!event.isPrimary || event.button !== 0 || gesture) return;
  const bounds = button.value.getBoundingClientRect();
  gesture = {
    pointerId: event.pointerId,
    startX: event.clientX,
    startY: event.clientY,
    offsetX: event.clientX - bounds.left,
    offsetY: event.clientY - bounds.top,
    position: position.value,
  };
  button.value.setPointerCapture(event.pointerId);
}

function moveDrag(event) {
  if (event.pointerId !== gesture?.pointerId) return;
  if (!dragging.value) {
    const distance = Math.hypot(event.clientX - gesture.startX, event.clientY - gesture.startY);
    if (distance < dragThreshold) return;
    dragging.value = true;
  }
  const bounds = track.value.getBoundingClientRect();
  position.value = {
    x: bounds.width ? clamp((event.clientX - gesture.offsetX - bounds.left) / bounds.width) : 0,
    y: bounds.height ? clamp((event.clientY - gesture.offsetY - bounds.top) / bounds.height) : 0,
  };
}

function finishDrag(event) {
  if (event.pointerId !== gesture?.pointerId) return;
  moveDrag(event);
  const wasDragging = dragging.value;
  gesture = null;
  dragging.value = false;
  if (wasDragging) {
    try {
      localStorage.setItem(storageKey, JSON.stringify(position.value));
    } catch {
      // The in-memory position also survives navigation between visible pages.
    }
  } else {
    openForum();
  }
}

function cancelDrag(event) {
  if (!gesture || (event && event.pointerId !== gesture.pointerId)) return;
  const { pointerId, position: startPosition } = gesture;
  gesture = null;
  dragging.value = false;
  position.value = startPosition;
  if (button.value.hasPointerCapture(pointerId)) button.value.releasePointerCapture(pointerId);
}

function openForum() {
  // The router's error handler displays failed page loads in the app shell.
  router.push('/forum.html').catch(() => {});
}

function activateFromClick(event) {
  // Pointer gestures are handled on release. A keyboard activation also fires click.
  if (event.detail === 0) openForum();
}

watch(
  () => props.visible,
  (visible) => {
    if (!visible) cancelDrag();
  },
);
</script>

<template>
  <div v-show="visible" ref="track" class="floating-forum-track">
    <button
      ref="button"
      type="button"
      class="floating-forum-button"
      :class="{ 'is-dragging': dragging }"
      :style="buttonStyle"
      aria-label="进入论坛"
      title="进入论坛"
      @pointerdown="startDrag"
      @pointermove="moveDrag"
      @pointerup="finishDrag"
      @pointercancel="cancelDrag"
      @lostpointercapture="cancelDrag"
      @click="activateFromClick"
    >
      <span class="floating-forum-label" aria-hidden="true">论</span>
    </button>
  </div>
</template>

<style scoped>
.floating-forum-track {
  --button-size: 48px;
  position: fixed;
  z-index: 32;
  /* The track marks the available positions for the button's top-left corner. */
  inset: max(min(80px, 35dvh), env(safe-area-inset-top))
    calc(16px + env(safe-area-inset-right) + var(--button-size))
    calc(16px + env(safe-area-inset-bottom) + var(--button-size))
    calc(16px + env(safe-area-inset-left));
  pointer-events: none;
}

@media (min-width: 901px) {
  .floating-forum-track {
    left: calc(var(--gh-sidebar-width, 256px) + 16px + env(safe-area-inset-left));
  }
}

.floating-forum-button {
  --motion-lift: 0px;
  --forum-button-surface: var(--gh-panel, #fff);
  --forum-button-accent: var(--accent, #4c6ef5);
  --forum-button-outline: var(--gh-link, #2f5fd0);
  position: absolute;
  display: grid;
  place-items: center;
  width: var(--button-size);
  height: var(--button-size);
  padding: 0;
  border: 1px solid var(--forum-button-outline);
  border-radius: 50%;
  background: color-mix(in srgb, var(--forum-button-accent) 26%, var(--forum-button-surface));
  color: var(--gh-fg, #1b2432);
  box-shadow: 0 2px 8px color-mix(in srgb, var(--forum-button-accent) 28%, transparent);
  pointer-events: auto;
  touch-action: none;
  user-select: none;
  cursor: grab;
}

.floating-forum-button.is-dragging {
  cursor: grabbing;
}

.floating-forum-button:is(:hover, :focus-visible, .is-dragging) {
  background: color-mix(in srgb, var(--forum-button-accent) 42%, var(--forum-button-surface));
}

.floating-forum-button:focus-visible {
  outline: 2px solid var(--forum-button-outline);
  outline-offset: 3px;
}

.floating-forum-label {
  font-family: var(--font-body, system-ui);
  font-size: 20px;
  font-weight: 700;
  line-height: 1;
  pointer-events: none;
}
</style>
