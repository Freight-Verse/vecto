// @vitest-environment happy-dom
import { afterEach, beforeEach, expect, it, vi } from "vitest"
import { enableAutoUnmount, flushPromises, mount } from "@vue/test-utils"
import { createPinia, setActivePinia } from "pinia"
import { RouterView, createMemoryHistory, createRouter } from "vue-router"
import { defineComponent, h } from "vue"

const get = vi.fn()
vi.mock("@/api", async (orig) => ({
	...(await orig<typeof import("@/api")>()),
	get: (...a: unknown[]) => get(...a),
}))
vi.mock("frappe-ui", () => ({ dialog: { danger: vi.fn() }, toast: { success: vi.fn() } }))
enableAutoUnmount(afterEach)

import { useRecordForm } from "./useRecordForm"

type Carrier = { name: string; modified: string; carrier_name: string; fmcsa?: string }
const carrier = (name: string, modified: string, extra: Partial<Carrier> = {}): Carrier => ({
	name,
	modified,
	carrier_name: name,
	...extra,
})

beforeEach(() => {
	setActivePinia(createPinia())
	get.mockReset()
})

async function form(id: string) {
	let api!: ReturnType<typeof useRecordForm<Carrier>>
	const Page = defineComponent({
		props: { carrierId: { type: String, required: true } },
		setup(props) {
			api = useRecordForm<Carrier>({
				id: () => props.carrierId,
				getMethod: "carrier.get",
				updateMethod: "carrier.update",
				idArg: "carrier_id",
				conflictCode: "CARRIER_CHANGED",
				shape: { fields: ["carrier_name"], tables: {} },
				editable: () => true,
				title: (r) => r.carrier_name,
				routeName: "carrier",
				routeParam: "carrierId",
				tabs: ["details"],
				tab: () => undefined,
				noun: "carrier",
			})
			return () => h("div")
		},
	})
	const router = createRouter({
		history: createMemoryHistory(),
		routes: [{ path: "/carriers/:carrierId/:tab?", name: "carrier", component: Page, props: true }],
	})
	await router.push(`/carriers/${id}`)
	mount(RouterView, { global: { plugins: [router] } })
	await flushPromises()
	return { api: () => api, router }
}

it("an answer for the carrier the user left is dropped", async () => {
	let slow!: (v: unknown) => void
	get.mockImplementationOnce(() => new Promise((resolve) => (slow = resolve)))
	get.mockResolvedValueOnce(carrier("B", "t1"))
	const { api, router } = await form("A")
	await router.push("/carriers/B")
	await flushPromises()
	api().draft.value!.fields.carrier_name = "B edited"
	slow(carrier("A", "t0"))
	await flushPromises()
	expect(api().record.value?.name).toBe("B")
	expect(api().draft.value?.fields.carrier_name).toBe("B edited")
})

it("a registry check's refresh keeps unsaved edits on the version they started from", async () => {
	get.mockResolvedValueOnce(carrier("A", "t0"))
	const { api } = await form("A")
	api().draft.value!.fields.carrier_name = "Edited"
	get.mockResolvedValueOnce(carrier("A", "t1", { fmcsa: "Active" }))
	await api().fetchRecord(true, true)
	expect(api().record.value).toMatchObject({ modified: "t0", fmcsa: "Active" })
	expect(api().draft.value?.fields.carrier_name).toBe("Edited")
})
