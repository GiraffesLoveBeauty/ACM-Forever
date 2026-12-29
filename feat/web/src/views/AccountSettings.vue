<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue';
import { auth, useRequests } from '../lib/api.js';
import { setProfile } from '../lib/profile-store.js';
import ProfileQuickEdit from '../components/ProfileQuickEdit.vue';
import EmailReminder from '../components/EmailReminder.vue';
import OjBindings from '../components/OjBindings.vue';

const request = useRequests();
const profile = ref();
const error = ref('');
const validQQ = computed(() => /^[1-9][0-9]{3,11}$/.test(auth.qq_id || ''));
let timer;
async function load() {
  clearTimeout(timer);
  error.value = '';
  try {
    const data = await request('/me/profile', {}, 'settings');
    if (!profile.value) setProfile({ name: data.user.name, avatar_url: data.user.avatar_url });
    profile.value = data;
    if (data.bindings?.some((b) => ['queued', 'running'].includes(b.sync_status)))
      timer = setTimeout(load, 3000);
  } catch (e) {
    if (e.name !== 'AbortError') error.value = e.message;
  }
}
onMounted(() => {
  if (auth.qq_id) load();
});
onBeforeUnmount(() => clearTimeout(timer));
</script>
<template>
  <main class="community-main account-settings">
    <div class="settings-head">
      <h1>账号设置</h1>
      <RouterLink to="/home.html">个人中心 ›</RouterLink>
    </div>
    <p v-if="error" role="alert">{{ error }} <button class="btn" @click="load">重试</button></p>
    <ProfileQuickEdit v-if="profile" :qq="auth.qq_id" :status="profile.user.status" />
    <p v-else-if="auth.qq_id && !error" role="status">正在加载个人资料…</p>
    <section class="security" aria-labelledby="security-title">
      <h2 id="security-title">
        <svg viewBox="0 0 24 24"><path d="M12 3 4 6v5c0 5 8 10 8 10s8-5 8-10V6Z" /></svg>账号安全
      </h2>
      <div class="setting-row">
        <svg viewBox="0 0 24 24">
          <rect x="3" y="5" width="18" height="14" rx="2" />
          <path d="m4 7 8 6 8-6" />
        </svg>
        <div class="info">
          <b>QQ 邮箱</b>
          <template v-if="validQQ">
            <span class="state" :class="{ bound: auth.email_bound }" role="status">{{
              auth.email_bound == null ? '状态暂不可用' : auth.email_bound ? '已绑定' : '未绑定'
            }}</span>
            <small>{{ auth.qq_id }}@qq.com</small>
            <small v-if="auth.email_binding_deadline"
              >请在
              {{
                new Date(auth.email_binding_deadline * 1000).toLocaleString('zh-CN')
              }}
              前绑定，逾期将无法直接登录。</small
            >
          </template>
          <small v-else>当前账号没有可用的 QQ 号，请联系管理员。</small>
        </div>
        <EmailReminder v-if="validQQ && auth.email_bound === false" inline />
      </div>
      <div class="setting-row">
        <svg viewBox="0 0 24 24">
          <rect x="5" y="10" width="14" height="11" rx="2" />
          <path d="M8 10V7a4 4 0 0 1 8 0v3" />
        </svg>
        <div class="info"><b>登录密码</b><small>已设置</small></div>
        <RouterLink class="btn" to="/change-password.html?next=/account-settings.html"
          >修改密码</RouterLink
        >
      </div>
    </section>
    <OjBindings v-if="profile" :bindings="profile.bindings || []" @refresh="load" />
    <RouterLink
      v-if="auth.account_closure_enabled && auth.qq_id"
      class="closure"
      to="/account-closure.html"
      >了解并申请注销账号 ↗</RouterLink
    >
  </main>
</template>
<style scoped>
.account-settings {
  container-type: inline-size;
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 18px;
  color: var(--text);
  padding-bottom: 40px;
}
.settings-head,
.setting-row,
.security h2 {
  display: flex;
  align-items: center;
  gap: 12px;
}
.settings-head {
  justify-content: space-between;
}
.settings-head h1 {
  font-size: 27px;
  margin: 0;
}
.settings-head a {
  color: var(--gh-link, var(--brand));
}
.security {
  background: var(--panel);
  border: 1px solid var(--line);
  border-radius: 12px;
}
.security h2 {
  margin: 0;
  padding: 17px 22px;
  border-bottom: 1px solid var(--line);
  font-size: 17px;
}
.security svg {
  flex: none;
  width: 20px;
  height: 20px;
  stroke: currentColor;
  fill: none;
  stroke-width: 1.7;
  stroke-linejoin: round;
}
.setting-row {
  margin: 0 22px;
  padding: 17px 0;
}
.setting-row + .setting-row {
  border-top: 1px solid var(--line);
}
.setting-row svg {
  color: var(--muted);
  background: color-mix(in srgb, currentColor 9%, transparent);
  box-sizing: border-box;
  width: 40px;
  height: 40px;
  padding: 9px;
  border-radius: 10px;
}
.setting-row:first-of-type svg {
  color: var(--gh-link, var(--brand));
}
.info {
  flex: 1;
  min-width: 0;
  overflow-wrap: anywhere;
}
.info small {
  display: block;
  margin-top: 4px;
  color: var(--muted);
  font-size: 13px;
}
.state {
  display: inline-block;
  font-size: 12px;
  padding: 2px 9px;
  border-radius: 18px;
  margin-left: 8px;
  color: #88460a;
  background: #fff1d5;
}
.bound {
  background: #def7e7;
  color: #16663a;
}
.closure {
  justify-self: end;
  color: var(--muted);
  font-size: 13px;
}
@container (max-width:540px) {
  .settings-head h1 {
    font-size: 22px;
  }
  .setting-row {
    margin-inline: 14px;
    gap: 6px;
    flex-wrap: wrap;
  }
  .setting-row svg {
    display: none;
  }
  .info small {
    font-size: 12px;
  }
  .security h2 {
    padding: 14px;
  }
}
</style>
