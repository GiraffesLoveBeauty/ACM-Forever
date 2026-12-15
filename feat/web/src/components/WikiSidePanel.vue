<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue';
import { WIKI_PANEL_MIN, WIKI_PANEL_MAX } from '../lib/wiki-panels.js';

const props = defineProps({
  side: { type: String, required: true },
  title: { type: String, required: true },
  panelId: { type: String, required: true },
  width: { type: Number, default: 220 },
  collapsed: Boolean,
  reserve: { type: Number, default: 360 },
});
const emit = defineEmits(['update:width', 'update:collapsed']);
const panel = ref(),
  resizing = ref(false),
  maximum = ref(WIKI_PANEL_MAX),
  actualWidth = ref(props.width);
const pointsLeft = computed(() => (props.side === 'left') !== props.collapsed);
let drag, observer;

function measure() {
  const parent = panel.value?.parentElement;
  if (!parent) return;
  const available =
    parent.clientWidth -
    parseFloat(window.getComputedStyle(parent).paddingLeft || 0) -
    parseFloat(window.getComputedStyle(parent).paddingRight || 0);
  maximum.value =
    available > 0
      ? Math.max(WIKI_PANEL_MIN, Math.min(WIKI_PANEL_MAX, available - props.reserve))
      : WIKI_PANEL_MAX;
  actualWidth.value = Math.round(panel.value.getBoundingClientRect().width) || props.width;
}
function resize(width) {
  emit('update:width', Math.round(Math.max(WIKI_PANEL_MIN, Math.min(maximum.value, width))));
}
function move(event) {
  if (!drag || event.pointerId !== drag.pointerId) return;
  resize(drag.width + (event.clientX - drag.x) * (props.side === 'left' ? 1 : -1));
}
function stop(event) {
  if (!drag || (event && event.pointerId !== drag.pointerId)) return;
  const target = drag.target;
  const pointerId = drag.pointerId;
  drag = undefined;
  if (target.hasPointerCapture?.(pointerId)) target.releasePointerCapture(pointerId);
  resizing.value = false;
  document.documentElement.classList.remove('wiki-panel-resizing');
  window.removeEventListener('pointermove', move);
  window.removeEventListener('pointerup', stop);
  window.removeEventListener('pointercancel', stop);
  window.removeEventListener('keydown', cancel);
  window.removeEventListener('blur', blur);
}
function blur() {
  stop();
}
function cancel(event) {
  if (event.key !== 'Escape' || !drag) return;
  emit('update:width', drag.previousWidth);
  stop();
}
function start(event) {
  if (event.button !== 0 || drag) return;
  event.preventDefault();
  event.currentTarget.focus();
  measure();
  drag = {
    target: event.currentTarget,
    pointerId: event.pointerId,
    x: event.clientX,
    width: actualWidth.value,
    previousWidth: props.width,
  };
  event.currentTarget.setPointerCapture?.(event.pointerId);
  resizing.value = true;
  document.documentElement.classList.add('wiki-panel-resizing');
  window.addEventListener('pointermove', move);
  window.addEventListener('pointerup', stop);
  window.addEventListener('pointercancel', stop);
  window.addEventListener('keydown', cancel);
  window.addEventListener('blur', blur);
}
function keys(event) {
  if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
  event.preventDefault();
  measure();
  if (event.key === 'Home') resize(WIKI_PANEL_MIN);
  else if (event.key === 'End') resize(maximum.value);
  else
    resize(
      actualWidth.value +
        (event.key === 'ArrowRight' ? 1 : -1) *
          (props.side === 'left' ? 1 : -1) *
          (event.shiftKey ? 40 : 10),
    );
}
onMounted(() => {
  measure();
  if (typeof ResizeObserver !== 'undefined') {
    observer = new ResizeObserver(measure);
    observer.observe(panel.value);
    observer.observe(panel.value.parentElement);
  }
});
onBeforeUnmount(() => {
  observer?.disconnect();
  stop();
});
</script>

<template>
  <aside
    ref="panel"
    class="wiki-side-panel"
    :class="['wiki-side-panel-' + side, { 'is-collapsed': collapsed, 'is-resizing': resizing }]"
    :style="{ width: (collapsed ? 36 : width) + 'px', '--wiki-panel-reserve': reserve + 'px' }"
    :aria-label="title"
  >
    <div class="wiki-panel-heading">
      <strong>{{ title }}</strong>
      <button
        type="button"
        class="wiki-panel-toggle"
        :aria-label="(collapsed ? '展开' : '收起') + title"
        :aria-expanded="!collapsed"
        :aria-controls="panelId"
        :title="(collapsed ? '展开' : '收起') + title"
        @click="$emit('update:collapsed', !collapsed)"
      >
        <svg
          viewBox="0 0 20 20"
          fill="none"
          stroke="currentColor"
          stroke-width="1.5"
          aria-hidden="true"
        >
          <rect x="2.5" y="3.5" width="15" height="13" rx="2" />
          <path :d="side === 'left' ? 'M7 4v12' : 'M13 4v12'" />
          <path :d="pointsLeft ? 'm11 7-3 3 3 3' : 'm9 7 3 3-3 3'" />
        </svg>
      </button>
    </div>
    <div :id="panelId" class="wiki-panel-content"><slot /></div>
    <div
      v-if="!collapsed"
      class="wiki-panel-resizer"
      role="separator"
      tabindex="0"
      aria-orientation="vertical"
      :aria-label="'调整' + title + '宽度'"
      :aria-controls="panelId"
      :aria-valuemin="WIKI_PANEL_MIN"
      :aria-valuemax="maximum"
      :aria-valuenow="actualWidth"
      :aria-valuetext="actualWidth + ' 像素'"
      title="拖动调整宽度；方向键微调，Shift 加速，Esc 取消"
      @pointerdown="start"
      @keydown="keys"
    ></div>
  </aside>
</template>

<style scoped>
.wiki-side-panel {
  position: sticky;
  top: 100px;
  flex: none;
  min-width: 160px;
  max-width: max(160px, calc(100% - var(--wiki-panel-reserve)));
  align-self: flex-start;
}
.wiki-side-panel-left {
  padding-right: 16px;
  border-right: 1px solid var(--line);
}
.wiki-side-panel-right {
  padding-left: 16px;
  border-left: 1px solid var(--line);
}
.wiki-panel-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 12px;
}
.wiki-panel-heading strong {
  color: var(--muted);
  font-size: 12px;
  font-weight: 600;
}
.wiki-panel-toggle {
  display: grid;
  place-items: center;
  flex: none;
  width: 32px;
  height: 32px;
  padding: 6px;
  border: 1px solid var(--line);
  border-radius: 6px;
  background: var(--panel);
  color: var(--muted);
  cursor: pointer;
}
.wiki-panel-toggle:hover {
  color: var(--gh-link, var(--brand));
  background: var(--gh-overlay, var(--bg));
}
.wiki-panel-toggle svg {
  width: 18px;
  height: 18px;
}
.wiki-panel-content {
  max-height: calc(100dvh - 160px);
  overflow-y: auto;
  scrollbar-width: thin;
  overflow-wrap: anywhere;
}
.wiki-panel-resizer {
  position: absolute;
  z-index: 2;
  top: 0;
  bottom: 0;
  width: 12px;
  min-height: 80px;
  cursor: col-resize;
  touch-action: none;
}
.wiki-side-panel-left .wiki-panel-resizer {
  right: -6px;
}
.wiki-side-panel-right .wiki-panel-resizer {
  left: -6px;
}
.wiki-panel-resizer::after {
  position: absolute;
  content: '';
  top: 0;
  bottom: 0;
  left: 5px;
  width: 2px;
  border-radius: 2px;
  background: transparent;
}
.wiki-panel-resizer::before {
  position: absolute;
  content: '';
  top: 48px;
  left: 3px;
  width: 6px;
  height: 24px;
  border-radius: 4px;
  background: var(--line);
}
.wiki-panel-resizer:hover::after,
.wiki-panel-resizer:focus-visible::after,
.is-resizing .wiki-panel-resizer::after {
  background: var(--gh-link, var(--brand));
}
.wiki-panel-resizer:focus-visible {
  outline: 2px solid var(--gh-link, var(--brand));
  outline-offset: 2px;
}
.is-collapsed {
  min-width: 36px;
  padding-inline: 0;
  border: 0;
}
.is-collapsed .wiki-panel-heading {
  justify-content: center;
}
.is-collapsed .wiki-panel-heading strong,
.is-collapsed .wiki-panel-content {
  display: none;
}
@media (max-width: 1100px) {
  .wiki-side-panel-right {
    position: static;
    width: 100% !important;
    max-width: none;
    padding: 16px;
    border: 1px solid var(--line);
    border-radius: 6px;
  }
  .wiki-side-panel-right .wiki-panel-content,
  .wiki-side-panel-right .wiki-panel-heading strong {
    display: block;
  }
  .wiki-side-panel-right .wiki-panel-heading {
    justify-content: flex-start;
  }
  .wiki-side-panel-right .wiki-panel-content {
    max-height: 50vh;
  }
  .wiki-side-panel-right .wiki-panel-resizer,
  .wiki-side-panel-right .wiki-panel-toggle {
    display: none;
  }
}
</style>
