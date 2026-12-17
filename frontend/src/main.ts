import { createApp } from "vue"
import { createPinia } from "pinia"
import { FrappeUI } from "frappe-ui"
import App from "./App.vue"
import router from "./router"
import { applyTheme } from "./theme"
import { translation } from "./translate"
import "./styles/tokens.css"

applyTheme()
createApp(App).use(createPinia()).use(router).use(FrappeUI).use(translation).mount("#app")
