import { watch } from "vue"
import { useRoute, useRouter } from "vue-router"

// What a link can ask of a list page that may already be open (brief 0026):
// ?q= searches; with &all=1 it shows every match, the saved filters set aside for this visit; ?new=1 opens the New
// dialog, and is cleared so a reload doesn't open it again.
export function useListRoute(on: { search: (query: string, all: boolean) => void; create: () => void }) {
	const route = useRoute()
	const router = useRouter()
	const here = route.path // the route also changes while this page is being left: that isn't for this list
	const asked = () => ({ query: String(route.query.q || ""), all: route.query.all === "1" })

	watch(
		() => [route.path, route.query.q, route.query.all],
		() => route.path === here && on.search(asked().query, asked().all),
	)
	watch(
		() => route.path === here && !!route.query.new,
		(wanted) => {
			if (!wanted) return
			const query = { ...route.query }
			delete query.new
			router.replace({ query })
			on.create()
		},
		{ immediate: true },
	)
	return { asked }
}
