<template>
  <div class="bs-page" v-loading="loading">
    <div class="bs-title">
      <el-icon><Setting /></el-icon>AI 模型配置
      <small>写入 llm_config 表并热生效，无需重启；留空 API Key 即回到本地规则引擎</small>
      <span class="grow"></span>
      <el-tag :type="form.llmEnabled ? 'success' : 'warning'" effect="dark">
        当前：{{ form.llmEnabled ? '大模型 + 本地兜底' : '本地规则引擎（离线可用）' }}
      </el-tag>
    </div>

    <div class="row">
      <section class="bs-card">
        <h4 class="sub">快速选择服务商</h4>
        <div class="providers">
          <div v-for="p in PROVIDERS" :key="p.name" class="provider" :class="{ on: form.baseUrl === p.baseUrl }"
               @click="applyProvider(p)">
            <b>{{ p.name }}</b>
            <span class="bs-sub">{{ p.model }}</span>
          </div>
        </div>

        <el-form :model="form" label-width="120px" class="mt14">
          <el-form-item label="API Key">
            <el-input v-model="form.apiKey" show-password
                      :placeholder="form.hasKey ? '已配置（回显为掩码，输入新值可覆盖）' : '留空则全局降级为本地规则引擎'" />
            <div class="bs-sub">{{ form.hasKey ? '检测到已保存的 Key，保存时含 * 的掩码串不会覆盖真实值' : '未配置 Key' }}</div>
          </el-form-item>
          <el-form-item label="Base URL">
            <el-input v-model="form.baseUrl" placeholder="OpenAI 协议地址，如 https://api.deepseek.com/v1" />
          </el-form-item>
          <el-form-item label="对话模型">
            <el-input v-model="form.chatModel" placeholder="deepseek-chat / gpt-4o-mini / qwen-plus …" />
          </el-form-item>
          <el-form-item label="视觉模型">
            <el-input v-model="form.visionModel" placeholder="留空则识图走 PIL 主色分析，如 qwen-vl-max" />
          </el-form-item>
          <el-form-item label="Embedding 模型">
            <el-input v-model="form.embedModel" placeholder="text-embedding-3-small；留空用本地 n-gram 哈希向量" />
          </el-form-item>
          <el-form-item label="Temperature">
            <el-slider v-model="form.temperature" :min="0" :max="2" :step="0.1" show-input style="width: 320px" />
          </el-form-item>
          <el-form-item label="超时(秒)">
            <el-input-number v-model="form.timeout" :min="5" :max="300" :step="5" />
          </el-form-item>
          <div class="bs-flex">
            <el-button type="primary" :loading="saving" @click="save">保存并热生效</el-button>
            <el-button :loading="testing" @click="test">测试连接</el-button>
            <el-button @click="reload">重新加载</el-button>
            <el-button text type="danger" @click="clearKey">清空 Key（转离线）</el-button>
          </div>
        </el-form>
      </section>

      <section class="bs-card">
        <h4 class="sub">连通性测试</h4>
        <template v-if="result.msg">
          <el-alert :type="result.ok ? 'success' : 'error'" :closable="false" show-icon :title="result.msg" />
          <el-descriptions :column="1" size="small" border class="mt10">
            <el-descriptions-item label="引擎">{{ result.engine === 'llm' ? '大模型' : '本地规则' }}</el-descriptions-item>
            <el-descriptions-item label="耗时">{{ fmtMs(result.costMs) }}</el-descriptions-item>
            <el-descriptions-item label="对话">{{ result.chat || '—' }}</el-descriptions-item>
            <el-descriptions-item label="向量化">{{ result.embedding || '—' }}</el-descriptions-item>
          </el-descriptions>
        </template>
        <el-empty v-else :image-size="60" description="点击「测试连接」验证 Key 与模型可用性" />

        <h4 class="sub">环境变量默认值（settings.py）</h4>
        <el-table :data="envRows" size="small" border>
          <el-table-column prop="key" label="配置项" width="120" />
          <el-table-column prop="value" label="默认值" show-overflow-tooltip />
          <el-table-column prop="remark" label="说明" min-width="150" show-overflow-tooltip />
        </el-table>

        <h4 class="sub">降级机制</h4>
        <ul class="down">
          <li>意图路由：LLM 结构化输出 → 关键词规则路由</li>
          <li>推荐：LLM 二次重排 → 四路混合打分（语义 + 协同过滤 + 联网 + 画像）</li>
          <li>规划：ReAct Agent 调工具 → 规则排期（1 页/分钟，≤3 本，天数 1~60）</li>
          <li>识图：视觉大模型 JSON → PIL 尺寸/主色弱标签</li>
          <li>Embedding：OpenAI Embeddings → 字符 n-gram 哈希向量（1024 维）</li>
        </ul>
      </section>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Setting } from '@element-plus/icons-vue'
import { llmApi } from '@/api'
import { setEngine } from '@/utils/auth'
import { fmtMs } from '@/utils/format'

const PROVIDERS = [
  { name: 'DeepSeek', baseUrl: 'https://api.deepseek.com/v1', model: 'deepseek-chat', embed: '' },
  { name: 'OpenAI', baseUrl: 'https://api.openai.com/v1', model: 'gpt-4o-mini', embed: 'text-embedding-3-small' },
  { name: '通义千问', baseUrl: 'https://dashscope.aliyuncs.com/compatible-mode/v1', model: 'qwen-plus', embed: 'text-embedding-v3', vision: 'qwen-vl-max' },
  { name: '智谱 GLM', baseUrl: 'https://open.bigmodel.cn/api/paas/v4', model: 'glm-4-flash', embed: 'embedding-3' },
  { name: 'Moonshot', baseUrl: 'https://api.moonshot.cn/v1', model: 'moonshot-v1-8k', embed: '' },
  { name: 'Ollama 本地', baseUrl: 'http://127.0.0.1:11434/v1', model: 'qwen2.5:7b', embed: 'nomic-embed-text' }
]

const loading = ref(false)
const saving = ref(false)
const testing = ref(false)
const result = reactive({})
const form = reactive({
  apiKey: '', hasKey: false, baseUrl: '', chatModel: '', visionModel: '',
  embedModel: '', temperature: 0.7, timeout: 60, llmEnabled: false
})

const envRows = computed(() =>
  Object.entries(config.envDefault || {}).map(([key, value]) => ({
    key, value: String(value ?? ''), remark: (config.remarks || {})[key] || ''
  }))
)
const config = reactive({ envDefault: {}, remarks: {} })

async function load() {
  loading.value = true
  try {
    const data = await llmApi.config()
    Object.assign(config, data)
    Object.assign(form, {
      apiKey: data.apiKey || '', hasKey: !!data.hasKey, baseUrl: data.baseUrl || '',
      chatModel: data.chatModel || '', visionModel: data.visionModel || '', embedModel: data.embedModel || '',
      temperature: Number(data.temperature ?? 0.7), timeout: Number(data.timeout ?? 60),
      llmEnabled: !!data.llmEnabled
    })
  } catch {
    /* 修复 DEF-016：接口失败由拦截器 toast，不保留未处理 rejection */
  } finally {
    loading.value = false
  }
}

function applyProvider(p) {
  form.baseUrl = p.baseUrl
  form.chatModel = p.model
  form.embedModel = p.embed || form.embedModel
  if (p.vision) form.visionModel = p.vision
  ElMessage.info(`已填入 ${p.name} 的默认地址与模型，仍需填写 API Key`)
}

async function save() {
  // 修复 DEF-017：地址必须是 http(s)，模型名非空，否则后端只会存下一个能调用失败的配置
  const baseUrl = String(form.baseUrl || '').trim()
  if (baseUrl && !/^https?:\/\//i.test(baseUrl)) {
    return ElMessage.warning('Base URL 需以 http:// 或 https:// 开头（留空则用 OpenAI 官方地址）')
  }
  if (form.llmEnabled && !String(form.chatModel || '').trim()) {
    return ElMessage.warning('启用大模型时至少填写对话模型名')
  }
  saving.value = true
  try {
    const payload = {
      apiKey: form.apiKey, baseUrl, chatModel: form.chatModel,
      visionModel: form.visionModel, embedModel: form.embedModel,
      temperature: form.temperature, timeout: form.timeout
    }
    const data = await llmApi.save(payload)
    Object.assign(form, data.config || {}, { llmEnabled: !!data.llmEnabled })
    setEngine(data.config || {})
    ElMessage.success(data.llmEnabled ? '已保存，大模型已启用' : '已保存，仍运行在本地规则引擎')
    await load()
  } catch {
    /* 修复 DEF-016 */
  } finally {
    saving.value = false
  }
}

async function test() {
  testing.value = true
  try {
    Object.assign(result, await llmApi.test({
      apiKey: form.apiKey, baseUrl: form.baseUrl, chatModel: form.chatModel, embedModel: form.embedModel
    }))
  } catch {
    /* 修复 DEF-016 */
  } finally {
    testing.value = false
  }
}

async function reload() {
  try {
    const data = await llmApi.reload()
    setEngine(data)
    ElMessage.success('已重新加载配置')
    await load()
  } catch {
    /* 修复 DEF-016 */
  }
}

async function clearKey() {
  const pass = await ElMessageBox.confirm('清空 API Key 后系统会降级为本地规则引擎 + 本地向量检索，确认？', '转为离线', {
    type: 'warning'
  }).then(() => true).catch(() => false) // 取消不是异常
  if (!pass) return
  try {
    await llmApi.save({ apiKey: '' })
    ElMessage.success('已清空，当前为离线规则引擎')
    await load()
  } catch {
    /* 修复 DEF-016 */
  }
}

onMounted(load)
</script>

<style scoped>
.row {
  display: grid;
  grid-template-columns: 1.15fr 1fr;
  gap: 14px;
  align-items: start;
}
.sub {
  margin: 0 0 10px;
  font-size: 14px;
  border-left: 3px solid var(--bs-primary);
  padding-left: 8px;
}
.providers {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(140px, 1fr));
  gap: 8px;
}
.provider {
  border: 1px solid var(--bs-border);
  border-radius: 8px;
  padding: 8px 10px;
  cursor: pointer;
  display: flex;
  flex-direction: column;
}
.provider:hover {
  border-color: var(--bs-primary);
}
.provider.on {
  border-color: var(--bs-primary);
  background: var(--bs-primary-soft);
}
.provider span {
  font-size: 11px;
}
.down {
  margin: 0;
  padding-left: 18px;
  font-size: 12px;
  color: var(--bs-text-sub);
  line-height: 1.9;
}
.grow {
  flex: 1;
}
.bs-title .grow {
  flex: 1;
}
</style>
