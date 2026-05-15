import { createApp } from 'vue'
import App from './App.vue'
import router from './router'
import { LoggingPlugin } from './utils/logger'
import './style.css'
import 'molstar/build/viewer/theme/light.css'

const app = createApp(App)

// Install logging plugin
app.use(LoggingPlugin)

// Use router
app.use(router)

// Mount app
app.mount('#app')

// Let html/body use style.css (warm gradient on html, transparent body)
document.documentElement.style.height = '100%'
document.body.style.height = '100%'
document.body.style.margin = '0'
document.body.style.background = 'transparent'
document.body.style.backgroundAttachment = 'fixed'