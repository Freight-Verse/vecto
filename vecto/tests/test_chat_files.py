# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Files in Vecto AI chat (brief 0051 part 2): only the person's own unsent uploads, PDF, PNG or JPG by content, at
most 20 MB, 5 a question and 10 a chat; only models marked Reads Files; a chat's files go with every later answer;
owner-only; deleted with the chat; unsent uploads removed after a day. No network: litellm.completion streams
recorded chunks."""

import json
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, now_datetime

from vecto.mcp import registry
from vecto.services import chat, chat_files
from vecto.tests.test_chat import KEY, MODEL, ROLE_MODEL, says, uses
from vecto.tests.test_roles import user_with


def blank_pdf() -> bytes:
	from io import BytesIO

	from pypdf import PdfWriter

	writer = PdfWriter()
	writer.add_blank_page(width=200, height=200)
	out = BytesIO()
	writer.write(out)
	return out.getvalue()


PDF = blank_pdf()


def image(kind: str) -> bytes:
	from io import BytesIO

	from PIL import Image

	out = BytesIO()
	Image.new("RGB", (4, 4), "white").save(out, kind)
	return out.getvalue()


PNG = image("PNG")
JPG = image("JPEG")


class TestChatFiles(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.set_user("Administrator")
		if not frappe.db.exists("Flow Provider", "anthropic"):
			frappe.get_doc(
				{"doctype": "Flow Provider", "provider": "anthropic", "enabled": 1, "api_key": KEY}
			).insert()
		for title, roles in ((MODEL, []), (ROLE_MODEL, [{"role": "Dispatcher"}])):
			if not frappe.db.exists("Flow Model", title):
				frappe.get_doc(
					{
						"doctype": "Flow Model",
						"title": title,
						"enabled": 1,
						"provider": "anthropic",
						"model_id": "anthropic/claude-opus-5-5",
						"api_key": KEY,
						"roles": roles,
					}
				).insert()
		chat_files.ensure_folder()
		cls.dispatcher = user_with("Dispatcher")
		cls.other = user_with("Account Manager")

	def setUp(self):
		frappe.set_user("Administrator")
		agreed = sorted(d["destination"] for d in chat.destinations())
		frappe.db.set_single_value(
			"TMS Settings",
			{
				"chat_model": ROLE_MODEL,
				"chat_sends_data": 1,
				"chat_consent": json.dumps(agreed),
				"chat_let_choose": 1,
			},
		)
		self.reads(ROLE_MODEL, 1)
		self.reads(MODEL, 0)

	def tearDown(self):
		frappe.set_user("Administrator")

	def reads(self, model, on):
		frappe.set_user("Administrator")
		name = frappe.db.get_value("Vecto AI Model", {"flow_model": model})
		if name:
			frappe.db.set_value("Vecto AI Model", name, "reads_files", on)
		else:
			frappe.get_doc({"doctype": "Vecto AI Model", "flow_model": model, "reads_files": on}).insert()

	def upload(self, data=PDF, name="ratecon.pdf", user=None, folder=chat_files.FOLDER, mark=True):
		frappe.set_user(user or self.dispatcher)
		doc = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": name,
				"content": data,
				"is_private": 1,
				"folder": folder,
				"attached_to_field": chat_files.MARK if mark else None,
			}
		).insert()
		return doc.name

	def send(self, files, text="Create a load from this", user=None, **kw):
		frappe.set_user(user or self.dispatcher)
		with patch("vecto.services.chat.frappe.enqueue"):
			return chat.send(text, files=files, dry_run=False, **kw)

	def codes(self, result):
		return [e["code"] for e in result["errors"]]

	def answer(self, message, *turns):
		frappe.set_user(self.dispatcher)  # an answer runs as the person who asked
		streams = iter([iter(t) for t in turns])
		with (
			patch("litellm.completion", side_effect=lambda **kw: next(streams)) as model,
			patch("vecto.services.chat.frappe.publish_realtime"),
			patch("vecto.mcp.registry.frappe.enqueue"),
		):
			chat.run(message)
		self.model = model
		return frappe.get_doc("Vecto AI Message", message)

	def sent_content(self, call=0):
		return self.model.call_args_list[call].kwargs["messages"]

	# --- sending ------------------------------------------------------------------------------------------------

	def test_a_sent_file_is_attached_to_its_question_and_shows_on_it(self):
		pdf = self.upload()
		result = self.send([pdf])
		self.assertTrue(result["ok"], result["errors"])
		question = frappe.get_all(
			"Vecto AI Message",
			filters={"conversation": result["conversation"], "role": "user"},
			pluck="name",
		)[0]
		file = frappe.db.get_value("File", pdf, ["attached_to_doctype", "attached_to_name"], as_dict=True)
		self.assertEqual((file.attached_to_doctype, file.attached_to_name), ("Vecto AI Message", question))
		shown = chat.conversation(result["conversation"])["messages"][0]["parts"]
		self.assertEqual(shown[0]["type"], "file")
		self.assertEqual(shown[0]["file_name"], "ratecon.pdf")
		self.assertTrue(shown[0]["url"].startswith("/private/files/"))

	def test_a_file_keeps_its_own_name_once_sent_not_the_one_it_travelled_under(self):
		pdf = self.upload(name="vcu0a1b2c3d4e_RateCon.pdf")
		result = self.send([pdf])
		self.assertEqual(frappe.db.get_value("File", pdf, "file_name"), "RateCon.pdf")
		question = frappe.get_all(
			"Vecto AI Message",
			filters={"conversation": result["conversation"], "role": "user"},
			pluck="parts",
		)[0]
		self.assertEqual(json.loads(question)[0]["file_name"], "RateCon.pdf")
		self.assertEqual(
			chat_files.shown_name("vcu_plain.pdf"), "vcu_plain.pdf"
		)  # only the exact prefix goes

	def test_the_dry_run_checks_the_files_and_attaches_nothing(self):
		pdf = self.upload()
		frappe.set_user(self.dispatcher)
		result = chat.send("Read this", files=[pdf], dry_run=True)
		self.assertTrue(result["ok"], result["errors"])
		self.assertIn("1 files go with it.", result["preview"]["notifications"])
		self.assertFalse(frappe.db.get_value("File", pdf, "attached_to_name"))

	def test_the_type_is_read_from_the_content_not_the_name(self):
		fake = self.upload(b"MZ\x90\x00 not a pdf", name="ratecon_acme.txt")
		refused = self.send([fake])
		self.assertEqual(self.codes(refused), ["FILE_TYPE"])
		# By place, not name: the error is kept in the AI Audit Log, which TMS Admins read (Codex).
		self.assertEqual(refused["errors"][0]["message"], "File 1 isn't a PDF, PNG or JPG.")
		png = self.upload(PNG, name="scan.jpg")  # named .jpg, but a PNG: read as the PNG it is
		jpg = self.upload(JPG, name="pod.jpg")
		self.assertTrue(self.send([png, jpg])["ok"])
		gif = self.upload(
			b"GIF89a" + b"\x00" * 16, name="x.gif"
		)  # the model reads GIFs; the chat takes PDF, PNG, JPG
		self.assertEqual(self.codes(self.send([gif])), ["FILE_TYPE"])

	def test_the_size_shown_is_the_lower_of_20_mb_and_the_sites_max_file_size(self):
		with patch("frappe.core.api.file.get_max_file_size", return_value=10 * 1024 * 1024):
			self.assertEqual(chat_files.limits()["max_bytes"], 10 * 1024 * 1024)
		with patch("frappe.core.api.file.get_max_file_size", return_value=50 * 1024 * 1024):
			self.assertEqual(chat_files.limits()["max_bytes"], chat_files.MAX_BYTES)

	def test_a_file_over_20_mb_is_refused(self):
		big = self.upload(PDF)
		with patch("vecto.services.chat_files.MAX_BYTES", len(PDF) - 1):
			self.assertEqual(self.codes(self.send([big])), ["FILE_TOO_LARGE"])

	def test_at_most_five_files_a_question_and_ten_a_chat(self):
		six = [self.upload(name=f"f{i}.pdf") for i in range(6)]
		self.assertEqual(self.codes(self.send(six)), ["TOO_MANY_FILES"])
		first = self.send(six[:5])
		self.assertTrue(first["ok"], first["errors"])
		frappe.db.set_value("Vecto AI Message", first["message"], "status", "done")
		more = [self.upload(name=f"g{i}.pdf") for i in range(6)]
		second = self.send(more[:5], conversation=first["conversation"])
		self.assertTrue(second["ok"], second["errors"])
		frappe.db.set_value("Vecto AI Message", second["message"], "status", "done")
		eleventh = self.send([more[5]], conversation=first["conversation"])
		self.assertEqual(self.codes(eleventh), ["CHAT_FILES_FULL"])
		self.assertIn("new chat", eleventh["errors"][0]["hint"])

	def test_someone_elses_upload_a_sent_one_or_one_from_elsewhere_is_refused(self):
		theirs = self.upload(user=self.other)
		self.assertEqual(self.codes(self.send([theirs])), ["FILE_NOT_FOUND"])
		elsewhere = self.upload(folder="Home")
		self.assertEqual(self.codes(self.send([elsewhere])), ["FILE_NOT_FOUND"])
		unmarked = self.upload(mark=False)  # in the folder, but not uploaded by the chat
		self.assertEqual(self.codes(self.send([unmarked])), ["FILE_NOT_FOUND"])
		frappe.set_user(self.dispatcher)
		dry = chat.send("Read it", files=[unmarked], dry_run=True)  # the check itself, before any lock
		self.assertEqual(self.codes(dry), ["FILE_NOT_FOUND"])
		mine = self.upload()
		self.assertTrue(self.send([mine])["ok"])
		self.assertEqual(self.codes(self.send([mine])), ["FILE_NOT_FOUND"])  # sent already
		self.assertEqual(self.codes(self.send(["nope"])), ["FILE_NOT_FOUND"])
		self.assertEqual(self.codes(self.send("x")), ["INVALID_VALUE"])

	def test_a_file_another_send_took_meanwhile_is_refused_at_the_lock(self):
		pdf = self.upload()
		real = chat_files.check

		def taken(*a, **kw):
			docs, errors = real(*a, **kw)
			# Another send attaches it between this one's check and its lock.
			frappe.db.set_value(
				"File", pdf, {"attached_to_doctype": "Vecto AI Message", "attached_to_name": "x"}
			)
			return docs, errors

		before = frappe.db.count("Vecto AI Message")
		with patch("vecto.services.chat.chat_files.check", side_effect=taken):
			result = self.send([pdf])
		self.assertEqual(self.codes(result), ["FILE_NOT_FOUND"])
		self.assertEqual(frappe.db.count("Vecto AI Message"), before)  # no question saved without its files

	def test_a_file_moved_or_made_public_meanwhile_is_refused_at_the_lock(self):
		for change in ({"is_private": 0}, {"folder": "Home"}):
			pdf = self.upload()
			real = chat_files.check

			def changed(*a, change=change, pdf=pdf, **kw):
				docs, errors = real(*a, **kw)
				frappe.db.set_value(
					"File", pdf, change, update_modified=False
				)  # between the check and the lock
				return docs, errors

			with patch("vecto.services.chat.chat_files.check", side_effect=changed):
				result = self.send([pdf])
			self.assertEqual(self.codes(result), ["FILE_NOT_FOUND"], change)
			self.assertFalse(frappe.db.get_value("File", pdf, "attached_to_name"))

	def test_only_models_marked_reads_files_take_them(self):
		pdf = self.upload()
		self.reads(ROLE_MODEL, 0)
		self.assertEqual(self.codes(self.send([pdf])), ["MODEL_NO_FILES"])
		self.reads(ROLE_MODEL, 1)
		frappe.set_user(self.dispatcher)
		shown = {m["name"]: m for m in chat.state()["models"]}
		self.assertTrue(shown[ROLE_MODEL]["reads_files"])
		self.assertEqual(chat.state()["files"]["max_per_chat"], 10)

	def test_an_own_keys_model_refuses_files(self):
		pdf = self.upload()
		with patch("vecto.services.chat_files.ai_keys.parse", return_value=("anthropic", "claude")):
			self.assertFalse(chat_files.reads_files("own:anything"))
			_, errors = chat_files.check([pdf], model="own:anything", conversation=None, user=self.dispatcher)
		self.assertEqual(errors[0]["code"], "MODEL_NO_FILES")
		self.assertIn("own key", errors[0]["message"])

	def test_a_chat_with_files_refuses_a_model_that_cant_read_them(self):
		pdf = self.upload()
		first = self.send([pdf])
		frappe.db.set_value("Vecto AI Message", first["message"], "status", "done")
		self.reads(ROLE_MODEL, 0)
		later = self.send(None, text="And the rate?", conversation=first["conversation"])
		self.assertEqual(self.codes(later), ["MODEL_NO_FILES"])
		self.assertEqual(later["errors"][0]["field"], "model")

	# --- answering ----------------------------------------------------------------------------------------------

	def test_the_files_go_with_the_answer_and_every_later_one(self):
		pdf = self.upload()
		first = self.send([pdf])
		self.answer(first["message"], says("A rate confirmation."))
		content = self.sent_content()[-1]["content"]
		self.assertIsInstance(content, list)
		self.assertIn("ratecon.pdf", content[0]["text"])
		self.assertEqual(content[1]["type"], "file")
		self.assertTrue(content[1]["file"]["file_data"].startswith("data:application/pdf;base64,"))
		later = self.send(None, text="What's the rate?", conversation=first["conversation"])
		self.answer(later["message"], says("$2,300."))
		sent = self.sent_content()
		self.assertTrue(any(isinstance(m["content"], list) for m in sent if m["role"] == "user"))

	def test_the_model_reads_a_questions_files_in_the_order_it_shows_them(self):
		first = self.upload(name="first.pdf")
		second = self.upload(PNG, name="second.png")
		# Uploaded side by side: the one shown second was stored first.
		frappe.db.set_value("File", second, "creation", add_days(now_datetime(), -1), update_modified=False)
		result = self.send([first, second], text="Compare the first with the second")
		(files,) = chat_files.attachments(result["conversation"]).values()
		self.assertEqual([f.name for f in files], ["first.pdf", "second.png"])

	def test_files_older_than_the_history_still_go(self):
		pdf = self.upload()
		first = self.send([pdf])
		self.answer(first["message"], says("Read."))
		with patch("vecto.services.chat.HISTORY", 1):
			later = self.send(None, text="And now?", conversation=first["conversation"])
			self.answer(later["message"], says("Still."))
		sent = self.sent_content()
		earlier = [m for m in sent if isinstance(m.get("content"), list)]
		self.assertEqual(len(earlier), 1)
		self.assertIn("earlier", earlier[0]["content"][0]["text"])

	def test_an_answer_fails_when_its_model_stopped_reading_files(self):
		pdf = self.upload()
		first = self.send([pdf])
		self.reads(ROLE_MODEL, 0)
		done = self.answer(first["message"], says("never"))
		self.model.assert_not_called()
		self.assertEqual(done.error_code, "MODEL_NO_FILES")

	def test_reads_files_turned_off_while_tools_ran_stops_before_the_next_request(self):
		first = self.send([self.upload()])
		calls = iter([True, False])  # the first request's check, then the one before the second

		with patch("vecto.services.chat.chat_files.reads_files", side_effect=lambda m: next(calls, False)):
			done = self.answer(first["message"], uses(("vecto_load_search", {})), says("never"))
		self.assertEqual(self.model.call_count, 1)  # nothing more went to the model (Codex)
		self.assertEqual(done.error_code, "MODEL_NO_FILES")

	def test_a_file_that_cant_be_read_stops_the_answer_instead_of_going_without_it(self):
		pdf = self.upload()
		first = self.send([pdf])
		with patch("frappe.core.doctype.file.file.File.get_content", side_effect=OSError("gone")):
			done = self.answer(first["message"], says("never"))
		self.model.assert_not_called()
		self.assertEqual(done.error_code, "FILE_MISSING")

	def test_only_files_the_person_sent_go_to_the_model(self):
		first = self.send([self.upload(name="sent.pdf")])
		self.answer(first["message"], says("Read."))
		answer_row = first["message"]
		# A file attached to the answer some other way: never a file the person sent with a question (Codex).
		frappe.set_user("Administrator")
		other = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": "other.pdf",
				"content": PDF,
				"is_private": 1,
				"attached_to_doctype": "Vecto AI Message",
				"attached_to_name": answer_row,
			}
		).insert(ignore_permissions=True)
		self.assertTrue(other.name)
		(files,) = chat_files.attachments(first["conversation"]).values()
		self.assertEqual([f.name for f in files], ["sent.pdf"])
		# …and it doesn't count against the chat's files either (Codex).
		self.assertEqual([r.file_name for r in chat_files.in_chat(first["conversation"])], ["sent.pdf"])

	def test_files_from_earlier_questions_go_oldest_first(self):
		first = self.send([self.upload(name="first.pdf")])
		self.answer(first["message"], says("Read."))
		later = self.send([self.upload(name="second.pdf")], conversation=first["conversation"])
		self.assertTrue(later["ok"], later["errors"])
		order = [f.name for files in chat_files.attachments(first["conversation"]).values() for f in files]
		self.assertEqual(order, ["first.pdf", "second.pdf"])

	def test_a_missing_usage_counts_a_file_as_a_set_amount(self):
		messages = [
			{
				"role": "user",
				"content": [
					{"type": "text", "text": "x"},
					{"type": "file", "file": {"file_data": "A" * 10_000_000}},
				],
			}
		]
		self.assertLess(chat._estimated_prompt(messages, None), 2 * chat_files.ESTIMATED_TOKENS)

	def test_the_system_prompt_says_files_are_data(self):
		frappe.set_user(self.dispatcher)
		conv = frappe._dict(page_context="{}", name=None)
		self.assertIn("files the person attaches", chat._system_prompt(conv))

	# --- who sees them, and when they go -------------------------------------------------------------------------

	def test_only_the_owner_opens_a_sent_file(self):
		pdf = self.upload()
		self.send([pdf])
		file = frappe.get_doc("File", pdf)
		frappe.set_user(self.other)
		self.assertFalse(file.has_permission("read"))
		frappe.set_user(self.dispatcher)
		self.assertTrue(file.has_permission("read"))

	def test_someone_else_cant_list_a_sent_file(self):
		pdf = self.upload()
		self.send([pdf])
		frappe.set_user(self.other)
		# Frappe's File list follows the message's role permission, not its hook: owner-only there too (Codex).
		self.assertNotIn(pdf, frappe.get_list("File", pluck="name", limit_page_length=0))
		frappe.set_user(self.dispatcher)
		self.assertIn(pdf, frappe.get_list("File", pluck="name", limit_page_length=0))

	def test_a_follow_up_preview_counts_the_files_already_in_the_chat(self):
		first = self.send([self.upload(), self.upload(PNG, name="b.png")])
		self.answer(first["message"], says("Read."))
		none_new = chat.send("And the weight?", conversation=first["conversation"], dry_run=True)
		self.assertIn("2 files go with it.", none_new["preview"]["notifications"])
		one_new = chat.send(
			"And this one?",
			conversation=first["conversation"],
			files=[self.upload(name="c.pdf")],
			dry_run=True,
		)
		self.assertIn("3 files go with it.", one_new["preview"]["notifications"])

	def test_deleting_the_chat_deletes_its_files(self):
		pdf = self.upload()
		result = self.send([pdf])
		frappe.db.set_value("Vecto AI Message", result["message"], "status", "done")
		messages = frappe.get_all(
			"Vecto AI Message", filters={"conversation": result["conversation"]}, pluck="name"
		)
		frappe.set_user(self.dispatcher)
		shown = chat.delete(result["conversation"], dry_run=True)
		self.assertIn("1 files sent in it are deleted.", shown["preview"]["notifications"])
		with patch("vecto.services.chat._streaming", return_value=None):
			self.assertTrue(chat.delete(result["conversation"], dry_run=False)["ok"])
		self.assertFalse(frappe.db.exists("File", pdf))
		self.assertFalse(frappe.db.exists("Deleted Document", {"deleted_name": pdf}))
		# Frappe deletes a message's Attachment Removed comments with it: none names the file after.
		self.assertFalse(
			frappe.db.exists(
				"Comment", {"reference_doctype": "Vecto AI Message", "reference_name": ("in", messages)}
			)
		)

	def test_unsent_uploads_go_after_a_day(self):
		old = self.upload(name="old.pdf")
		new = self.upload(name="new.pdf")
		elsewhere = self.upload(name="kept.pdf", folder="Home")
		unmarked = self.upload(name="desk.pdf", mark=False)  # put in the folder another way: not the chat's
		sent = self.upload(name="sent.pdf")
		self.send([sent])
		for name in (old, elsewhere, sent, unmarked):
			frappe.db.set_value("File", name, "creation", add_days(now_datetime(), -2), update_modified=False)
		frappe.set_user("Administrator")
		chat_files.remove_unsent()
		self.assertFalse(frappe.db.exists("File", old))
		for name in (new, elsewhere, sent, unmarked):
			self.assertTrue(frappe.db.exists("File", name))
		self.assertIsNone(frappe.db.get_value("File", sent, "attached_to_field"))  # the mark goes when sent

	def test_the_cleanup_keeps_a_file_moved_out_after_it_looked(self):
		pdf = self.upload()
		frappe.db.set_value("File", pdf, "creation", add_days(now_datetime(), -2), update_modified=False)
		real = frappe.get_all

		def then_moved(doctype, *a, **kw):
			found = real(doctype, *a, **kw)
			if doctype == "File" and kw.get("pluck") == "name":
				frappe.db.set_value("File", pdf, "folder", "Home")  # moved between the search and the delete
			return found

		frappe.set_user("Administrator")
		with patch("vecto.services.chat_files.frappe.get_all", side_effect=then_moved):
			chat_files.remove_unsent()
		self.assertTrue(frappe.db.exists("File", pdf))

	def test_a_follow_up_is_refused_when_a_file_sent_earlier_is_gone(self):
		pdf = self.upload()
		first = self.send([pdf])
		self.answer(first["message"], says("Read."))
		before = frappe.db.count("Vecto AI Message")
		# Made public, then detached: either way its answers would fail, so the question isn't saved.
		for change in ({"is_private": 0}, {"attached_to_doctype": None, "attached_to_name": None}):
			frappe.db.set_value("File", pdf, change, update_modified=False)
			later = self.send(None, text="And the weight?", conversation=first["conversation"])
			self.assertEqual(self.codes(later), ["FILE_MISSING"], change)
			self.assertEqual(frappe.db.count("Vecto AI Message"), before)

	def test_the_cleanup_keeps_a_file_sent_after_it_looked(self):
		pdf = self.upload()
		frappe.db.set_value("File", pdf, "creation", add_days(now_datetime(), -2), update_modified=False)
		real = frappe.get_all

		def then_sent(doctype, *a, **kw):
			found = real(doctype, *a, **kw)
			if doctype == "File" and kw.get("pluck") == "name":
				# Sent between the cleanup's search and its delete.
				frappe.db.set_value(
					"File", pdf, {"attached_to_doctype": "Vecto AI Message", "attached_to_name": "m1"}
				)
			return found

		frappe.set_user("Administrator")
		with patch("vecto.services.chat_files.frappe.get_all", side_effect=then_sent):
			chat_files.remove_unsent()
		self.assertTrue(frappe.db.exists("File", pdf))

	def test_the_send_tool_takes_files(self):
		pdf = self.upload()
		frappe.set_user(self.dispatcher)
		result = registry.call_tool(
			"vecto_chat_send", {"text": "Read it", "files": json.dumps([pdf]), "dry_run": True}
		)
		self.assertTrue(result["ok"], result["errors"])
		result = registry.call_tool(
			"vecto_chat_send", {"text": "Read it", "files": json.dumps(["nope"]), "dry_run": True}
		)
		self.assertEqual(result["errors"][0]["code"], "FILE_NOT_FOUND")
		self.assertEqual(set(result["errors"][0]), {"code", "message", "hint", "field"})
