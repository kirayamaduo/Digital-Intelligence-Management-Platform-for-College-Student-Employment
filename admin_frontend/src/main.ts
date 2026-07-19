import { createApp } from 'vue'
import { createPinia } from 'pinia'
import ElementPlus from 'element-plus'
import 'element-plus/dist/index.css'
import App from './App.vue'
import router from './router'
import './styles/main.css'
import { clearLegacyAuthArtifacts } from './utils/authStorage'

// Never migrate the former origin-wide token into an admin session. The two
// frontends now keep independent credentials even though they share a host.
clearLegacyAuthArtifacts()

const app = createApp(App)
app.use(createPinia())
app.use(router)
app.use(ElementPlus)
app.mount('#app')
