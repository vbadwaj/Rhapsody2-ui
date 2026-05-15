import { createApp } from 'vue'
import App from './App.vue'
import router from './router'
import { LoggingPlugin } from './utils/logger'
import './style.css'
import 'molstar/build/viewer/theme/light.css'

const app = createApp(App)

app.use(LoggingPlugin)

app.use(router)

app.mount('#app')

document.documentElement.style.height = '100%'
document.body.style.height = '100%'
document.body.style.margin = '0'
document.body.style.background = 'transparent'
document.body.style.backgroundAttachment = 'fixed'