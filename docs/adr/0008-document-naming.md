# ADR-0008: UUID record IDs and sequence-based document numbers
Status: **Accepted** (2026-12-12) · Proposed: 2026-12-12 · Decider: Anupam

**Context.**
- Frappe's naming series (`getseries()` in `frappe/model/naming.py`) reads `tabSeries` with
  `SELECT … FOR UPDATE` and keeps the row lock until the transaction commits. Every insert of a doctype
  waits for the previous insert's whole transaction; transactions that take two series locks in different
  orders deadlock. Agents, imports and background jobs creating loads at the same time hit lock-wait
  timeouts and deadlocks.
- Name-based masters (`field:carrier_name`, `field:plate_number`…) can't hold two carriers, drivers or
  locations with the same name, and renaming one rewrites every link.
- Frappe v16's built-in `autoname: "UUID"` stores names in MariaDB's native `uuid` type, which needs
  MariaDB 10.7+. Frappe v16 itself supports 10.6 (e.g. Ubuntu 22.04's default).
- Nobody runs Vecto in production yet, so the change needs no data patch.

**Decision.**
1. **Record IDs are UUIDv7 strings** for business documents (Load Order, Tender, Trip, and later Quote,
   Rate Sheet, Freight Invoice, Carrier Settlement), masters (Carrier, Shipper, TMS Driver, TMS Vehicle,
   TMS Location) and system/event tables (Vecto Tool Call, Vecto Idempotency Key, later Tracking Event,
   EDI Message). The controller sets them in `autoname()` via `vecto.services.numbering.new_id()`
   (`naming_rule: "By script"`), stored as text. UUIDv7 is time-ordered, so inserts stay at the end of the index.
2. **People read a number or a title, never the ID.**
   - Documents get a read-only, unique `<doc>_number` (e.g. `load_number`) as their title, set in
     `before_insert` by `next_number()`.
   - Masters show their name field as title in links (`show_title_field_in_link`); duplicate names are allowed.
   - Methods accept a load number wherever they accept a Load Order ID; outputs carry `*_title` fields.
3. **Numbers come from one MariaDB SEQUENCE per doctype** (`nextval`), created on install and migrate
   (DDL commits, so never mid-save). `nextval` holds no lock until commit. A rolled-back insert leaves a
   gap; numbers never repeat. Yearly resets are not supported.
4. **Each company formats its numbers** in TMS Settings → Document Numbers: prefix, digits, suffix, with
   `{YYYY}`, `{YY}`, `{MM}` tokens. Changes apply to new documents.
5. **Unchanged:** Load Status and Commodity keep `field:` names (small configuration lists); child tables
   keep Frappe's default; ERPNext Sales/Purchase Invoices keep ERPNext numbering (legal, gapless).
6. **Never use `naming_series`** in Vecto doctypes.

**Consequences.**
+ No series lock contention or deadlocks on Vecto inserts; IDs are globally unique, so merging sites or
  importing data can't collide.
+ Duplicate master names are possible; renames don't touch links.
+ Works on every MariaDB version Frappe supports. If the minimum moves to 10.7+, switching to Frappe's
  native `UUID` type is a column change: stored values are already valid UUIDs.
− IDs in URLs are long (`/app/load-order/0193…`); people navigate by number and title.
− Gaps in document numbers after rollbacks; no per-year restart of the counter.
− Text UUIDs take 36 bytes instead of 16 in indexes until the native type is adopted.
