import { createApp } from 'vue'
import ElementPlus from 'element-plus'
import zhCn from 'element-plus/es/locale/lang/zh-cn'
import 'element-plus/dist/index.css'

import App from './App.vue'
import router from './router'
import './styles/index.css'

// 图标未启用自动导入：各页面在 <script> 中显式 import 所需图标
createApp(App).use(ElementPlus, { locale: zhCn }).use(router).mount('#app')
