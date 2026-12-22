import frappeUIPreset from "frappe-ui/tailwind"

// Brand tokens (docs/BRAND.md) as `vecto-*` colours; values live in src/styles/tokens.css.
const v = (name) => `var(--v-${name})`
export default {
	presets: [frappeUIPreset],
	content: [
		"./index.html",
		"./src/**/*.{vue,js,ts}",
		"./node_modules/frappe-ui/src/**/*.{vue,js,ts}",
		"./node_modules/frappe-ui/experimental/**/*.{vue,js,ts}", // the Calendar view uses frappe-ui/experimental
	],
	theme: {
		extend: {
			fontFamily: {
				sans: ["Inter", "system-ui", "sans-serif"],
				mono: ["JetBrains Mono", "ui-monospace", "monospace"],
			},
			boxShadow: {
				overlay: v("shadow-overlay"),
				"inset-line": "inset 0 0 0 1px var(--v-line)",
				"active-row": "inset 2px 0 0 var(--v-ink)", // the row open in the Record Preview
			},
			borderRadius: { marker: "2px", segment: "7px" },
			lineHeight: { shell: "18px", stack: "15px" },
			// Shell sizes from the Design canvas (brief 0010).
			spacing: {
				0.75: "3px",
				1.25: "5px",
				1.75: "7px",
				2.25: "9px",
				5.5: "22px",
				9.5: "38px",
				"ws-menu": "248px",
				sidebar: "216px",
				rail: "52px",
				row: "30px",
				crumb: "26px",
				"nav-head": "26px", // a sidebar group heading that folds its group (board 196)
				profile: "38px",
				avatar: "22px",
				select: "34px",
				4.5: "18px",
				popover: "330px",
				"filter-summary": "340px",
				"filter-builder": "620px",
				"form-rail": "300px", // Load Form right rail (board 11)
				notifications: "360px", // the bell panel (board 166)
				missing: "420px", // the Missing list (board 200)
			},
			// Canvas type: Inter 13/18 with no extra tracking (Frappe UI's text-sm adds 0.02em and weight 420).
			fontSize: {
				shell: ["13px", { lineHeight: "18px", letterSpacing: "0", fontWeight: "400" }],
				label: ["11px", { lineHeight: "16px", letterSpacing: "0" }],
				meta: ["12px", { lineHeight: "18px", letterSpacing: "0", fontWeight: "400" }],
				"2xs": ["10px", { lineHeight: "14px", letterSpacing: "0" }],
			},
			colors: {
				vecto: Object.fromEntries(
					[
						"paper",
						"surface",
						"raised",
						"overlay",
						"hover",
						"line",
						"line-strong",
						"ink",
						"ink-secondary",
						"ink-muted",
						"primary",
						"on-primary",
						"signal",
						"signal-text",
						"signal-tint",
						"signal-tint-ink",
						"success",
						"success-tint",
						"success-ink",
						"warning",
						"warning-tint",
						"warning-ink",
						"danger",
						"danger-tint",
						"danger-ink",
						"info",
						"info-tint",
						"info-ink",
					].map((name) => [name, v(name)]),
				),
			},
		},
	},
}
