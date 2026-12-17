// Every mounted component gets the global __() the app installs in main.ts.
import { config } from "@vue/test-utils"
import { translation } from "./translate"

config.global.plugins.push(translation)
