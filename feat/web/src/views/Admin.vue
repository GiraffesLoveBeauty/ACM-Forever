<script setup>
import { computed, provide, defineAsyncComponent, onMounted } from 'vue';
import { useRoute, onBeforeRouteLeave, onBeforeRouteUpdate } from 'vue-router';
import { sections } from '../router.js';
import { api, showError } from '../lib/api.js';
const route = useRoute();
const modules = {
  announcements: defineAsyncComponent(() => import('../admin/Announcements.vue')),
  accounts: defineAsyncComponent(() => import('../admin/Accounts.vue')),
  members: defineAsyncComponent(() => import('../admin/Members.vue')),
  training: defineAsyncComponent(() => import('../admin/Training.vue')),
  problems: defineAsyncComponent(() => import('../admin/Problems.vue')),
  'cf-practice': defineAsyncComponent(() => import('../admin/CfPractice.vue')),
  contests: defineAsyncComponent(() => import('../admin/Contests.vue')),
  'sync-center': defineAsyncComponent(() => import('../admin/SyncWorkspace.vue')),
  moderation: defineAsyncComponent(() => import('../admin/Moderation.vue')),
  email: defineAsyncComponent(() => import('../admin/Email.vue')),
  settings: defineAsyncComponent(() => import('../admin/Settings.vue')),
  wiki: defineAsyncComponent(() => import('../admin/Wiki.vue')),
};
const section = computed(() =>
  Object.hasOwn(sections, route.query.section) ? route.query.section : 'accounts',
);

const icons = {
  accounts: '▤',
  members: '◉',
  training: '◎',
  problems: '▦',
  'cf-practice': '⌘',
  contests: '◈',
  'sync-center': '⇄',
  announcements: '◈',
  moderation: '☷',
  email: '✉',
  settings: '⚙',
  wiki: '▧',
  'tag-management': '▧',
};
const GROUP_TITLES = {
  accounts: '账户与成员',
  members: '账户与成员',
  training: '训练与题目',
  problems: '训练与题目',
  'cf-practice': '训练与题目',
  contests: '训练与题目',
  'sync-center': '训练与题目',
  announcements: '社区与系统',
  moderation: '社区与系统',
  email: '社区与系统',
  settings: '社区与系统',
  wiki: '社区与系统',
};
const groups = computed(() => {
  const out = [];
  for (const [key, label] of Object.entries(sections)) {
    if (key === 'problems' || key === 'contests') continue;
    const title = GROUP_TITLES[key] || '其他';
    let group = out.find((item) => item.title === title);
    if (!group) {
      group = { title, items: [] };
      out.push(group);
    }
    group.items.push({ key, label });
  }
  const training = out.find((group) => group.title === '训练与题目');
  if (training) {
    training.items.push({
      key: 'tag-management',
      label: '标签管理',
      to: '/admin.html?section=problems&action=manual',
    });
  }
  return out;
});
const activeGroup = computed(() => GROUP_TITLES[section.value] || '其他');
const overview = computed(
  () =>
    (section.value === 'accounts' && !['open', 'import'].includes(route.query.tab)) ||
    activeGroup.value === '训练与题目' ||
    activeGroup.value === '社区与系统',
);
const selectedTab = computed(() =>
  section.value === 'problems' && route.query.action === 'manual'
    ? 'tag-management'
    : section.value,
);
const currentItems = computed(
  () => groups.value.find((group) => group.title === activeGroup.value)?.items || [],
);
let leaveGuard = () => true;
provide('registerLeaveGuard', (handler) => {
  leaveGuard = handler;
  return () => {
    if (leaveGuard === handler) leaveGuard = () => true;
  };
});
onBeforeRouteLeave((to) => leaveGuard(to));
onBeforeRouteUpdate((to) => {
  if (
    (to.query.section || 'accounts') !== section.value ||
    (section.value === 'training' && to.fullPath !== route.fullPath) ||
    (section.value === 'accounts' &&
      (to.query.tab !== route.query.tab || to.query.import_id !== route.query.import_id))
  )
    return leaveGuard(to);
});
onMounted(async () => {
  try {
    const preferences = await api('/ui/preferences');
    document.documentElement.style.setProperty('--font-scale', preferences.font_scale || 1);
  } catch (e) {
    showError(e);
  }
});
</script>
<template>
  <main
    class="admin-home-layout"
    :class="{
      'wiki-workspace': section === 'wiki',
      'manage-shell': overview,
      'training-section': activeGroup === '训练与题目',
    }"
  >
    <div v-if="overview" class="manage-heading">
      <h1>{{ activeGroup }}</h1>
      <RouterLink
        class="btn primary"
        v-if="section === 'accounts'"
        to="/admin.html?section=accounts&tab=open"
        ><span aria-hidden="true">＋</span> 开通账号</RouterLink
      >
      <button
        type="button"
        class="btn primary"
        v-if="section === 'training' && !route.query.task_id"
        @click="
          $router.push({
            path: '/admin.html',
            query: {
              ...route.query,
              section: 'training',
              task_id: 'new',
              tab: 'edit',
              step: 1,
              page: undefined,
            },
          })
        "
      >
        ＋ 新建训练任务
      </button>
    </div>
    <header v-else class="forum-welcome admin-welcome">
      <div class="industrial-hero-dots" aria-hidden="true"></div>
      <div class="industrial-hero-copy">
        <span class="forum-kicker">ACM FOREVER / 管理工作台</span>
        <h1>{{ sections[section] }}</h1>
        <p>维护成员、训练与社区，让每一项管理工作都清楚、有序。</p>
      </div>
      <div class="industrial-hero-bottom" aria-hidden="true">
        <span>管理工作台</span><span>学习 / 训练 / 社区</span>
      </div>
    </header>
    <div class="admin-nav-row">
      <nav :class="overview ? 'manage-tabs' : 'admin-subtabs'" aria-label="功能模块">
        <RouterLink
          v-for="item in currentItems"
          :key="item.key"
          :to="
            item.to || (item.key === 'accounts' ? '/admin.html' : `/admin.html?section=${item.key}`)
          "
          :class="{ active: selectedTab === item.key, 'admin-subtab': !overview }"
          :aria-current="selectedTab === item.key ? 'page' : undefined"
          ><span v-if="!overview" class="admin-subtab-icon" aria-hidden="true">{{
            icons[item.key]
          }}</span
          >{{ item.label }}</RouterLink
        >
      </nav>
    </div>
    <section class="admin-workspace">
      <div class="admin-module">
        <component :is="modules[section]" :key="section" />
      </div>
    </section>
  </main>
</template>
