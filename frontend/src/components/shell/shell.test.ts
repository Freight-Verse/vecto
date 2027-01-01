// @vitest-environment happy-dom
import { describe, expect, it, beforeEach, vi } from "vitest"
import { mount, flushPromises } from "@vue/test-utils"
import { createPinia, setActivePinia } from "pinia"
import { createMemoryHistory, createRouter, type Router } from "vue-router"
import { defineComponent, h } from "vue"
import AppSidebar from "./AppSidebar.vue"
import AssistantPanel from "./AssistantPanel.vue"
import { actionPageOf, fillPrompt } from "@/aiActions"
import { promptPage, recordSubject } from "@/assistant"
import ProfileMenu from "./ProfileMenu.vue"
import IconButton from "@/components/IconButton.vue"
import AppShell from "@/layouts/AppShell.vue"
import { useLayout } from "@/stores/layout"
import { useChat } from "@/stores/chat"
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
			{ path: "/ai", name: "ai", component: page },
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

	it("passes the click event on, as a menu trigger needs (it reads defaultPrevented)", async () => {
		const w = mount(IconButton, { props: { label: "Suggested Actions" }, global })
		await w.find("button").trigger("click")
		expect(w.emitted("click")?.[0][0]).toBeInstanceOf(Event)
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
	// The panel reads Vecto AI's status on mount; these tests are about the frame, not the chat.
	beforeEach(() => {
		setActivePinia(createPinia())
		vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, json: async () => ({ message: null }) }))
	})

	it("hides Close when the role keeps it open, and resizes by keyboard", async () => {
		const locked = mount(AssistantPanel, {
			props: { ...props, locked: { open: true, fullScreen: false, width: false } },
			global,
		})
		expect(locked.find('[aria-label="Close Vecto AI"]').exists()).toBe(false)
		await locked.find('[role="separator"]').trigger("keydown", { key: "ArrowLeft" })
		expect(locked.emitted("resize")?.[0]).toEqual([400])

		const open = mount(AssistantPanel, {
			props: { ...props, overlay: true, locked: { open: false, fullScreen: false, width: true } },
			global,
		})
		expect(open.find('[aria-label="Close Vecto AI"]').exists()).toBe(true)
		expect(open.find('[role="separator"]').exists()).toBe(false)
		expect(open.find("aside").classes()).toContain("absolute")
	})
})

describe("assistant helpers", () => {
	it("names the open record in a suggested action's question", () => {
		const load = { page: "load", record: "L-00042", label: "L-00042" }
		expect(fillPrompt("What's missing on {record}?", load)).toBe("What's missing on load L-00042?")
		expect(fillPrompt("Credit of {customer}", load)).toBe("Credit of the customer of load L-00042")
		const carrier = { page: "carrier", record: "01a2", label: "Coastline Carriers" }
		expect(fillPrompt("Why is {record} in review?", carrier)).toBe(
			"Why is carrier Coastline Carriers (ID 01a2) in review?",
		)
		const customer = { page: "customer", record: "c1", label: "Acme" }
		expect(fillPrompt("Open loads of { customer }.", customer)).toBe("Open loads of customer Acme (ID c1).")
		expect(fillPrompt("Summarize {view}.", { page: "loads", record: null, label: "Loads" })).toBe(
			"Summarize Loads.",
		)
		expect(fillPrompt("Summarize {view}.", { page: null, record: null, label: null })).toBe(
			"Summarize this view.",
		)
	})

	it("keeps a record's name literal, even with {customer} or $& in it", () => {
		const carrier = { page: "carrier", record: "01a2", label: "Acme {customer} $& Co" }
		expect(fillPrompt("Why is {record} in review? {view}", carrier)).toBe(
			"Why is carrier Acme {customer} $& Co (ID 01a2) in review? this view",
		)
		expect(recordSubject("carrier", "01a2", "Rates $' Co")).toBe("carrier Rates $' Co (ID 01a2)")
	})

	it("gives a Space URL the prompts of its page (Codex, #249)", () => {
		const pages = [{ id: "carriers", slug: "carriers" }]
		expect(promptPage("space-page", { spaceId: "vecto", pageSlug: "carriers" }, pages)).toBe("carriers")
		expect(promptPage("space-page", { pageSlug: "nope" }, pages)).toBeNull()
		expect(promptPage("loads", {})).toBe("loads")
	})

	it("reads a chat's saved page context", () => {
		expect(actionPageOf({ route: "load", record: "L-1", label: "L-1" })).toEqual({
			page: "load",
			record: "L-1",
			label: "L-1",
		})
		expect(actionPageOf(null)).toEqual({ page: null, record: null, label: null })
	})
})

describe("AppShell keyboard", () => {
	beforeEach(() => {
		setActivePinia(createPinia())
		// The shell asks Frappe for the unread count on mount.
		vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, json: async () => ({ message: 0 }) }))
	})

	async function shell(path = "/loads") {
		const router = makeRouter(path)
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

	it.each(["/ai", "/s/vecto/p/ai"])(
		"on the Vecto AI page (%s) the panel and its header button stay hidden, and ⌘J does nothing",
		async (path) => {
			useSpace().space = {
				id: "vecto",
				navigation: [],
				pages: [
					{
						id: "ai",
						slug: "ai",
						title: "Vecto AI",
						legacy_path: "/ai",
						blocks: [{ instance: "x", component: "vecto.ai.page", layout: { x: 0, y: 0, w: 12 } }],
					},
				],
			} as never
			const w = await shell(path)
			const layout = useLayout()
			layout.$patch({ chat: { open: true, fullScreen: false, width: 384 } })
			await flushPromises()
			expect(w.find("#chat").exists()).toBe(false)
			expect(w.find('header [aria-keyshortcuts="Meta+J"]').exists()).toBe(false)
			press("j", { metaKey: true })
			await flushPromises()
			expect(w.find("#chat").exists()).toBe(false)
			expect(layout.chat.open).toBe(true) // the saved choice is kept for the other pages
			w.unmount()
		},
	)

	it("Try in Chat opens the panel, or the Vecto AI page when a role locks the panel closed", async () => {
		const w = await shell()
		useChat().composerDraft = "Summarize the exceptions in Loads List."
		await flushPromises()
		expect(w.find("#chat").exists()).toBe(true)
		w.unmount()

		setActivePinia(createPinia())
		const locked = await shell()
		useLayout().$patch({ lockedPaths: ["chat.open"], chat: { open: false, fullScreen: false, width: 384 } })
		await flushPromises()
		const router = (locked.vm as unknown as { $router: Router }).$router
		useChat().composerDraft = "Summarize the exceptions in Loads List."
		await flushPromises()
		expect(router.currentRoute.value.path).toBe("/ai")
		locked.unmount()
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
