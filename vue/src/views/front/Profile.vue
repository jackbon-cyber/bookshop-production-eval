<template>
  <div class="bs-page">
    <div class="top">
      <section class="bs-card who">
        <el-avatar :size="66" :src="avatar">{{ displayName().slice(0, 1) }}</el-avatar>
        <div class="meta">
          <h3>{{ displayName() }}</h3>
          <div class="bs-sub">{{ info.username }} · 读者 · 加入于 {{ fmtDate(info.createTime) }}</div>
          <div class="bs-sub">{{ info.signature || '还没有个性签名' }}</div>
          <div class="bs-flex mt10">
            <el-tag size="small" effect="plain">画像版本 v{{ profileVersion }}</el-tag>
            <el-tag size="small" :type="auth.llmEnabled ? 'success' : 'warning'" effect="plain">
              {{ auth.llmEnabled ? '画像由 LLM 提炼' : '画像由书架统计推断' }}
            </el-tag>
            <el-button link type="primary" size="small" @click="pwd.visible = true">修改密码</el-button>
            <el-button link type="primary" size="small" @click="router.push('/front/shelf')">管理书架</el-button>
          </div>
        </div>
      </section>

      <div class="kpi-grid stats">
        <div class="kpi"><div class="num">{{ stats.shelfTotal || 0 }}</div><div class="label">书架藏书</div></div>
        <div class="kpi"><div class="num">{{ stats.avgRating || '—' }}</div><div class="label">我的均分</div></div>
        <div class="kpi"><div class="num">{{ stats.chats || 0 }}</div><div class="label">对话轮次</div></div>
        <div class="kpi"><div class="num">{{ stats.plans || 0 }}</div><div class="label">阅读计划</div></div>
        <div class="kpi"><div class="num">{{ stats.memories || 0 }}</div><div class="label">长期记忆</div></div>
      </div>
    </div>

    <div class="grid">
      <section class="bs-card">
        <div class="bs-title">
          <el-icon><DataAnalysis /></el-icon>阅读偏好
          <small>ProfileAgent 每次对话自进化，写回 user.profileText</small>
        </div>
        <p class="style">{{ profile.style || profile.profileText || '还没有画像数据，先去书架标记几本书或问一次助手。' }}</p>
        <div class="bs-flex mb10" style="flex-wrap: wrap">
          <el-tag v-for="c in profile.topCategories || []" :key="c" type="primary" effect="light">{{ c }}</el-tag>
          <el-tag v-for="t in profile.topTags || []" :key="t" type="success" effect="light">{{ t }}</el-tag>
          <span v-if="!(profile.topCategories || []).length" class="bs-sub">暂无偏好标签</span>
        </div>
        <ChartBox v-if="hasWeights" :option="weightOption" height="230px" />
        <ChartBox v-else-if="stats.topCategories?.length" :option="weightOption" height="230px" />
        <el-empty v-else :image-size="60" description="暂无分类分布" />
      </section>

      <section class="bs-card">
        <div class="bs-title">
          <el-icon><Collection /></el-icon>书架分布
        </div>
        <ChartBox :option="shelfOption" height="230px" />
        <div class="bs-flex mt10" style="flex-wrap: wrap">
          <el-tag v-for="t in stats.topTags || []" :key="t[0]" size="small" effect="plain">{{ t[0] }} × {{ t[1] }}</el-tag>
        </div>
      </section>
    </div>

    <section class="bs-card mt14">
      <div class="bs-title">
        <el-icon><MagicStick /></el-icon>长期记忆（memory_record）
        <small>跨会话保留，权重越高越优先被召回；可直接删除</small>
        <span class="grow"></span>
        <el-button size="small" plain @click="load">刷新</el-button>
      </div>
      <div v-if="memories.length" class="mem-grid">
        <div v-for="m in memories" :key="m.id" class="mem">
          <div class="bs-flex" style="justify-content: space-between">
            <el-tag size="small" :type="TYPE_TAG[m.type] || 'info'">{{ m.type }}</el-tag>
            <el-button link type="danger" size="small" @click="forget(m)">删除</el-button>
          </div>
          <p>{{ m.content }}</p>
          <div class="bs-sub">权重 {{ m.weight }} · {{ m.source }} · {{ fmtTime(m.createTime) }}</div>
        </div>
      </div>
      <el-empty v-else :image-size="60" description="还没有记忆条目" />
    </section>

    <section class="bs-card mt14">
      <div class="bs-title"><el-icon><Tickets /></el-icon>最近书架行为</div>
      <el-table :data="records" size="small" max-height="320">
        <el-table-column prop="title" label="书名" min-width="180" show-overflow-tooltip />
        <el-table-column prop="category" label="分类" width="110" />
        <el-table-column label="状态" width="90">
          <template #default="{ row }">
            <el-tag size="small" :type="SHELF_TAG[row.status]">{{ SHELF_TEXT[row.status] || row.status }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="rating" label="评分" width="80" />
        <el-table-column prop="progress" label="进度" width="90">
          <template #default="{ row }">{{ row.progress || 0 }}%</template>
        </el-table-column>
        <el-table-column prop="comment" label="短评" min-width="200" show-overflow-tooltip />
        <el-table-column prop="updateTime" label="时间" width="130" />
      </el-table>
    </section>

    <el-dialog v-model="pwd.visible" title="修改密码" width="380px">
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
        <el-button @click="pwd.visible = false">取消</el-button>
        <el-button type="primary" :loading="pwd.saving" @click="changePassword">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { DataAnalysis, Collection, MagicStick, Tickets } from '@element-plus/icons-vue'
import ChartBox from '@/components/ChartBox.vue'
import { userApi } from '@/api'
import { auth, displayName } from '@/utils/auth'
import { SHELF_TAG, SHELF_TEXT, fmtDate, fmtTime } from '@/utils/format'
import { fullUrl } from '@/utils/request'
import { LIMITS as limits, loadLimits, passwordRule } from '@/utils/rules'

const router = useRouter()
const info = reactive({})
const profile = reactive({})
const stats = reactive({})
const memories = reactive([])
const records = reactive([])
const profileVersion = computed(() => info.profileVersion || 0)
const avatar = computed(() => (info.avatar ? fullUrl(info.avatar) : ''))
const pwdRef = ref(null)
const pwd = reactive({ visible: false, saving: false, oldPassword: '', newPassword: '', confirm: '' })
// 修复 DEF-017：阈值跟 /settings 对齐，不再把“至少 6 位”写在 placeholder 里却不拦
const pwdRules = computed(() => ({
  oldPassword: [{ required: true, message: '请输入原密码', trigger: 'blur' }],
  newPassword: [passwordRule('新密码')],
  confirm: [{
    validator: (rule, value, callback) =>
      value === pwd.newPassword ? callback() : callback(new Error('两次输入的新密码不一致')),
    trigger: 'blur'
  }]
}))

const TYPE_TAG = { INSIGHT: 'warning', PREFERENCE: 'primary', TAG: 'success', RATING: 'info' }

const hasWeights = computed(() => Object.keys(profile.categoryWeights || {}).length > 0)
const weightOption = computed(() => {
  const pairs = hasWeights.value
    ? Object.entries(profile.categoryWeights).sort((a, b) => b[1] - a[1]).slice(0, 8)
    : (stats.topCategories || []).slice(0, 8)
  return {
    grid: { left: 78, right: 24, top: 18, bottom: 24 },
    tooltip: { trigger: 'axis' },
    xAxis: { type: 'value', splitLine: { lineStyle: { color: '#eef1f7' } } },
    yAxis: { type: 'category', data: pairs.map((p) => p[0]), inverse: true },
    series: [{
      type: 'bar',
      data: pairs.map((p) => Number(p[1]).toFixed(2)),
      barWidth: 14,
      itemStyle: { borderRadius: [0, 6, 6, 0], color: '#2f6fed' }
    }]
  }
})
const shelfOption = computed(() => {
  const shelf = stats.shelf || {}
  const data = Object.entries(shelf).map(([name, value]) => ({ name: SHELF_TEXT[name] || name, value }))
  return {
    tooltip: { trigger: 'item' },
    legend: { bottom: 0 },
    series: [{
      type: 'pie',
      radius: ['46%', '70%'],
      center: ['50%', '44%'],
      itemStyle: { borderRadius: 6, borderColor: '#fff', borderWidth: 2 },
      label: { formatter: '{b} {c}' },
      data: data.length ? data : [{ name: '暂无', value: 1 }]
    }]
  }
})

async function load() {
  try {
    const data = await userApi.profile()
    Object.assign(info, await userApi.info().catch(() => ({})))
    Object.assign(profile, data.profile || {})
    Object.assign(stats, data.stats || {})
    memories.splice(0, memories.length, ...(data.memories || []))
    records.splice(0, records.length, ...(data.records || []))
  } catch {
    /* 修复 DEF-016：拦截器已提示，保留上一次回显供对照 */
  }
}

async function forget(mem) {
  const pass = await ElMessageBox.confirm('删除这条长期记忆？后续推荐将不再参考它。', '提示', { type: 'warning' })
    .then(() => true)
    .catch(() => false) // 取消不是异常
  if (!pass) return
  try {
    await userApi.forget(mem.id)
    memories.splice(memories.indexOf(mem), 1)
    ElMessage.success('已删除')
  } catch {
    /* 拦截器已提示 */
  }
}

async function changePassword() {
  try {
    await pwdRef.value.validate()
  } catch {
    return ElMessage.warning('请先修正表单中标红项')
  }
  if (pwd.newPassword === pwd.oldPassword) return ElMessage.warning('新密码不能与原密码相同')
  pwd.saving = true
  try {
    await userApi.password({ oldPassword: pwd.oldPassword, newPassword: pwd.newPassword })
    ElMessage.success('密码已更新，下次登录请用它')
    pwd.visible = false
    Object.assign(pwd, { oldPassword: '', newPassword: '', confirm: '' })
  } catch {
    /* 拦截器已提示 */
  } finally {
    pwd.saving = false
  }
}

onMounted(() => {
  loadLimits()
  load()
})
</script>

<style scoped>
.top {
  display: grid;
  grid-template-columns: 380px 1fr;
  gap: 14px;
}
.who {
  display: flex;
  gap: 14px;
  align-items: center;
}
.who h3 {
  margin: 0 0 4px;
}
.stats {
  grid-template-columns: repeat(auto-fill, minmax(126px, 1fr));
}
.grid {
  display: grid;
  grid-template-columns: 1.35fr 1fr;
  gap: 14px;
  margin-top: 14px;
}
.style {
  background: #f7f9fc;
  border-radius: 8px;
  padding: 10px;
  font-size: 13px;
  line-height: 1.7;
  color: #404a58;
}
.mem-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
  gap: 10px;
}
.mem {
  border: 1px solid var(--bs-border);
  border-radius: 10px;
  padding: 10px;
}
.mem p {
  margin: 6px 0 4px;
  font-size: 13px;
  line-height: 1.6;
}
.grow {
  flex: 1;
}
.bs-title .grow {
  flex: 1;
}
</style>
