<template>
  <el-container class="manager-layout">
    <el-aside :width="collapse ? '64px' : '210px'" class="aside">
      <div class="logo" @click="router.push('/manager/dashboard')">
        <el-icon><Reading /></el-icon>
        <span v-show="!collapse">图书智能推荐 · 管理端</span>
      </div>
      <el-menu :default-active="route.path" :collapse="collapse" :collapse-transition="false"
               background-color="#1f2733" text-color="#c3cbd8" active-text-color="#fff" router>
        <el-menu-item v-for="item in menus" :key="item.path" :index="item.path">
          <el-icon><component :is="item.icon" /></el-icon>
          <template #title>{{ item.title }}</template>
        </el-menu-item>
      </el-menu>
    </el-aside>

    <el-container>
      <el-header class="header">
        <div class="bs-flex">
          <el-icon class="pointer" size="18" @click="collapse = !collapse">
            <Fold v-if="!collapse" /><Expand v-else />
          </el-icon>
          <b>{{ route.meta.title || '管理端' }}</b>
          <EngineBadge />
        </div>
        <div class="bs-flex">
          <el-button link @click="router.push('/front/hall')">
            <el-icon><Promotion /></el-icon>&nbsp;读者门户
          </el-button>
          <el-button link @click="openDocs">接口文档</el-button>
          <el-divider direction="vertical" />
          <el-dropdown @command="onCommand">
            <span class="user">
              <el-avatar :size="26" :src="avatar">{{ displayName().slice(0, 1) }}</el-avatar>
              &nbsp;{{ displayName() }}<el-icon><ArrowDown /></el-icon>
            </span>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item command="password">修改密码</el-dropdown-item>
                <el-dropdown-item command="logout" divided>退出登录</el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
        </div>
      </el-header>

      <el-main class="main">
        <router-view v-slot="{ Component }">
          <keep-alive :max="6">
            <component :is="Component" :key="route.path" />
          </keep-alive>
        </router-view>
      </el-main>
    </el-container>

    <el-dialog v-model="pwdVisible" title="修改密码" width="380px">
      <el-form ref="pwdRef" :model="pwd" :rules="pwdRules" label-width="80px">
        <el-form-item label="原密码" prop="oldPassword">
          <el-input v-model="pwd.oldPassword" type="password" show-password maxlength="64" />
        </el-form-item>
        <el-form-item label="新密码" prop="newPassword">
          <el-input v-model="pwd.newPassword" type="password" show-password maxlength="64"
                    :placeholder="`至少 ${limits.minPassword} 位`" />
        </el-form-item>
        <el-form-item label="确认新密码" prop="confirm">
          <el-input v-model="pwd.confirm" type="password" show-password maxlength="64" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="pwdVisible = false">取消</el-button>
        <el-button type="primary" :loading="pwdLoading" @click="changePassword">保存</el-button>
      </template>
    </el-dialog>
  </el-container>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  Reading, Fold, Expand, Promotion, ArrowDown,
  DataLine, Notebook, UserFilled, Avatar, Bell, Tickets, PieChart, Setting, EditPen, FolderOpened
} from '@element-plus/icons-vue'
import EngineBadge from '@/components/EngineBadge.vue'
import { auth, clearAuth, displayName } from '@/utils/auth'
import { authApi } from '@/api'
import { BASE_URL, fullUrl } from '@/utils/request'
import { LIMITS as limits, loadLimits, passwordRule } from '@/utils/rules'

const route = useRoute()
const router = useRouter()
const collapse = ref(false)
const pwdVisible = ref(false)
const pwdLoading = ref(false)
const pwd = reactive({ oldPassword: '', newPassword: '', confirm: '' })
const pwdRef = ref(null)
// 修复 DEF-029：与管理端/门户端共用同一套口令规则，不再自己硬编码“至少 6 位”
const pwdRules = computed(() => ({
  oldPassword: [{ required: true, message: '请输入原密码', trigger: 'blur' }],
  newPassword: [passwordRule('新密码')],
  confirm: [{
    validator: (rule, value, callback) =>
      value === pwd.newPassword ? callback() : callback(new Error('两次输入的新密码不一致')),
    trigger: 'blur'
  }]
}))

const avatar = computed(() => (auth.user?.avatar ? fullUrl(auth.user.avatar) : ''))

const ICONS = {
  DataLine, Notebook, UserFilled, Avatar, Bell, Tickets, PieChart, Setting, EditPen, FolderOpened
}
// 菜单直接取自路由表，避免两处维护
const menus = computed(() =>
  (router.getRoutes().filter((r) => r.path.startsWith('/manager/') && r.meta.title)).map((r) => ({
    path: r.path,
    title: r.meta.title,
    icon: ICONS[r.meta.icon] || DataLine
  }))
)

// 修复 DEF-024：/docs 是后端 Swagger 页，不属于前端路由，用 router.push 会落到 404 视图
const openDocs = () => window.open(`${BASE_URL}/docs`, '_blank', 'noopener')

async function changePassword() {
  try {
    await pwdRef.value.validate()
  } catch {
    return ElMessage.warning('请先修正表单中标红项')
  }
  if (pwd.newPassword === pwd.oldPassword) return ElMessage.warning('新密码不能与原密码相同')
  pwdLoading.value = true
  try {
    await authApi.updatePassword({ oldPassword: pwd.oldPassword, newPassword: pwd.newPassword })
    ElMessage.success('密码已更新')
    pwdVisible.value = false
    Object.assign(pwd, { oldPassword: '', newPassword: '', confirm: '' })
  } catch {
    /* 拦截器已提示 */
  } finally {
    pwdLoading.value = false
  }
}

async function onCommand(cmd) {
  if (cmd === 'password') {
    Object.assign(pwd, { oldPassword: '', newPassword: '', confirm: '' })
    pwdRef.value?.clearValidate()
    pwdVisible.value = true
    return
  }
  // 修复 DEF-016：取消退出不是异常，不能留未处理的 rejection
  const pass = await ElMessageBox.confirm('确认退出登录？', '提示', { type: 'warning' })
    .then(() => true).catch(() => false)
  if (!pass) return
  clearAuth()
  router.replace('/login')
}

onMounted(loadLimits)
</script>

<style scoped>
.manager-layout {
  height: 100%;
}
.aside {
  background: #1f2733;
  transition: width 0.2s;
  overflow-x: hidden;
}
.logo {
  height: 56px;
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 0 16px;
  color: #fff;
  font-weight: 600;
  white-space: nowrap;
  cursor: pointer;
  border-bottom: 1px solid #2c3644;
}
.aside :deep(.el-menu) {
  border-right: none;
}
.header {
  background: #fff;
  border-bottom: 1px solid var(--bs-border);
  display: flex;
  align-items: center;
  justify-content: space-between;
  height: 56px;
}
.user {
  display: flex;
  align-items: center;
  cursor: pointer;
  color: var(--bs-text);
}
.main {
  background: var(--bs-bg);
  padding: 0;
  overflow-y: auto;
}
.pointer {
  cursor: pointer;
}
</style>
