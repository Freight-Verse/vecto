// Light/dark: follows the OS until the user picks one; the choice is kept in localStorage.
const KEY = "vecto.theme"
type Theme = "light" | "dark"

export function currentTheme(): Theme {
	const saved = localStorage.getItem(KEY)
	if (saved === "light" || saved === "dark") return saved
	return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light"
}

export function applyTheme(theme: Theme = currentTheme()) {
	document.documentElement.setAttribute("data-theme", theme)
}

export function toggleTheme(): Theme {
	const next: Theme = currentTheme() === "dark" ? "light" : "dark"
	localStorage.setItem(KEY, next)
	applyTheme(next)
	return next
}
