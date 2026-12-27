<template>
  <div class="book-card" @click="$emit('open', book)">
    <img class="book-cover" :src="cover" :alt="book.title" loading="lazy"
         @error="cover = fallback" />
    <div class="book-body">
      <div class="book-name">{{ book.title || '未命名' }}</div>
      <div class="bs-sub ellipsis">{{ book.author || '佚名' }}</div>
      <div class="bs-flex" style="justify-content: space-between">
        <span class="rating">★ {{ Number(book.rating || 0).toFixed(1) }}</span>
        <el-tag v-if="book.category" size="small" type="info" effect="plain">{{ book.category }}</el-tag>
      </div>
      <div v-if="book.reason" class="reason-line ellipsis-2">{{ book.reason }}</div>
      <div v-if="tags.length" class="tag-row">
        <el-tag v-for="t in tags.slice(0, 3)" :key="t" size="small" effect="light" round>{{ t }}</el-tag>
      </div>
      <slot name="footer" :book="book" />
    </div>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import { splitTags } from '@/utils/format'

const props = defineProps({ book: { type: Object, required: true } })
defineEmits(['open'])

// 后端封面接口在图书不存在时返回 404，占位图用内联 SVG 避免请求
const fallback =
  'data:image/svg+xml;charset=utf-8,' +
  encodeURIComponent(
    '<svg xmlns="http://www.w3.org/2000/svg" width="180" height="240">' +
      '<rect width="100%" height="100%" fill="#e8edf7"/>' +
      '<text x="50%" y="50%" font-size="16" fill="#8b97ac" text-anchor="middle">无封面</text>' +
      '</svg>'
  )
const cover = ref(props.book.cover || fallback)
const tags = computed(() => props.book.tagList || splitTags(props.book.tags))
</script>

<style scoped>
.ellipsis {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.ellipsis-2 {
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.rating {
  color: var(--bs-accent);
  font-weight: 600;
  font-size: 13px;
}
.tag-row {
  display: flex;
  gap: 4px;
  flex-wrap: wrap;
  margin-top: 2px;
}
</style>
