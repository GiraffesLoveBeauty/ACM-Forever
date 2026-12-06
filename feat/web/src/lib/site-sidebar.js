import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue';

const MIN_WIDTH = 180;
const MAX_WIDTH = 400;
const STORAGE_KEY = 'acm-site-sidebar-v1';

export function useSiteSidebar() {
  let saved;
  try {
    saved = JSON.parse(localStorage.getItem(STORAGE_KEY));
  } catch {
    // Layout preferences are optional when browser storage is unavailable.
  }
  const width = ref(
    Number.isFinite(saved?.width)
      ? Math.round(Math.max(MIN_WIDTH, Math.min(MAX_WIDTH, saved.width)))
      : 256,
  );
  const collapsed = ref(saved?.collapsed === true);
  const maximum = ref(MAX_WIDTH);
  const actualWidth = computed(() => Math.min(width.value, maximum.value));
  const resizing = ref(false);
  let drag, previousWidth, previousPriority, stopLayout;

  watch([width, collapsed], () => {
    try {
      localStorage.setItem(
        STORAGE_KEY,
        JSON.stringify({ width: width.value, collapsed: collapsed.value }),
      );
    } catch {
      // Keep the controls usable without persistent storage.
    }
  });

  function measure() {
    maximum.value = Math.max(MIN_WIDTH, Math.min(MAX_WIDTH, window.innerWidth - 600));
    if (window.innerWidth <= 900) stop();
  }
  function resize(value) {
    width.value = Math.round(Math.max(MIN_WIDTH, Math.min(maximum.value, value)));
  }
  function move(event) {
    if (drag && event.pointerId === drag.pointerId) resize(drag.width + event.clientX - drag.x);
  }
  function stop(event) {
    if (!drag || (event && event.pointerId !== drag.pointerId)) return;
    const { target, pointerId } = drag;
    drag = undefined;
    if (target.hasPointerCapture?.(pointerId)) target.releasePointerCapture(pointerId);
    resizing.value = false;
    document.documentElement.classList.remove('site-sidebar-resizing');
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
    width.value = drag.previousWidth;
    stop();
  }
  function start(event) {
    if (event.button !== 0 || drag || collapsed.value || window.innerWidth <= 900) return;
    event.preventDefault();
    event.currentTarget.focus();
    measure();
    drag = {
      target: event.currentTarget,
      pointerId: event.pointerId,
      x: event.clientX,
      width: actualWidth.value,
      previousWidth: width.value,
    };
    event.currentTarget.setPointerCapture?.(event.pointerId);
    resizing.value = true;
    document.documentElement.classList.add('site-sidebar-resizing');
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
    if (event.key === 'Home') resize(MIN_WIDTH);
    else if (event.key === 'End') resize(maximum.value);
    else
      resize(
        actualWidth.value + (event.key === 'ArrowRight' ? 1 : -1) * (event.shiftKey ? 40 : 10),
      );
  }
  function toggle() {
    stop();
    collapsed.value = !collapsed.value;
  }
  onMounted(() => {
    const style = document.documentElement.style;
    previousWidth = style.getPropertyValue('--gh-sidebar-width');
    previousPriority = style.getPropertyPriority('--gh-sidebar-width');
    measure();
    stopLayout = watch(
      [actualWidth, collapsed],
      () => {
        style.setProperty('--gh-sidebar-width', `${collapsed.value ? 60 : actualWidth.value}px`);
      },
      { immediate: true, flush: 'sync' },
    );
    window.addEventListener('resize', measure);
  });
  onBeforeUnmount(() => {
    stop();
    stopLayout?.();
    window.removeEventListener('resize', measure);
    const style = document.documentElement.style;
    if (previousWidth) style.setProperty('--gh-sidebar-width', previousWidth, previousPriority);
    else style.removeProperty('--gh-sidebar-width');
  });
  return { collapsed, actualWidth, maximum, resizing, minimum: MIN_WIDTH, start, keys, toggle };
}
