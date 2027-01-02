# Changelog

All notable changes to Vecto. Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow
[Semantic Versioning](https://semver.org/). Release process: [`docs/RELEASES.md`](docs/RELEASES.md).

## [Unreleased]

### Added
- Scheduled AI jobs (backend; the screens come next): a TMS Admin sets a question for Vecto AI to answer on a
  schedule, every 15 or 30 minutes, hourly, daily, on weekdays or weekly, in the site's time. Each job runs as a
  person the admin picks, never with more access than that person has now, on a company model they may use. It can
  look things up, flag records with a note and draft changes; it never changes a record itself. Its results go to
  Home › Needs Attention for the roles the job names, each item only to people who may read its record; a drafted
  change is previewed again as the person who confirms it. A job whose person lost access is skipped and TMS Admins
  are told once. Max Job Runs per Day (default 200) caps all jobs together, their tokens show in AI Usage as
  Scheduled Jobs and don't count against anyone's daily limit, and runs are kept 90 days unless an item is open.
- Vecto AI can answer with a table or a bar chart, such as late deliveries by carrier in the last 30 days, counting,
  adding up or averaging Loads, Tenders, Carriers, Quotes, Freight Bills or Claims, grouped by one field. It counts
  only the records you may read, keeps money per currency and weights per unit, and reads statuses by their category.
  An answer can be saved as a report: the question, not the numbers, run again for each person who opens it, with
  their permissions; Only Me or shared with roles you hold. The answer shows as a card in the chat with Save as
  Report, which previews the report before saving it, with a rolling range or the days it counted. Saved reports
  are in Reports · From Vecto AI: open one to run it now, look at another range without saving it, and, as its
  owner, rename it, change who sees it or delete it.
- Files in Vecto AI chat: attach PDFs and images (PNG, JPG) with the paperclip or drop them on the chat, up to 20 MB
  each, 5 a question and 10 a chat, and Vecto AI reads them, for example turning a rate confirmation into a load
  preview you confirm. Only models marked Reads Files take files. Only you can open the files you send; deleting the
  chat deletes them, and uploads never sent are removed after a day.
- Suggested actions for Vecto AI: each page offers ready questions and changes in the chat's welcome, a Suggested
  Actions menu next to the message box and chips on the Vecto AI page, filled in with the open load, customer or
  view. TMS Admins edit them in Settings → Suggested Actions: what each asks, where and for whom it shows, the
  order, and Reset to Vecto Defaults; Try in Chat puts one in the chat's box. A Change action still shows a preview
  before anything changes.
- AI usage and a daily limit: Settings → AI Usage shows TMS Admins everyone's Vecto AI tokens by period and key, per
  day, by model and by person, with Export; own-key tokens show as one total per person, never their models.
  Settings → My AI Usage shows each person today's company tokens against their daily limit, this month's company and
  own-key tokens, changes confirmed from chat, and their largest chats, with the same period and key filters as AI
  Usage. Daily Tokens per User (Settings → AI Models →
  Chat Defaults, 200,000 by default) limits company-key tokens per person per day; when they're used up, the chat
  says so until midnight, with Use My Models and Ask for More (a notification to the TMS Admins).
- Personal keys: a TMS Admin can let people add their own Anthropic or OpenAI key (Settings → AI Models → Personal
  Keys), for the roles they pick, and choose what happens when a person's key fails. Settings → My AI Models shows the
  company models a person can use, their own keys (only the last four characters) with the models each shows under
  My Models in the chat's picker, and the model new chats start with. Only the owner sees their key, not even a TMS
  Admin; answers on an own key are billed to it and marked in the AI Audit Log.
- Settings → AI Models (Vecto AI group): a TMS Admin connects Anthropic, OpenAI or an OpenAI-compatible URL from
  Vecto, without Frappe's own Settings → Models. Test Connection lists the models the key may use (or says why it
  couldn't connect); the admin turns some on, picks the default for everyone and sees a preview before Connect.
  Keys are never shown again: cards show only their last four characters. Each model gets a display name, a tag
  (Best, Balanced, Fast), a note, who can use it and the roles it's the default for. Chat Defaults: the default
  model, If a Provider Fails (show the problem, or try the next model and say so), Let People Choose a Model and
  Tool Calls per Answer. Fetch Models adds a provider's new models, off. The chat's model picker now lists models
  in that order with their tags and notes, and greys out the ones your roles can't use. TMS Admins can connect a
  provider from the chat panel's Set Up screen too.
- Vecto AI page (sidebar → Vecto AI, `/vecto/ai`): your chats by day (Today, Yesterday, Earlier) with search, and
  Rename or Delete from each chat's menu, each with a preview first. The chat in the middle is the same as the
  panel's; on the right, Working On shows the page a chat started from and the tools it used (Read, or Confirm for
  a change). New Chat in the header. The panel stays hidden on this page.
- Vecto AI chat, part 2 (the panel, ⌘J): a welcome with what Vecto AI can do, questions for the page you're on and
  your recent chats; answers stream in with the tools used (each links to the AI Audit Log) and changes as preview
  cards with a button named for the action and Cancel. Problems (a failed key, a busy provider, too many steps)
  keep what was said and offer Try Again; Stop ends an answer. Until a TMS Admin turns chat on, the panel says how
  (TMS Admins get Open Settings). Settings → Vecto AI gets the Chat Model, Chat Sends Data to the Provider with
  where chats go, and the two limits. The panel no longer shows how to connect an outside AI client; that guide
  stays linked from the Not Set Up screen.
- Vecto AI chat, part 1 (backend): people ask Vecto AI questions about their freight. It looks things up with
  Vecto's own tools, as the person and within their permissions, and proposes changes only as previews the person
  confirms or cancels (Cancelled now shows in the AI Audit Log). Chat is off until a TMS Admin picks a Chat Model
  and turns on Chat Sends Data to the Provider, which shows where chats will go first. Who may use which model
  follows the Flow Model's roles. Answers stream as they are written, can be stopped, and stop at Max Tool Calls or
  Max Tokens per Answer. Chats are private: only the person who started one can read it. The screens follow.
- AI Audit Log: a Log Reads view shows who searched the log or opened an entry. The other views leave those reads
  out, so they show the calls people and AI clients made. The sidebar item shows only for TMS roles.
- AI Audit Log, part 2 (screens): Admin → AI Audit Log lists every call to a Vecto tool (All Calls, Changes, Denied,
  Errors) with its audit ID, time, mode, tool, record, who, source, result and time taken; search, filters, sort,
  group, and Export Log saves the picked calls or the whole view as CSV. An entry shows who called which tool from
  where and how it ended, What Changed (Before and After), the arguments and result as kept, the preview and confirm
  that share its key, and the record it was about. Anyone can open the log; everyone but TMS Admins sees only their
  own calls. A call that returns no list no longer shows "0 results".
- AI Audit Log, part 1 (backend): every Vecto tool call now has an audit number (A-00001…), a mode (Read, Preview,
  Confirmed, Denied, Error), the record it was about with its number, how many records a list returned, the error's
  message and What Changed, field by field. Calls from Vecto's own screens show as App, apart from other API
  callers, and a screen's preview and its confirm share one key, so the log can show them together. Two new read
  tools, `vecto_tool_audit_search` and `vecto_tool_audit_get`: TMS Admins see every call, everyone else their own.
  Existing calls are numbered in the order they were made.
- EDI, part 2 (screens): Admin → EDI lists messages with trading partners (Needs Attention, All, Inbound,
  Outbound) with their status, partner, type, order or load and acknowledgement. A message shows its raw X12 beside
  what Vecto read, each field with its segment (pick one to mark its lines), the checks with the failing segment
  marked, the partner and the replies. Respond With 990 shows the 990 before it's queued; Reprocess reads a 204 in
  Error again. Settings → Trading Partners adds and edits partners, with a preview before saving.
- EDI, part 1 (backend): trading partners (the customer each tenders for, its X12 IDs and the documents it exchanges)
  and EDI messages. A partner's 204 load tender, posted by a connector or uploaded, becomes a Shipment Order (Came From
  EDI 204) when its stops match your facilities, or waits in Error with what to fix and can be reprocessed; a changed
  204 updates the order and a cancel cancels it; the same file twice creates nothing. Accept or Decline sends a 990;
  check calls and stop times send 214s for event types with an X12 code (filled in for the defaults); a submitted
  invoice sends a 210; every group gets a 997, and the partner's 997s mark ours Acknowledged or Rejected. Outgoing
  messages wait in an outbox a connector (VAN or AS2 gateway) collects through the API, with a new EDI Connector
  role. A test partner's 204s are read and answered but make no order. Settings → EDI holds your ISA ID and SCAC. Eleven new tools (`vecto_edi_*`).
- Times (received, filed, added, due, "5 min ago") now show the right moment when your browser is in another time
  zone than the site: Vecto reads the server's times in the site's zone (System Settings) on every screen.
- Vecto AI reads documents (Intake, part 1): Settings → Vecto Settings → Vecto AI picks the Intake Model, one of the
  models set up in Frappe's own Settings → Models (Anthropic, OpenAI, any OpenAI-compatible endpoint and others), and
  turns on Intake Reads Documents, which is off by default. Vecto then reads an email and its PDFs or images into a
  document type and fields, each with a confidence and the words it came from; a person confirms anything it does.
  Every model call is in the tool-call audit, without the email or documents. New tool `vecto_ai_intake_status`.
- Vecto now needs Frappe 16.61.0 or later (it uses Frappe Flow's AI models).
- Intake, part 3 (screen): Intake in the sidebar under Home, with the number of open items. The inbox (All, Open,
  Done) with sender, time, subject, type and state; the document in the middle (the PDF or image, or the email text);
  on the right what Vecto AI found, each field with its confidence, the matched record and why. Change the type,
  correct the fields, pick or drop the record, Read Again, Not Needed and Confirm, each previewed first. A carrier
  packet asks what each file is. Upload adds a file as a new item. With reading off, the panel says so and you fill
  the type and fields in yourself.
- Intake, part 2 (backend): mark an incoming Email Account Vecto Intake and each email it receives becomes an Intake
  item; uploaded files can become one too. Vecto reads it (when reading is on) and matches it by its own rules (a load,
  PO, tender, quote or shipment order number; the sender's customer or carrier; a carrier's MC or DOT number), saying
  why. One Confirm files it: a POD on its load, marking the POD received; a rate confirmation on the load's accepted
  tender; a quote request as a draft quote; a carrier packet as the carrier's documents. Edit, Not This Load and Not
  Needed first if needed. New tools `vecto_intake_search`, `_get`, `_upload`, `_read_again`, `_edit`, `_match`,
  `_confirm` and `_dismiss`; the screen comes next.
- Operations → Shipments: customer orders with one pickup and several deliveries (weight, pallets and a reference
  each), above Loads in the sidebar. Split Into Loads shows the plan first: one truck per delivery, or Fill Trucks to
  the equipment's Max Payload in stop order, never splitting a delivery; each truck priced from the customer's rate
  sheet for its lane. Confirm creates the loads as Draft, linked back to the order, which then follows them (In
  Progress, Delivered) with Loads Covered. Stop windows are in each facility's time zone. Equipment Types get Max
  Payload and Payload UOM (in Desk). Settings → Shipment Order Statuses. New tools `vecto_shipment_order_*` and
  `vecto_shipment_order_status_*`.
- Operations → Claims: the list of open and all claims, the next deadline first, and New Claim on a load. The claim
  page shows the four amounts, what happened, photos and documents with Upload, the lines, who pays, progress and
  deadlines; File With Carrier previews the email and its attachments, and Record Payment, Settle, Deny and Reopen
  each preview first. Settings → Claim Statuses.
- Claims, backend: cargo claims (damage, shortage, loss) on a load In Transit or later, with what happened, lines
  (product, salvage, freight), who pays (the load's carrier by default), insurer and the amounts in the load's
  currency. File emails the claim form PDF and picked attachments to the carrier, then marks it Filed; payments,
  Settle, Deny and Reopen follow. Deadlines come from Settings → Claims (file within 9 months of delivery, the carrier
  acknowledges within 30 and decides within 120 days of filing). Claim statuses are configurable. New Claims Manager
  role. New tools `vecto_claim_*` and `vecto_claim_status_*`.
- Finance → Reports: Margin, Carrier Scorecards, On-Time and Receivables Aging tabs for 30 days, 90 days, this year
  or a custom range and one currency, with KPI tiles, ranked bars, a weekly on-time chart with a table view, and CSV
  export.
- Reports, backend: margin by customer and lane, carrier scorecards with a grade, on-time performance by week and
  cause, and receivables aging from ERPNext, for a date range and one currency, as read tools for the chat and MCP.
  Settings → Vecto Settings has a new Reports section: On-Time Grace and the three scorecard limits.
- Tracking on the load page: the Tracking tab shows the load's progress through its stops with the ETA from the latest
  check call, and its check calls with source, location and note. Log Check Call previews, then logs, a check call
  with an optional ETA in the stop's local time; "next due" follows Settings → Check Calls Every (default 2 hours)
  while the load is in transit. Check calls are never changed after they're logged. Event types (Check Call, Arrival,
  Departure, Delay, Note) can be renamed; Vecto uses their fixed category. New tools `vecto_tracking_get` and
  `vecto_tracking_log_check_call`.
- Exceptions: every 5 minutes Vecto opens an exception for a load at risk (late for pickup, late delivery from the ETA,
  missed appointment, check call overdue, carrier fell off, detention past the facility's free time, POD missing after
  Settings → POD Due After, default 24 hours) and closes it with the reason Cleared once the cause is gone. One open
  exception per load, rule and stop. Exceptions can also be opened by hand with a manual type, assigned, snoozed (they
  stay counted and come back) and resolved with a reason; the note goes on the load's timeline and emailing the
  customer's contact is optional. Exception types and reasons can be renamed; Vecto uses their fixed rule and
  category. Numbers X-0001, set in Settings → Number Formats. New tools `vecto_exception_*`,
  `vecto_exception_type_*` and `vecto_exception_reason_*`.
- Exceptions workbench under Operations: the open exceptions by time left to act, filtered by type and by Everyone,
  Assigned to Me or Unassigned, with the picked one's facts, timeline and actions: Assign to Me, Snooze 1 h, Open
  Load and Resolve with a reason (and the optional customer email), each previewed first. Settings → Exception Types
  and Exception Reasons.
- Quotes (backend): a price for one load on a lane, numbered Q-0001 (Settings → Number Formats), with its linehaul
  sell and buy, the fuel surcharge for the pickup date, charges on each side, totals and the margin against the
  minimum and target. Price it from the customer's rate sheet (Contract), the average of your recent loads on the
  lane, or by hand; name a carrier to price the buy side from its rate sheet too; see the lane's last 90 days. A new
  quote is valid for the days set in Settings (Quotes Valid For, default 7). Quote statuses are configurable over five fixed categories (Draft,
  Sent, Won, Lost, Expired). New tools `vecto_quote_search`, `vecto_quote_get`, `vecto_quote_price_sources` and
  `vecto_quote_save`.
- Quote actions on the quote page: Send Quote, Request Approval (below the minimum margin), Approve and Reject (TMS
  Admins), Mark Won, Mark Lost (with the reason) and Create Load Order, each previewed before it runs; only the
  actions you can take now are shown. Send previews the email. Settings → Quote Statuses renames, colors and orders the
  quote statuses over their fixed categories. New tools `vecto_quote_status_search`, `vecto_quote_status_save` and
  `vecto_quote_status_reorder`.
- Quotes screens: the Quotes list (Open Quotes and All Quotes) under Sales, New Quote, and the quote page with Lane
  and Freight, Price Sources (Contract from the rate sheets, your recent loads on the lane), Accessorials, Pricing and
  This Lane, Last 90 Days. While you edit a Draft, Pricing shows the totals and margin for your edits; Set Sell to
  Margin picks a linehaul for a margin, and a quote below the minimum says it needs a TMS Admin's approval. Save
  previews first.
- Quote actions (backend): send a quote by email with its PDF; a quote below the minimum margin needs a TMS Admin's
  approval for its exact totals first; mark it won or lost (with the reason); turn a won quote into a load once, with
  its stops, rates, fuel and charges (the quote's carrier is suggested for the tender, not assigned). Open quotes past
  their Valid Until date expire each day. New tools `vecto_quote_send`, `vecto_quote_request_approval`,
  `vecto_quote_decide_approval`, `vecto_quote_mark_won`, `vecto_quote_mark_lost` and `vecto_quote_create_load`.
- Rate Sheets screens: the Rate Sheets list (All Sheets and Active Sheets) under a new Sales section in the sidebar,
  New Rate Sheet, and the sheet page with its lines, how many loads each priced in the last 90 days, the history and
  Test a Lane. Add, Edit and Remove Line, Edit Dates, Activate Sheet, Copy to New Sheet and Import Lines (each row's
  result before anything changes, rows with errors downloadable) all preview first. Settings → Fuel Surcharge shows
  the active table, the current diesel price and surcharge, the last weeks' prices, and lets you edit the table and
  enter the week's price.
- Rate sheets and fuel surcharge (backend): lane rates for a customer or a carrier between two dates, by zip, state or
  rate zone, equipment and mode, priced Flat, Per Mile or Per CWT with a minimum charge. A new sheet is a Draft until
  activated; two active sheets of one party can't overlap; one line per lane, equipment and mode. Import lines from a
  CSV or XLSX with a row-by-row preview, Edit Dates, Copy to New Sheet and Test a Lane. The fuel surcharge table (one
  active) and the weekly diesel price set the surcharge as a percent of linehaul. New tools `vecto_rate_sheet_*`,
  `vecto_rate_zone_*` and `vecto_fuel_*`. Rate sheet numbers (RS-) are set in Settings → Number Formats.
- Freight bill tax: a bill carries the carrier invoice's tax, entered with the bill or a corrected bill. Approve puts
  it on the Purchase Invoice through the purchase tax template ERPNext picks for the carrier, and the bill shows Tax
  and To Pay. Submitting the invoice is refused if its taxes or total no longer match the bill. ERPNext's withholding
  (TDS) still applies on top. Existing bills take the tax their invoice already has.
- Settings → Freight Bill Statuses (under Finance): the freight bill statuses by fixed category, with their colors,
  order and how many bills use each, on the same screen as Load Statuses. New tools
  `vecto_freight_bill_status_search`, `_save`, `_reorder`. Carrier Pay on a load's Billing tab now updates when one of
  its bills is approved, posted or paid elsewhere.
- Freight Bills screens (under Finance): the bills To Review or All Bills with their audit, status, billed, agreed and
  difference; a Record Preview with the checks; Upload Bill to enter a carrier's invoice with a preview of each line's
  check; Approve Matched for several. A bill's page shows each line against the agreed rate, where Finance accepts or
  cuts a charge the load doesn't have and sets what to pay, then Approve, Dispute (a message to copy; nothing is sent),
  Record Corrected Bill or Accept As Billed. The load's Billing tab lists its carrier bills under Carrier Pay.
- Freight bills (backend): enter a carrier's invoice for a load, and Vecto checks each line against
  the load's agreed carrier amounts with the tolerance per line. Approve creates the carrier's Purchase Invoice with
  the approved amounts; a charge the load doesn't have is accepted into an approved carrier charge or cut. Dispute
  records the reason and what you'll pay (Vecto sends nothing). Approve Matched approves the bills that match. The
  bill reads Posted once its Purchase Invoice is submitted. New tools `vecto_freight_bill_search`, `_get`, `_create`,
  `_approve`, `_dispute`, `_resolve`, `_approve_matched`. Freight Bill numbers are set in Settings → Document Numbers.
- Billing Queue (under Finance): delivered loads still to invoice, with their POD, customer rate, carrier cost, margin,
  and the customer invoice's state from ERPNext (Waiting for POD, No Customer Rate, Ready to Invoice, Draft,
  Submitted). Select loads and Create Invoices: a preview of what will be created and what is skipped and why, then
  the result for each load. New tools `vecto_billing_queue` and `vecto_billing_create_invoices`.

### Changed
- Intake decides whether Vecto AI can read an attached file from its content, as the chat does, not from its name:
  a PDF or image with another file ending is read now.
- TMS Finance can read ERPNext's Sales Invoices and Payment Entries (read only), so the role alone opens Receivables
  Aging. Set once on install and on upgrade; an admin who removes it keeps that choice.
- A load whose customer invoice was cancelled by someone who may not change loads stays in Billing, shows Invoice
  Cancelled in the Billing Queue and can be invoiced again from there.
- Freight bills edited in Desk or through the REST API: while a bill is open, only what the carrier's invoice says
  can be corrected (invoice number, dates, the PDF, and on a Received bill a line's description and billed amount);
  an approved, posted or cancelled bill only its PDF. A bill is cancelled or reopened by its status; everything else goes through its
  actions in Vecto.
- A delivered load's customer invoice now needs its POD received and a customer rate. The load's Billing tab says
  what is missing and offers Mark POD Received. A customer invoice made in ERPNext Desk for such a load is refused
  too. POD Received can now also be set in Desk and through the REST API.

### Fixed
- The tool-call audit no longer keeps a secret's new value from a preview's changes in its result summary (for
  example a map API key saved in Settings): it is masked as in the arguments.
- Shell, customer, carrier, compliance and freight bill screens:
  - A write whose outcome is unknown (a lost answer, a gateway error, a server error) keeps its key in the open
    dialog, through Back and new previews, until the server answers for it, so Confirm again replays it instead of
    writing a second charge. The dialog says it may have been saved. A success the browser can't read (a login page, a
    cut-off body) is an error, never a preview or a finished write.
  - CSV exports open a cell that would run as a spreadsheet formula as text; amounts stay numbers.
  - Appointment windows show the facility's time as written, even when the browser's zone changes for daylight saving.
  - Lists: Export Selected writes the rows as last read; a read that works clears the last error; a quiet refresh that
    replaces a foreground one ends its loading.
  - Late answers are dropped: Home blocks, the Space after going back, the Load Status list, link pickers (which also
    drop old choices when their scope changes), customer, facility and carrier pages, and compliance regions.
  - Creating a load from a customer, or running a registry check on a carrier, no longer moves unsaved edits onto the
    newer record, so a save still refuses another user's contact, address or document changes instead of removing them.
  - Compliance settings: each tab keeps the version its unsaved edits started from; the Registry Checks footer counts,
    saves and discards only its own changes.
  - Freight bills: a change by someone else while this page holds decisions waits for Load Latest instead of dropping
    them; moving to another bill closes its dialogs.
- Loads screens:
  - The Loads page totals add up each currency on its own.
  - Accepting a tender is refused if a counter changed the offer since the preview.
  - Tender and counter previews show exact amounts, not whole dollars.
  - Unsaved stop edits keep stops someone else added meanwhile.
  - A driver, vehicle or trailer picked but not dispatched survives a refresh.
  - Moving to another load hides the previous load's actions while it reads.
  - Edits typed during a save preview stay unsaved instead of being dropped.
  - New Load creates nothing after Cancel.
  - A detention charge's description follows its stop.
  - Late answers no longer replace newer carrier options, calendar previews or Record Previews.
- Freight bills: a bill entered in Desk or through the REST API starts Received, with no decisions or amounts to pay,
  and takes its number from Document Numbers. A line's approved amount follows a new agreed amount when it was the
  default. Changing a status's category, or the default of a category, can't race a bill moving into it. Search no
  longer finds a bill by the number of a load you can't read.
- Opening Customers, Carriers, Facilities or Freight Bills from a link that opens the New dialog no longer fails
  with "couldn't load".
- Trips and dispatch: a driver or vehicle is on one open trip a day however the trip is saved (Desk, the REST API, the
  generic tools), and two plans for the same driver at the same moment can't both save. Renaming a driver or vehicle keeps its trips
  booked, and merging two that both have open trips is refused. Busy trips are named only to
  people who may read them, and planning needs permission to create trips before it checks for conflicts. The Dispatch
  Board's suggested offer is the linehaul that keeps the total buy at the Good margin, after fuel and carrier charges.
  Truck posts show a carrier's compliance only to people who may read the carrier.
- Stops: a save in Desk or the REST API records actual times only from Dispatched on, never in the future, and never a
  departure before its arrival. A stop's planned time follows its window when the window moves. A load's pickup and
  delivery dates and a stop's planned time lock at dispatch with its other details.
- Tenders: a tender saved in Desk, the REST API or the generic tools changes only its notes. Answers, counters,
  the rate, carrier, expiry and override reason go through Vecto's tender actions, which run the compliance gate and
  move the load; a new tender saved that way is a Pending offer, with an override reason only from someone who may
  override. Two offers to the same carrier for one load at the same moment can't both open, and closing a load's last
  two offers at once moves it back to Planning. An offer can't be accepted or countered after its load changed
  currency. An offer's hours must be above 0, and a counter's expiry may carry a UTC offset. A margin exactly at a
  band's limit is in that band.
- Customers: an unpaid invoice counts in its receivable account's currency, so a USD customer billed through an INR
  account isn't shown 85 times over its limit. Credit status is set from the exact usage (100.04% is Over), a saved
  warning percent of 0 is kept, and "last 90 days" is 90 calendar days. A save in Desk or the REST API refuses a
  negative credit limit or two default shipping addresses, as the customer screen does.
- Facilities: an hours row that isn't a set of fields is refused instead of dropped, so a malformed update can't clear
  a facility's hours. A load's stop warnings name only facilities the user may read.
- Carrier compliance: a check whose alert goes to the person who ran it no longer fails. A registry check is reused
  only for the number it asked about. A Compliance Region saved in Desk or the REST API keeps its number ranges and
  its key's audit fields, and a second region for the same registry is refused. Two Run Nows at the same moment
  can't both start, and a Run Now preview changes nothing. A policy's rules change only in Carrier Compliance, with
  its alerts and history, and its preview counts and names only carriers and loads the editor may read.
- Billing and charges, from a review of the whole app:
  - A load's invoice summary asked for with no load no longer lists every invoice not made from a load.
  - Two invoice requests for one load at the same moment can't both make an invoice, customer or carrier: the database
    keeps one open main invoice of each kind per load. A charge saved while an invoice is made keeps the invoice's
    links: the load is read as it is after waiting for its lock.
  - Create Invoices makes only what its preview showed: a load whose amount, currency, customer or submit mode
    changed since is refused, checked on the invoice as it is built.
  - A charge saved in Desk with quantity 0 is refused rather than billed as one unit.
  - A rejected charge changed in Desk (a new receipt) goes back to finance instead of being approved automatically.
  - On a load with totals entered by hand, a charge that was in those totals can't change after delivery; add a new
    charge for the difference.
  - Turning off totals entered by hand with the text "0" through the API is caught by the Billing lock.
- Freight bills: Dispute refuses a bill someone changed since its preview and records the amount the preview showed;
  a bill left without a date gets the date its preview showed, even when confirmed after midnight; the invoice file
  must be a PDF or an image, and New Freight Bill says why an upload failed.
- A preview (a dry run of any change: invoices, load edits, status changes, charges, settings, layouts, transition
  rules, customers, carriers, facilities) no longer tells open lists that the record changed.
- Block states: a block that can't show now says why, inside the block, and the rest of the page keeps working.
  "Vecto was updated" offers Reload Page when a new version replaced its code (one bar for the whole page when the
  deployed version changed), and names unsaved edits a reload would discard. "Couldn't load" offers Try Again, Report
  Problem and Copy Details, with the technical details folded away. Report Problem sends only those details and an
  optional note to the site's TMS Admins and System Managers (an Error Log and a notification); no record data.
  "Isn't installed" names the missing app, and "No access" names the role and who to ask.
- Billing screens: the load's Billing tab lists every charge with its customer and carrier amounts, its approval and
  why it waits, its receipt and invoices, with Approve and Reject for TMS Finance and TMS Admins, approved totals apart
  from pending ones, and a banner offering a supplemental invoice once an invoice is submitted. Add Charge suggests
  detention hours from the stop's times; invoices are previewed line by line, saved as drafts or submitted. Charges to
  Approve (under Finance) lists pending charges across loads. Settings gets Charge Codes and a Billing card (new
  invoices as drafts or submitted, carrier bill tolerance). A charge now has its own carrier rate, and the automatic
  approval limit checks the larger side. New tools `vecto_charge_pending` and `vecto_charge_save_code`.
- Billing charges: detention, layover, lumper and other charges are charge codes, each its own line on the invoices.
  A charge added before delivery is part of the agreed rate; one added after waits for TMS Finance or a TMS Admin
  unless its code approves it automatically up to an amount and its receipt is there. Only approved charges count in
  totals, margin and invoices. Detention hours are suggested from the stop's arrival and departure, less the free
  time. A charge approved after the invoice was submitted goes on a supplemental invoice; while it's a draft, the
  charge joins the draft. TMS Settings decide whether new invoices are drafts or submitted, and how far a carrier's
  bill may be from the approved cost. New tools `vecto_charge_search`, `_suggest_quantity`, `_add`, `_approve`,
  `_reject` and `vecto_invoice_create_supplemental`.
- Settings: one screen to set Vecto up without Desk, with a section list beside each section. Load Statuses (names,
  colors, customer and carrier labels by fixed category, and the order by dragging a row within its category; a rename moves loads with it, and a status in use keeps
  its category), Number Formats (prefix, digits and suffix, with the next number), Document Requirements (which
  carrier documents are required and which expire), Layouts and Locks (what everyone or a role starts from, and what a
  role locks), and Vecto Settings (company and accounting, automation, margin bands (a scale that grows with the limits, and the markup each limit equals), operations, maps, and API keys that
  are never shown again). Every change previews first; TMS Admins and System Managers edit, others read. While a page
  shows its own sidebar, the app sidebar folds to the icon rail. New tools `vecto_settings_get`, `_update`,
  `vecto_load_status_search`, `_save`, `_reorder`, `vecto_carrier_document_type_search`, `_save`, `vecto_role_layout_get`, `_save`.
- Vecto AI Assistant panel: until chat arrives, it shows prompts for the page you're on (click one to copy it) and how
  to use Vecto from Claude or any MCP client today: this site's server address and the Claude Code command, each with
  Copy, the Claude Desktop steps, whether MCP is on, what an admin turns on for sign-in, a link to the full setup
  guide, and how many read and write tools Vecto offers. On a load, carrier, customer or facility, the prompts name
  that record.
- Dispatch Board: a day's pickups at a glance, with tabs for the next five days and All or My Loads. Loads that still
  need a carrier stay pinned on top, soonest pickup first. Each shows the best compliant carrier at their last rate on
  the lane, or at the target buy that keeps the margin Good. Tender sends it with the usual preview, and a pending
  tender can be withdrawn or marked accepted. Pickups by Time shows every load by hour, coloured by state: no carrier,
  tender pending, covered, dispatched, or a problem from What's Missing. The side panel lists truck posts that carriers
  called or emailed in (Add Post), each matched to the loads it fits or is near, with Offer. Own Fleet lists company
  drivers and their trip, and Plan Trip creates a planned trip. Trips and the Desk dispatch page move to the new
  Vecto Dispatch module. New tools `vecto_dispatch_board`, `_fleet`, `_plan_trip`, `vecto_capacity_search`, `_create`,
  `_close`.
- Facilities: a list and a form for pickup and delivery locations, with receiving and shipping hours for each day,
  holidays, appointment rules, how to book, free time, dock notes for drivers, contacts and a map pin you place by
  hand. The list and the form show the last 90 days there: stops, average wait, how often a truck waited past free
  time and on-time arrivals. When a load's stop falls on a day the facility is closed, outside its hours or on a
  holiday, the save preview and New Load say so; nothing is blocked. Record Actual Time takes the departure as well as
  the arrival, and each stop's menu opens it from In Transit on, so the departure can follow the arrival. Maps use OpenFreeMap by default; TMS Settings can point to another map style. New tools
  `vecto_facility_search`, `_get`, `_create`, `_update`. Existing phone numbers become a contact, and old hours text
  moves into the notes.
- Transition rules: decide who may move a load from one status to another and what it needs first: a reason, filled
  fields, or none of the chosen What's Missing items. Rules can apply to one customer or load type. Every path obeys
  them: the app, Desk, the API and the assistant; Vecto's own moves (tender answers, invoices) skip roles and reasons.
  With no rule, moves work as before. New sites and existing ones get two rules: a reason to move a load back to
  planning from tendering or covered. New tools `vecto_transition_rule_search`, `_get`, `_save`, `_delete`. Rules are
  edited in Desk for now; a Settings screen comes next.
- Margin bands: carrier options, tenders and the load's totals say whether a margin is Low, Fair or Good, by two
  percent limits in TMS Settings (defaults 10 and 15). Counter offers: record the carrier's counter or ours on a pending
  tender, with the margin before and after shown first; accepting takes the latest rate, and each tender keeps its
  counter history. New tool `vecto_tender_counter`. On the load's Tender and Dispatch tab, carrier options and tenders
  show the band beside the margin, each tender has a Counter button and its history, and Totals shows the band once
  there is a carrier cost. The two limits are set in TMS Settings.
- What's missing on a load (server side): for each load, what it still lacks for its next step, by status category
  (for example no delivery stop, insurance that ends before delivery, not dispatched after the pickup time, no proof of
  delivery, no carrier bill), each with where to fix it. It only informs: nothing stops a status change. New tool
  `vecto_load_missing` for one load or up to 50.
- The load page header shows what's missing: "Nothing Missing", or a count in the worst severity's colour that opens
  the list, danger first, each item with a button that names its fix (Dispatch, Open Carrier, Create Invoice, Create
  Carrier Bill, Mark POD Received…) and takes you there. The Load Preview shows the same list, compact.
- Loads have a POD Received flag. "No proof of delivery" checks it, and Mark POD Received sets it (preview first; tool
  `vecto_load_mark_pod_received`). Loads that already had a POD attachment are marked received on migrate.
- Record Actual Time: a missing actual pickup or delivery time is entered from the Missing list, in the facility's
  local time, preview first (tool `vecto_load_record_stop_time`).
- Screens update on their own: when someone else changes a load, carrier or customer, Home, the Loads, Carriers and
  Customers lists, the Load Preview and the load page show it within about 2 seconds, without a reload. A list keeps
  the selection, scroll and open preview, and waits while rows are picked or a dialog is open. A load with unsaved
  edits is never overwritten: only its activity updates, and saving still refuses the old version. The bell and a
  compliance run's progress follow too. When live updates are unavailable, open screens read again every Refresh
  Interval (TMS Settings, 60 seconds).
- You see what others changed: on a load you're editing, a notice names who changed it, when and what; See Changes
  shows it, and Reload asks before discarding your edits. New activity by others is marked New until you see it. A
  list with rows selected says how many records changed and refreshes on Refresh, keeping the selection. When live
  updates are down, the sidebar says "Offline · updating every 60 s".
- FMCSA carrier check (US), server side: look up a carrier by USDOT or MC number, and check a carrier against
  FMCSA with a preview first. Each check is kept as a Compliance Snapshot. FMCSA's authority and safety rating
  replace what was entered by hand. A carrier FMCSA lists as out of service or not allowed to operate goes to Review,
  or is blocked if the US Compliance Region is set to Blocked. Dispatchers, Carrier Managers and TMS Admins can run a
  check. The US region is added turned off: a TMS Admin enters the FMCSA web key and enables it. Tools
  `vecto_carrier_registry_lookup` and `vecto_carrier_compliance_check`.
- FMCSA screens: the carrier's Compliance tab has an FMCSA Check panel (last check, allowed to operate, out of
  service, authority, safety, a SAFER link, and Check FMCSA with a preview first) and the last 10 checks with what each
  changed. New Carrier has Look Up by USDOT or MC number when the FMCSA key is set. The Carriers list has a Last FMCSA
  Check column and filter (Never, Older Than Freshness). The demo set includes two checked carriers.

- Compliance gate for tender, accept and dispatch (server side): when the carrier's last FMCSA check is older than
  the region's freshness window, or never ran, Vecto checks FMCSA first and decides on the answer. New Compliance
  Region setting Require Fresh Check Before Tender, on by default; off, the preview only warns. If FMCSA doesn't
  answer, or the carrier has no USDOT or MC, the carrier is in Review and a Carrier Manager or TMS Admin can still go
  ahead with a reason. Moving a load into Dispatched checks its carrier the same way; `vecto_load_transition` takes
  `override_reason`, kept in the status log.
- The tender, accept and Change Status dialogs show the compliance gate: the FMCSA check it just ran, a warning that
  the last check is old, or why the carrier can't be used and what to do next. Change Status asks a Carrier Manager or
  TMS Admin for an override reason when the carrier needs a review. A refusal in Change Status no longer goes
  unseen.
- Daily FMCSA re-checks and change alerts (server side): once a day Vecto re-checks active carriers whose last
  FMCSA check is out of date, oldest first, up to a daily limit per region (500 by default). A TMS Admin or System
  Manager can also run it now. Every check that finds a change (out of service, authority, allowed to operate, safety
  rating, insurance on file) is recorded. When a carrier gets worse or is Compliant again, Carrier Managers, the
  dispatchers of its open loads and the senders of its open tenders get a notification. If FMCSA can't be reached,
  the run stops and TMS Admins are told once that day. New tools `vecto_carrier_compliance_events`,
  `vecto_compliance_region_get`, `vecto_compliance_region_update` and `vecto_compliance_region_run_now`.
- Compliance screens for the daily re-checks: Settings › Carrier Compliance in the Vecto app (TMS Admin, System
  Manager, Carrier Manager) shows each region, its settings with a preview before saving, a write-only web key, the
  last run (Finished, Running or Stopped, and why) with Run Now, and the carriers affected now. Carrier Managers see
  it read-only. The carrier's Check History marks each check that changed compliance, with the state change. Bell
  notifications show the change under the title, who checked (Daily Check or a person) and a dot in the new state's
  colour; carrier and region notifications open in the Vecto app instead of Desk.
- Compliance Policy screen: Settings › Carrier Compliance has a Compliance Policy tab per region. It shows the rules
  no one can change, then each rule with its limit, its action (Block, Review, Warn or Off) and how many carriers it
  reports today, next to the carrier states now and what each action does. Picking Block warns at once that it has no
  override. Save Policy shows the changes and which carriers change state before anything is saved. The Default
  Region is picked by the title. Carrier Managers see the policy read-only. A carrier's Compliance tab names the
  region and policy rule behind each reason, who set that rule and when, and what the state means for dispatch. A
  policy change that moves a carrier to another state shows in its Check History, with who saved it and which rules
  changed.

### Changed
- The sidebar uses Lucide icons, one per item (Loads a package, Carriers a truck, Customers a building), and each group
  heading folds its group: a folded group shows how many items it holds and keeps the page you're on. In the collapsed
  sidebar the group's divider folds it. The choice is saved for you.
- Insurance Missing and Insurance Expired can only Block or Review, not Warn or Off; existing sites that set them to
  Warn or Off go back to Review.
- When a policy change makes carriers Blocked, the dispatchers of their open loads get one notification. The carriers
  stay on those loads; new tenders to them are refused. The preview names those loads. Changing the default region
  names them too but tells no one.
- Write buttons name what they do: Save Settings, Save Check, Save Policy, Set Default Region, instead of Confirm.
- Compliance rules are now data: each Compliance Region has a Compliance Policy that sets, for every finding
  (authority not Active, Unsatisfactory safety, insurance missing, expired or expiring, documents missing, expired or
  expiring), whether it blocks the carrier, needs a review, only warns or is off, with the days for the expiring
  rules. New rules: a minimum auto liability ($1,000,000) and cargo insurance ($100,000) amount, Review by default. A
  rule set to Block has no override. Carriers with no USDOT or MC follow the default region's policy (US). Do Not Use,
  out of service and not allowed to operate stay Blocked by law. New tools `vecto_compliance_region_update_policy`
  and `vecto_compliance_region_set_default`.
- The carrier state Expiring is now Warning (`warning` in tool results and filters). TMS Settings' Insurance Warning
  (Days) moves into the policy; existing sites keep their value.
- A carrier FMCSA lists as out of service or not allowed to operate is now Blocked by default, with no override; the
  US region is changed to Blocked on existing sites.
- Accepting a tender for a carrier that now needs a compliance review is refused unless the tender was sent with an
  override reason.
- A blocked carrier's tender and accept refusals give the reason (for example out of service), not only Do Not Use.
- A carrier with check history can't be deleted; mark it Inactive instead.
- Compliance messages ("Out of service, according to FMCSA on …", insurance and document expiry) give dates in the
  site's System Settings date format instead of 2026-12-20.

### Fixed
- A load's activity names a charge by its code ("Charge Added: Detention", "Charge Detention Approval") instead of
  calling every row a stop.
- A load that is covered but not dispatched: the Missing list's Dispatch opens Change Status at Dispatched, at
  its preview (#241).

## [0.1.1] - 2026-12-19
Fixes for v0.1.0; no schema changes, so updating needs no data steps. Release notes:
[`docs/releases/v0.1.1.md`](docs/releases/v0.1.1.md).

### Fixed
- On a new site, opening Vecto before the setup wizard is finished goes to the wizard first, as Desk does, instead of
  showing Vecto without a company or currency.
- A load opened from a notification or a Desk link shows its load number in the address and the breadcrumb, not its
  internal ID.
- An offer can't be accepted once its carrier is marked Do Not Use, even if that happened after the offer was sent.
  Rejecting or cancelling it still works, in Vecto, Desk and the API.

## [0.1.0] - 2026-12-17
**Public Preview**, the first tagged release. Nobody ran Vecto in production before it, so earlier schema changes have no
data patches; development sites may need their Vecto records reset. Release notes:
[`docs/releases/v0.1.0.md`](docs/releases/v0.1.0.md).

### Changed
- Carrier and its documents, document types and equipment are in their own Frappe module, Vecto Carrier. Names, data and
  permissions stay the same; existing dev sites run migrate.
- The Frappe module Agent is now Vecto Agent, so it can't clash with another app's module. Python paths change from
  `vecto.agent` to `vecto.vecto_agent`. Existing dev sites: run migrate, then delete the unused Agent row in Module Def.
- Desk shows the Vecto mark in the sidebar app switcher instead of a "V" letter.
- Tendering is safer: a second accept is refused, Do Not Use carriers can't be tendered, accepting runs with your own
  permissions, a load whose offers all expire or are rejected goes back to Planning, and a load's carrier can only be
  set by accepting a tender. The carrier rules also apply to tenders saved directly in Desk or through the generic API.
- The same rules now apply when a record is saved directly in Desk or through the generic API: only finance changes a
  customer's credit limit and payment terms, an expired or closed tender can't be answered, and a load's driver and
  vehicle belong to its carrier. Accept and Reject on a Tender in Desk preview first, and Reject asks for a reason.
- `vecto.api.v1.loads.tender_load` (deprecated) previews by default, needs an `idempotency_key` to commit, and returns
  the same result as `vecto.api.tender.create`. Desk's Tender Load asks for confirmation first.
- Once a load is in Billing, overridden totals are locked like its rates.
- A load's Origin and Destination now follow its stops: the first pickup and the last delivery.
- Load Order is no longer submittable (ADR-0009): no Submit, Cancel or Amend. Details and stops can be edited
  until the load is dispatched; leaving Draft needs a stop; cancel a load by changing its status. Reset dev
  sites with submitted loads, or set their Load Order docstatus to 0.
- Load list: select rows and Export Selected to CSV; click a row for the Record Preview (lane, carrier, money,
  activity) with Change Status and Open Form View; double-click or Enter opens the load.
- Load list toolbar: Filters (hover summary, Filter Builder with Status Category, Pickup Date, Carrier, Customer,
  Equipment and Load Type), Sort and Group By menus, Refresh; filters, sort and grouping are saved per user.
- The SPA load list follows the Design canvas: dense table with pinned load number, sortable and resizable
  columns, Column Settings (show, pin, reorder, density), page totals and paging; each user's setup is saved.
- `vecto.api.load.search`: several status categories, "is not" filters, carrier assigned or not, load type,
  equipment, multi-field sort, a `total` count and the list's money, dispatcher and freight fields.
- Carrier equipment types use the Equipment Type master instead of a fixed list.
- The SPA shell follows the Design canvas: sidebar with sections and Search, profile menu with Theme and
  Keyboard Shortcuts, header with breadcrumb and the Vecto AI button, and a resizable assistant panel that
  overlays the content below 1366 px. Shortcuts: ⌘K, ⌘J, ?, Esc.
- Sidebar workspace menu (company, site, members, Workspace Settings, Open Desk) and a notifications bell with
  an unread dot and a panel of the user's notifications, with Mark All Read.
- SPA labels use Title Case; the sidebar starts collapsed below 1024 px and the assistant panel opens over the
  content on tablets; the assistant is marked with the sparkle icon.
- Record IDs are UUIDv7; loads, tenders and trips show a number (`L-00042`) as title (ADR-0008). Naming series removed.
- Load Status seeding moved from fixtures to install and migrate.

### Fixed
- `%` and `_` typed in the customer and carrier lists' search are plain text, as in the load list.
- Carriers show as Expiring on sites where Insurance Warning (Days) was never saved: it now means 30 days, not 0. A saved 0 still
  turns the warning off.
- Loads opened from a link (Home's category counts, a customer's View Loads) no longer save that filter as the
  user's own; their saved filters come back on the next visit.

### Added
- Search Everything (⌘K / Ctrl+K, or Search in the sidebar): find a load by number, PO, customer, location or carrier, a
  carrier by name, MC or USDOT, or a customer by name or code, from any screen, and open it with Enter. It also opens
  pages, starts New Load, New Customer and New Carrier, and See All opens the list with every match. New tool
  `vecto.api.search.everything`.
- Home (`/vecto`): loads per status category, each opening the filtered list; Needs Attention, the loads and carriers with
  a problem (no carrier close to pickup, covered but not dispatched, a carrier that needs a compliance review, delivered
  but not invoiced) with a button to where it is fixed; and today's pickups, deliveries and loads at risk. The hours and
  days that flag a load are in TMS Settings → Home. The same data is available to AI clients.
- Vecto opens after login on new installs (System Settings → Default App). Existing sites: set Default App to Vecto
  yourself. People without access to Vecto still get Desk or their account page.
- Blocks on a Space page can work together (ADR-0010): a block binds to the record selected in another block or to a
  fixed record, and a new Load Summary component shows the load picked in a Loads list. For app developers: components
  declare `gives` and `contexts` (now objects with `doctype` and `required`), and read through a shared data layer. A list whose selection another block shows doesn't open its own Record Preview.
- Carrier Managers can tender loads (Load Order read and write, Tender create), and so override a carrier's
  compliance review with a reason.
- Carriers (`/vecto/carriers`, under Operations, added through the Vecto Space): list with compliance badges
  (Compliant, Expiring, Review, Blocked), insurance expiry, equipment, home base, top lane and loads; preview with the
  reasons; New Carrier; and the Carrier Form with Compliance, Details, Equipment (units), Loads and Documents (upload,
  expiry). Compliance is entered by hand until the FMCSA check: authority, safety rating, auto liability and cargo
  insurance, and documents; required documents are set per Carrier Document Type. Tendering to a carrier in Review
  shows the reasons and needs an override reason from a Carrier Manager or TMS Admin, stored on the tender and shown in
  the load's activity. Demo carriers cover every compliance state.
- Composable UI foundation (ADR-0010): apps register UI components in a validated manifest; the sidebar and pages
  come from the standard Vecto Space (JSON in the app, synced on migrate); every block renders in its own error
  boundary with No Access, Needs an update and Component unavailable states; pages also open at
  `/vecto/s/<space>/p/<page>`. Developer guide in `docs/ui/REGISTRY.md`.
- Customer Form (`/vecto/customers/<customer>`, tabs in the URL: Details, Contacts, Shipping Addresses, Credit and
  Terms, Loads) with the Last 90 Days, Top Lanes and Activity rail; edit details, contacts and addresses with a
  preview and Save (finance edits credit limit and payment terms). A credit banner at the warning percent, and the
  same warning on New Load and the Load Form; nothing is blocked. The Load Form's Customer link opens the form.
- Customers list (`/vecto/customers`, under Operations): name, code, credit badge (Good, Near Limit, Over Limit, No
  Limit), billing city, payment terms, open loads, credit used and limit, 90-day revenue and last pickup; filters,
  sort, group by credit or terms, column settings, a preview with a credit meter, New Load for the customer and
  View Loads, and New Customer (`N`). Demo customers get codes, credit limits and payment terms.
- Customer tools: search customers with credit, open loads and 90-day revenue; one customer with contacts, addresses,
  last 90 days, top lanes and recent loads; credit used against the limit (open loads plus unpaid invoices, warn
  only, warning threshold in TMS Settings). Loads and the New Load preview carry the customer's credit status.
- Customer create and edit tools with a preview: details, contacts and shipping addresses; only finance changes the
  credit limit and payment terms.
- Load Form tabs have their own URL: `/vecto/loads/<load>/tender` and `/vecto/loads/<load>/billing`.
- Load Form → Billing tab: the load's customer invoice and carrier bill with status and totals, and Create (carrier
  invoice number and date for the bill) with a preview of the lines; save as a draft or submit at once.
- Invoices from loads: draft ERPNext Sales Invoice (customer) and Purchase Invoice (carrier) with a preview; the
  ERPNext Customer or Supplier is created on first use; the customer invoice moves the load to Billing and a cancelled
  one moves it back. Vecto Finance Role Profile. Demo data adds a US company and draft invoices.
- Demo data: `bench --site <site> vecto-demo load|clear` and TMS Settings → Demo Data load a fictional US brokerage
  (customers, facilities in five time zones, carriers, 30 loads in every status, tenders, trips) and clear exactly it.
- Roles Account Manager (customers and loads, no tendering), Tracking Rep (read loads, trips, tenders) and Vecto
  Agent (marks automation users; no permissions of its own).
- Facilities have a time zone; stop windows show and are entered in the facility's local time ("08:00–10:00 CST"),
  and Calendar events carry the local time while sitting on the site-time grid.
- Every load has a currency (from the customer's billing currency, else the site's); amounts show in it, and
  Report and Kanban totals are per currency, never converted. Currency on New Load and the Load Form.
- Load Form → Tender and Dispatch tab: Carrier Options with margin at the last offer and compliance, Tender with a
  preview, Record Accept / Reject / Cancel on each tender, and Dispatch (driver, vehicle, trailer number) with a preview.
- Tendering tools: carrier options with margin at offer, tender, record accept or reject, cancel; dispatch assignment
  (driver, vehicle, trailer number).
- New Load: create a load from the SPA (button or the N key); it starts as a Draft with a pickup and a delivery stop.
- `vecto.api.load.create`: create a Draft load with a preview first.
- Load Calendar view: pickup and delivery appointments by day, week or month, with the list's search and filters.
- `vecto.api.load.stop_events`: appointments in a date range for agents and the Calendar.
- Load Kanban view: a column per status; drag a card to change its status through the usual preview and confirm, or
  see why the move isn't allowed.
- Load Form: a clearer Change Status dialog (allowed statuses by stage, why others aren't allowed, preview, and a
  warning when someone changed the load first) and Add a Comment in the activity rail.
- Load Report view: margin by customer with a chart, subtotals and a total over every filtered load, and CSV
  export; switch views from the header (your choice is remembered).
- `vecto.api.load.summary`: counts and money per group over the filtered loads.
- Load Form editing: change details and stops until a load is dispatched; Save shows what changes first, warns if
  someone else saved meanwhile (your edits are kept), and asks before you leave with unsaved changes.
- Load Form layout: status in the breadcrumb, Assign Carrier, Change Status and More (Open in Desk, Cancel Load),
  Details and Tender and Dispatch tabs, and a right rail with totals, related records and activity.
- `vecto.api.load.activity`: a load's status changes, edits and comments, newest first.
- `vecto.api.load.update`: edit a load's details and stops until it's dispatched, with a preview, idempotent commit and a stale-edit check.
- SPA labels are translatable, and admins can rename any label with a Desk Translation record.
- Records in lists, notifications and menus open in a new tab with ⌘/Ctrl/middle-click, and right-click has Open in New Tab and Copy Link.
- Masters on top of ERPNext: Shipper, Carrier (with equipment types), TMS Location, Commodity, TMS Driver,
  TMS Vehicle, TMS Settings.
- Load Order with stops, rates, fuel surcharge, accessorials, totals and margin; Tender; Trip; Desk dispatch board.
- Configurable Load Statuses with ten fixed categories, and a lifecycle service with category guards, dry run,
  idempotent retries and a Change Status button.
- Tool registry (`@vecto_tool`): one definition for REST, Frappe's `/api/v2/mcp` and the in-app chat; every
  call audited in Vecto Tool Call.
- Load tools: `vecto.api.load.search`, `get`, `allowed_transitions`, `transition`.
- Write-tool framework: previews by default, idempotency key store with replay and conflict detection,
  `Idempotency-Key` header.
- Guards on every path: status only via the lifecycle, append-only status log, fixed document numbers, money lock
  at Billing, insert-only audit tables.
- Default Agent Instructions for MCP clients; `docs/CONNECT_AI_CLIENT.md`.
- Configurable document numbers (TMS Settings → Document Numbers).
- CI: lint, server tests on a fresh site with migrate, attribution check, and a Frontend job.
- Vecto SPA at `/vecto`: brand light/dark themes, navigation, assistant panel (placeholder), Home with counts per
  status category, load list with search and category filter, load page with Change Status (preview → confirm).
- SPA layouts saved per user on the server: App → Frappe Role → User, with role locks and "Reset layout to
  role default" (Vecto Layout).

### Added (load data)
- Load Order: Equipment Type, Miles and Weight UOM (default from TMS Settings); stops: appointment window and
  Appointment Status. Equipment Type and Appointment Status are configurable masters with defaults.

