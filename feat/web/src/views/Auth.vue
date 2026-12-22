<script setup>
import EmailCode from '../components/EmailCode.vue';
import { ref, computed, onMounted } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { api, auth, setAuth, logoutSession, safeNext } from '../lib/api.js';
const route = useRoute(),
  router = useRouter(),
  identifier = ref(''),
  password = ref(''),
  nextPassword = ref(''),
  confirmation = ref(''),
  busy = ref(false),
  message = ref('');
const changing = computed(() => route.path === '/change-password.html');
const mode = ref('login'),
  options = ref({}),
  code = ref(''),
  name = ref('');
const creating = computed(() => ['register', 'reset'].includes(mode.value));
const headings = {
  login: '欢迎回来',
  register: '创建账号',
  reset: '找回密码',
  bind: '验证 QQ 邮箱',
};
onMounted(async () => {
  if (!changing.value) {
    try {
      options.value = await api('/auth/email-options');
    } catch {
      message.value = '暂时无法获取邮箱服务状态。';
    }
  }
});
function switchMode(value) {
  mode.value = value;
  message.value = code.value = confirmation.value = password.value = '';
}
async function submit() {
  if (busy.value) return;
  busy.value = true;
  message.value = '';
  try {
    if (creating.value) {
      if (password.value !== confirmation.value) throw Error('两次输入的密码不一致。');
      const register = mode.value === 'register';
      await api(register ? '/auth/register' : '/auth/reset-password', {
        method: 'POST',
        body: {
          qq_id: identifier.value,
          password: password.value,
          code: code.value,
          ...(register ? { name: name.value } : {}),
        },
      });
      switchMode('login');
      message.value = register
        ? '注册成功，请使用 QQ 号和密码登录。'
        : '密码已重置，请使用新密码登录。';
      return;
    }
    if (changing.value) {
      if (nextPassword.value !== confirmation.value) throw Error('两次输入的新密码不一致。');
      await api('/auth/change-password', {
        method: 'POST',
        body: { old_password: password.value, new_password: nextPassword.value },
      });
      auth.must_change_password = false;
    } else {
      const data = await api('/auth/login', {
        method: 'POST',
        body: {
          username: identifier.value,
          ...(mode.value === 'bind' ? { email_code: code.value } : {}),
          ...(/^(?:1|\d{4,12})$/.test(identifier.value) ? { qq_id: identifier.value } : {}),
          password: password.value,
        },
      });
      setAuth({ ...data, ...(await api('/auth/me')) }, true);
    }
    const next = safeNext(
      route.query.next,
      changing.value ? (auth.role === 'member' ? '/home.html' : '/admin.html') : '/index.html',
      changing.value ? ['/change-password.html'] : [],
    );
    password.value = '';
    nextPassword.value = '';
    confirmation.value = '';
    await router.push(
      auth.must_change_password ? { path: '/change-password.html', query: { next } } : next,
    );
  } catch (e) {
    if (e.code === 'EMAIL_BINDING_REQUIRED') mode.value = 'bind';
    message.value = e.message;
  } finally {
    busy.value = false;
  }
}
async function logout() {
  try {
    await logoutSession();
    await router.push('/login.html');
  } catch (e) {
    message.value = e.message;
  }
}
</script>
<template>
  <main class="auth-main">
    <form class="card auth-card" @submit.prevent="submit">
      <h1>{{ changing ? '修改密码' : headings[mode] }}</h1>
      <p class="muted">
        {{
          changing || creating
            ? '正式密码为 12–128 位，请避免使用姓名、QQ 或常见密码。'
            : mode === 'bind'
              ? '使用原密码和邮箱验证码完成绑定并登录。'
              : '使用社区账号登录 ACM Forever。'
        }}
      </p>
      <label v-if="!changing"
        >{{ mode === 'login' ? '用户名 / QQ' : 'QQ 号'
        }}<input v-model.trim="identifier" autocomplete="username" required
      /></label>
      <label v-if="mode === 'register'"
        >昵称<input v-model.trim="name" maxlength="100" required
      /></label>
      <EmailCode
        v-if="!changing && mode !== 'login'"
        :key="mode"
        v-model="code"
        :qq="identifier"
        :purpose="mode"
        :disabled="busy"
      />
      <label
        >{{ creating ? '设置新密码' : changing ? '当前密码' : '密码'
        }}<input
          v-model="password"
          type="password"
          :autocomplete="creating ? 'new-password' : 'current-password'"
          :minlength="creating ? 12 : undefined"
          :maxlength="creating ? 128 : undefined"
          required /></label
      ><label v-if="creating"
        >确认密码<input v-model="confirmation" type="password" autocomplete="new-password" required
      /></label>
      <template v-if="changing"
        ><label
          >新密码<input
            v-model="nextPassword"
            type="password"
            autocomplete="new-password"
            minlength="12"
            maxlength="128"
            required /></label
        ><label
          >确认新密码<input
            v-model="confirmation"
            type="password"
            autocomplete="new-password"
            minlength="12"
            maxlength="128"
            required /></label
      ></template>
      <p role="alert">{{ message }}</p>
      <button class="btn primary" :disabled="busy">
        {{
          busy
            ? '正在处理…'
            : changing
              ? '保存新密码'
              : mode === 'register'
                ? '立即注册'
                : mode === 'reset'
                  ? '重置密码'
                  : mode === 'bind'
                    ? '绑定并登录'
                    : '登录'
        }}</button
      ><button v-if="changing" class="btn" type="button" @click="logout">退出登录</button>
      <div v-if="!changing" class="auth-links">
        <button
          v-if="mode !== 'login'"
          type="button"
          class="btn"
          :disabled="busy"
          @click="switchMode('login')"
        >
          返回登录
        </button>
        <template v-else>
          <button
            v-if="options.registration"
            type="button"
            class="btn"
            :disabled="busy"
            @click="switchMode('register')"
          >
            注册账号
          </button>
          <button
            v-if="options.mail"
            type="button"
            class="btn"
            :disabled="busy"
            @click="switchMode('reset')"
          >
            忘记密码
          </button>
        </template>
      </div>
    </form>
  </main>
</template>

<style scoped>
.auth-links {
  display: flex;
  justify-content: space-between;
  gap: 8px;
}
.auth-links:empty {
  display: none;
}
</style>
