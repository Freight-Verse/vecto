// @vitest-environment happy-dom
import { describe, expect, it, beforeEach, vi } from "vitest"
import { mount, flushPromises } from "@vue/test-utils"
import { createPinia, setActivePinia } from "pinia"
import { createMemoryHistory, createRouter } from "vue-router"
import { defineComponent, h } from "vue"
import AppSidebar from "./AppSidebar.vue"
import AssistantPanel from "./AssistantPanel.vue"
import { claudeCodeCommand, mcpUrl, pagePrompts, promptPage } from "@/assistant"
import ProfileMenu from "./ProfileMenu.vue"
import IconButton from "@/components/IconButton.vue"
import AppShell from "@/layouts/AppShell.vue"
import { useLayout } from "@/stores/layout"
import { useSession } from "@/stores/session"
import { useSpace } from "@/stores/space"
import type { Space } from "@/types"

// The standard Vecto Space as the server sends it (vecto/ui/spaces/vecto.json): the sidebar comes from here.
const page = (id: string, legacy: string, component: string) => ({
	id,
	slug: id,
	title: id,
	legacy_path: legacy,
	blocks: [
		{
			instance: id,
			component,
			version: "^1.0",
			layout: { x: 0, y: 0, w: 12 },
			config: {},
			bindings: {},
			takes: [],
			state: "ok" as const,
			message: null,
			title: null,
			app: "vecto",
			component_version: "1.0.0",
		},
	],
})
const SPACE: Space = {
	id: "vecto",
	title: "Vecto",
	is_standard: true,
	modified: "",
	navigation: [
		{ section: null, items: [{ id: "n.home", label: "Home", icon: "home", page: "home" }] },
		{
			section: "Operations",
			items: [
				{ id: "n.loads", label: "Loads", icon: "loads", page: "loads" },
				{ id: "n.customers", label: "Customers", icon: "customers", page: "customers" },
			],
		},
	],
	pages: [
		page("home", "/", "vecto.load.categories"),
		page("loads", "/loads", "vecto.load.list"),
		page("customers", "/customers", "vecto.customer.list"),
	],
}

// Frappe UI's source doesn't load under Vitest (extensionless ESM imports), and its Tooltip and Dialog need a
// provider and portals. These stand-ins keep what the user sees: the tooltip text, the button.
vi.mock("frappe-ui", async () => {
	const { defineComponent: dc, h: hh } = await import("vue")
	return {
		Tooltip: dc({
			props: { text: String, side: String, disabled: Boolean },
			setup:
				(props, { slots }) =>
				() =>
					hh("div", { "data-tip": props.text }, slots.default?.()),
		}),
		Dialog: dc({ setup: () => () => null }),
		Button: dc({ props: { label: String }, setup: (props) => () => hh("button", props.label) }),
		Textarea: dc({
			props: { placeholder: String, disabled: Boolean },
			setup: (props) => () => hh("textarea", { placeholder: props.placeholder, disabled: props.disabled }),
		}),
		toast: { success: vi.fn(), error: vi.fn() },
	}
})
const global = {}

function makeRouter(path = "/") {
	const page = defineComponent({ render: () => h("div") })
	const router = createRouter({
		history: createMemoryHistory(),
		routes: [
			{ path: "/", component: page },
			{ path: "/loads", name: "loads", component: page },
			{ path: "/loads/:loadRef", name: "load", component: page },
			{ path: "/customers", name: "customers", component: page },
			{ path: "/s/:spaceId/p/:pageSlug", name: "space-page", component: page },
		],
	})
	router.push(path)
	return router
}

const sidebarProps = {
	overlay: false,
	theme: "light" as const,
	fullName: "Demo Dispatcher",
	profileOpen: false,
	workspace: "FreightVerse Demo",
	workspaceOpen: false,
	notificationsOpen: false,
	unread: 0,
}

describe("AppSidebar", () => {
	beforeEach(() => {
		setActivePinia(createPinia())
		useSpace().space = SPACE
	})

	it("is empty until the Space loads, so nothing is hard-coded", async () => {
		useSpace().space = null
		const router = makeRouter("/")
		await router.isReady()
		const w = mount(AppSidebar, {
			props: { ...sidebarProps, collapsed: false, roles: [] },
			global: { ...global, plugins: [router] },
		})
		expect(w.findAll("nav a")).toHaveLength(0)
	})

	it("shows the built screens in canvas sections, with the profile", async () => {
		const router = makeRouter("/loads/L-00042")
		await router.isReady()
		const w = mount(AppSidebar, {
			props: { ...sidebarProps, collapsed: false, roles: ["Dispatcher"] },
			global: { ...global, plugins: [router] },
		})
		expect(w.findAll("nav a").map((a) => a.text())).toEqual(["Home", "Loads", "Customers"])
		expect(w.text()).toContain("Operations")
		expect(w.find('[aria-current="page"]').text()).toBe("Loads")
		expect(w.text()).toContain("Demo Dispatcher")
		expect(w.text()).toContain("Dispatcher")
	})

	it("collapsed: icons with accessible names and tooltips, sections as dividers that fold", async () => {
		const router = makeRouter("/")
		await router.isReady()
		const w = mount(AppSidebar, {
			props: { ...sidebarProps, collapsed: true, roles: [] },
			global: { ...global, plugins: [router] },
		})
		expect(w.findAll("nav a").map((a) => a.attributes("aria-label"))).toEqual(["Home", "Loads", "Customers"])
		expect(w.findAll("nav a").every((a) => a.text() === "")).toBe(true)
		expect(w.text()).not.toContain("Operations")
		// The rail's divider folds the group too, keeping the page you're on (none here)
		const divider = w.get('nav button[aria-expanded="true"]')
		expect(divider.attributes("aria-label")).toBe("Hide Operations")
		await divider.trigger("click")
		expect(w.findAll("nav a").map((a) => a.attributes("aria-label"))).toEqual(["Home"])
		expect(w.get('nav button[aria-expanded="false"]').attributes("aria-label")).toBe("Show Operations · 2")
	})

	it("folds a group by its heading, keeps the page you're on, and saves the choice (board 196)", async () => {
		const router = makeRouter("/loads")
		await router.isReady()
		const w = mount(AppSidebar, {
			props: { ...sidebarProps, collapsed: false, roles: ["Dispatcher"] },
			global: { ...global, plugins: [router] },
		})
		const head = w.get('nav button[aria-expanded="true"]')
		expect(head.attributes("aria-label")).toBe("Hide Operations")
		await head.trigger("click")
		expect(useLayout().nav.folded).toEqual(["Operations"])
		expect(useLayout().body.nav.folded).toEqual(["Operations"])
		expect(w.findAll("nav a").map((a) => a.text())).toEqual(["Home", "Loads"]) // Loads is open
		const folded = w.get('nav button[aria-expanded="false"]')
		expect(folded.attributes("aria-label")).toBe("Show Operations")
		expect(folded.text()).toContain("2") // how many items the group has
		await folded.trigger("click")
		expect(w.findAll("nav a").map((a) => a.text())).toEqual(["Home", "Loads", "Customers"])
	})
})

describe("IconButton", () => {
	it("is disabled with a lock badge and the lock tooltip when locked", () => {
		const w = mount(IconButton, {
			props: { label: "Collapse Sidebar", locked: true, lockedTip: "Locked by Dispatcher Role Layout" },
			global,
		})
		expect(w.find("button").attributes("disabled")).toBeDefined()
		expect(w.find("button").attributes("aria-label")).toBe("Collapse Sidebar")
		expect(w.find("[data-tip]").attributes("data-tip")).toBe("Locked by Dispatcher Role Layout")
		expect(w.findAll("button svg").length).toBe(1)
	})
})

describe("ProfileMenu", () => {
	it("lists the built items and reports the choice", async () => {
		const w = mount(ProfileMenu, {
			props: { fullName: "Demo Dispatcher", subtitle: "Dispatcher", theme: "dark", left: 222 },
			attachTo: document.body,
		})
		const items = w.findAll('[role="menuitem"]')
		expect(items.map((i) => i.text())).toEqual([
			"ThemeDark",
			"Reset Layout to Role Default",
			"Keyboard Shortcuts?",
			"Open Desk",
			"Log Out",
		])
		await items[1].trigger("click")
		expect(w.emitted("choose")?.[0]).toEqual(["reset-layout"])
		expect(w.emitted("close")).toBeTruthy()
		w.unmount()
	})
})

describe("AssistantPanel", () => {
	const props = { width: 384, fullScreen: false, overlay: false, lockedBy: "Dispatcher" }

	it("hides Close when the role keeps it open, and resizes by keyboard", async () => {
		const locked = mount(AssistantPanel, {
			props: { ...props, locked: { open: true, fullScreen: false, width: false } },
			global,
		})
		expect(locked.find('[aria-label="Close Assistant"]').exists()).toBe(false)
		await locked.find('[role="separator"]').trigger("keydown", { key: "ArrowLeft" })
		expect(locked.emitted("resize")?.[0]).toEqual([400])

		const open = mount(AssistantPanel, {
			props: { ...props, overlay: true, locked: { open: false, fullScreen: false, width: true } },
			global,
		})
		expect(open.find('[aria-label="Close Assistant"]').exists()).toBe(true)
		expect(open.find('[role="separator"]').exists()).toBe(false)
		expect(open.find("aside").classes()).toContain("absolute")
	})

	it("until chat ships: the page's prompts to copy, the MCP address and whether MCP is on", async () => {
		setActivePinia(createPinia())
		const writeText = vi.fn().mockResolvedValue(undefined)
		Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true })
		useSession().boot = {
			assistant: { mcp_enabled: false, oauth_registration: false, reads: 40, writes: 25 },
		} as never
		const router = makeRouter("/")
		await router.push("/loads")
		const w = mount(AssistantPanel, {
			props: { ...props, locked: { open: false, fullScreen: false, width: false } },
			global: { plugins: [router] },
		})
		const prompts = w.findAll('section[aria-labelledby="assistant-prompts"] button')
		expect(prompts.map((b) => b.text())).toEqual(pagePrompts("loads"))
		await prompts[0].trigger("click")
		expect(writeText).toHaveBeenLastCalledWith(pagePrompts("loads")[0])

		const connect = w.find('[data-part="vecto.assistant.connect"]')
		expect(connect.text()).toContain("MCP Off")
		expect(connect.text()).toContain("Enable MCP")
		expect(connect.text()).toContain(`${window.location.origin}/api/v2/mcp`)
		expect(connect.text()).toContain("40 read tools · 25 write tools")
		expect(connect.find('[data-part="vecto.assistant.oauth"]').text()).toContain(
			"Dynamic Client Registration",
		)
		expect(connect.find("a").attributes("href")).toContain("docs/CONNECT_AI_CLIENT.md")
		await connect
			.findAll("button")
			.find((b) => b.text() === "Copy")!
			.trigger("click")
		expect(writeText).toHaveBeenLastCalledWith(`${window.location.origin}/api/v2/mcp`)
		expect(w.find("textarea").attributes("disabled")).toBeDefined()
	})
})

describe("assistant helpers", () => {
	it("names the open record in a record page's prompts", () => {
		expect(pagePrompts("load", { loadRef: "L-00042" })[0]).toBe("What's missing on load L-00042?")
		expect(pagePrompts("carrier", { carrierId: "01a2" }, "Coastline Carriers")[0]).toBe(
			"Why is carrier Coastline Carriers (ID 01a2) in review?",
		)
		expect(pagePrompts("facility", { facilityId: "f9" })[0]).toBe("When is facility f9 open this week?")
		expect(pagePrompts("load", {})).toEqual(pagePrompts("home"))
	})

	it("gives a Space URL the prompts of its page (Codex, #249)", () => {
		const pages = [{ id: "carriers", slug: "carriers" }]
		expect(promptPage("space-page", { spaceId: "vecto", pageSlug: "carriers" }, pages)).toBe("carriers")
		expect(pagePrompts(promptPage("space-page", { pageSlug: "carriers" }, pages))).toEqual(
			pagePrompts("carriers"),
		)
		expect(promptPage("space-page", { pageSlug: "nope" }, pages)).toBeNull()
		expect(promptPage("loads", {})).toBe("loads")
	})

	it("falls back to Home's prompts and builds the MCP address from the site", () => {
		expect(pagePrompts("not-found")).toEqual(pagePrompts("home"))
		expect(mcpUrl("https://tms.example.com/")).toBe("https://tms.example.com/api/v2/mcp")
		expect(claudeCodeCommand("https://x/api/v2/mcp")).toBe(
			"claude mcp add --transport http vecto https://x/api/v2/mcp",
		)
	})
})

describe("AppShell keyboard", () => {
	beforeEach(() => {
		setActivePinia(createPinia())
		// The shell asks Frappe for the unread count on mount.
		vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, json: async () => ({ message: 0 }) }))
	})

	async function shell() {
		const router = makeRouter("/loads")
		await router.isReady()
		useSession().boot = {
			user: "d@example.com",
			full_name: "Demo Dispatcher",
			roles: ["Dispatcher"],
		} as never
		const w = mount(AppShell, { global: { ...global, plugins: [router] }, attachTo: document.body })
		await flushPromises()
		return w
	}
	const press = (key: string, extra: KeyboardEventInit = {}) =>
		window.dispatchEvent(new KeyboardEvent("keydown", { key, ...extra }))

	it("⌘J opens the assistant and Esc closes it", async () => {
		const w = await shell()
		press("j", { metaKey: true })
		await flushPromises()
		expect(w.find("#chat").exists()).toBe(true)
		press("Escape")
		await flushPromises()
		expect(w.find("#chat").exists()).toBe(false)
		w.unmount()
	})

	it("Esc closes the profile menu before a panel, and never a role-locked panel", async () => {
		const w = await shell()
		const layout = useLayout()
		layout.$patch({ chat: { open: true, fullScreen: false, width: 384 }, lockedPaths: ["chat.open"] })
		await w.find('[aria-haspopup="menu"]').trigger("click")
		expect(w.find('[role="menu"]').exists()).toBe(true)
		press("Escape")
		await flushPromises()
		expect(w.find('[role="menu"]').exists()).toBe(false)
		expect(w.find("#chat").exists()).toBe(true)
		press("Escape")
		await flushPromises()
		expect(w.find("#chat").exists()).toBe(true)
		w.unmount()
	})
})

describe("WorkspaceMenu", () => {
	it("shows the current workspace with its site and members, then Desk links", async () => {
		const { default: WorkspaceMenu } = await import("./WorkspaceMenu.vue")
		const w = mount(WorkspaceMenu, {
			props: { company: "FreightVerse Demo", siteName: "localhost.v16", memberCount: 9 },
		})
		expect(w.find('[role="menuitemradio"]').text()).toContain("FD")
		expect(w.find('[role="menuitemradio"]').text()).toContain("FreightVerse Demo")
		expect(w.find('[role="menuitemradio"]').text()).toContain("localhost.v16 · 9 members")
		expect(w.findAll('[role="menuitem"]').map((b) => b.text())).toEqual(["Workspace Settings", "Open Desk"])
	})
})

describe("NotificationsPanel", () => {
	beforeEach(() => setActivePinia(createPinia()))

	async function panel() {
		const { default: NotificationsPanel } = await import("./NotificationsPanel.vue")
		const router = makeRouter("/")
		await router.isReady()
		return mount(NotificationsPanel, { props: { left: 222 }, global: { plugins: [router] } })
	}

	it("shows the empty state", async () => {
		const w = await panel()
		expect(w.text()).toContain("No Notifications")
		expect(w.find("button").attributes("disabled")).toBeDefined() // Mark All Read
	})

	it("lists notifications as plain text, marks unread, and opens one", async () => {
		const { useNotifications } = await import("@/stores/notifications")
		const store = useNotifications()
		store.items = [
			{
				name: "n1",
				subject: "<b>L-00057</b> missed two check calls",
				type: "Alert",
				read: 0,
				creation: "2026-12-14 09:00:00",
				document_type: "Load Order",
				document_name: "x",
			},
			{
				name: "n2",
				subject: "POD received",
				type: "Alert",
				read: 1,
				creation: "2026-12-01 09:00:00",
				document_type: null,
				document_name: null,
			},
		]
		store.unread = 1
		const w = await panel()
		const rows = w.findAll("li > a, li > button")
		expect(rows[0].attributes("href")).toBe("/loads/x") // a Load Order: a real link to its page
		expect(rows[0].text()).toContain("L-00057 missed two check calls (unread)")
		expect(rows[1].text()).not.toContain("(unread)")
		expect(w.find("button").attributes("disabled")).toBeUndefined()
		await rows[0].trigger("click")
		expect(w.emitted("open")?.[0]?.[0]).toMatchObject({ name: "n1" })
	})
})
