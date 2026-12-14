---
name: vecto-ui-component
description: Build or change a Vue component in the Vecto SPA (frontend/), including Vecto AI chat pieces adapted from Vercel AI Elements. Use for any new screen part, card, dialog, list piece or chat element.
---

# Building a Vecto UI component

Read `AGENTS.md`, `.claude/rules/30-frontend.md` and ADR-0004 first. This skill adds the steps for making a
component that looks and behaves like the rest of Vecto.

## 1. Find the design before writing code
- The Design canvas **"Vecto UI foundation prototype"** is the source of truth for mockup UI
  (DECISION_LOG, 2026-12-13): https://claude.ai/artifact/UBZx6EMbUyCmvRaBEW87Hr. Find the board for the
  screen (the task brief names it) and match its layout, labels, states and keyboard behaviour.
- DocType names, fields and business rules come from `docs/PHASE_SPEC.md` (Name Mapping table), not from
  the canvas. If the canvas and the spec disagree on data, follow the spec and note it in the PR.
- No board for what you are building? Stop and ask (AGENTS.md §7). Don't invent a layout.

## 2. Choose what to build on, in this order
1. **An existing Vecto component** in `frontend/src/components/` (StatusBadge, EmptyState, ErrorState, cards).
2. **A Frappe UI 1.2.0 component** (Button, Dropdown, Popover, Dialog, Tooltip, Badge, Switch, Tabs,
   FormControl, TextInput, Select, Autocomplete, DatePicker, Avatar, toast). Check the installed
   `node_modules/frappe-ui/src` for the real props before using one.
3. **A Vecto wrapper around a Frappe UI part** when the part is marked experimental (for example the
   command palette), so it can be swapped later (ADR-0004).
4. **Plain markup + Frappe UI pieces** when nothing fits (for example the dense data table).

If a board has no tablet layout, follow the rules in §5 and list what you decided in the PR.

Never add shadcn-vue, Reka UI, Radix Vue, AI Elements Vue, another UI kit or another icon package. Tailwind
stays on 3.x with the Frappe UI preset. Adding any UI dependency needs a DECISION_LOG row or an ADR first.

## 3. Write it the Vecto way
- `<script setup lang="ts">`, typed `defineProps` / `defineEmits`, Pinia only for shared state.
- **Tokens only:** `vecto-*` Tailwind colours or `var(--v-*)` from `src/styles/tokens.css`. No hex, no
  literal spacing outside the Tailwind scale. Check both `data-theme="light"` and `"dark"`.
- **Radius and type:** Frappe UI 1.2 names radii `rounded-1`…`rounded-9` (4, 5, 6, 8, 10 px…); `rounded-md`
  and `rounded-lg` don't exist and render square. Shell text uses `text-shell` (Inter 13/18, no tracking), as
  on the canvas; Frappe UI's `text-sm` adds 0.02em tracking and weight 420. 12 px text is `text-meta` and
  11 px `text-label`, not `text-xs`. Frappe UI's base styles pad inputs and table cells: add `py-0`.
- **Read `.claude/skills/frappe-ui/CORE.md` first** for the real props and slots of Frappe UI 1.2.
- **Form controls come from Frappe UI**, never hand-built: Checkbox, Switch, TextInput (icon in `#prefix`), Select,
  TabButtons (segmented choices), Button. They pass `aria-label` and listeners to the real control. Select
  options can't use an empty value.
- **Lists:** build on `frontend/src/components/list/` (DataTable, ColumnSettings, PagingFooter) with a module
  definition like `src/modules/loads.ts`; save per-user state with `usePageLayout` (layout service).
- **Match the canvas by measuring:** compare computed styles (box, font, radius, colour) of your component with
  the canvas markup, not just screenshots.
- **Signal orange** (`vecto-signal`) only for the mark, the focus ring, the selected nav marker and the AI
  sparkle icon (BRAND.md). Never for buttons, statuses or body text. Primary buttons use `vecto-primary`.
- **Labels in Title Case** (PHASE_SPEC § Labels). Show record numbers and titles (`L-00042`); never UUIDs.
- **No configurable vocabulary in code:** status names, colours and categories come from data (ADR-0006).
- **States:** every component that loads data has loading (skeleton), empty and error states.
- **Accessibility:** real buttons and links, an accessible name on every icon button, a tooltip on every
  icon-only button, visible focus, Esc closes popovers then dialogs, arrow keys where the board shows them,
  `prefers-reduced-motion` respected.
- **Writes:** any action that changes data shows a preview first, then Confirm, and reuses one idempotency
  key for retries. Follow `src/statusChange.ts` (dry_run → confirm).

## 4. Adapting Vercel AI Elements (chat pieces)
Decision (DECISION_LOG, 2026-12-13): Vecto rebuilds AI Elements' component patterns on Frappe UI and Vecto
tokens. It does not install AI Elements, AI Elements Vue or shadcn-vue.

- Read the React source of the matching element in `vercel/ai-elements` (MIT). Keep its structure, part
  names and props where they make sense; rewrite everything else for Vue:

  | React / AI Elements | Vecto (Vue + Frappe UI) |
  |---|---|
  | `children`, compound parts | default and named slots; parts as small child components |
  | `className` + `cn()` | `class` with array/object bindings; tokens, not shadcn variables |
  | `useState` / `useEffect` | `ref` / `computed` / `watch` / `onMounted` |
  | Radix Collapsible | a `button` with `aria-expanded` + `v-show` region |
  | Radix Tooltip / HoverCard | Frappe UI Tooltip / Popover |
  | ScrollArea | native `overflow-auto` with the app's scrollbar styling |
  | `lucide-react` icons | the icons the repo already uses; no new icon package |
  | AI SDK `useChat` messages | Vecto message type (see below) |

- Keep the MIT notice: put `Adapted from vercel/ai-elements (MIT, Copyright Vercel, Inc.)` in a comment at
  the top of each adapted file, and list the library in the repo's third-party notices if one exists.
  This is credit for borrowed code, not agent attribution; AGENTS.md §1 still applies to commits and PRs.
- **Data, not the AI SDK:** chat components take Vecto's own message shape (role, parts: text, reasoning,
  tool call, tool result, confirmation), fed by Frappe realtime. Streaming appends parts; components must
  render partial text and partial tool calls without flicker.
- **Markdown:** check what Frappe UI already ships for rendering markdown before adding anything, and
  always sanitise model output.

Suggested mapping (names follow the repo's plain PascalCase, files in `src/components/chat/`):

| AI Elements | Vecto component | Notes |
|---|---|---|
| Conversation | `ChatThread` | scroll-to-bottom button, empty state with suggested prompts |
| Message | `ChatMessage` | user vs assistant, timestamp, actions slot |
| Response | `ChatText` | sanitised markdown, partial streaming |
| PromptInput | `ChatInput` | Enter sends, Shift+Enter new line, attach, stop while streaming |
| Reasoning | `ChatReasoning` | collapsed by default, “Used 3 tools” style summary |
| Tool | `ToolCallRow` | tool name, Read or Confirm badge, link to the Tool Call audit |
| Confirmation | `ConfirmCard` | preview diff + money impact, Confirm / Edit / Cancel (MCP_AND_CHAT.md) |
| Sources | `ChatSources` | links to records and documents, never raw URLs to internal IDs |
| Actions | `MessageActions` | copy, retry; icon buttons with tooltips |
| Suggestion | `PromptSuggestions` | per page, from the page context |
| CodeBlock | `CodeBlock` | only where a board needs it (EDI, JSON in the audit log) |

Tool results render as Vecto cards (Load, Carrier, Rate table, Timeline), never as raw JSON.

## 5. Test and check
- Put logic in a plain `.ts` module next to the component and test it with Vitest (`*.test.ts`), like
  `statusChange.test.ts`.
- Mount the component with `@vue/test-utils` (DECISION_LOG 2026-12-13; added by the first component brief)
  and test what the user sees: states, keyboard, emitted events, accessible names.
- Run from `frontend/`: `yarn typecheck`, `yarn lint`, `yarn format`, `yarn test`. Paste the summary in the PR.
- Look at the result in light and dark, at 768, 1024, 1280, 1440 and 1920 wide, with the keyboard only.
  The SPA works down to tablet (DECISION_LOG 2026-12-13, MCP_AND_CHAT.md). Below 1024 the sidebar starts
  collapsed and side panels open over the content; touch targets are at least 40 px. Phone layouts are only
  for the carrier portal and the driver view.

## 6. Before opening the PR
- The board number(s) you matched are in the PR description.
- Any difference from the board is listed under "Open questions", with the reason.
- No new dependency, colour or label that isn't in the board, the tokens or the spec.
