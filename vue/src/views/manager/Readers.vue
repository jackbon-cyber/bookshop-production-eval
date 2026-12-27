<template>
  <div class="bs-page">
    <section class="bs-card">
      <div class="bs-title">
        <el-icon><UserFilled /></el-icon>读者管理
        <small>共 {{ total }} 位 · 删除读者会级联清理书架 / 计划 / 对话 / 记忆</small>
      </div>

      <div class="bs-toolbar">
        <el-input v-model="query.keyword" placeholder="用户名 / 昵称" clearable style="width: 200px" @keyup.enter="reload" />
        <el-radio-group v-model="query.status" @change="reload">
          <el-radio-button :value="0">全部</el-radio-button>
          <el-radio-button :value="1">启用</el-radio-button>
          <el-radio-button :value="2">停用</el-radio-button>
        </el-radio-group>
        <el-button type="primary" plain @click="reload"><el-icon><Search /></el-icon>&nbsp;查询</el-button>
        <span class="grow"></span>
        <el-button type="danger" plain :disabled="!selection.length" @click="removeBatch">
          <el-icon><Delete /></el-icon>&nbsp;批量删除（{{ selection.length }}）
        </el-button>
        <el-button type="success" @click="openForm()"><el-icon><Plus /></el-icon>&nbsp;新增读者</el-button>
      </div>

      <el-table :data="list" v-loading="loading" size="small" border stripe @selection-change="onSelect">
        <el-table-column type="selection" width="42" />
        <el-table-column label="头像" width="62">
          <template #default="{ row }">
            <el-avatar :size="30" :src="row.avatar">{{ (row.nickname || '?').slice(0, 1) }}</el-avatar>
          </template>
        </el-table-column>
        <el-table-column prop="username" label="账号" width="120" />
        <el-table-column prop="nickname" label="昵称" width="120" />
        <el-table-column prop="phone" label="手机号" width="120" />
        <el-table-column prop="signature" label="签名" min-width="150" show-overflow-tooltip />
        <el-table-column prop="shelfCount" label="书架" width="70" />
        <el-table-column prop="chatCount" label="提问" width="70" />
        <el-table-column label="画像" width="80">
          <template #default="{ row }">v{{ row.profileVersion || 0 }}</template>
        </el-table-column>
        <el-table-column label="状态" width="80">
          <template #default="{ row }">
            <el-switch :model-value="row.status === 1" @change="(v) => toggle(row, v)" />
          </template>
        </el-table-column>
        <el-table-column prop="createTime" label="注册时间" width="150" />
        <el-table-column label="操作" width="210" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" size="small" @click="openForm(row)">编辑</el-button>
            <el-button link size="small" @click="uploadAvatar(row)">头像</el-button>
            <el-button link size="small" @click="resetPassword(row)">重置密码</el-button>
            <el-button link type="danger" size="small" @click="remove(row)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>

      <el-pagination class="mt14" background layout="prev, pager, next, sizes, total" :total="total"
                     v-model:current-page="query.pageNum" v-model:page-size="query.pageSize"
                     :page-sizes="[10, 20, 50]" @change="load" />
    </section>

    <el-dialog v-model="form.visible" :title="form.id ? '编辑读者' : '新增读者'" width="460px">
      <el-form ref="formRef" :model="form" :rules="rules" label-width="80px">
        <el-form-item label="账号" prop="username">
          <el-input v-model="form.username" :disabled="!!form.id" maxlength="64"
                    :placeholder="`至少 ${limits.minUsername} 位`" />
        </el-form-item>
        <el-form-item label="昵称" prop="nickname"><el-input v-model="form.nickname" maxlength="64" /></el-form-item>
        <el-form-item label="手机号" prop="phone">
          <el-input v-model="form.phone" maxlength="11" placeholder="选填，11 位手机号" />
        </el-form-item>
        <el-form-item label="签名" prop="signature">
          <el-input v-model="form.signature" type="textarea" :rows="2" maxlength="200" show-word-limit />
        </el-form-item>
        <el-form-item label="密码" prop="password">
          <el-input v-model="form.password" type="password" show-password maxlength="64"
                    :placeholder="form.id ? '留空则不修改' : `必填，至少 ${limits.minPassword} 位`" />
        </el-form-item>
        <el-form-item label="状态" prop="status">
          <el-radio-group v-model="form.status">
            <el-radio :value="1">启用</el-radio>
            <el-radio :value="2">停用</el-radio>
          </el-radio-group>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="form.visible = false">取消</el-button>
        <el-button type="primary" :loading="form.saving" @click="save">保存</el-button>
      </template>
    </el-dialog>

    <input ref="fileInput" type="file" accept="image/*" hidden @change="onFileChange" />
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { UserFilled, Search, Plus, Delete } from '@element-plus/icons-vue'
import { fileApi, userApi } from '@/api'
import { LIMITS as limits, loadLimits, numberRule, passwordRule, phoneRule, textRule, usernameRule } from '@/utils/rules'

const loading = ref(false)
const list = ref([])
const total = ref(0)
const selection = ref([])
const formRef = ref(null)
const fileInput = ref(null)
let avatarTarget = null
const query = reactive({ keyword: '', status: 0, pageNum: 1, pageSize: 10 })
const form = reactive({
  visible: false, saving: false, id: 0, username: '', nickname: '', phone: '',
  signature: '', password: '', status: 1
})
// 修复 DEF-017：新增读者必须显式给口令（不再前端默认 123456），其余字段同步拦住
const rules = computed(() => ({
  username: [usernameRule('账号')],
  nickname: [textRule('昵称', { max: 64, required: false })],
  phone: [phoneRule()],
  signature: [textRule('签名', { max: 200, required: false })],
  password: [passwordRule('密码', { allowEmpty: !!form.id })],
  status: [numberRule('状态', { min: 1, max: 2, integer: true })]
}))

async function load() {
  loading.value = true
  try {
    const data = await userApi.page(query)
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

const onSelect = (rows) => (selection.value = rows)

function openForm(row) {
  Object.assign(form, {
    visible: true, saving: false, id: row?.id || 0, username: row?.username || '',
    nickname: row?.nickname || '', phone: row?.phone || '', signature: row?.signature || '',
    password: '', status: row?.status ?? 1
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
    if (form.id) {
      await userApi.update({
        id: form.id, nickname: form.nickname, phone: form.phone,
        signature: form.signature, status: form.status, password: form.password || undefined
      })
    } else {
      await userApi.add({
        username: form.username, password: form.password, nickname: form.nickname,
        phone: form.phone, signature: form.signature, status: form.status
      })
    }
    ElMessage.success('已保存')
    form.visible = false
    load()
  } catch {
    /* 拦截器已提示 */
  } finally {
    form.saving = false
  }
}

async function toggle(row, enabled) {
  try {
    await userApi.status(row.id, enabled ? 1 : 2)
    row.status = enabled ? 1 : 2
    ElMessage.success(enabled ? '已启用' : '已停用')
  } catch {
    row.status = enabled ? 2 : 1 // 失败回滚，不让表格与实际状态不一致
  }
}

async function resetPassword(row) {
  const { value } = await ElMessageBox.prompt(`重置「${row.nickname}」的密码`, '重置密码', {
    inputPlaceholder: `至少 ${limits.minPassword} 位`,
    inputValidator: (v) => (v && v.length >= limits.minPassword ? true : `新口令至少 ${limits.minPassword} 位`)
  }).catch(() => ({ value: null }))
  if (!value) return
  try {
    await userApi.update({ id: row.id, password: value })
    ElMessage.success('密码已重置')
  } catch {
    /* 拦截器已提示 */
  }
}

/** 统一处理二次确认：点「取消」不该变成 unhandled rejection（修复 DEF-016） */
function confirm(text, title = '危险操作') {
  return ElMessageBox.confirm(text, title, { type: 'warning' }).then(() => true).catch(() => false)
}

async function remove(row) {
  const pass = await confirm(
    `删除「${row.nickname}」将同时清理其书架、阅读计划、对话记录与长期记忆，确认？`
  )
  if (!pass) return
  try {
    await userApi.remove(row.id)
    ElMessage.success('已删除')
    load()
  } catch {
    /* 拦截器已提示 */
  }
}

async function removeBatch() {
  const pass = await confirm(`确认删除选中的 ${selection.value.length} 位读者及其全部关联数据？`)
  if (!pass) return
  const ids = selection.value.map((r) => r.id)
  try {
    const data = await userApi.removeBatch(ids)
    ElMessage.success(`已删除 ${data.deleted ?? ids.length} 位读者`)
    load()
  } catch {
    /* 拦截器已提示 */
  }
}

function uploadAvatar(row) {
  avatarTarget = row
  fileInput.value.value = ''
  fileInput.value.click()
}

async function onFileChange(event) {
  const file = event.target.files?.[0]
  if (!file || !avatarTarget) return
  if (!(file.type || '').startsWith('image/')) return ElMessage.warning('只能上传图片文件')
  if (file.size > limits.maxImageMb * 1024 * 1024) return ElMessage.warning(`图片超过 ${limits.maxImageMb}MB`)
  const payload = new FormData()
  payload.append('file', file)
  try {
    const data = await fileApi.upload(payload)
    // 后端只给签名外链 + 相对路径，入库用相对路径、回显用签名链接
    await userApi.update({ id: avatarTarget.id, avatar: data.path })
    avatarTarget.avatar = data.url || data.path
    ElMessage.success('头像已更新')
  } catch {
    /* 拦截器已提示 */
  } finally {
    avatarTarget = null
  }
}

onMounted(() => {
  loadLimits()
  load()
})
</script>

<style scoped>
.grow {
  flex: 1;
}
.bs-title .grow {
  flex: 1;
}
</style>
