<script setup>
import { computed, ref, watch, onBeforeUnmount } from 'vue';
import { useRequests, date } from '../lib/api.js';
const props = defineProps({ bindings: { type: Array, default: () => [] } });
const emit = defineEmits(['refresh']);
const request = useRequests();

// 各平台存放验证码的公开字段（与后端 binding_service 的提示保持一致）
const VERIFICATION_FIELDS = {
  codeforces: 'Codeforces 设置的 First name（名字）或 Organization（组织）',
  atcoder: 'AtCoder 设置的 Affiliation（所属）',
};
const verificationField = computed(
  () => VERIFICATION_FIELDS[selected.value?.platform] || '个人资料中可编辑的公开字段',
);
const cookie = ref('');
function openCredential(binding) {
  selected.value = binding;
  mode.value = 'credential';
  cookie.value = '';
  error.value = '';
  message.value = '';
}
async function saveCredential() {
  if (busy.value || !selected.value) return;
  busy.value = true;
  error.value = '';
  message.value = '';
  try {
    const data = await request(
      '/me/bindings/' + selected.value.platform + '/credential',
      { method: 'PUT', body: { cookie: cookie.value }, timeoutMs: 20000 },
      'credential-write',
    );
    message.value = data.message || '已保存。';
    cookie.value = '';
    close();
    emit('refresh');
  } catch (e) {
    error.value = e?.message || '保存失败';
  } finally {
    busy.value = false;
  }
}
async function clearCredential(binding) {
  if (busy.value) return;
  if (!confirm(`清除已保存的 ${binding.label} Cookie？之后同步只能拿到题目列表。`)) return;
  busy.value = true;
  error.value = '';
  message.value = '';
  selected.value = binding;
  try {
    await request(
      '/me/bindings/' + binding.platform + '/credential',
      { method: 'DELETE' },
      'credential-write',
    );
    emit('refresh');
  } catch (e) {
    error.value = e?.message || '清除失败';
  } finally {
    busy.value = false;
  }
}
const platformIcons = {
  codeforces: new URL('../assets/oj/codeforces.ico', import.meta.url).href,
  atcoder: new URL('../assets/oj/atcoder.png', import.meta.url).href,
  luogu: new URL('../assets/oj/luogu.ico', import.meta.url).href,
  nowcoder: new URL('../assets/oj/nowcoder.ico', import.meta.url).href,
};
const selected = ref(null),
  mode = ref('verify'),
  account = ref(''),
  password = ref(''),
  confirmed = ref(false),
  challenge = ref(null),
  busy = ref(false),
  message = ref(''),
  error = ref('');
const verifying = computed(() => ['verify', 'verify-current'].includes(mode.value));
const verifyingCurrent = computed(
  () =>
    verifying.value &&
    (challenge.value
      ? sameAccount(challenge.value.account, selected.value?.account)
      : mode.value === 'verify-current'),
);
function sameAccount(first, second) {
  return Boolean(first && second) && first.toLowerCase() === second.toLowerCase();
}
function needsCurrentVerification(binding) {
  return (
    binding.self_service &&
    binding.account &&
    binding.provenance?.source === 'admin_import' &&
    !binding.provenance.owner_verified_at
  );
}
function close() {
  selected.value = null;
  password.value = '';
  confirmed.value = false;
  challenge.value = null;
  account.value = '';
}
function open(binding, action) {
  close();
  selected.value = binding;
  mode.value = action;
  const pending = binding.verification;
  const pendingCurrent = sameAccount(pending?.account, binding.account);
  challenge.value =
    ['verify', 'verify-current'].includes(action) &&
    (action === 'verify-current') === pendingCurrent
      ? pending
      : null;
  account.value = challenge.value?.account || (action === 'verify-current' ? binding.account : '');
  message.value = '';
  error.value = '';
}
async function perform(action, body = {}, method = 'POST') {
  if (busy.value || !selected.value) return;
  busy.value = true;
  error.value = '';
  message.value = '';
  try {
    const data = await request(
      '/me/bindings/' + selected.value.platform + (action ? '/' + action : ''),
      { method, body, timeoutMs: 25000 },
      'binding-write',
    );
    if (action === 'verification') {
      challenge.value = data;
      account.value = data.account;
    } else {
      message.value = data.message;
      close();
    }
    password.value = '';
    emit('refresh');
  } catch (e) {
    password.value = '';
    if (e.name !== 'AbortError') error.value = e.message;
  } finally {
    busy.value = false;
  }
}
function confirmBinding() {
  perform('confirm', {
    verification_id: challenge.value.verification_id,
    password: password.value,
    confirmed: confirmed.value,
    current_account: selected.value.account,
  });
}
function removeBinding() {
  perform(
    '',
    {
      password: password.value,
      confirmed: confirmed.value,
      current_account: selected.value.account,
    },
    'DELETE',
  );
}
watch(
  () => props.bindings,
  (bindings) => {
    if (
      selected.value &&
      bindings.find((item) => item.platform === selected.value.platform)?.account !==
        selected.value.account
    )
      close();
  },
);
onBeforeUnmount(close);
</script>
<template>
  <section class="community-panel oj-bindings" aria-labelledby="oj-bindings-heading">
    <div class="panel-heading binding-panel-heading">
      <h2 id="oj-bindings-heading">OJ 绑定与同步</h2>
      <button class="btn" :disabled="busy" @click="emit('refresh')">刷新状态</button>
    </div>
    <p v-if="message" class="binding-feedback" role="status">{{ message }}</p>
    <p v-if="error" class="binding-feedback binding-feedback-error" role="alert">{{ error }}</p>
    <p class="muted binding-intro">
      绑定核验只需修改 OJ 的公开资料，不需要 OJ 登录密码。改绑验证失败时保留原账号与数据。
    </p>
    <div class="profile-binding-grid oj-binding-grid">
      <div v-for="binding in bindings" :key="binding.platform" class="binding-card">
        <div class="binding-card-heading">
          <div class="binding-platform-name">
            <img
              v-if="platformIcons[binding.platform]"
              class="binding-platform-icon"
              :src="platformIcons[binding.platform]"
              width="26"
              height="26"
              alt=""
            />
            <h3>{{ binding.label }}</h3>
          </div>
          <span class="binding-state" :class="binding.binding_status">
            {{ { unbound: '未绑定', pending: '待验证', bound: '已绑定' }[binding.binding_status] }}
          </span>
        </div>
        <div class="binding-summary">
          <div class="binding-summary-main">
            <b class="binding-account">{{ binding.account || '尚未绑定 OJ 账号' }}</b>
            <p class="binding-sync-message">{{ binding.message }}</p>
          </div>
          <div class="binding-summary-meta">
            <small class="binding-last-sync"
              >最近成功同步：{{ date(binding.last_success_at) }}</small
            >
            <p v-if="binding.provenance?.source === 'admin_import'" class="muted binding-footnote">
              管理员导入录入，尚未完成本人归属核验；同步状态与归属核验分别记录。
            </p>
            <p
              v-else-if="binding.provenance?.source === 'member_verified'"
              class="muted binding-footnote"
            >
              已通过本人归属核验。
            </p>
            <p v-if="binding.platform === 'luogu'" class="muted binding-footnote">
              {{
                binding.credential_set
                  ? '已保存你的洛谷 Cookie，同步时会读取提交时间与难度。'
                  : '洛谷需要你的 Cookie 才能读到提交时间与难度；不设置时只同步题目列表。'
              }}
            </p>
            <p v-if="!binding.self_service" class="muted binding-footnote">
              该平台的网页归属验证尚未开放，绑定或改绑请联系管理员。
            </p>
          </div>
        </div>
        <div v-if="binding.self_service || binding.account" class="chips binding-actions">
          <button
            v-if="needsCurrentVerification(binding)"
            class="btn"
            :disabled="busy"
            @click="open(binding, 'verify-current')"
          >
            核验当前账号
          </button>
          <button
            v-if="binding.self_service"
            class="btn"
            :disabled="busy"
            @click="open(binding, 'verify')"
          >
            {{
              binding.verification && !sameAccount(binding.verification.account, binding.account)
                ? '继续验证 / 重新申请'
                : binding.account
                  ? '改绑账号'
                  : '绑定账号'
            }}
          </button>
          <template v-if="binding.account"
            ><button class="btn" :disabled="busy" @click="open(binding, 'unbind')">解绑</button
            ><button
              class="btn"
              :disabled="busy || ['queued', 'running'].includes(binding.sync_status)"
              @click="open(binding, 'sync')"
            >
              同步记录
            </button></template
          >
        </div>
        <div v-if="binding.platform === 'luogu'" class="chips binding-actions">
          <button class="btn" :disabled="busy" @click="openCredential(binding)">
            {{ binding.credential_set ? '更新 Cookie' : '设置 Cookie' }}
          </button>
          <button
            v-if="binding.credential_set"
            class="btn"
            :disabled="busy"
            @click="clearCredential(binding)"
          >
            清除 Cookie
          </button>
        </div>
      </div>
    </div>
    <section
      v-if="selected && mode === 'credential'"
      class="card binding-operation"
      aria-labelledby="binding-operation-heading"
    >
      <div class="binding-operation-heading">
        <h3 id="binding-operation-heading">{{ selected.label }} · 同步 Cookie</h3>
        <button class="btn" :disabled="busy" @click="close">取消</button>
      </div>
      <form class="credential-form" @submit.prevent="saveCredential">
        <label>
          洛谷 Cookie
          <textarea
            v-model.trim="cookie"
            class="credential-input"
            rows="4"
            required
            placeholder="__client_id=...; _uid=..."
            spellcheck="false"
          />
        </label>
        <button class="btn primary" :disabled="busy">{{ busy ? '保存中…' : '保存 Cookie' }}</button>
      </form>
      <p class="muted">
        从浏览器开发者工具 → 网络 → 任意 luogu.com.cn 请求 → 请求头 Cookie 整行复制，需包含
        <code>__client_id</code> 与 <code>_uid</code>。
      </p>
      <p class="muted">Cookie 等同于登录凭据，只用于同步你的洛谷记录。</p>
    </section>
    <section
      v-if="selected && mode !== 'credential'"
      class="card binding-operation"
      aria-labelledby="binding-operation-heading"
    >
      <div class="binding-operation-heading">
        <h3 id="binding-operation-heading">
          {{ selected.label }} ·
          {{
            {
              verify: verifyingCurrent
                ? '核验当前账号'
                : selected.account
                  ? '验证新账号'
                  : '首次绑定',
              'verify-current': '核验当前账号',
              unbind: '确认解绑',
              sync: '同步本人记录',
            }[mode]
          }}
        </h3>
        <button class="btn" :disabled="busy" @click="close">取消</button>
      </div>
      <template v-if="verifying">
        <p v-if="verifyingCurrent" role="note">
          仅核验当前账号的本人归属，保留现有绑定、AC、提交证据和训练挑战；核验成功后按现有流程同步记录。
        </p>
        <form
          class="binding-verification-form"
          @submit.prevent="perform('verification', { account })"
        >
          <label
            >{{ mode === 'verify-current' ? '当前账号' : '新账号'
            }}<input
              v-model.trim="account"
              :readonly="mode === 'verify-current'"
              required
              maxlength="64"
              autocomplete="off" /></label
          ><button class="btn primary" :disabled="busy">
            {{ busy ? '处理中…' : '申请验证码' }}
          </button>
        </form>
        <div v-if="challenge" class="binding-challenge">
          <p>
            请将验证码 <code>{{ challenge.code }}</code> 保存到 {{ verificationField }}，然后确认验证。
          </p>
          <p>
            目标账号：{{ challenge.account }} · 有效至
            {{ date(challenge.expires_at) }}。重新申请将使旧验证失效。
          </p>
        </div>
      </template>
      <template v-if="mode === 'unbind' || (verifying && selected.account && challenge)">
        <p v-if="!verifyingCurrent" role="note">
          当前账号：{{ selected.account }}。解绑或成功改绑会清理该平台的
          AC、提交证据及同步状态，并结束该平台进行中的训练挑战；收藏与历史学习资料保留，其他平台不受影响。
        </p>
        <label class="binding-password"
          >当前登录密码<input
            v-model="password"
            type="password"
            autocomplete="current-password"
            maxlength="256"
        /></label>
        <label class="binding-confirmation"
          ><input v-model="confirmed" type="checkbox" />{{
            verifyingCurrent ? '我确认核验当前账号的归属' : '我已确认平台、账号和以上数据影响'
          }}</label
        >
      </template>
      <button
        v-if="verifying && challenge"
        class="btn primary"
        :disabled="busy || (Boolean(selected.account) && (!password || !confirmed))"
        @click="confirmBinding"
      >
        {{ busy ? '验证中…' : verifyingCurrent ? '确认核验' : '确认验证并绑定' }}
      </button>
      <button
        v-if="mode === 'unbind'"
        class="btn primary"
        :disabled="busy || !password || !confirmed"
        @click="removeBinding"
      >
        确认解绑
      </button>
      <template v-if="mode === 'sync'"
        ><p>仅同步本人 {{ selected.label }} 记录。已有记录在失败时保留。</p>
        <button class="btn primary" :disabled="busy" @click="perform('sync')">
          开始同步
        </button></template
      >
    </section>
  </section>
</template>

<style scoped>
.oj-bindings.community-panel {
  min-width: 0;
  border-radius: 10px;
  box-shadow: none;
}
.oj-bindings .binding-panel-heading,
.binding-card-heading,
.binding-operation-heading {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}
.oj-bindings .binding-panel-heading h2 {
  margin: 0;
  color: var(--text);
  font-size: 16px;
  font-weight: 650;
  letter-spacing: -0.02em;
}
.oj-bindings .binding-intro {
  margin: 10px 0 14px;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.8;
}
.oj-bindings .oj-binding-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 0;
  border-top: 1px solid var(--line);
}
.oj-bindings .binding-operation {
  min-width: 0;
  padding: 18px;
  border: 1px solid var(--line);
  border-radius: 7px;
  background: var(--panel);
  box-shadow: none;
  overflow-wrap: anywhere;
}
.oj-bindings .binding-card {
  display: grid;
  grid-template-columns: 180px minmax(0, 1fr) auto;
  align-items: center;
  gap: 18px;
  min-width: 0;
  padding: 15px 0;
  border: 0;
  border-bottom: 1px solid var(--line);
  border-radius: 0;
  background: transparent;
  box-shadow: none;
  overflow-wrap: anywhere;
}
.oj-bindings .binding-card:last-child {
  border-bottom: 0;
  padding-bottom: 0;
}
.binding-card-heading {
  display: grid;
  grid-template-columns: minmax(0, 120px) max-content;
  justify-content: start;
  gap: 8px;
}
.binding-platform-name {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}
.binding-platform-icon {
  flex: none;
  width: 26px;
  height: 26px;
  padding: 3px;
  border: 1px solid var(--line);
  border-radius: 5px;
  background: #fff;
  object-fit: contain;
}
.oj-bindings .binding-card:hover {
  border-color: var(--line);
  transform: none;
  box-shadow: none;
}
.binding-card-heading h3,
.binding-operation-heading h3 {
  margin: 0;
  color: var(--text);
  font-size: 14px;
  font-weight: 650;
  line-height: 1.6;
}
.binding-state {
  display: inline-flex;
  flex: none;
  justify-self: start;
  align-items: center;
  min-height: 23px;
  padding: 1px 8px;
  border: 1px solid var(--line);
  border-radius: 20px;
  background: var(--subtle-bg, var(--bg));
  color: var(--muted);
  font-size: 11px;
  line-height: 1.5;
  white-space: nowrap;
}
.binding-state.bound {
  border-color: color-mix(in srgb, var(--gh-link, var(--brand)) 25%, var(--line));
  background: color-mix(in srgb, var(--gh-link, var(--brand)) 7%, var(--panel));
  color: var(--gh-link, var(--brand));
}
.binding-state.pending {
  color: var(--gh-attention, var(--muted));
}
.binding-account {
  margin: 0;
  color: var(--text);
  font-size: 13px;
  font-weight: 600;
  line-height: 1.6;
}
.binding-sync-message {
  margin: 0;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.7;
}
.binding-last-sync {
  color: var(--muted);
  font-size: 11px;
  line-height: 1.7;
}
.binding-summary {
  min-width: 0;
}
.binding-summary-main,
.binding-summary-meta {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 4px 12px;
  min-width: 0;
}
.binding-summary-meta {
  gap: 3px 12px;
  margin-top: 4px;
}
.oj-bindings .binding-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 7px;
  justify-content: flex-end;
  max-width: 310px;
  margin: 0;
}
.oj-bindings .btn {
  min-height: 32px;
  padding: 5px 11px;
  border-radius: 6px;
  font-size: 12px;
  white-space: normal;
  line-height: 1.6;
}
.binding-footnote {
  margin: 0;
  color: var(--muted);
  font-size: 11px;
  line-height: 1.8;
}
.binding-footnote + .binding-footnote {
  margin-top: 0;
}
.binding-feedback {
  margin: 14px 0 0;
  padding: 10px 12px;
  border: 1px solid var(--line);
  border-radius: 6px;
  background: var(--subtle-bg, var(--bg));
  color: var(--text);
  font-size: 13px;
  line-height: 1.7;
}
.binding-feedback-error {
  border-color: color-mix(in srgb, var(--gh-attention, var(--muted)) 45%, var(--line));
}
.oj-bindings .binding-operation {
  margin-top: 16px;
  background: var(--subtle-bg, var(--bg));
}
.binding-operation-heading {
  margin-bottom: 16px;
}
.binding-operation p {
  margin: 12px 0;
  color: var(--muted);
  font-size: 13px;
  line-height: 1.8;
}
.binding-verification-form {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  gap: 10px;
  margin: 0;
}
.binding-verification-form > label,
.binding-password {
  display: flex;
  flex: 1 1 220px;
  flex-direction: column;
  gap: 6px;
  min-width: 0;
  max-width: 420px;
  color: var(--text);
  font-size: 12px;
}
.oj-bindings .binding-operation input:not([type='checkbox']) {
  box-sizing: border-box;
  width: 100%;
  min-width: 0;
  min-height: 36px;
  border-radius: 6px;
  background: var(--panel);
  box-shadow: none;
  font-size: 13px;
}
.binding-operation .binding-challenge {
  margin-top: 16px;
  padding: 0 14px;
  border: 1px solid var(--line);
  border-radius: 6px;
  background: var(--panel);
}
.binding-challenge code {
  white-space: normal;
  overflow-wrap: anywhere;
}
.binding-confirmation {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  margin: 12px 0 16px;
  color: var(--text);
  font-size: 12px;
  line-height: 1.8;
}
.oj-bindings .binding-confirmation input[type='checkbox'] {
  flex: none;
  width: 15px;
  height: 15px;
  min-height: 15px;
  padding: 0;
  margin: 3px 0 0;
  accent-color: var(--gh-link, var(--brand));
  box-shadow: none;
}
.oj-bindings :is(button, input):focus-visible {
  outline: 2px solid var(--gh-link, var(--brand));
  outline-offset: 3px;
}
@media (max-width: 680px) {
  .oj-bindings .binding-operation {
    padding: 15px;
  }
  .oj-bindings .binding-card {
    grid-template-columns: minmax(0, 1fr);
    gap: 9px;
    padding: 14px 0;
  }
  .oj-bindings .binding-actions {
    justify-content: flex-start;
    max-width: none;
  }
}
@container personal-center (max-width: 900px) {
  .oj-bindings .binding-card {
    grid-template-columns: 180px minmax(0, 1fr);
    gap: 10px 16px;
  }
  .oj-bindings .binding-actions {
    grid-column: 2;
    justify-content: flex-start;
    max-width: none;
  }
}
@container personal-center (max-width: 600px) {
  .oj-bindings .binding-card {
    grid-template-columns: minmax(0, 1fr);
    gap: 9px;
    padding: 14px 0;
  }
  .oj-bindings .binding-actions {
    grid-column: 1;
    justify-content: flex-start;
    max-width: none;
  }
}
@media (max-width: 400px) {
  .binding-verification-form {
    align-items: stretch;
    flex-direction: column;
  }
  .binding-verification-form > label {
    flex-basis: auto;
  }
}
.credential-form {
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin: 10px 0 6px;
  align-items: flex-start;
}
.credential-form label {
  display: flex;
  flex-direction: column;
  gap: 6px;
  width: 100%;
  font-size: 13px;
  color: var(--gh-fg-muted, #566b6a);
}
.credential-input {
  width: 100%;
  min-height: 84px;
  padding: 10px 12px;
  border: 1px solid var(--gh-border, #d5dfda);
  border-radius: 8px;
  background: var(--gh-panel, #fffefa);
  color: var(--gh-fg, #1d3738);
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 12px;
  line-height: 1.5;
  resize: vertical;
}
</style>
