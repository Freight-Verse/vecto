// Stroke icons copied from the Design canvas "Vecto UI foundation prototype" (24 × 24 viewBox).
export const ICONS = {
	home: "M3 11l9-7 9 7v9h-6v-6H9v6H3z",
	intake: "M3 13h5l2 3h4l2-3h5M5 5h14l2 8v6H3v-6z",
	exceptions: "M12 4l9 16H3zM12 10v4M12 17h.01",
	shipments: "M3 8l9-5 9 5v8l-9 5-9-5zM3 8l9 5 9-5M12 13v8",
	loads: "M3 7h11v10H3zM14 10h4l3 3v4h-7",
	dispatch: "M4 4h6v16H4zM14 4h6v10h-6z",
	carriers: "M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4 21c1-4 4-6 8-6s7 2 8 6",
	search: "M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM20 20l-3.5-3.5",
	sidebar: "M5 4h14a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2zM9 4v16",
	lock: "M7 11h10a2 2 0 0 1 2 2v6a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2v-6a2 2 0 0 1 2-2zM8 11V7a4 4 0 0 1 8 0v4",
	close: "M6 6l12 12M18 6L6 18",
	expand: "M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5",
	chevronDown: "M7 10l5 5 5-5",
	pin: "M12 16v6M8 2.5h8l-1.5 7 3.5 3.5V16H6v-3l3.5-3.5z",
	reset: "M4 12a8 8 0 1 0 2.3-5.7M4 4v5h5",
	gear: "M12.22 2h-.44a2 2 0 0 0-2 2v.18a2 2 0 0 1-1 1.73l-.43.25a2 2 0 0 1-2 0l-.15-.08a2 2 0 0 0-2.73.73l-.22.38a2 2 0 0 0 .73 2.73l.15.1a2 2 0 0 1 1 1.72v.51a2 2 0 0 1-1 1.74l-.15.09a2 2 0 0 0-.73 2.73l.22.38a2 2 0 0 0 2.73.73l.15-.08a2 2 0 0 1 2 0l.43.25a2 2 0 0 1 1 1.73V20a2 2 0 0 0 2 2h.44a2 2 0 0 0 2-2v-.18a2 2 0 0 1 1-1.73l.43-.25a2 2 0 0 1 2 0l.15.08a2 2 0 0 0 2.73-.73l.22-.39a2 2 0 0 0-.73-2.73l-.15-.08a2 2 0 0 1-1-1.74v-.5a2 2 0 0 1 1-1.74l.15-.09a2 2 0 0 0 .73-2.73l-.22-.38a2 2 0 0 0-2.73-.73l-.15.08a2 2 0 0 1-2 0l-.43-.25a2 2 0 0 1-1-1.73V4a2 2 0 0 0-2-2zM12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z",
	more: "M5 12h.01M12 12h.01M19 12h.01",
	chevronLeft: "M15 6l-6 6 6 6",
	chevronRight: "M9 6l6 6-6 6",
	bell: "M6 8a6 6 0 0 1 12 0c0 7 3 8 3 8H3s3-1 3-8M10 20a2 2 0 0 0 4 0",
	chevronUpDown: "M8 9l4-4 4 4M8 15l4 4 4-4",
} as const

export type IconName = keyof typeof ICONS
