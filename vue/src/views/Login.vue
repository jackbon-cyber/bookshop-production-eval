<template>
  <div class="login-page">
    <div class="poster">
      <h1>多 Agent 图书推荐与阅读规划系统</h1>
      <p>Supervisor 编排 4 个专家 Agent：画像分析 · 检索推荐 · 阅读规划 · 多模态识图</p>
      <ul>
        <li>说一句「两周读完这 3 本书」→ 自动逐日计划与打卡</li>
        <li>拍一张封面 → 视觉识别 + 语义检索回查书库</li>
        <li>零 Key 也能跑：自动降级为本地规则引擎 + 本地向量检索</li>
      </ul>
      <div class="badges">
        <span>FastAPI</span><span>LangGraph</span><span>LangChain Tools</span>
        <span>自研向量库</span><span>Vue3 + Element Plus</span>
      </div>
    </div>

    <el-card class="panel" shadow="never">
      <el-tabs v-model="tab">
        <el-tab-pane label="登录" name="login">
          <el-form ref="loginRef" :model="form" :rules="rules" label-position="top" @keyup.enter="submit">
            <el-form-item label="账号" prop="username">
              <el-input v-model="form.username" size="large" placeholder="admin / reader / alice">
                <template #prefix><el-icon><User /></el-icon></template>
              </el-input>
            </el-form-item>
            <el-form-item label="密码" prop="password">
              <el-input v-model="form.password" type="password" size="large" show-password placeholder="登录密码">
                <template #prefix><el-icon><Lock /></el-icon></template>
              </el-input>
            </el-form-item>
            <el-button type="primary" size="large" class="wide" :loading="loading" @click="submit">进入系统</el-button>
            <div class="quick">
              <span class="bs-sub">快速体验：</span>
              <el-button link type="primary" @click="fill('admin', SEED.admin)">管理员 admin</el-button>
              <el-button link type="primary" @click="fill('reader', SEED.reader)">读者 reader</el-button>
              <el-button link type="primary" @click="fill('alice', SEED.reader)">读者 alice</el-button>
            </div>
          </el-form>
        </el-tab-pane>

        <el-tab-pane label="注册读者" name="register">
          <el-form ref="regRef" :model="form" :rules="regRules" label-position="top" @keyup.enter="submit">
            <el-form-item :label="`账号（≥${limits.minUsername} 位）`" prop="username">
              <el-input v-model="form.username" size="large" maxlength="64" placeholder="用于登录" />
            </el-form-item>
            <el-form-item label="昵称" prop="nickname">
              <el-input v-model="form.nickname" size="large" maxlength="64" placeholder="选填，默认与账号相同" />
            </el-form-item>
            <el-form-item :label="`密码（≥${limits.minPassword} 位）`" prop="password">
              <el-input v-model="form.password" type="password" size="large" show-password maxlength="64" />
            </el-form-item>
            <el-form-item label="确认密码" prop="confirm">
              <el-input v-model="form.confirm" type="password" size="large" show-password maxlength="64" />
            </el-form-item>
            <el-button type="success" size="large" class="wide" :loading="loading" @click="submit">注册并登录</el-button>
          </el-form>
        </el-tab-pane>
      </el-tabs>
      <p class="tip">
        未登录也可浏览<router-link to="/front/hall">图书大厅</router-link>与<router-link to="/front/assistant">AI 助手</router-link>（游客态无画像加权）。
      </p>
    </el-card>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { User, Lock } from '@element-plus/icons-vue'
import { authApi } from '@/api'
import { setLogin } from '@/utils/auth'
import { LIMITS as limits, loadLimits, loginPasswordRule, passwordRule, textRule, usernameRule } from '@/utils/rules'

// 快速体验按钮用的种子口令：不在页面上直接印出明文，改为点一下自动填充
const SEED = { admin: 'admin', reader: '123456' }

const route = useRoute()
const router = useRouter()
const tab = ref('login')
const loading = ref(false)
const loginRef = ref(null)
const regRef = ref(null)
const form = reactive({ username: '', password: '', nickname: '', confirm: '' })

// 修复 DEF-017：注册按后端策略拦在提交前，阈值从 /settings 同步。
// 登录表单只校“填了没”：强度规则仅适用于设置新口令，否则存量短口令账号会被前端锁在门外。
const rules = computed(() => ({
  username: [{ required: true, message: '请输入账号', trigger: 'blur' }],
  password: [loginPasswordRule('密码')]
}))
const regRules = computed(() => ({
  username: [usernameRule('账号')],
  nickname: [textRule('昵称', { max: 64, required: false })],
  password: [passwordRule('密码')],
  confirm: [{
    validator: (rule, value, callback) =>
      value === form.password ? callback() : callback(new Error('两次输入的密码不一致')),
    trigger: 'blur'
  }]
}))

function fill(username, password) {
  tab.value = 'login'
  Object.assign(form, { username, password, nickname: '', confirm: '' })
}

async function submit() {
  const formRef = tab.value === 'login' ? loginRef.value : regRef.value
  if (!formRef) return ElMessage.warning('表单尚未就绪，请重试')
  const valid = await formRef.validate().catch(() => false)
  if (!valid) return ElMessage.warning('请先修正表单中标红项')
  loading.value = true
  try {
    if (tab.value === 'register') {
      await authApi.register({ username: form.username, password: form.password, nickname: form.nickname })
      ElMessage.success('注册成功，已自动登录')
    }
    const data = await authApi.login({ username: form.username, password: form.password, role: '' })
    setLogin(data)
    const target = data.role === 'admin' ? '/manager/dashboard' : route.query.redirect || '/front/hall'
    router.replace(String(target))
  } catch {
    /* 修复 DEF-016：失败原因由拦截器统一 toast，这里不再抛 rejection */
  } finally {
    loading.value = false
  }
}

onMounted(loadLimits)
</script>

<style scoped>
.login-page {
  min-height: 100%;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 48px;
  padding: 30px;
  flex-wrap: wrap;
  background:
    radial-gradient(900px 420px at 12% 8%, #dbe7ff 0%, rgba(219, 231, 255, 0) 70%),
    var(--bs-bg);
}
.poster {
  max-width: 520px;
  color: var(--bs-text);
}
.poster h1 {
  font-size: 30px;
  line-height: 1.35;
  margin: 0 0 12px;
}
.poster p {
  color: var(--bs-text-sub);
  font-size: 15px;
  margin: 0 0 14px;
}
.poster ul {
  padding-left: 20px;
  line-height: 2;
  color: #404a58;
}
.badges {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  margin-top: 18px;
}
.badges span {
  background: #fff;
  border: 1px solid var(--bs-border);
  border-radius: 20px;
  padding: 4px 12px;
  font-size: 12px;
  color: var(--bs-text-sub);
}
.panel {
  width: 380px;
  border-radius: 16px;
  box-shadow: 0 12px 40px rgba(31, 39, 51, 0.1);
}
.wide {
  width: 100%;
}
.quick {
  margin-top: 10px;
  display: flex;
  align-items: center;
  flex-wrap: wrap;
}
.tip {
  text-align: center;
  font-size: 12px;
  color: var(--bs-text-sub);
  margin: 6px 0 0;
}
</style>
