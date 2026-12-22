// Every mounted component gets the global __() the app installs in main.ts.
import { config } from "@vue/test-utils"
import { translation } from "./translate"

config.global.plugins.push(translation)
// Render TransitionGroup's own tag (the live activity's <ol>), so tests see the real markup.
config.global.stubs = { ...config.global.stubs, "transition-group": false, TransitionGroup: false }
