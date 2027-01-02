app_name = "vecto"
app_title = "Vecto"
app_publisher = "Freightverse"
app_description = "A modern Transportation Management System built on Frappe — manage freight, shipments, carriers, and logistics operations end to end."
app_email = "tech@freightverse.io"
app_license = "agpl-3.0"
# Desk shows this mark for Vecto (sidebar app switcher); without it Desk draws a letter. Source: docs/brand/vecto/.
app_logo_url = "/assets/vecto/images/vecto-logo.svg"

# The apps screen and the Default App setting (brief 0025): people land here after login when it is the default.
add_to_apps_screen = [
	{
		"name": "vecto",
		"logo": "/assets/vecto/images/vecto-logo.svg",
		"title": "Vecto",
		"route": "/vecto",
		"has_permission": "vecto.services.access.can_use_vecto",
	}
]

# ERPNext is required (Company, Account, Payment Terms Template, Customer, Supplier, UOM).
required_apps = ["erpnext"]

after_install = "vecto.install.after_install"
after_migrate = "vecto.install.after_migrate"

# Fixtures exported via: bench --site localhost.v16 export-fixtures --app vecto
fixtures = [
	{
		"dt": "Role",
		"filters": [
			[
				"name",
				"in",
				[
					"TMS Admin",
					"Dispatcher",
					"Carrier Manager",
					"TMS Finance",
					"TMS Customer",
					"TMS Carrier Portal",
					"Account Manager",
					"Tracking Rep",
					"Vecto Agent",
					"Claims Manager",
					"EDI Connector",
				],
			]
		],
	},
]

# Includes in <head>
# ------------------

# include js, css files in header of desk.html
# app_include_css = "/assets/vecto/css/vecto.css"
# app_include_js = "/assets/vecto/js/vecto.js"

# include js, css files in header of web template
# web_include_css = "/assets/vecto/css/vecto.css"
# web_include_js = "/assets/vecto/js/vecto.js"

# Document Events
# ---------------
# Tenders are created by tender_load or the Desk action, never automatically (ADR-0009).
# The SPA (brief 0008): every /vecto/* path renders vecto/www/vecto.html.
website_route_rules = [{"from_route": "/vecto/<path:app_path>", "to_route": "vecto"}]

# Composable UI (ADR-0010, brief 0023): manifests of the components this app registers, and its standard Spaces.
# Paths are relative to the app's package. Other apps declare the same hooks to add components and Spaces.
vecto_ui_manifests = ["ui/manifests/vecto.json"]
vecto_ui_spaces = ["ui/spaces/vecto.json"]

# Vecto Tool Call: users read only their own audit rows; nobody edits or deletes them (ADR-0007 §6).
permission_query_conditions = {
	"Intake Item": "vecto.services.intake.get_permission_query_conditions",
	"Vecto AI Suggested Action": "vecto.services.ai_actions.get_permission_query_conditions",
	"Vecto AI Saved Report": "vecto.services.ai_reports.get_permission_query_conditions",
	"Vecto AI Job": "vecto.services.ai_jobs.get_permission_query_conditions",
	"Vecto AI Job Run": "vecto.services.ai_jobs.run_permission_query_conditions",
	"Vecto Tool Call": "vecto.vecto_agent.doctype.vecto_tool_call.vecto_tool_call.get_permission_query_conditions",
	"Vecto AI Conversation": "vecto.vecto_ai.doctype.vecto_ai_conversation.vecto_ai_conversation.get_permission_query_conditions",
	"Vecto AI Message": "vecto.vecto_ai.doctype.vecto_ai_message.vecto_ai_message.get_permission_query_conditions",
	"Vecto AI Usage": "vecto.vecto_ai.doctype.vecto_ai_usage.vecto_ai_usage.get_permission_query_conditions",
	"Vecto AI Personal Key": "vecto.vecto_ai.doctype.vecto_ai_personal_key.vecto_ai_personal_key.get_permission_query_conditions",
	"Vecto Layout": "vecto.vecto.doctype.vecto_layout.vecto_layout.get_permission_query_conditions",
}

has_permission = {
	"Intake Item": "vecto.services.intake.has_permission",
	"Vecto AI Suggested Action": "vecto.services.ai_actions.has_permission",
	"Vecto AI Saved Report": "vecto.services.ai_reports.has_permission",
	"Vecto AI Job": "vecto.services.ai_jobs.has_permission",
	"Vecto AI Job Run": "vecto.services.ai_jobs.run_has_permission",
	"Vecto Tool Call": "vecto.vecto_agent.doctype.vecto_tool_call.vecto_tool_call.has_permission",
	"Vecto AI Conversation": "vecto.vecto_ai.doctype.vecto_ai_conversation.vecto_ai_conversation.has_permission",
	"Vecto AI Message": "vecto.vecto_ai.doctype.vecto_ai_message.vecto_ai_message.has_permission",
	"Vecto AI Usage": "vecto.vecto_ai.doctype.vecto_ai_usage.vecto_ai_usage.has_permission",
	"Vecto AI Personal Key": "vecto.vecto_ai.doctype.vecto_ai_personal_key.vecto_ai_personal_key.has_permission",
	"Vecto Idempotency Key": "vecto.vecto_agent.doctype.vecto_idempotency_key.vecto_idempotency_key.has_permission",
	"Vecto Layout": "vecto.vecto.doctype.vecto_layout.vecto_layout.has_permission",
}

doc_events = {
	# Frappe grants a share's access without a role and after permission hooks: a claim is never shared with a Website
	# User or with everyone (brief 0044). A saved report is shared only through its roles (brief 0052).
	"DocShare": {"validate": ["vecto.services.claims.check_share", "vecto.services.ai_reports.check_share"]},
	# A received email on an Email Account marked Vecto Intake becomes an Intake Item (brief 0046).
	"Communication": {"after_insert": "vecto.services.intake.on_communication"},
	"File": {"after_insert": "vecto.services.intake.on_file"},
	"Tender": {
		"on_update": [
			"vecto.vecto.doctype.tender.tender.hand_over_open_key",
			"vecto.vecto.doctype.tender.tender.sync_load_order_status",
		],
		"on_trash": "vecto.vecto.doctype.tender.tender.give_up_open_key",
	},
	# A cancelled or deleted customer invoice moves its load back out of Billing (brief 0020).
	# A load event with an X12 code sends a 214 to the partner whose 204 made the load (brief 0047).
	"Load Event": {"after_insert": "vecto.services.edi.on_load_event"},
	"Sales Invoice": {
		"on_submit": "vecto.services.edi.on_sales_invoice_submit",  # a 210 for an EDI partner's load (brief 0047)
		"before_insert": "vecto.services.billing.check_sales_invoice_pod",
		"validate": "vecto.services.billing.set_main_key",
		"on_update": "vecto.services.billing.main_key_moved",
		"on_cancel": [
			"vecto.services.billing.release_main_key",
			"vecto.services.billing.on_sales_invoice_gone",
			"vecto.services.edi.on_sales_invoice_cancel",  # an unsent 210 stays unsent (brief 0047)
		],
		"on_trash": [
			"vecto.services.billing.release_main_key",
			"vecto.services.billing.on_sales_invoice_gone",
		],
	},
	"Purchase Invoice": {
		"before_validate": "vecto.services.freight_bill.keep_bill_tax",
		"validate": "vecto.services.billing.set_main_key",
		"on_update": "vecto.services.billing.main_key_moved",
		"before_submit": "vecto.services.freight_bill.check_purchase_invoice",
		"on_submit": "vecto.services.freight_bill.on_purchase_invoice_submit",
		"on_cancel": [
			"vecto.services.billing.release_main_key",
			"vecto.services.billing.clear_charge_links",
			"vecto.services.freight_bill.on_purchase_invoice_gone",
		],
		"on_trash": [
			"vecto.services.billing.release_main_key",
			"vecto.services.billing.clear_charge_links",
			"vecto.services.freight_bill.on_purchase_invoice_gone",
		],
	},
}

# Scheduled Tasks
# ---------------
scheduler_events = {
	"hourly": ["vecto.tasks.expire_pending_tenders"],
	"daily": [
		"vecto.services.idempotency.delete_expired",
		"vecto.tasks.expire_quotes",
		"vecto.services.chat_files.remove_unsent",
		"vecto.services.ai_jobs.clean_up",
	],
	"daily_long": ["vecto.tasks.recheck_carriers"],
	"cron": {"*/5 * * * *": ["vecto.tasks.run_exception_rules", "vecto.services.ai_jobs.run_due"]},
}

# scheduler_events_template = {
# 	"all": [
# 		"vecto.tasks.all"
# 	],
# 	"daily": [
# 		"vecto.tasks.daily"
# 	],
# 	"hourly": [
# 		"vecto.tasks.hourly"
# 	],
# 	"weekly": [
# 		"vecto.tasks.weekly"
# 	],
# 	"monthly": [
# 		"vecto.tasks.monthly"
# 	],
# }

# Testing
# -------

# before_tests = "vecto.install.before_tests"

# Extend DocType Class
# ------------------------------
#
# Specify custom mixins to extend the standard doctype controller.
# extend_doctype_class = {
# 	"Task": "vecto.custom.task.CustomTaskMixin"
# }

# Overriding Methods
# ------------------------------
#
# override_whitelisted_methods = {
# 	"frappe.desk.doctype.event.event.get_events": "vecto.event.get_events"
# }
#
# each overriding function accepts a `data` argument;
# generated from the base implementation of the doctype dashboard,
# along with any modifications made in other Frappe apps
# override_doctype_dashboards = {
# 	"Task": "vecto.task.get_dashboard_data"
# }

# exempt linked doctypes from being automatically cancelled
#
# auto_cancel_exempted_doctypes = ["Auto Repeat"]

# Ignore links to specified DocTypes when deleting documents
# -----------------------------------------------------------

# ignore_links_on_delete = ["Communication", "ToDo"]

# Request Events
# ----------------
# before_request = ["vecto.utils.before_request"]
# after_request = ["vecto.utils.after_request"]

# Job Events
# ----------
# before_job = ["vecto.utils.before_job"]
# after_job = ["vecto.utils.after_job"]

# User Data Protection
# --------------------

# user_data_fields = [
# 	{
# 		"doctype": "{doctype_1}",
# 		"filter_by": "{filter_by}",
# 		"redact_fields": ["{field_1}", "{field_2}"],
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_2}",
# 		"filter_by": "{filter_by}",
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_3}",
# 		"strict": False,
# 	},
# 	{
# 		"doctype": "{doctype_4}"
# 	}
# ]

# Authentication and authorization
# --------------------------------

# auth_hooks = [
# 	"vecto.auth.validate"
# ]

# Automatically update python controller files with type annotations for this app.
# export_python_type_annotations = True

# default_log_clearing_doctypes = {
# 	"Logging DocType Name": 30  # days to retain logs
# }

# Translation
# ------------
# List of apps whose translatable strings should be excluded from this app's translations.
# ignore_translatable_strings_from = []
