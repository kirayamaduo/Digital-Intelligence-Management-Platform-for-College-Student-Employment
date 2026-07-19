import { createApp } from 'vue'
import { createPinia } from 'pinia'
import App from './App.vue'
import router from './router'
import './styles/main.css'
import { clearLegacyAuthArtifacts } from './utils/authStorage'

// The student and admin apps share one HTTPS origin. Discard the old shared
// keys instead of guessing which role they belong to; users sign in once again.
clearLegacyAuthArtifacts()

const app = createApp(App)
app.use(createPinia())
app.use(router)
app.mount('#app')
