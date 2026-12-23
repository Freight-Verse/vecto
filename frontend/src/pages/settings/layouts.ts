/** Whether the loaded layout `view` is the one picked (`scope`, `role`). While a switch is loading it isn't, and the
 * screen must not save the previous view's edits to the newly picked role. */
export function viewMatches(
	view: { scope: string; role: string | null } | null,
	scope: string,
	role: string,
): boolean {
	return !!view && view.scope === scope && (scope === "App" || view.role === role)
}
