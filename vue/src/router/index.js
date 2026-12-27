import { createRouter, createWebHistory } from 'vue-router'
import { ElMessage } from 'element-plus'
import { getToken, role } from '@/utils/auth'

const FrontLayout = () => import('@/layouts/FrontLayout.vue')
const ManagerLayout = () => import('@/layouts/ManagerLayout.vue')

const routes = [
  { path: '/', redirect: '/front/hall' },
  {
    path: '/login',
    name: 'Login',
    component: () => import('@/views/Login.vue'),
    meta: { title: '登录', anonymous: true }
  },
  /* ---------------- 门户端（读者） ---------------- */
  {
    path: '/front',
    component: FrontLayout,
    redirect: '/front/hall',
    meta: { roles: ['reader', 'admin'] },
    children: [
      { path: 'hall', name: 'Hall', component: () => import('@/views/front/Hall.vue'), meta: { title: '图书大厅', icon: 'Reading', anonymous: true } },
      { path: 'assistant', name: 'Assistant', component: () => import('@/views/front/Assistant.vue'), meta: { title: 'AI 推荐助手', icon: 'ChatDotRound', anonymous: true } },
      { path: 'shelf', name: 'Shelf', component: () => import('@/views/front/Shelf.vue'), meta: { title: '我的书架', icon: 'Collection', roles: ['reader'] } },
      { path: 'plans', name: 'Plans', component: () => import('@/views/front/Plans.vue'), meta: { title: '阅读计划', icon: 'Calendar', roles: ['reader'] } },
      { path: 'camera', name: 'Camera', component: () => import('@/views/front/Camera.vue'), meta: { title: '拍照搜书', icon: 'Camera', roles: ['reader'] } },
      { path: 'profile', name: 'Profile', component: () => import('@/views/front/Profile.vue'), meta: { title: '我的画像', icon: 'User', roles: ['reader'] } }
    ]
  },
  /* ---------------- 管理端 ---------------- */
  {
    path: '/manager',
    component: ManagerLayout,
    redirect: '/manager/dashboard',
    meta: { roles: ['admin'] },
    children: [
      { path: 'dashboard', name: 'Dashboard', component: () => import('@/views/manager/Dashboard.vue'), meta: { title: '运营大屏', icon: 'DataLine' } },
      { path: 'books', name: 'Books', component: () => import('@/views/manager/Books.vue'), meta: { title: '图书管理', icon: 'Notebook' } },
      { path: 'readers', name: 'Readers', component: () => import('@/views/manager/Readers.vue'), meta: { title: '读者管理', icon: 'UserFilled' } },
      { path: 'admins', name: 'Admins', component: () => import('@/views/manager/Admins.vue'), meta: { title: '管理员管理', icon: 'Avatar' } },
      { path: 'notices', name: 'Notices', component: () => import('@/views/manager/Notices.vue'), meta: { title: '系统公告', icon: 'Bell' } },
      { path: 'agent-logs', name: 'AgentLogs', component: () => import('@/views/manager/AgentLogs.vue'), meta: { title: '运行日志', icon: 'Tickets' } },
      { path: 'agent-stats', name: 'AgentStats', component: () => import('@/views/manager/AgentStats.vue'), meta: { title: '节点统计', icon: 'PieChart' } },
      { path: 'llm', name: 'LlmConfig', component: () => import('@/views/manager/LlmConfig.vue'), meta: { title: '模型配置', icon: 'Setting' } },
      { path: 'prompts', name: 'Prompts', component: () => import('@/views/manager/Prompts.vue'), meta: { title: 'Prompt 模板', icon: 'EditPen' } },
      { path: 'files', name: 'Files', component: () => import('@/views/manager/Files.vue'), meta: { title: '文件与索引', icon: 'FolderOpened' } }
    ]
  },
  { path: '/:pathMatch(.*)*', name: 'NotFound', component: () => import('@/views/NotFound.vue'), meta: { anonymous: true, title: '页面不存在' } }
]

const router = createRouter({
  history: createWebHistory(),
  routes,
  scrollBehavior: () => ({ top: 0 })
})

router.beforeEach((to) => {
  // 公开页：大厅与助手允许游客浏览（后端游客态自动降级，书架/计划等需登录）
  if (to.meta.anonymous) return true
  if (!getToken()) return { path: '/login', query: { redirect: to.fullPath } }
  // 修复 DEF-014：子路由的 roles 优先于父级，管理员不再能进到只读读者页然后被 401 踢回登录页
  const roles = [...to.matched].reverse().find((r) => r.meta.roles)?.meta.roles || []
  if (roles.length && !roles.includes(role())) {
    ElMessage.warning(role() === 'admin' ? '该页面仅读者可用，已返回管理端' : '该页面需要读者账号')
    return role() === 'admin' ? { path: '/manager/dashboard' } : { path: '/front/hall' }
  }
  return true
})

// 缺陷复测新增：标题改到 afterEach 设置。beforeEach 里设置时，被角色守卫重定向
// 出去的那次导航会停在目标页名上（如管理员误入 /front/camera 被弹回大屏，标题仍是「拍照搜书」）
router.afterEach((to) => {
  document.title = `${to.meta.title || '多 Agent 图书推荐系统'} · 图书智能推荐`
})

export default router
