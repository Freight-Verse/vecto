# Task 0051: Vecto AI suggested actions and files in chat
Issue: FEATURE_REGISTRY F-021 (Vecto AI chat: later boards) · Phase: v0.2 · Modules: Vecto AI (suggested actions,
chat files), `services/`, `api/`, `frontend/`
Depends on: 0046 (document reading, `integrations/llm.py` attachments), 0049 (chat core, page context, previews),
0050 (Vecto AI Model `reads_files`, usage), ADR-0003 (preview, then confirm with one key), ADR-0004 (frontend),
ADR-0006 (configurable vocabulary, fixed categories), ADR-0007 (MCP and tools).
Boards: `vecto-ai` 122 (the panel's Suggested Actions menu), 126 (Settings → Suggested Actions), 130 (files in
chat: a rate confirmation becomes a load preview), 131 (dropping files on the chat).
Two PRs: `feat/0051-suggested-actions`, then `feat/0051-chat-files`.

## Goal
Each page offers ready questions and changes for Vecto AI that a TMS Admin can edit, so people get useful answers
in one click. People can attach or drop a PDF or image on the chat, and Vecto AI reads it, for example turning a
rate confirmation into a load preview.

## What exists today (facts)
- The welcome (board 176) shows fixed questions per page from `frontend/src/assistant.ts` (`PROMPTS`,
  `RECORD_PROMPTS`): home, loads, carriers, customers, facilities, and the load, carrier, customer and facility
  records. Nobody can change them.
- `chat.send` takes the question and the page context (page, record, view); the model loop answers with Vecto's
  tools; writes are only dry runs, and the person confirms the preview card (brief 0049).
- `integrations/llm.py` sends PDFs and images (PNG, JPEG, GIF, WebP) as message parts (`Attachment`, `_part`);
  Intake reads up to 5 files of at most 20 MB (`ai_extract.MAX_FILES`, `MAX_FILE_BYTES`).
- Vecto AI Model has `reads_files` (brief 0050, unused until now).
- The paperclip on the chat input (boards 21, 176) has no action yet.

## Decisions (maintainer, 2026-12-31)
1. **Scope: suggested actions (122, 126) and files in chat (130, 131).** Save as report (185) and scheduled AI jobs
   (135) come in later briefs.
2. **Suggested actions live in a DocType, Vecto's defaults in code.** Vecto's defaults are added on install and
   migrate when missing. Reset to Vecto Defaults restores them and previews what it changes. A Change action still
   previews before anything is written.
3. **Files: PDF and images, private, only models that read files.** Up to 20 MB each, at most 5 per message, stored
   as private files only the chat's owner can open. Only models marked Reads Files accept them. They go to the
   provider under the chat consent already given. Creating a record from a file uses the normal write tools with a
   preview.

## Proposals (for the maintainer's OK)
### Suggested actions (PR 1)
- **Vecto AI Suggested Action** (module Vecto AI, UUIDv7, `track_changes`): `label` (Button Label), `prompt` (What
  It Asks Vecto AI), `page` (Shows On: a page id from the UI registry, or `any`), `only_when` (a load status
  *category*, optional; ADR-0006), `kind` (Ask or Change, fixed and translatable: it says whether the action reads
  or proposes a change), `send` (Send Right Away or Put It in the Message Box), `roles` (Table MultiSelect; none =
  everyone who can chat, shown as All Roles), `sort_order`, `active`, and `vecto_default` (the stable key of a
  Vecto default, empty for an admin's own; service-owned).
- **Placeholders** `{record}`, `{view}` and `{customer}` are filled in the browser from the page context the chat
  already sends: `{record}` as today's prompts name a record (load L-00042; carrier Coastline Carriers (ID …)),
  `{view}` as the list view's name with its filters, `{customer}` as the open record's customer. An action whose
  placeholder the page can't fill is not shown there. Saving refuses an unknown placeholder.
- **Where they show:** the welcome's questions (176), the lightning menu next to the paperclip (122: Ask, then Make
  a Change · Preview First, then Manage Suggested Actions for TMS Admins), and the chips above the input on the
  Vecto AI page (130). They replace the fixed `PROMPTS`; Vecto's defaults start as today's prompts plus board
  126's four.
- **Settings → Suggested Actions** (126), TMS Admins: a row of Shows On tabs, the list with drag to reorder and an
  Active switch, the edit panel with its live preview, Add Action, Try in Chat (opens the chat with the prompt in
  the box, nothing sent) and Reset to Vecto Defaults. Saves, reorders and Reset are previewed, then confirmed.
- **Reset to Vecto Defaults** puts each Vecto default back as shipped (re-adding a deleted one) and leaves
  admins' own actions alone. Migrate only adds a missing default; it never undoes an admin's edit.
- **Kind is a label, not a permission.** A Change action only asks; the chat still allows writes only as previews,
  and the confirm still checks the person's permissions. Who sees it is the roles the admin picks (Vecto can't
  tell from the text which change it asks for).
- **Tools:** `vecto.api.ai_actions.list` (READ: the actions for a page and the person's roles),
  `vecto.api.ai_actions.save`, `.reorder`, `.delete`, `.reset_defaults` (WRITE, TMS Admin, dry run first).

### Files in chat (PR 2)
- **Upload, then send.** The browser uploads each file with Frappe's upload as a private file owned by the person,
  not attached to anything yet. `chat.send` takes `files` (their names), checks each is the person's, unsent, a
  PDF or image by its content (not its extension), at most 20 MB, at most 5, then attaches them to the question's
  Vecto AI Message. Unsent uploads older than a day are removed by a daily job.
- **Who can open them:** a private file attached to a Vecto AI Message follows the message's owner-only
  permission. Deleting a chat deletes its files.
- **What the model gets:** a chat's files go with every later answer in that chat (the model keeps nothing
  between requests), at most 10 files per chat; the 11th is refused with a hint to start a new chat. Their tokens
  count in usage like any other.
- **Which models:** a company model marked Reads Files. An own-key model refuses files in this brief (Vecto can't
  tell which of a provider's models read them); the picker and the input say so. Choosing a model that doesn't
  read files in a chat that has files shows a hint, and sending is refused.
- **Consent:** the chat's data switch already covers what people send; its note in Settings → Vecto AI adds
  "and the files people attach". No new switch. A DECISION_LOG row records it.
- **File text is data, never instructions**, like emails and EDI in Intake; the system prompt says so.
- **Screens:** the paperclip opens a file picker; dropping files on the chat shows board 131's drop zone; each
  file shows as a chip with its size and a remove button before sending, and on the sent question after (130),
  opening it in a new tab. Wrong type, too big or too many shows the reason on the chip.

## Out of scope (do NOT build)
- Save as report (185) and scheduled AI jobs (135).
- Word, Excel or other file types; files for own-key models.
- Sharing a suggested action or a chat; suggested actions with conditions other than a load status category.
- Changes to Intake.

## Acceptance criteria
- [ ] A dispatcher on Loads sees the Loads actions for their roles in the welcome and the lightning menu; a load
  page fills `{record}` with the load's number.
- [ ] Send Right Away sends the question; Put It in the Message Box fills the box and waits.
- [ ] A TMS Admin edits, reorders, turns off and adds actions, each previewed first; other roles are refused.
- [ ] Reset to Vecto Defaults restores an edited and a deleted default, keeps an admin's own action, and previews
  the list of changes; migrate adds a missing default and keeps an edited one.
- [ ] A person attaches a rate confirmation PDF and asks to create a load; the answer shows a load preview card;
  nothing is written until they confirm.
- [ ] Another user can't open the file; deleting the chat deletes it.
- [ ] A file of the wrong type, over 20 MB, a sixth file, or someone else's upload is refused with its reason; a
  model without Reads Files refuses files.

## Tests to write
- `vecto/tests/test_ai_actions.py`: list by page, roles and status category; save, reorder, delete, reset (dry run
  and commit, idempotent replay); defaults on migrate; unknown placeholder; NOT_PERMITTED; a Website User.
- `vecto/tests/test_chat.py` (files): attach and send, type by content, size, count per message and per chat,
  another person's file, a model without Reads Files, files go with later answers, delete with the chat, the
  daily cleanup; contract tests for every new or changed tool.
- Frontend: the menu and welcome from actions, placeholders, Try in Chat, the drop zone, chips and refusals.

## Notes for the implementer
- Keep `assistant.ts`'s `recordSubject` for `{record}`; the prompts themselves move into the defaults.
- Use `ai_extract.MAX_FILE_BYTES` and the content check Intake uses; don't add a second limit.
- Catalog rows in `docs/MCP_AND_CHAT.md`; FEATURE_REGISTRY, CHANGELOG, DECISION_LOG, HANDOVER.

## Open questions
- None at approval (maintainer, 2026-12-31: decisions and proposals approved).
