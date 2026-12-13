<script setup>
import { computed } from 'vue';
import { useRoute } from 'vue-router';
import WikiCategories from '../components/WikiCategories.vue';
import WikiPages from '../components/WikiPages.vue';
const route = useRoute(),
  tab = computed(() => route.query.tab || 'categories');
</script>
<template>
  <div class="wiki-admin">
    <header class="workspace-heading">
      <div>
        <span>知识手册 / WIKI</span>
        <h1>Wiki 管理</h1>
      </div>
      <RouterLink class="btn" to="/wiki.html">阅读 Wiki ↗</RouterLink>
    </header>
    <nav class="workspace-tabs wiki-admin-tabs" aria-label="Wiki 管理分区">
      <RouterLink
        :aria-current="tab === 'categories' ? 'page' : undefined"
        to="/admin.html?section=wiki&tab=categories"
        >分类管理</RouterLink
      ><RouterLink
        :aria-current="tab === 'pages' ? 'page' : undefined"
        to="/admin.html?section=wiki&tab=pages"
        >文章管理</RouterLink
      >
    </nav>
    <WikiCategories v-if="tab === 'categories'" /><WikiPages v-else />
  </div>
</template>
