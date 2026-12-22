import { createApp } from "vue"
import { createPinia } from "pinia"
import { FrappeUI } from "frappe-ui"
import App from "./App.vue"
import router from "./router"
import { setPollInterval, startRealtime } from "./realtime"
import { applyTheme } from "./theme"
import { translation } from "./translate"
import "./styles/tokens.css"

applyTheme()
// Screens keep themselves current (brief 0031); polling stands in when realtime is down.
setPollInterval(window.vecto_boot?.refresh_interval)
startRealtime(window.vecto_boot)
createApp(App).use(createPinia()).use(router).use(FrappeUI).use(translation).mount("#app")
