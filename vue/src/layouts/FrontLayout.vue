<template>
  <div class="front-layout">
    <header class="nav">
      <div class="nav-inner">
        <div class="brand" @click="router.push('/front/hall')">
          <el-icon size="20"><Reading /></el-icon>
          <span>书海导航</span>
          <em>多 Agent 推荐 · 阅读规划</em>
        </div>

        <nav class="tabs">
          <router-link v-for="item in menus" :key="item.path" :to="item.path"
                       :class="['tab', { active: route.path === item.path }]">
            <el-icon><component :is="item.icon" /></el-icon>{{ item.title }}
          </router-link>
        </nav>

        <div class="bs-flex right">
          <EngineBadge />
          <el-popover placement="bottom" :width="330" trigger="click">
            <template #reference>
              <el-badge :value="notices.length" :hidden="!notices.length" class="bell">
                <el-icon size="18"><Bell /></el-icon>
              </el-badge>
            </template>
            <div class="notice-box">
              <div v-if="!notices.length" class="bs-empty">暂无公告</div>
              <div v-for="n in notices" :key="n.id" class="notice">
                <div class="bs-flex">
                  <el-tag size="small" :type="n.top ? 'danger' : 'info'" effect="light">{{ n.type }}</el-tag>
                  <b>{{ n.title }}</b>
                </div>
                <p>{{ n.content }}</p>
                <span class="bs-sub">{{ fmtDate(n.createTime) }} · {{ n.views }} 阅</span>
              </div>
            </div>
          </el-popover>

          <template v-if="auth.user">
            <el-dropdown @command="onCommand">
              <span class="user">
                <el-avatar :size="28" :src="avatar">{{ displayName().slice(0, 1) }}</el-avatar>
                &nbsp;{{ displayName() }}<el-icon><ArrowDown /></el-icon>
              </span>
              <template #dropdown>
                <el-dropdown-menu>
                  <el-dropdown-item v-if="isAdmin()" command="manager">进入管理端</el-dropdown-item>
                  <el-dropdown-item v-if="isReader()" command="profile">我的画像</el-dropdown-item>
                  <el-dropdown-item command="password">修改密码</el-dropdown-item>
                  <el-dropdown-item command="logout" divided>退出登录</el-dropdown-item>
                </el-dropdown-menu>
              </template>
            </el-dropdown>
          </template>
          <el-button v-else type="primary" size="small" @click="router.push('/login')">登录 / 注册</el-button>
        </div>
      </div>
    </header>

    <main class="body">
      <router-view v-slot="{ Component }">
        <component :is="Component" />
      </router-view>
    </main>

    <footer class="foot">
      离线可用：未配置大模型 Key 时自动降级为「本地规则引擎 + 本地向量检索」· FastAPI + LangGraph + Vue3
    </footer>

    <el-dialog v-model="pwdVisible" title="修改密码" width="380px">
      <el-form label-width="80px">
        <el-form-item label="原密码"><el-input v-model="pwd.oldPassword" type="password" show-password /></el-form-item>
        <el-form-item label="新密码">
          <el-input v-model="pwd.newPassword" type="password" show-password maxlength="32" />
          <div class="bs-sub">至少 6 位，建议含字母与数字</div>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="pwdVisible = false">取消</el-button>
        <el-button type="primary" :loading="pwdLoading" @click="changePassword">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import {
  Reading, Bell, ArrowDown, ChatDotRound, Collection, Calendar, Camera, User, DataLine
} from '@element-plus/icons-vue'
import EngineBadge from '@/components/EngineBadge.vue'
import { auth, clearAuth, displayName, isAdmin, isReader, role } from '@/utils/auth'
import { authApi, noticeApi } from '@/api'
import { fmtDate } from '@/utils/format'
import { fullUrl } from '@/utils/request'

const route = useRoute()
const router = useRouter()
const notices = ref([])
const pwdVisible = ref(false)
const pwdLoading = ref(false)
const pwd = reactive({ oldPassword: '', newPassword: '' })

const ICONS = { Reading, ChatDotRound, Collection, Calendar, Camera, User, DataLine }
// 修复 DEF-014：管理员在门户只保留公开页，不再展示只属于读者的菜单（避免点一下就 401 弹回登录）
const menus = computed(() =>
  router
    .getRoutes()
    .filter((r) => r.path.startsWith('/front/') && r.meta.title)
    .filter((r) => !r.meta.roles || r.meta.roles.includes(role()))
    .map((r) => ({
      path: r.path,
      title: r.meta.title,
      icon: ICONS[r.meta.icon] || Reading
    }))
)
const avatar = computed(() => (auth.user?.avatar ? fullUrl(auth.user.avatar) : ''))

onMounted(async () => {
  try {
    notices.value = await noticeApi.all(6)
  } catch {
    notices.value = []
  }
})

async function changePassword() {
  if (!pwd.oldPassword || pwd.newPassword.length < 6) {
    return ElMessage.warning('请填写原密码，新密码至少 6 位')
  }
  pwdLoading.value = true
  try {
    await authApi.updatePassword({ ...pwd })
    ElMessage.success('密码已更新')
    pwdVisible.value = false
    Object.assign(pwd, { oldPassword: '', newPassword: '' })
  } catch {
    /* 拦截器已提示 */
  } finally {
    pwdLoading.value = false
  }
}

function onCommand(cmd) {
  if (cmd === 'manager') return router.push('/manager/dashboard')
  if (cmd === 'profile') return router.push('/front/profile')
  if (cmd === 'password') {
    Object.assign(pwd, { oldPassword: '', newPassword: '' })
    pwdVisible.value = true
    return
  }
  clearAuth()
  router.replace('/login')
}
</script>

<style scoped>
.front-layout {
  min-height: 100%;
  display: flex;
  flex-direction: column;
}
.nav {
  background: #fff;
  border-bottom: 1px solid var(--bs-border);
  position: sticky;
  top: 0;
  z-index: 20;
}
.nav-inner {
  max-width: 1280px;
  margin: 0 auto;
  height: 58px;
  padding: 0 18px;
  display: flex;
  align-items: center;
  gap: 18px;
}
.brand {
  display: flex;
  align-items: center;
  gap: 6px;
  font-weight: 700;
  font-size: 16px;
  cursor: pointer;
  color: var(--bs-primary);
}
.brand em {
  font-style: normal;
  font-size: 12px;
  font-weight: 400;
  color: var(--bs-text-sub);
}
.tabs {
  display: flex;
  gap: 4px;
  flex: 1;
  overflow-x: auto;
}
.tab {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 7px 12px;
  border-radius: 8px;
  color: var(--bs-text-sub);
  white-space: nowrap;
  font-size: 14px;
}
.tab:hover {
  background: var(--bs-primary-soft);
}
.tab.active {
  background: var(--bs-primary);
  color: #fff;
}
.right {
  flex-shrink: 0;
}
.bell {
  display: flex;
  cursor: pointer;
}
.notice-box {
  max-height: 320px;
  overflow-y: auto;
}
.notice {
  padding: 6px 0;
  border-bottom: 1px dashed var(--bs-border);
}
.notice p {
  margin: 4px 0;
  font-size: 13px;
  color: #47515f;
}
.body {
  flex: 1;
  max-width: 1280px;
  width: 100%;
  margin: 0 auto;
}
.user {
  display: flex;
  align-items: center;
  cursor: pointer;
}
.foot {
  text-align: center;
  color: var(--bs-text-sub);
  font-size: 12px;
  padding: 16px;
}
</style>
