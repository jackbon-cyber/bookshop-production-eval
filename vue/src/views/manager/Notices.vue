<template>
  <div class="bs-page">
    <section class="bs-card">
      <div class="bs-title">
        <el-icon><Bell /></el-icon>系统公告
        <small>门户端顶栏铃铛展示 TOP{{ 6 }}，读者可见 status=1 的公告</small>
        <span class="grow"></span>
        <el-button type="danger" plain :disabled="!selection.length" @click="removeBatch">
          <el-icon><Delete /></el-icon>&nbsp;批量删除（{{ selection.length }}）
        </el-button>
        <el-button type="success" @click="openForm()"><el-icon><Plus /></el-icon>&nbsp;发布公告</el-button>
      </div>

      <div class="bs-toolbar">
        <el-input v-model="query.keyword" placeholder="标题 / 内容" clearable style="width: 220px" @keyup.enter="reload" />
        <el-select v-model="query.type" placeholder="全部类型" clearable style="width: 140px" @change="reload">
          <el-option v-for="t in TYPES" :key="t" :label="t" :value="t" />
        </el-select>
        <el-button type="primary" plain @click="reload"><el-icon><Search /></el-icon>&nbsp;查询</el-button>
      </div>

      <el-table :data="list" v-loading="loading" size="small" border stripe @selection-change="(r) => (selection = r)">
        <el-table-column type="selection" width="42" />
        <el-table-column prop="id" label="ID" width="60" />
        <el-table-column label="标题" min-width="200">
          <template #default="{ row }">
            <el-tag v-if="row.top" size="small" type="danger" effect="dark" class="tag">置顶</el-tag>
            <b class="pointer" @click="openForm(row)">{{ row.title }}</b>
          </template>
        </el-table-column>
        <el-table-column prop="content" label="内容" min-width="260" show-overflow-tooltip />
        <el-table-column label="类型" width="90">
          <template #default="{ row }">
            <el-tag size="small" :type="TYPE_TAG[row.type] || 'info'" effect="plain">{{ row.type }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="publisher" label="发布人" width="100" />
        <el-table-column prop="views" label="阅读" width="70" />
        <el-table-column label="状态" width="90">
          <template #default="{ row }">
            <el-switch :model-value="row.status === 1" @change="(v) => toggle(row, v)" />
          </template>
        </el-table-column>
        <el-table-column prop="createTime" label="发布时间" width="150" />
        <el-table-column label="操作" width="110" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" size="small" @click="openForm(row)">编辑</el-button>
            <el-button link type="danger" size="small" @click="remove(row)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>

      <el-pagination class="mt14" background layout="prev, pager, next, sizes, total" :total="total"
                     v-model:current-page="query.pageNum" v-model:page-size="query.pageSize"
                     :page-sizes="[10, 20, 50]" @change="load" />
    </section>

    <el-dialog v-model="form.visible" :title="form.id ? '编辑公告' : '发布公告'" width="560px">
      <el-form ref="formRef" :model="form" :rules="rules" label-width="80px">
        <el-form-item label="标题" prop="title">
          <el-input v-model="form.title" maxlength="120" show-word-limit placeholder="必填，120 字以内" />
        </el-form-item>
        <el-form-item label="内容" prop="content">
          <el-input v-model="form.content" type="textarea" :rows="5" maxlength="2000" show-word-limit />
        </el-form-item>
        <div class="grid2">
          <el-form-item label="类型" prop="type">
            <el-select v-model="form.type" style="width: 100%">
              <el-option v-for="t in TYPES" :key="t" :label="t" :value="t" />
            </el-select>
          </el-form-item>
          <!-- 后端不再接受前端传发布人，改为只读回显当前管理员 -->
          <el-form-item label="发布人">
            <el-input :model-value="form.id ? form.publisher : (auth.user?.username || '当前管理员')" disabled />
          </el-form-item>
          <el-form-item label="置顶" prop="top">
            <el-switch v-model="form.top" :active-value="1" :inactive-value="0" />
          </el-form-item>
          <el-form-item label="状态" prop="status">
            <el-radio-group v-model="form.status">
              <el-radio :value="1">发布</el-radio>
              <el-radio :value="0">草稿</el-radio>
            </el-radio-group>
          </el-form-item>
        </div>
      </el-form>
      <template #footer>
        <el-button @click="form.visible = false">取消</el-button>
        <el-button type="primary" :loading="form.saving" @click="save">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Bell, Plus, Search, Delete } from '@element-plus/icons-vue'
import { noticeApi } from '@/api'
import { auth } from '@/utils/auth'
import { numberRule, textRule } from '@/utils/rules'

// 修复 DEF-017/口径分裂：类型不再前端拍一份，从 GET /notice/types 取
const TYPES = ref(['公告'])
const TYPE_TAG = { 公告: 'primary', 功能: 'success', 活动: 'warning', 运维: 'danger', 系统: 'info', 维护: 'danger' }

const loading = ref(false)
const list = ref([])
const total = ref(0)
const selection = ref([])
const formRef = ref(null)
const query = reactive({ keyword: '', type: '', pageNum: 1, pageSize: 10 })
const form = reactive({
  visible: false, saving: false, id: 0, title: '', content: '', type: '公告',
  publisher: '', top: 0, status: 1
})
const rules = computed(() => ({
  title: [textRule('标题', { max: 120 })],
  content: [textRule('内容', { max: 2000, required: false })],
  type: [{ required: true, message: '请选择类型', trigger: 'change' }],
  top: [numberRule('置顶', { min: 0, max: 1, integer: true })],
  status: [numberRule('状态', { min: 0, max: 1, integer: true })]
}))

async function loadTypes() {
  const data = await noticeApi.types().catch(() => null)
  if (Array.isArray(data) && data.length) TYPES.value = data
}

async function load() {
  loading.value = true
  try {
    const data = await noticeApi.page(query)
    list.value = data.list || []
    total.value = data.total || 0
  } catch {
    /* 修复 DEF-016：拦截器已提示 */
    list.value = []
    total.value = 0
  } finally {
    loading.value = false
  }
}

function reload() {
  query.pageNum = 1
  load()
}

function openForm(row) {
  Object.assign(form, {
    visible: true, saving: false, id: row?.id || 0, title: row?.title || '', content: row?.content || '',
    type: row?.type || TYPES.value[0], publisher: row?.publisher || '', top: row?.top || 0, status: row?.status ?? 1
  })
  formRef.value?.clearValidate()
}

async function save() {
  try {
    await formRef.value.validate()
  } catch {
    return ElMessage.warning('请先修正表单中标红项')
  }
  form.saving = true
  try {
    const body = { title: form.title, content: form.content, type: form.type, top: form.top, status: form.status }
    if (form.id) await noticeApi.update({ id: form.id, ...body })
    else await noticeApi.add(body)
    ElMessage.success('已保存')
    form.visible = false
    load()
  } catch {
    /* 拦截器已提示 */
  } finally {
    form.saving = false
  }
}

async function toggle(row, on) {
  try {
    await noticeApi.update({ id: row.id, status: on ? 1 : 0 })
    row.status = on ? 1 : 0
    ElMessage.success(on ? '已发布' : '已转为草稿')
  } catch {
    row.status = on ? 0 : 1 // 失败回滚开关
  }
}

async function remove(row) {
  const pass = await ElMessageBox.confirm(`删除公告「${row.title}」？`, '提示', { type: 'warning' })
    .then(() => true).catch(() => false)
  if (!pass) return
  try {
    await noticeApi.remove(row.id)
    ElMessage.success('已删除')
    load()
  } catch {
    /* 拦截器已提示 */
  }
}

async function removeBatch() {
  const pass = await ElMessageBox.confirm(`确认删除选中的 ${selection.value.length} 条公告？`, '提示', { type: 'warning' })
    .then(() => true).catch(() => false)
  if (!pass) return
  try {
    const data = await noticeApi.removeBatch(selection.value.map((r) => r.id))
    ElMessage.success(`已删除 ${data.deleted ?? ''} 条`)
    load()
  } catch {
    /* 拦截器已提示 */
  }
}

onMounted(() => {
  loadTypes()
  load()
})
</script>

<style scoped>
.tag {
  margin-right: 4px;
}
.grid2 {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0 12px;
}
.grow {
  flex: 1;
}
.bs-title .grow {
  flex: 1;
}
</style>
