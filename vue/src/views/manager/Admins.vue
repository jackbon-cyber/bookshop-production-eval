<template>
  <div class="bs-page">
    <section class="bs-card">
      <div class="bs-title">
        <el-icon><Avatar /></el-icon>管理员管理
        <small>sys_admin 表·口令已统一为 pbkdf2 摘要，新增时必须显式设置且不默认弱口令</small>
      </div>

      <div class="bs-toolbar">
        <el-input v-model="query.keyword" placeholder="账号" clearable style="width: 200px" @keyup.enter="reload" />
        <el-button type="primary" plain @click="reload"><el-icon><Search /></el-icon>&nbsp;查询</el-button>
        <span class="grow"></span>
        <el-button type="success" @click="openForm()"><el-icon><Plus /></el-icon>&nbsp;新增管理员</el-button>
      </div>

      <el-table :data="list" v-loading="loading" size="small" border stripe>
        <el-table-column label="头像" width="62">
          <template #default="{ row }">
            <el-avatar :size="30" :src="row.avatar">{{ (row.nickname || '?').slice(0, 1) }}</el-avatar>
          </template>
        </el-table-column>
        <el-table-column prop="username" label="账号" width="140" />
        <el-table-column prop="nickname" label="昵称" width="140" />
        <el-table-column prop="role" label="角色" width="110">
          <template #default="{ row }">
            <el-tag size="small" :type="row.role === 'super' ? 'danger' : 'primary'" effect="light">{{ row.role }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="phone" label="手机号" width="140" />
        <el-table-column label="状态" width="100">
          <template #default="{ row }">
            <el-switch :model-value="row.status === 1" :disabled="row.id === selfId" @change="(v) => toggle(row, v)" />
          </template>
        </el-table-column>
        <el-table-column prop="createTime" label="创建时间" min-width="150" />
        <el-table-column label="操作" width="150" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" size="small" @click="openForm(row)">编辑</el-button>
            <el-button link size="small" @click="resetPassword(row)">重置密码</el-button>
            <el-button link type="danger" size="small" :disabled="row.id === selfId" @click="remove(row)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>

      <el-pagination class="mt14" background layout="prev, pager, next, total" :total="total"
                     v-model:current-page="query.pageNum" :page-size="query.pageSize" @change="load" />
    </section>

    <el-dialog v-model="form.visible" :title="form.id ? '编辑管理员' : '新增管理员'" width="440px">
      <el-form ref="formRef" :model="form" :rules="rules" label-width="80px">
        <el-form-item label="账号" prop="username">
          <el-input v-model="form.username" :disabled="!!form.id" maxlength="64"
                    :placeholder="`至少 ${limits.minUsername} 位`" />
        </el-form-item>
        <el-form-item label="昵称" prop="nickname"><el-input v-model="form.nickname" maxlength="64" /></el-form-item>
        <el-form-item label="角色" prop="role">
          <el-select v-model="form.role" style="width: 100%">
            <el-option label="admin（普通管理员）" value="admin" />
            <el-option label="super（超级管理员）" value="super" />
          </el-select>
        </el-form-item>
        <el-form-item label="手机号" prop="phone">
          <el-input v-model="form.phone" maxlength="11" placeholder="选填，11 位手机号" />
        </el-form-item>
        <el-form-item label="密码" prop="password">
          <el-input v-model="form.password" type="password" show-password maxlength="64"
                    :placeholder="form.id ? '留空则不修改' : `至少 ${limits.minPassword} 位`" />
        </el-form-item>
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
import { Avatar, Search, Plus } from '@element-plus/icons-vue'
import { userApi } from '@/api'
import { auth } from '@/utils/auth'
import { LIMITS as limits, loadLimits, passwordRule, phoneRule, textRule, usernameRule } from '@/utils/rules'

const loading = ref(false)
const list = ref([])
const total = ref(0)
const selfId = auth.user?.id
const formRef = ref(null)
const query = reactive({ keyword: '', pageNum: 1, pageSize: 10 })
const form = reactive({ visible: false, saving: false, id: 0, username: '', nickname: '', role: 'admin', phone: '', password: '' })
// 修复 DEF-017：字段级 rules，错误能红字定位到具体输入框
const rules = computed(() => ({
  username: [usernameRule('管理员账号')],
  nickname: [textRule('昵称', { max: 64, required: false })],
  role: [{ required: true, message: '请选择角色', trigger: 'change' }],
  phone: [phoneRule()],
  password: [passwordRule('密码', { allowEmpty: !!form.id })]
}))

async function load() {
  loading.value = true
  try {
    const data = await userApi.adminPage(query)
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
    visible: true, saving: false, id: row?.id || 0, username: row?.username || '',
    nickname: row?.nickname || '', role: row?.role || 'admin', phone: row?.phone || '', password: ''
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
      await userApi.adminUpdate({
        id: form.id, nickname: form.nickname, role: form.role, phone: form.phone,
        password: form.password || undefined
      })
    } else {
      await userApi.adminAdd({
        username: form.username, password: form.password, nickname: form.nickname,
        role: form.role, phone: form.phone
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
    await userApi.adminUpdate({ id: row.id, status: enabled ? 1 : 0 })
    row.status = enabled ? 1 : 0
    ElMessage.success(enabled ? '已启用' : '已停用')
  } catch {
    row.status = enabled ? 2 : 1 // 失败回滚开关，不让表格与实际状态不一致
  }
}

async function resetPassword(row) {
  const { value } = await ElMessageBox.prompt(`重置「${row.username}」的密码`, '重置密码', {
    inputPlaceholder: `新口令，至少 ${limits.minPassword} 位`
  }).catch(() => ({ value: null }))
  if (value === null) return
  // 后端只在 password 非空时写入口令，留空提交会造成“提了成功但其实没改”
  if (!value) return ElMessage.warning('请输入新口令')
  if (value.length < limits.minPassword) {
    return ElMessage.warning(`新口令至少 ${limits.minPassword} 位`)
  }
  try {
    await userApi.adminUpdate({ id: row.id, password: value })
    ElMessage.success('密码已重置')
  } catch {
    /* 拦截器已提示 */
  }
}

async function remove(row) {
  const okToDelete = await ElMessageBox.confirm(`删除管理员「${row.username}」？`, '危险操作', { type: 'warning' })
    .then(() => true)
    .catch(() => false) // 修复 DEF-016：取消不是异常
  if (!okToDelete) return
  try {
    await userApi.adminRemove(row.id)
    ElMessage.success('已删除')
    load()
  } catch {
    /* 拦截器已提示 */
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
