import pluginVue from "eslint-plugin-vue"
import tseslint from "typescript-eslint"
import vueParser from "vue-eslint-parser"

export default [
	{ ignores: ["dist/**", "node_modules/**"] },
	...tseslint.configs.recommended,
	...pluginVue.configs["flat/recommended"],
	{
		files: ["**/*.vue"],
		languageOptions: { parser: vueParser, parserOptions: { parser: tseslint.parser, sourceType: "module" } },
	},
	{
		rules: {
			// Formatting is Prettier's job.
			"vue/html-indent": "off",
			"vue/max-attributes-per-line": "off",
			"vue/singleline-html-element-content-newline": "off",
			"vue/html-self-closing": "off",
			"vue/html-closing-bracket-newline": "off",
			"vue/multi-word-component-names": "off",
		},
	},
]
