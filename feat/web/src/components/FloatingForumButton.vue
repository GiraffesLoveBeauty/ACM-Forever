<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { useRouter } from 'vue-router';

const props = defineProps({ visible: Boolean });
const router = useRouter();
const track = ref();
const link = ref();
const dragging = ref(false);
const navigationHeight = ref(0);
const forumPath = '/forum.html';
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
const linkStyle = computed(() => ({
  left: `${position.value.x * 100}%`,
  top: `${position.value.y * 100}%`,
}));

let gesture = null;
let suppressPointerClick = false;
let navigationObserver;

function startDrag(event) {
  if (!event.isPrimary || event.button !== 0 || gesture) return;
  suppressPointerClick = false;
  if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
  if (event.pointerType === 'mouse') event.preventDefault();
  const bounds = link.value.getBoundingClientRect();
  gesture = {
    pointerId: event.pointerId,
    startX: event.clientX,
    startY: event.clientY,
    offsetX: event.clientX - bounds.left,
    offsetY: event.clientY - bounds.top,
    position: position.value,
  };
  link.value.setPointerCapture(event.pointerId);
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
  suppressPointerClick = dragging.value;
  gesture = null;
  dragging.value = false;
  if (!suppressPointerClick) return;
  try {
    localStorage.setItem(storageKey, JSON.stringify(position.value));
  } catch {
    // The in-memory position also survives navigation between visible pages.
  }
}

function cancelDrag(event) {
  if (!gesture || (event && event.pointerId !== gesture.pointerId)) return;
  const { pointerId, position: startPosition } = gesture;
  gesture = null;
  dragging.value = false;
  position.value = startPosition;
  if (link.value.hasPointerCapture(pointerId)) link.value.releasePointerCapture(pointerId);
}

async function activateFromClick(event, navigate) {
  if (event.detail > 0 && suppressPointerClick) {
    suppressPointerClick = false;
    event.preventDefault();
    return;
  }
  const failure = await navigate(event);
  if (event.detail !== 0 || failure || router.currentRoute.value.path !== forumPath) return;
  await nextTick();
  link.value?.ownerDocument.getElementById('directory-title')?.focus({ preventScroll: true });
}

onMounted(() => {
  const navigation = track.value.parentElement?.querySelectorAll(
    ':scope > .forum-header, :scope > .gh-sidebar',
  );
  if (!navigation) return;
  function measureNavigation() {
    navigationHeight.value = Array.from(navigation).reduce(
      (height, element) => height + element.getBoundingClientRect().height,
      0,
    );
  }
  measureNavigation();
  if (typeof ResizeObserver !== 'undefined') {
    navigationObserver = new ResizeObserver(measureNavigation);
    navigation.forEach((element) => navigationObserver.observe(element, { box: 'border-box' }));
  }
});
onBeforeUnmount(() => navigationObserver?.disconnect());

watch(
  () => props.visible,
  (visible) => {
    if (!visible) cancelDrag();
  },
);
</script>

<template>
  <div
    v-show="visible"
    ref="track"
    class="floating-forum-track"
    :style="{ '--forum-navigation-height': navigationHeight + 'px' }"
  >
    <RouterLink v-slot="{ href, navigate }" :to="forumPath" custom>
      <a
        ref="link"
        :href="href"
        class="floating-forum-button"
        :class="{ 'is-dragging': dragging }"
        :style="linkStyle"
        draggable="false"
        aria-label="进入论坛"
        title="进入论坛"
        @pointerdown="startDrag"
        @pointermove="moveDrag"
        @pointerup="finishDrag"
        @pointercancel="cancelDrag"
        @lostpointercapture="cancelDrag"
        @click="activateFromClick($event, navigate)"
      >
        <span class="floating-forum-label" aria-hidden="true">论</span>
      </a>
    </RouterLink>
  </div>
</template>

<style scoped>
.floating-forum-track {
  --button-size: 48px;
  --track-top: max(min(80px, 35dvh), env(safe-area-inset-top));
  --track-bottom: calc(16px + env(safe-area-inset-bottom) + var(--button-size));
  position: fixed;
  z-index: 32;
  /* The track marks the available positions for the button's top-left corner. */
  inset: var(--track-top) calc(16px + env(safe-area-inset-right) + var(--button-size))
    var(--track-bottom) calc(16px + env(safe-area-inset-left));
  pointer-events: none;
}

@media (max-width: 900px) {
  .floating-forum-track {
    top: clamp(
      var(--track-top),
      calc(var(--forum-navigation-height) + 8px),
      100dvh - var(--track-bottom)
    );
  }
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
  text-decoration: none;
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
