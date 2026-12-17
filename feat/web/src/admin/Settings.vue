<script setup>
import { ref, reactive, inject, onMounted } from 'vue';
import { useRequests, notify, showError } from '../lib/api.js';
const request = useRequests(),
  font = ref(1),
  time = ref(''),
  group = ref(''),
  qq = ref(''),
  admins = reactive({ root: [], admins: [], can_manage: false });
async function save(path, body, message) {
  try {
    const data = await request(path, { method: 'PUT', body });
    notify(message);
    return data;
  } catch (e) {
    showError(e);
  }
}
async function appearance() {
  if (await save('/ui/preferences', { font_scale: font.value }, '字号已保存'))
    document.documentElement.style.setProperty('--font-scale', font.value);
}
function add() {
  const value = qq.value.trim();
  if (!/^\d{4,12}$/.test(value)) return notify('请输入有效 QQ 号。');
  if (!admins.admins.includes(value) && !admins.root.includes(value)) admins.admins.push(value);
  qq.value = '';
}
async function bot() {
  const data = await save('/admins', { admins: admins.admins }, 'QQBot 管理员已保存');
  if (data) Object.assign(admins, data);
}
async function report(disable = false) {
  if (
    await save(
      '/settings/contest-report',
      { time: disable ? '' : time.value },
      disable ? '比赛播报已关闭' : '比赛播报时间已保存',
    )
  )
    if (disable) time.value = '';
}
onMounted(async () => {
  const results = await Promise.allSettled([
    request('/ui/preferences'),
    request('/settings/contest-report'),
    request('/admins'),
  ]);
  for (const [i, result] of results.entries()) {
    if (result.status === 'rejected') {
      showError(result.reason);
      continue;
    }
    if (i === 0) font.value = result.value.font_scale || 1;
    if (i === 1) {
      time.value = result.value.time || '';
      group.value = result.value.group_id || '';
    }
    if (i === 2) Object.assign(admins, result.value);
  }
});
</script>
<template>
  <div class="system-settings">
    <section class="admin-panel">
      <h2>外观</h2>
      <form class="filters" @submit.prevent="appearance">
        <label
          >字号比例<input
            v-model="font"
            type="number"
            min="0.8"
            max="1.5"
            step="0.05"
            required /></label
        ><button class="btn primary">保存字号</button>
      </form>
    </section>
    <section class="admin-panel">
      <h2>Codeforces 比赛播报</h2>
      <form class="filters" @submit.prevent="report()">
        <label>每日播报时间（北京时间）<input v-model="time" type="time" required /></label
        ><button class="btn primary">保存时间</button
        ><button class="btn" type="button" @click="report(true)">关闭播报</button>
      </form>
      <p class="setting-status">通知群　{{ group || '未配置' }}</p>
    </section>
    <section class="admin-panel">
      <div class="setting-title">
        <h2>QQBot 管理员</h2>
        <span v-if="!admins.can_manage" class="setting-badge">只读</span>
      </div>
      <p class="setting-status">QQBot Root　{{ admins.root.join('、') || '未配置' }}</p>
      <p v-if="!admins.admins.length && !admins.can_manage" class="setting-status">
        暂无其他管理员
      </p>
      <div v-for="id in admins.admins" :key="id" class="list-item">
        <span>QQ {{ id }}</span
        ><button
          v-if="admins.can_manage"
          class="btn"
          @click="admins.admins = admins.admins.filter((value) => value !== id)"
        >
          移除
        </button>
      </div>
      <form v-if="admins.can_manage" class="filters" @submit.prevent="add">
        <label>管理员 QQ<input v-model="qq" inputmode="numeric" placeholder="4–12 位数字" /></label
        ><button class="btn">添加到名单</button>
        <button type="button" class="btn primary" @click="bot">保存名单</button>
      </form>
    </section>
  </div>
</template>
