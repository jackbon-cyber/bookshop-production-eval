<template>
  <el-drawer :model-value="modelValue" size="520px" :with-header="false"
             @update:model-value="$emit('update:modelValue', $event)">
    <div v-loading="loading" class="detail">
      <template v-if="book">
        <div class="head">
          <img class="mini-cover" :src="book.cover" :alt="book.title" />
          <div class="flex-1">
            <h3>{{ book.title }}</h3>
            <div class="bs-sub">{{ book.author || '佚名' }}<span v-if="book.publisher"> · {{ book.publisher }}</span></div>
            <div class="bs-flex mt10" style="flex-wrap: wrap">
              <el-rate :model-value="Number(book.rating) || 0" disabled allow-half size="small" />
              <b class="rate-num">{{ Number(book.rating || 0).toFixed(1) }}</b>
              <span class="bs-sub">{{ book.ratingCount || 0 }} 人评 · 热度 {{ book.heat || 0 }}</span>
            </div>
            <div class="bs-flex mt10" style="flex-wrap: wrap">
              <el-tag size="small" effect="plain">{{ book.category || '未分类' }}</el-tag>
              <el-tag v-for="t in book.tagList" :key="t" size="small" type="success" effect="light">{{ t }}</el-tag>
              <el-tag size="small" type="info">难度 {{ book.difficulty }}/5</el-tag>
              <el-tag v-if="book.pages" size="small" type="info">{{ book.pages }} 页</el-tag>
            </div>
          </div>
        </div>

        <el-descriptions :column="2" size="small" border class="mt14">
          <el-descriptions-item label="ISBN">{{ book.isbn || '—' }}</el-descriptions-item>
          <el-descriptions-item label="定价">{{ book.price ? `¥${book.price}` : '—' }}</el-descriptions-item>
          <el-descriptions-item label="封面来源">{{ book.coverSource || 'local' }}</el-descriptions-item>
          <el-descriptions-item label="状态">{{ book.status === 1 ? '上架' : '下架' }}</el-descriptions-item>
        </el-descriptions>

        <h4 class="sec">内容简介</h4>
        <p class="desc">{{ book.description || '暂无简介' }}</p>

        <!-- 修复 DEF-015：这里漏了括号，isReader 是函数引用，永远为真 -->
        <template v-if="isReader()">
          <h4 class="sec">加入书架</h4>
          <div class="bs-flex shelf-op">
            <el-radio-group v-model="form.status" size="small">
              <el-radio-button value="want">想读</el-radio-button>
              <el-radio-button value="reading">在读</el-radio-button>
              <el-radio-button value="read">已读</el-radio-button>
            </el-radio-group>
            <el-rate v-model="form.rating" allow-half show-score score-template="{value} 分" size="small" />
          </div>
          <el-input v-model="form.comment" type="textarea" :rows="2" maxlength="120" show-word-limit
                    placeholder="写一句短评（120 字内，会出现在本书评论里）" />
          <div class="bs-flex mt10">
            <span class="bs-sub">进度</span>
            <el-slider v-model="form.progress" :max="100" :step="5" style="flex: 1" size="small" />
            <el-button type="primary" size="small" :loading="saving" @click="save">保存</el-button>
          </div>
          <div v-if="book.mine" class="bs-sub mt10">
            当前记录：{{ SHELF_TEXT[book.mine.status] }} · {{ book.mine.rating }} 分 · {{ book.mine.progress }}%
          </div>
        </template>
        <el-alert v-else type="info" :closable="false" class="mt14" show-icon
                  :title="isAdmin() ? '当前为管理员账号，书架/评分仅读者可用' : '登录读者账号后可收藏、评分与写短评'" />

        <template v-if="book.comments?.length">
          <h4 class="sec">读者短评（{{ book.comments.length }}）</h4>
          <div v-for="c in book.comments" :key="c.id" class="comment">
            <div class="bs-flex">
              <el-rate :model-value="Number(c.rating) || 0" disabled size="small" allow-half />
              <el-tag size="small" effect="plain">{{ SHELF_TEXT[c.status] || c.status }}</el-tag>
              <span class="bs-sub">{{ c.updateTime }}</span>
            </div>
            <div>{{ c.comment }}</div>
          </div>
        </template>

        <template v-if="book.similar?.length">
          <h4 class="sec">语义相似（本地向量库）</h4>
          <div class="similar">
            <div v-for="s in book.similar" :key="s.bookId" class="sim-item" @click="open(s.bookId)">
              <img :src="s.cover" :alt="s.title" />
              <span class="ellipsis">{{ s.title }}</span>
              <em>{{ s.score }}</em>
            </div>
          </div>
        </template>
      </template>
      <el-empty v-else-if="!loading" description="未找到图书" />
    </div>
  </el-drawer>
</template>

<script setup>
import { reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { bookApi, shelfApi } from '@/api'
import { isReader, isAdmin } from '@/utils/auth'
import { SHELF_TEXT } from '@/utils/format'

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  bookId: { type: [Number, String], default: 0 }
})
const emit = defineEmits(['update:modelValue', 'saved'])

const loading = ref(false)
const saving = ref(false)
const book = ref(null)
const form = reactive({ status: 'want', rating: 0, progress: 0, comment: '' })

async function load(id) {
  if (!id) return
  loading.value = true
  try {
    book.value = await bookApi.detail(id)
    const mine = book.value.mine || {}
    Object.assign(form, {
      status: mine.status || 'want',
      rating: Number(mine.rating) || 0,
      progress: Number(mine.progress) || 0,
      comment: mine.comment || ''
    })
  } catch {
    book.value = null
  } finally {
    loading.value = false
  }
}

function open(id) {
  emit('update:modelValue', true)
  load(id)
}

async function save() {
  // 修复 DEF-017：与后端 _read_rating/_read_progress 同口径，避免提交后才报错
  if (form.rating < 0 || form.rating > 5) return ElMessage.warning('评分需在 0~5 分之间')
  if (form.progress < 0 || form.progress > 100) return ElMessage.warning('进度需在 0~100 之间')
  if ((form.comment || '').length > 120) return ElMessage.warning('短评不能超过 120 字')
  saving.value = true
  try {
    await shelfApi.save({ bookId: book.value.id, ...form })
    ElMessage.success('已保存到书架')
    emit('saved', book.value.id)
    await load(book.value.id)
  } catch {
    /* 修复 DEF-016：拦截器已弹错，这里兼带吃掉 rejection */
  } finally {
    saving.value = false
  }
}

watch(() => [props.modelValue, props.bookId], ([visible, id]) => {
  if (visible && id) load(id)
}, { immediate: true })
</script>

<style scoped>
.detail {
  min-height: 300px;
}
.head {
  display: flex;
  gap: 14px;
}
.mini-cover {
  width: 108px;
  aspect-ratio: 3 / 4;
  object-fit: cover;
  border-radius: 8px;
  background: #eef1f7;
}
.flex-1 {
  flex: 1;
  min-width: 0;
}
h3 {
  margin: 0 0 4px;
  font-size: 18px;
}
.sec {
  margin: 18px 0 8px;
  font-size: 14px;
  border-left: 3px solid var(--bs-primary);
  padding-left: 8px;
}
.desc {
  color: #47515f;
  line-height: 1.75;
  margin: 0;
  font-size: 13px;
}
.rate-num {
  color: var(--bs-accent);
}
.shelf-op {
  flex-wrap: wrap;
  margin-bottom: 8px;
}
.comment {
  background: #f7f9fc;
  border-radius: 8px;
  padding: 8px 10px;
  font-size: 13px;
  margin-bottom: 8px;
}
.similar {
  display: grid;
  grid-template-columns: repeat(5, 1fr);
  gap: 8px;
}
.sim-item {
  cursor: pointer;
  font-size: 12px;
}
.sim-item img {
  width: 100%;
  aspect-ratio: 3 / 4;
  object-fit: cover;
  border-radius: 6px;
  background: #eef1f7;
}
.sim-item em {
  font-style: normal;
  color: var(--bs-text-sub);
}
.ellipsis {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  margin: 3px 0 1px;
}
</style>
