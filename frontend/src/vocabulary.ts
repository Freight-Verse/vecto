// Configurable vocabulary from the boot data (Select options on the DocTypes), never fixed lists (AGENTS §4).
import { __ } from "@/translate"

const boot = () => (typeof window !== "undefined" ? window.vecto_boot : undefined)

export function loadTypes(): string[] {
	return boot()?.load_types ?? []
}

export function stopTypes(): string[] {
	return boot()?.stop_types ?? []
}

/** Options for a Select or TabButtons: stored value, translated label. */
export function asOptions(values: string[]) {
	return values.map((v) => ({ label: __(v), value: v }))
}
