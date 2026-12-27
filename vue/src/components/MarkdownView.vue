<template>
  <div class="md-body" v-html="html" />
</template>

<script setup>
import { computed } from 'vue'
import { marked } from 'marked'

const props = defineProps({
  content: { type: String, default: '' },
  inline: { type: Boolean, default: false }
})

marked.setOptions({ gfm: true, breaks: true, mangle: false, headerIds: false })

/**
 * 安全修复 DEF-007：原先只用正则剔 <script> 与带引号的事件属性，
 * `<img src=x onerror=alert(1)>`（无引号）与 `<svg onload=...>` 均可绕过并实测执行。
 * 改为 DOMParser + 标签/属性白名单，逐节点重建，不依赖第三方 sanitize 库。
 */
const ALLOWED = {
  a: ['href', 'title'],
  p: [], br: [], span: ['class'], div: ['class'],
  strong: [], b: [], em: [], i: [], u: [], s: [], del: [], mark: [], small: [], sub: [], sup: [],
  ul: ['start'], ol: ['start', 'type'], li: ['class'],
  blockquote: [], code: ['class'], pre: [], kbd: [],
  h1: [], h2: [], h3: [], h4: [], h5: [], h6: [],
  table: [], thead: [], tbody: [], tfoot: [], tr: [],
  th: ['colspan', 'rowspan', 'align'], td: ['colspan', 'rowspan', 'align'],
  hr: [], img: ['src', 'alt', 'title'], dl: [], dt: [], dd: []
}
// 直接整段丢弃（不保留其文本），避免 style/script 内容以纯文本形式泄漏到页面
const DROP = ['script', 'style', 'iframe', 'object', 'embed', 'link', 'meta', 'base', 'form', 'input', 'button', 'textarea', 'select', 'option', 'svg', 'math', 'template', 'noscript']
const URL_ATTR = { href: true, src: true }
const BAD_URL = /^(javascript|vbscript|livescript|data:text\/html|file):/i

function safeUrl(value, name) {
  const raw = String(value || '').replace(/[\u0000-\u001f\u007f]/g, '').trim()
  const flat = raw.replace(/\s+/g, '').toLowerCase()
  if (!flat) return ''
  if (flat.startsWith('data:image/')) return ['img'].includes(name) ? raw : ''
  if (BAD_URL.test(flat)) return ''
  if (name === 'a' && /^(mailto:|tel:)/i.test(flat)) return ''
  return raw
}

function applyAttrs(el, name) {
  const allow = ALLOWED[name]
  for (const attr of Array.from(el.attributes)) {
    const key = attr.name.toLowerCase()
    if (key.startsWith('on') || !allow.includes(key)) {
      el.removeAttribute(attr.name)
      continue
    }
    if (URL_ATTR[key]) {
      const url = safeUrl(attr.value, name)
      if (!url) {
        el.parentNode?.removeChild(el)
        return false
      }
      el.setAttribute(key, url)
      if (key === 'href' && /^https?:/i.test(url)) el.setAttribute('rel', 'noopener noreferrer')
    }
  }
  if (name === 'a') {
    el.setAttribute('target', '_blank')
    el.setAttribute('rel', 'noopener noreferrer')
  }
  return true
}

function cleanNode(node) {
  let child = node.firstChild
  while (child) {
    const next = child.nextSibling
    if (child.nodeType === 1) {
      const name = child.tagName.toLowerCase()
      if (DROP.includes(name)) {
        child.parentNode?.removeChild(child)
      } else if (!ALLOWED[name]) {
        cleanNode(child)
        while (child.firstChild) node.insertBefore(child.firstChild, child)
        child.parentNode?.removeChild(child)
      } else if (applyAttrs(child, name) !== false) {
        cleanNode(child)
      }
    } else if (child.nodeType !== 3) {
      child.parentNode?.removeChild(child)
    }
    child = next
  }
}

function sanitize(source) {
  // 直接清洗 body，避免包裹层被内容里的闭合标签提前剪断
  const doc = new DOMParser().parseFromString(String(source || ''), 'text/html')
  if (!doc.body) return ''
  cleanNode(doc.body)
  return doc.body.innerHTML
}

const html = computed(() => {
  const text = props.content || ''
  if (!text.trim()) return ''
  return sanitize(props.inline ? marked.parseInline(text) : marked.parse(text))
})
</script>
