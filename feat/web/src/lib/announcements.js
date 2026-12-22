import { ref, onMounted } from 'vue';
import { useRequests } from './api.js';

export const categories = ['训练', '赛事', '社区', '系统'];
export function useAnnouncements() {
  const request = useRequests(),
    items = ref([]),
    loading = ref(true),
    error = ref('');
  async function load() {
    loading.value = true;
    error.value = '';
    try {
      items.value = await request('/announcements');
    } catch (e) {
      if (e.name !== 'AbortError') error.value = e.message;
    } finally {
      loading.value = false;
    }
  }
  onMounted(load);
  return { items, loading, error, load, request };
}
