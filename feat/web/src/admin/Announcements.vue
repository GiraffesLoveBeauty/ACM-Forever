<script setup>
import { ref, inject, onUnmounted, nextTick } from 'vue';
import { date, notify, showError } from '../lib/api.js';
import { categories, useAnnouncements } from '../lib/announcements.js';
const { items, loading, error, load, request } = useAnnouncements();
const draft = ref(),
  busy = ref(false),
  first = ref(),
  warning = ref('');
let initial = '';
function canLeave() {
  return (
    !busy.value &&
    (!draft.value || initial === JSON.stringify(draft.value) || confirm('放弃尚未保存的公告修改？'))
  );
}
const unregister = inject('registerLeaveGuard')(canLeave);
onUnmounted(unregister);
async function edit(item) {
  busy.value = true;
  warning.value = '';
  try {
    draft.value = item
      ? await request('/announcements/' + item.id)
      : {
          title: '',
          publisher: 'ACM 竞赛队',
          category: '训练',
          summary: '',
          body: '',
          events: [],
          pinned: false,
        };
    initial = JSON.stringify(draft.value);
    await nextTick();
    first.value?.focus();
  } catch (e) {
    showError(e);
  } finally {
    busy.value = false;
  }
}
async function save(method, item) {
  if (busy.value) return;
  if (method === 'DELETE' && !confirm('确定永久删除「' + item.title + '」及其日程？')) return;
  const body =
    method === 'PATCH'
      ? { version: item.version, pinned: !item.pinned }
      : method === 'DELETE'
        ? { version: item.version }
        : item;
  const prior = items.value.find((row) => row.pinned);
  if (body.pinned && prior && prior.id !== item.id && !confirm('置顶后「' + prior.title + '」将取消置顶，是否继续？'))
    return;
  busy.value = true;
  warning.value = '';
  try {
    const payload = body.pinned
      ? { ...body, expected_pin: prior ? { id: prior.id, version: prior.version } : null }
      : body;
    await request('/announcements' + (item.id ? '/' + item.id : ''), { method, body: payload });
    draft.value = null;
    notify(
      {
        POST: '公告已发布',
        PUT: '公告已更新',
        DELETE: '公告已删除',
        PATCH: body.pinned ? '已置顶' : '已取消置顶',
      }[method],
    );
    await load();
  } catch (e) {
    if (e.name !== 'AbortError') warning.value = e.message;
    if ([404, 409].includes(e.status)) await load();
  } finally {
    busy.value = false;
  }
}
</script>
<template>
  <section class="ann-admin card">
    <div class="actions">
      <h2>{{ draft ? (draft.id ? '编辑公告' : '发布公告') : '公告管理' }}</h2>
      <button v-if="!draft" class="btn primary" :disabled="busy || loading" @click="edit()">
        ＋ 发布公告
      </button>
    </div>
    <p v-if="error" role="alert">{{ error }} <button class="btn" @click="load">重新加载</button></p>
    <form v-if="draft" @submit.prevent="save(draft.id ? 'PUT' : 'POST', draft)">
      <label>标题<input ref="first" v-model.trim="draft.title" required maxlength="100" /></label>
      <div class="pair">
        <label
          >分类<select v-model="draft.category">
            <option v-for="c in categories" :key="c">{{ c }}</option>
          </select></label
        >
        <label>发布方<input v-model.trim="draft.publisher" required maxlength="30" /></label>
      </div>
      <label
        >置顶摘要（选填）<input
          v-model.trim="draft.summary"
          maxlength="150"
          placeholder="在首页横幅中展示关键信息"
      /></label>
      <label
        >正文<textarea v-model="draft.body" required maxlength="20000" rows="8"></textarea>
      </label>
      <div class="actions">
        <b>近期日程（北京时间，选填）</b
        ><button
          type="button"
          class="btn"
          :disabled="draft.events.length >= 12"
          @click="draft.events.push({ label: '', at: '' })"
        >
          ＋ 添加日程
        </button>
      </div>
      <div v-for="(event, i) in draft.events" :key="i" class="event">
        <input
          v-model.trim="event.label"
          required
          aria-label="日程名称"
          placeholder="日程名称"
          maxlength="40"
        />
        <input v-model="event.at" type="datetime-local" required aria-label="日程时间" />
        <button class="btn" type="button" @click="draft.events.splice(i, 1)">移除</button>
      </div>
      <label class="check"><input type="checkbox" v-model="draft.pinned" />置顶到首页横幅</label>
      <p v-if="warning" role="alert">{{ warning }}</p>
      <div class="actions">
        <button type="submit" class="btn primary" :disabled="busy">
          {{ draft.id ? '保存修改' : '确认发布' }}
        </button>
        <button class="btn" type="button" :disabled="busy" @click="canLeave() && (draft = null)">
          取消
        </button>
      </div>
    </form>
    <template v-else>
      <p v-if="warning" role="alert">{{ warning }}</p>
      <p v-if="loading">正在加载公告…</p>
      <p v-else-if="!items.length && !error">暂无公告。发布后，所有访客均可在首页查看。</p>
      <article v-for="item in items" :key="item.id">
        <div>
          <strong><span v-if="item.pinned">置顶　</span>{{ item.title }}</strong>
          <div class="muted">
            {{ item.category }} · {{ item.publisher }} · {{ date(item.created_at) }}
          </div>
        </div>
        <div class="actions">
          <button class="btn" :disabled="busy" @click="edit(item)">编辑</button>
          <button class="btn" :disabled="busy" @click="save('PATCH', item)">
            {{ item.pinned ? '取消置顶' : '置顶' }}
          </button>
          <button class="btn danger" :disabled="busy" @click="save('DELETE', item)">删除</button>
        </div>
      </article>
    </template>
  </section>
</template>
<style scoped>
.ann-admin {
  padding: 22px;
  overflow-wrap: anywhere;
}
.actions,
article,
.event,
.pair {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.actions h2 {
  margin: 0 auto 0 0;
  font-size: 19px;
}
.ann-admin > .actions {
  margin-bottom: 18px;
}
article {
  justify-content: space-between;
  padding: 18px 0;
  border-top: 1px solid var(--gh-border);
}
article strong {
  font-size: 15px;
}
article span {
  color: var(--gh-link);
}
article .muted {
  font-size: 13px;
  margin-top: 4px;
}
form,
label {
  display: grid;
  gap: 7px;
  min-width: 0;
}
form {
  gap: 16px;
  max-width: 820px;
}
.pair label,
.event input {
  flex: 1 1 220px;
  min-width: 0;
}
label :is(input:not([type='checkbox']), textarea, select) {
  width: 100%;
  min-width: 0;
}
.check {
  display: flex;
  align-items: center;
}
.check input {
  width: 16px;
  height: 16px;
}
[role='alert'] {
  color: var(--gh-danger);
}
@media (max-width: 600px) {
  .ann-admin {
    padding: 14px;
  }
}
</style>
