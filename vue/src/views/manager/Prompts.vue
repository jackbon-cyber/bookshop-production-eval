<template>
  <div class="bs-page" v-loading="loading">
    <div class="bs-title">
      <el-icon><EditPen /></el-icon>Prompt 模板
      <small>优先级：数据库自定义 &gt; 内置默认；保存后立即生效（prompts.get_prompt 每次读取）</small>
      <span class="grow"></span>
      <el-button size="small" @click="load"><el-icon><Refresh /></el-icon>&nbsp;刷新</el-button>
    </div>

    <div class="row">
      <aside class="bs-card list">
        <div v-for="p in items" :key="p.pkey" :class="['item', { on: current.pkey === p.pkey }]" @click="pick(p)">
          <div class="bs-flex" style="justify-content: space-between">
            <b>{{ p.name }}</b>
            <el-tag size="small" :type="p.source === 'db' ? 'success' : 'info'" effect="plain">
              {{ p.source === 'db' ? '自定义' : '内置' }}
            </el-tag>
          </div>
          <div class="bs-sub">{{ NODE_TEXT[p.node] || p.node }} · {{ p.pkey }}</div>
          <div class="bs-sub">
            <el-tag size="small" :type="p.enabled ? 'success' : 'danger'" effect="light">
              {{ p.enabled ? '已启用' : '已停用（走内置）' }}
            </el-tag>
            {{ p.updateTime || '未修改' }}
          </div>
        </div>
      </aside>

      <section class="bs-card editor">
        <template v-if="current.pkey">
          <div class="bs-flex head">
            <el-input v-model="current.name" style="width: 220px" placeholder="模块名称" />
            <el-select v-model="current.node" style="width: 140px">
              <el-option v-for="n in NODE_LIST" :key="n" :label="NODE_TEXT[n]" :value="n" />
            </el-select>
            <el-switch v-model="current.enabled" :active-value="1" :inactive-value="0" active-text="启用"
                       inline-prompt @change="toggle" />
            <span class="grow"></span>
            <el-button size="small" @click="restore">恢复内置内容</el-button>
            <el-button size="small" type="primary" :loading="saving" @click="save">保存模板</el-button>
          </div>

          <el-input v-model="current.remark" class="mt10" placeholder="备注说明" />

          <div class="vars mt10">
            <span class="bs-sub">可用变量：</span>
            <el-tag v-for="v in vars" :key="v" size="small" effect="plain" class="pointer"
                    @click="appendVar(v)">{{ '{' + v + '}' }}</el-tag>
            <span v-if="!vars.length" class="bs-sub">该模块无占位变量</span>
          </div>

          <el-input v-model="current.content" type="textarea" :rows="16" class="mt10" resize="vertical"
                    placeholder="System Prompt 内容，支持 {query} 之类的占位符" />

          <div v-if="builtinText" class="compare mt10">
            <div class="bs-flex">
              <b>内置默认</b>
              <span class="bs-sub">{{ diffText }}</span>
            </div>
            <pre>{{ builtinText }}</pre>
          </div>
        </template>
        <el-empty v-else description="左侧选择一个 Prompt 模块" />
      </section>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { EditPen, Refresh } from '@element-plus/icons-vue'
import { promptApi } from '@/api'
import { NODE_LIST, NODE_TEXT } from '@/utils/format'

const loading = ref(false)
const saving = ref(false)
const items = ref([])
const builtin = reactive({})
const current = reactive({})

// 修复 DEF-009：/prompt/defaults 返回的是 {name,node,content,...} 对象，
// 旧代码把整个对象当字符串用，导致变量列表为空、内置对照区显示 [object Object]
const builtinText = computed(() => builtin[current.pkey]?.content || '')

// 占位变量直接从内置模板推导，避免与 prompts.py 不同步
const vars = computed(() =>
  Array.from(new Set([...extractVars(builtinText.value), ...extractVars(current.content)]))
)
const diffText = computed(() =>
  (current.content || '').trim() === builtinText.value.trim() ? '与内置一致' : '已自定义，与内置不同'
)

function extractVars(text) {
  const found = String(text || '').match(/\{([a-zA-Z_][a-zA-Z0-9_]*)\}/g) || []
  return Array.from(new Set(found.map((f) => f.slice(1, -1))))
}

async function load() {
  loading.value = true
  try {
    items.value = await promptApi.list().catch(() => [])
    Object.assign(builtin, await promptApi.defaults().catch(() => ({})))
    if (!current.pkey && items.value.length) pick(items.value[0])
    else pick(items.value.find((p) => p.pkey === current.pkey) || items.value[0])
  } finally {
    loading.value = false
  }
}

function pick(p) {
  if (!p) return
  Object.assign(current, JSON.parse(JSON.stringify(p)))
  if (!current.enabled && current.enabled !== 0) current.enabled = 1
  // DB 行内容为空时回填内置模板，避免编辑器一片空白
  if (!current.content) current.content = builtin[p.pkey]?.content || ''
}

async function save() {
  if (!String(current.content || '').trim()) return ElMessage.warning('模板内容不能为空')
  if (String(current.content).length > 4000) return ElMessage.warning('模板内容不能超过 4000 字')
  saving.value = true
  try {
    await promptApi.save({
      pkey: current.pkey, name: current.name, node: current.node,
      content: current.content, remark: current.remark, enabled: current.enabled
    })
    ElMessage.success('模板已保存，立即生效')
    load()
  } catch {
    /* 修复 DEF-016：拦截器已提示，这里吞掉 rejection */
  } finally {
    saving.value = false
  }
}

async function toggle() {
  if (!current.id) return ElMessage.info('内置模板尚未落库，保存后才会出现在数据库列表')
  try {
    await promptApi.toggle(current.id, current.enabled)
    ElMessage.success(current.enabled ? '已启用' : '已停用（该模块回落到内置默认）')
    load()
  } catch {
    current.enabled = current.enabled ? 0 : 1
  }
}

async function restore() {
  const text = builtinText.value
  if (!text) return ElMessage.info('该模块没有内置默认值')
  try {
    await ElMessageBox.confirm('用内置默认内容覆盖当前编辑框？（尚未写库，仍需点击保存）', '提示', { type: 'warning' })
  } catch {
    return
  }
  current.content = text
}

function appendVar(v) {
  current.content = `${current.content || ''}{${v}} `
}

onMounted(load)
</script>

<style scoped>
.row {
  display: grid;
  grid-template-columns: 258px 1fr;
  gap: 14px;
  align-items: start;
}
.list {
  padding: 8px;
  position: sticky;
  top: 12px;
}
.item {
  padding: 9px 10px;
  border-radius: 9px;
  cursor: pointer;
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.item:hover {
  background: var(--bs-primary-soft);
}
.item.on {
  background: var(--bs-primary-soft);
  outline: 1px solid var(--bs-primary);
}
.head {
  flex-wrap: wrap;
}
.vars {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}
.compare pre {
  margin: 6px 0 0;
  background: #f7f9fc;
  border-radius: 8px;
  padding: 10px;
  font-size: 12px;
  max-height: 220px;
  overflow: auto;
  white-space: pre-wrap;
}
.editor :deep(textarea) {
  font-family: Consolas, Menlo, monospace;
  font-size: 13px;
  line-height: 1.7;
}
.grow {
  flex: 1;
}
.bs-title .grow {
  flex: 1;
}
</style>
