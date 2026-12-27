// QA 静态检查：模板里用到的局部组件 / 图标是否已导入（复现 ChatDotRound 一类的 “Failed to resolve component”）
const fs = require('fs')
const path = require('path')

function walk(dir, out = []) {
  for (const f of fs.readdirSync(dir)) {
    const p = path.join(dir, f)
    if (fs.statSync(p).isDirectory()) walk(p, out)
    else if (f.endsWith('.vue')) out.push(p)
  }
  return out
}

const EL = new Set(['el-icon', 'el-button', 'el-input', 'el-form', 'el-select', 'el-option', 'el-table', 'el-tag', 'el-card'])
const ICON_MOD = path.join(__dirname, '..', '..', 'vue', 'node_modules', '@element-plus', 'icons-vue', 'dist', 'index.js')
const KNOWN_ICONS = new Set(fs.existsSync(ICON_MOD) ? Object.keys(require(ICON_MOD)) : [])

const root = path.join(__dirname, '..', '..', 'vue', 'src')
let issues = 0
for (const file of walk(root)) {
  const src = fs.readFileSync(file, 'utf8')
  const tpl = (src.match(/<template>([\s\S]*?)<\/template>/) || ['', ''])[1]
  const script = (src.match(/<script[^>]*>([\s\S]*?)<\/script>/) || ['', ''])[1]
  const imported = new Set()
  for (const m of script.matchAll(/import\s*\{([^}]*)\}\s*from\s*['"][^'"]+['"]/g)) {
    m[1].split(',').forEach((x) => imported.add(x.trim().split(/\s+as\s+/).pop()))
  }
  for (const m of script.matchAll(/import\s+(\w+)\s+from/g)) imported.add(m[1])
  const used = new Set()
  for (const m of tpl.matchAll(/<([A-Z][A-Za-z0-9]*)[\s/>]/g)) used.add(m[1])
  for (const m of tpl.matchAll(/:\s*is=\"([A-Za-z_$][\w$]*)\"/g)) used.add(m[1])
  for (const name of used) {
    if (EL.has(name.toLowerCase())) continue
    if (!imported.has(name)) {
      const hint = KNOWN_ICONS.has(name) ? '（@element-plus/icons-vue 存在该图标，但未 import）' : '（非 Element Plus 图标，来源不明）'
      console.log(`[MISS] ${path.relative(root, file)}  模板使用 <${name}/> 但未导入 ${hint}`)
      issues++
    }
  }
  // 导入了但模板没用（可能是 ICONS 映射表引用，脚本里出现即算使用）
  for (const name of imported) {
    if (/^el/i.test(name)) continue
    if (!new RegExp(`\\b${name}\\b`).test(tpl + script.replace(new RegExp(`import[\\s\\S]*?from[^\\n]+`, 'g'), ''))) {
      console.log(`[UNUSED] ${path.relative(root, file)}  导入 ${name} 未使用`)
      issues++
    }
  }
}
console.log(`\n共 ${issues} 处待确认`)
