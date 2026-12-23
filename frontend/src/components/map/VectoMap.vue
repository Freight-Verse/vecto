<template>
	<!-- The one map component (brief 0035): MapLibre GL JS with the style from TMS Settings (OpenFreeMap by default).
	     Screens use this, never MapLibre directly, so the map library can be swapped (ADR-0004). -->
	<div
		class="relative overflow-hidden rounded-3 border border-vecto-line bg-vecto-surface"
		data-part="vecto.map"
	>
		<!-- Map styles are light, in dark mode too: the pin and controls inside keep light-theme tokens. -->
		<div
			ref="el"
			data-theme="light"
			role="img"
			:aria-label="label"
			class="size-full"
			:class="editable ? 'cursor-crosshair' : ''"
		/>
		<div
			v-if="failed"
			class="absolute inset-0 flex items-center justify-center px-4 text-center text-meta text-vecto-ink-muted"
		>
			{{ __("The map couldn't load. The coordinates are still saved.") }}
		</div>
		<div
			v-else-if="!hasPin && editable"
			class="pointer-events-none absolute inset-x-0 top-2 flex justify-center"
		>
			<span class="rounded-2 bg-vecto-raised px-2 py-0.5 text-label text-vecto-ink-secondary shadow-sm">
				{{ __("Click the map to place the pin") }}
			</span>
		</div>
	</div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue"
import type { Map as MapLibreMap, Marker } from "maplibre-gl"
import { useSession } from "@/stores/session"
import { __ } from "@/translate"

const props = defineProps<{
	latitude: number | null
	longitude: number | null
	label: string
	editable?: boolean
}>()
const emit = defineEmits<{ move: [latitude: number, longitude: number] }>()

const DEFAULT_STYLE = "https://tiles.openfreemap.org/styles/liberty"
const NO_PIN_CENTER: [number, number] = [-96, 38] // the contiguous US; a facility without a pin
const session = useSession()
const el = ref<HTMLElement | null>(null)
const failed = ref(false)
const hasPin = computed(() => props.latitude !== null && props.longitude !== null)
let map: MapLibreMap | null = null
let marker: Marker | null = null
let maplibre: typeof import("maplibre-gl") | null = null

const round = (v: number) => Math.round(v * 1e6) / 1e6

function placeMarker() {
	if (!map || !maplibre) return
	if (!hasPin.value) {
		marker?.remove()
		marker = null
		return
	}
	const at: [number, number] = [props.longitude!, props.latitude!]
	if (!marker) {
		marker = new maplibre.Marker({ draggable: !!props.editable, color: "currentColor" })
			.setLngLat(at)
			.addTo(map)
		marker.getElement().classList.add("text-vecto-ink")
		marker.on("dragend", () => {
			const p = marker!.getLngLat()
			emit("move", round(p.lat), round(p.lng))
		})
	} else marker.setLngLat(at)
	marker.setDraggable(!!props.editable)
}

onMounted(async () => {
	try {
		// Loaded only where a map shows, so other pages don't carry it.
		const [lib, worker] = await Promise.all([
			import("maplibre-gl"),
			// MapLibre's own worker file, served unchanged from /assets (rebundled by Vite it parses no tiles).
			import("maplibre-gl/dist/maplibre-gl-worker.mjs?url"),
			import("maplibre-gl/dist/maplibre-gl.css"),
		])
		lib.setWorkerUrl(worker.default)
		maplibre = lib
		if (!el.value) return
		map = new lib.Map({
			container: el.value,
			style: session.boot?.map?.style_url || DEFAULT_STYLE,
			center: hasPin.value ? [props.longitude!, props.latitude!] : NO_PIN_CENTER,
			zoom: hasPin.value ? 13 : 3,
			attributionControl: { compact: true },
			cooperativeGestures: false,
		})
		map.addControl(new lib.NavigationControl({ showCompass: false }), "top-right")
		// MapLibre opens the compact credits on load; on a rail-sized map they cover it. The ⓘ button shows them.
		map.once("load", () =>
			el.value?.querySelector(".maplibregl-ctrl-attrib")?.classList.remove("maplibregl-compact-show"),
		)
		map.on("error", (e) => {
			// A missing tile is not a failure; a style that can't load is.
			if (!map?.isStyleLoaded() && (e.error as { status?: number })?.status) failed.value = true
		})
		map.on("click", (e) => {
			if (props.editable) emit("move", round(e.lngLat.lat), round(e.lngLat.lng))
		})
		placeMarker()
	} catch {
		failed.value = true // no WebGL, or the library didn't load
	}
})

watch(
	() => [props.latitude, props.longitude, props.editable],
	(_now, before) => {
		const moved = before && (before[0] !== props.latitude || before[1] !== props.longitude)
		placeMarker()
		if (moved && hasPin.value && map)
			map.easeTo({ center: [props.longitude!, props.latitude!], zoom: Math.max(map.getZoom(), 12) })
	},
)

onBeforeUnmount(() => {
	marker?.remove()
	map?.remove()
	map = null
})
</script>
