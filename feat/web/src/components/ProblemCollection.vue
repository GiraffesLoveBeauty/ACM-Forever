<script setup>
import { computed, reactive, ref, watch } from 'vue';
import { useProblemCollection } from '../lib/problem-collection.js';
import { luoguCollection } from '../lib/luogu-problems.js';
import { collectionTime } from '../lib/problem-filters.js';
import { platformName } from '../lib/training-tasks.js';
import ProblemRangeFilters from './ProblemRangeFilters.vue';
import ProblemSyncSchedule from './ProblemSyncSchedule.vue';
import ProblemDatabaseBrowser from './ProblemDatabaseBrowser.vue';
import ProblemTaskProgress from './ProblemTaskProgress.vue';
const emit = defineEmits(['published']);
const databaseBrowser = ref(null);
const {
  database,
  databaseMessage,
  initializing,
  initialize,
  task,
  message,
  locked,
  submitting,
  cancelling,
  cancel,
  checkTask,
  submit: collectionSubmit,
} = useProblemCollection(() => {
  emit('published');
  return databaseBrowser.value?.refresh();
});
const form = reactive({
  platform: 'atcoder',
  scope: 'contest',
  language: 'en',
  contest_id: '',
  problem_ids: '',
  limit: 20,
  batch_size: 100,
  refresh: false,
  range_mode: 'all',
  start_at: '',
  end_at: '',
  time_basis: '',
});
const full = computed(() => form.scope === 'platform');
const cf = computed(() => form.platform === 'codeforces');
const luogu = computed(() => form.platform === 'luogu');
const nowcoder = computed(() => form.platform === 'nowcoder');
watch(
  () => form.platform,
  (platform, previous) => {
    Object.assign(form, {
      range_mode: 'all',
      start_at: '',
      end_at: '',
      time_basis: platform === 'luogu' ? 'first_seen' : 'contest',
    });
    if (platform === 'nowcoder')
      Object.assign(form, { scope: 'problems', problem_ids: '', batch_size: 100, refresh: false });
    else if (platform === 'luogu')
      Object.assign(form, {
        scope: 'problems',
        language: 'zh-CN',
        limit: 100,
        batch_size: 50,
        problem_ids: '',
      });
    else if (previous === 'luogu' || previous === 'nowcoder')
      Object.assign(form, {
        scope: 'contest',
        language: 'en',
        limit: 20,
        batch_size: 100,
        problem_ids: '',
      });
  },
);
watch(cf, (value) => {
  if (value) form.language = 'en';
});
const active = computed(() => task.value && ['queued', 'running'].includes(task.value.status));

function nowcoderPayload() {
  if (full.value) {
    const batchSize = Number(form.batch_size);
    if (!Number.isInteger(batchSize) || batchSize < 1 || batchSize > 100)
      throw Error('每批处理题数必须为 1–100 的整数。');
    return { platform: 'nowcoder', scope: 'platform', batch_size: batchSize };
  }
  const ids = form.problem_ids
    .trim()
    .split(/[\s,，]+/)
    .filter(Boolean);
  if (!ids.length || ids.length > 100) throw Error('请填写 1–100 个牛客题号。');
  if (ids.some((id) => !/^(?:NC)?[1-9][0-9]{0,8}$/i.test(id)))
    throw Error('请输入 NC 加正整数或纯数字题号，例如 NC330166；不要填写链接。');
  return {
    platform: 'nowcoder',
    scope: 'problems',
    problem_ids: [...new Set(ids.map((id) => id.replace(/^NC/i, '')))],
    refresh: form.refresh,
  };
}

async function submit() {
  if (luogu.value || nowcoder.value) {
    try {
      const payload = nowcoder.value
        ? nowcoderPayload()
        : { ...luoguCollection(form), ...collectionTime(form) };
      await collectionSubmit(payload);
    } catch (cause) {
      message.value = cause.message;
    }
    return;
  }
  const count = Number(full.value ? form.batch_size : form.limit);
  if (!Number.isInteger(count) || count < 1 || count > 100) {
    message.value = '题数必须为 1–100 的整数。';
    return;
  }
  const ids = [
    ...new Set(
      form.problem_ids
        .trim()
        .split(/[\s,，]+/)
        .filter(Boolean),
    ),
  ];
  if (!full.value && ids.length > 100) {
    message.value = '最多指定 100 个题号。';
    return;
  }
  const payload = {
    platform: form.platform,
    scope: form.scope,
    language: cf.value ? 'en' : form.language,
    refresh: form.refresh,
  };
  if (full.value) payload.batch_size = count;
  else
    Object.assign(payload, { contest_id: form.contest_id.trim(), problem_ids: ids, limit: count });
  try {
    await collectionSubmit({ ...payload, ...collectionTime(form) });
  } catch (cause) {
    message.value = cause.message;
  }
}
</script>
<template>
  <ProblemSyncSchedule />
  <section class="admin-section" aria-labelledby="problem-db-heading">
    <div class="admin-section-heading">
      <div>
        <h2 id="problem-db-heading">服务端数据库</h2>
        <p>初始化 SQLite 表结构，保留已有题目与样例。</p>
      </div>
    </div>
    <div class="admin-panel">
      <div class="admin-form-footer">
        <p class="admin-message" role="status">{{ databaseMessage }}</p>
        <button
          id="problem-db-init"
          class="btn admin-button"
          :disabled="initializing"
          @click="initialize"
        >
          {{ initializing ? '正在初始化…' : '初始化数据库' }}
        </button>
      </div>
      <div class="chips">
        <span v-for="row in database?.platforms || []" :key="row.platform" class="chip"
          >{{ platformName(row.platform) }} · 目录 {{ row.total }} 题 · 已采集
          {{ row.collected }} 题 · 失败 {{ row.failed }} 题 · 样例 {{ row.samples }} 组</span
        >
      </div>
    </div>
  </section>
  <section class="admin-section problem-sync" aria-labelledby="problem-sync-heading">
    <div class="admin-section-heading">
      <div>
        <h2 id="problem-sync-heading">拉取题目</h2>
        <p>从公开比赛、洛谷 P 题库或牛客竞赛题库采集题面与样例。</p>
      </div>
      <RouterLink class="admin-jump" to="/admin.html?section=sync-center&tab=queue">
        查看任务队列 →
      </RouterLink>
    </div>
    <div class="admin-panel">
      <form id="problem-sync-form" @submit.prevent="submit">
        <fieldset id="problem-sync-fields" :disabled="locked">
          <div class="admin-create-grid">
            <label
              >平台<select id="sync-platform" v-model="form.platform">
                <option value="atcoder">AtCoder</option>
                <option value="codeforces">Codeforces</option>
                <option value="luogu">洛谷 · 公开 P 题库</option>
                <option value="nowcoder">牛客 · 竞赛题库</option>
              </select></label
            >
            <label
              >拉取范围<select id="sync-scope" v-model="form.scope">
                <template v-if="nowcoder">
                  <option value="problems">指定牛客题号</option>
                  <option value="platform">整个牛客题库</option>
                </template>
                <template v-else-if="luogu"
                  ><option value="problems">指定 P 题号</option>
                  <option value="catalog">仅同步题目目录</option>
                  <option value="platform">同步全部目录、题面与样例</option></template
                >
                <template v-else
                  ><option value="contest">单场比赛</option>
                  <option value="platform">该平台全部题目</option></template
                >
              </select></label
            >
            <label v-if="!nowcoder"
              >题面语言<select id="sync-language" v-model="form.language" :disabled="cf || luogu">
                <option v-if="luogu" value="zh-CN">中文优先</option>
                <template v-else
                  ><option value="en">英文</option>
                  <option value="ja">日文</option></template
                >
              </select></label
            >
            <label v-if="full || (luogu && form.scope === 'catalog')"
              >每批处理题数<input
                id="sync-batch-size"
                v-model.number="form.batch_size"
                type="number"
                min="1"
                max="100"
                step="1"
                required
            /></label>
            <label v-else-if="!luogu && !nowcoder"
              >最多拉取题数<input
                id="sync-limit"
                v-model.number="form.limit"
                type="number"
                min="1"
                max="100"
                step="1"
                required
            /></label>
            <label v-if="!full && !luogu && !nowcoder"
              >比赛 ID<input
                id="sync-contest"
                v-model.trim="form.contest_id"
                required
                maxlength="100"
                :pattern="cf ? '[1-9][0-9]{0,4}' : '[A-Za-z0-9_-]{1,100}'"
                :inputmode="cf ? 'numeric' : 'text'"
                :placeholder="cf ? '例如 1843' : '例如 abc370'"
              /><small>{{
                cf ? '普通公开比赛 ID，暂不支持 Gym。' : '填写 AtCoder 比赛 ID。'
              }}</small></label
            >
            <label v-if="nowcoder && !full"
              >指定牛客题号<input
                id="sync-problems"
                v-model="form.problem_ids"
                required
                maxlength="1600"
                placeholder="例如 NC330166, 330164"
              /><small>填写 1–100 个公开竞赛题库题号，用逗号或空格分隔。</small></label
            >
            <label v-else-if="!full && (!luogu || form.scope === 'problems')"
              >{{ luogu ? '指定 P 题号（必填）' : '指定题号（选填）'
              }}<input
                id="sync-problems"
                v-model="form.problem_ids"
                :required="luogu"
                maxlength="1600"
                :placeholder="
                  luogu ? '例如 P1001, P1002' : cf ? '例如 1843A, 1843B' : '例如 abc370_a, abc370_b'
                "
              /><small>{{
                luogu
                  ? '填写 1–100 个公开 P 题号，用逗号或空格分隔。'
                  : '多个题号用逗号或空格分隔；留空时按比赛题序拉取。'
              }}</small></label
            >
            <label v-if="full && !nowcoder"
              >同步时间范围<select id="sync-range" v-model="form.range_mode">
                <option value="all">全部</option>
                <option value="time">自由选择时间范围</option>
              </select></label
            >
            <ProblemRangeFilters
              v-if="full && !nowcoder && form.range_mode === 'time'"
              :filters="form"
              collection
              @change="Object.assign(form, $event)"
            />
          </div>
          <div class="admin-form-footer">
            <label v-if="!nowcoder || !full" class="admin-toggle"
              ><input id="sync-refresh" v-model="form.refresh" type="checkbox" /><span
                >重新拉取已有题目</span
              ></label
            ><button class="btn primary admin-button" type="submit">
              {{
                submitting
                  ? '提交中…'
                  : active
                    ? '正在拉取…'
                    : luogu
                      ? form.scope === 'catalog'
                        ? '同步题目目录'
                        : full
                          ? '同步目录并补全题面'
                          : '采集指定题目'
                      : nowcoder
                        ? full
                          ? '拉取整个牛客题库'
                          : '采集指定题目'
                        : full
                          ? '拉取该平台全部题目'
                          : '开始拉取'
              }}
            </button>
          </div>
        </fieldset>
      </form>
      <p class="admin-form-note">
        {{
          nowcoder
            ? full
              ? '先同步全部公开题目目录，再逐批补齐题面和样例。首次拉取可能需要数小时，中断后重新拉取会跳过已有题面。'
              : '匿名采集指定牛客竞赛题目，默认跳过已有题面。'
            : luogu
              ? form.scope === 'problems'
                ? '匿名采集指定 P 题目，保留原生难度和标签；默认跳过已有题面。'
                : form.scope === 'catalog'
                  ? '只同步题目目录及原生分类，不拉取正文。目录同步可能持续较长时间。'
                  : '先同步公开 P 题目录，再分批补全全部题面、原生标签、难度和样例，不调用 AI。每批题数不是总量上限；受限或中断会显示剩余数量。'
              : full
                ? '先导入公开题目目录，再自动逐批拉取全部题面与样例；每批题数不是总数量上限。全量采集可能持续数小时，默认跳过已采集题目，再次运行可继续未完成题目。'
                : '默认跳过已采集题目。题数为本次上限；离开页面后后台任务继续执行。'
        }}
      </p>
      <p v-if="message" role="status" aria-live="polite">{{ message }}</p>
      <ProblemTaskProgress v-if="task" :task="task" />
      <div class="chips problem-sync-actions">
        <button class="btn" type="button" :disabled="submitting" @click="checkTask">
          刷新采集状态
        </button>
        <button v-if="active" class="btn" type="button" :disabled="cancelling" @click="cancel">
          {{ cancelling ? '正在取消…' : '取消采集' }}
        </button>
      </div>
    </div>
  </section>
  <ProblemDatabaseBrowser v-if="database?.initialized" ref="databaseBrowser" />
  <section v-else-if="database" class="admin-section">
    <div class="admin-section-heading">
      <div>
        <h2>题库记录</h2>
        <p>初始化 SQLite 数据库后即可浏览已保存的题目与题面。</p>
      </div>
    </div>
  </section>
</template>
