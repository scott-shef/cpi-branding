"""No bench or installed Frappe required: python3 -B -m unittest discover -s tests -v."""

import ast
import copy
import datetime
import importlib.util
import os
import subprocess
import sys
import types
import unittest
from pathlib import Path
from typing import Literal
from unittest.mock import Mock, patch
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
STANDARD_FIELD_TYPES = {
	"name": "Link", "owner": "Link", "creation": "Datetime", "modified": "Datetime",
	"modified_by": "Link", "docstatus": "Int", "idx": "Int",
}
FIELD_TYPES = {
	"posting_time": "Time", "posting_date": "Date", "custom_checked_at": "Datetime",
	"from_date": "Date", "to_date": "Date", "service_stop_date": "Date",
	"qty": "Float", "rate": "Currency", "grand_total": "Currency", "is_paid": "Check",
	"items": "Table", "custom_bill_rows": "Table MultiSelect",
}


def portable_cast(fieldtype, value, show_warning=False):
	"""Small offline double; the reference tests also run Frappe's real caster."""
	if fieldtype in ("Float", "Currency", "Percent"):
		return float(str(value or 0).replace(",", ""))
	if fieldtype in ("Int", "Check"):
		return int(value or 0)
	if fieldtype == "Date" and not value:
		return datetime.date.today()
	if fieldtype == "Datetime" and value is None:
		return datetime.datetime.now()
	if fieldtype == "Datetime" and value == "":
		return None
	if fieldtype == "Time" and isinstance(value, datetime.time):
		return datetime.timedelta(
			hours=value.hour, minutes=value.minute, seconds=value.second, microseconds=value.microsecond,
		)
	if fieldtype == "Time" and isinstance(value, str):
		parsed = parse_time(value)
		return datetime.timedelta(
			hours=parsed.hour, minutes=parsed.minute, seconds=parsed.second, microseconds=parsed.microsecond,
		)
	if fieldtype == "Date" and isinstance(value, str):
		return datetime.date.fromisoformat(value)
	if fieldtype == "Datetime" and isinstance(value, str):
		return datetime.datetime.fromisoformat(value)
	if fieldtype in ("Data", "Link", "Select", "Text"):
		return "" if value is None else str(value)
	return value


def parse_time(value):
	# The portable suite has no dateutil dependency. This parser also supplies
	# only the external parser boundary for the pinned to_timedelta function.
	return datetime.datetime.strptime(value, "%H:%M:%S.%f" if "." in value else "%H:%M:%S")


class Row(dict):
	__getattr__ = dict.get
	__setattr__ = dict.__setitem__


class Document:
	def __init__(self, values, before=None):
		self.values = copy.deepcopy(values)
		self.before = before
		self.flags = Row()
		self.meta = Row(
			queue_in_background=False,
			get_field=lambda field: (
				None if field in STANDARD_FIELD_TYPES or field in ("doctype", "parent", "parenttype", "parentfield")
				else Row(fieldname=field, fieldtype=FIELD_TYPES.get(field, "Data"))
			),
		)
		self._action = "submit"

	def __getattr__(self, name):
		return self.values.get(name)

	def get(self, field, default=None):
		value = self.values.get(field, default)
		if FIELD_TYPES.get(field) in ("Table", "Table MultiSelect") and isinstance(value, list):
			return [Document(row) if isinstance(row, dict) else row for row in value]
		return value

	def get_value(self, field):
		return portable_cast(self.meta.get_field(field).fieldtype, self.get(field))

	def set(self, field, value):
		self.values[field] = value

	def is_new(self):
		return bool(self.get("__islocal"))

	def get_doc_before_save(self):
		return self.before

	def as_dict(self, **kwargs):
		result = {}
		for field, value in self.values.items():
			if field.startswith("__"):
				continue
			if FIELD_TYPES.get(field) in ("Table", "Table MultiSelect"):
				value = [row.as_dict(**kwargs) for row in self.get(field) or []]
			elif FIELD_TYPES.get(field) in ("Float", "Currency", "Check"):
				value = portable_cast(FIELD_TYPES[field], value)
			if kwargs.get("convert_dates_to_str") and isinstance(
				value, (datetime.date, datetime.time, datetime.timedelta),
			):
				value = str(value)
			result[field] = copy.deepcopy(value)
		return result

	def check_permission(self, permission):
		pass


def load_module(name, path):
	spec = importlib.util.spec_from_file_location(name, path)
	module = importlib.util.module_from_spec(spec)
	spec.loader.exec_module(module)
	return module


class ApprovalCheckTests(unittest.TestCase):
	def setUp(self):
		self.user = "agent.admin@cpi-staging.test"
		self.roles = ["System Manager", "Accounts User"]
		self.transition = Row(
			state="Pending Approval", next_state="Approved", allowed="System Manager",
			action="Approve", allow_self_approval=0, condition=None, transition_tasks=None,
		)
		self.workflow = Row(
			workflow_state_field="workflow_state",
			states=[
				Row(state="Draft", doc_status="0"),
				Row(state="Pending Approval", doc_status="0"),
				Row(state="Approved", doc_status="1", update_field=None),
				Row(state="Cancelled", doc_status="2"),
			],
			transitions=[self.transition],
		)
		self.before = Document(dict(
			doctype="Purchase Invoice", name="ZZ Approval PI", docstatus=0,
			workflow_state="Pending Approval", owner="agent.keri@cpi-staging.test",
			custom_bill_status="", cost_center="Original", project=None,
			items=[dict(name="item-1", qty=1, rate=5, idx=1)],
		))
		self.doc = Document(self.before.values, self.before)
		self.doc.set("docstatus", 1)
		self.doc.set("workflow_state", "Approved")
		self.frappe = types.ModuleType("frappe")
		self.frappe._ = lambda text: text
		self.frappe.PermissionError = PermissionError
		self.frappe.DoesNotExistError = type("DoesNotExistError", (Exception,), {})
		self.frappe.ValidationError = type("ValidationError", (Exception,), {})
		self.frappe.session = Row(user=self.user)
		self.frappe.get_roles = Mock(side_effect=lambda: self.roles)
		self.frappe.get_cached_doc = Mock(return_value=self.workflow)
		self.frappe.get_doc = Mock(return_value=self.before)
		self.frappe.throw = Mock(side_effect=lambda message, exc=ValueError: self._throw(message, exc))
		self.frappe.flags = Row()
		self.frappe.local = Row(form_dict=Row())
		self.wf_module = types.ModuleType("frappe.model.workflow")
		self.wf_module.get_workflow_name = Mock(return_value="CPI test workflow")
		self.wf_module.get_transitions = Mock(return_value=[self.transition])
		self.wf_module.has_approval_access = Mock(return_value=True)
		utils = types.ModuleType("frappe.utils")
		utils.cint = lambda value: int(value or 0)
		utils.cast_fieldtype = portable_cast
		model = types.ModuleType("frappe.model")
		model.std_fields = [dict(fieldname=name, fieldtype=kind) for name, kind in STANDARD_FIELD_TYPES.items()]
		modules = {
			"frappe": self.frappe,
			"frappe.model": model,
			"frappe.model.workflow": self.wf_module,
			"frappe.utils": utils,
		}
		self.addCleanup(patch.stopall)
		patch.dict(sys.modules, modules).start()
		self.check = load_module("approval_check_under_test", ROOT / "cpi_branding/approval_check.py")

	@staticmethod
	def _throw(message, exc):
		raise exc(message)

	def refuse(self):
		with self.assertRaisesRegex(PermissionError, "This needs approval. Use the Approve action."):
			self.check.require_workflow_approval(self.doc)

	def service(self, role="CPI BILL Transfer"):
		self.roles = [role]
		self.before.set("docstatus", 1)
		self.before.set("workflow_state", "Approved")
		self.doc = Document(self.before.values, self.before)
		self.doc._action = "update_after_submit"

	def service_refuse(self):
		with self.assertRaisesRegex(PermissionError, "only change BILL fields"):
			self.check.restrict_service_bill_update(self.doc)

	def test_approver_changed_state_passes_for_po_and_pi(self):
		for doctype in self.check.APPROVAL_DOCTYPES:
			with self.subTest(doctype=doctype):
				self.doc.set("doctype", doctype)
				self.before.set("doctype", doctype)
				self.check.require_workflow_approval(self.doc)
				self.wf_module.get_transitions.assert_called_with(self.before, self.workflow)
				self.wf_module.has_approval_access.assert_called_with(self.user, self.before, self.transition)

	def test_direct_put_docstatus_only_refused_from_draft_and_pending(self):
		self.roles = ["Purchase User"]
		for doctype in self.check.APPROVAL_DOCTYPES:
			for state in ("Draft", "Pending Approval"):
				with self.subTest(doctype=doctype, state=state):
					self.doc.set("doctype", doctype)
					self.before.set("workflow_state", state)
					self.doc.set("workflow_state", state)
					self.refuse()

	def test_client_submit_refused(self):
		self.frappe.local.form_dict.cmd = "frappe.client.submit"
		self.doc.set("workflow_state", "Pending Approval")
		self.refuse()

	def test_forged_route_flags_and_fields_do_not_authorize(self):
		self.frappe.local.form_dict.cmd = "frappe.model.workflow.apply_workflow"
		self.frappe.flags.workflow_approved = True
		self.doc.flags.workflow_approved = True
		self.doc.set("approval_granted", True)
		self.doc.set("workflow_state", "Pending Approval")
		self.refuse()

	def test_forged_approved_state_without_permitted_transition_refused(self):
		self.wf_module.get_transitions.return_value = []
		self.refuse()

	def test_transition_to_other_state_does_not_authorize(self):
		self.wf_module.get_transitions.return_value = [Row(next_state="Rejected")]
		self.refuse()

	def test_non_submitted_target_state_refused(self):
		for state in ("Draft", "Cancelled", "Missing", None):
			with self.subTest(state=state):
				self.doc.set("workflow_state", state)
				self.refuse()

	def test_prelabelled_approved_draft_cannot_submit(self):
		self.before.set("workflow_state", "Approved")
		self.refuse()

	def test_missing_stored_workflow_state_refused_with_approval_message(self):
		self.before.set("workflow_state", None)
		self.refuse()

	def test_insert_as_submitted_refused_even_with_a_supplied_existing_name(self):
		self.doc.set("__islocal", 1)
		self.refuse()
		self.frappe.get_doc.assert_not_called()

	def test_missing_stored_document_refused(self):
		self.doc.before = None
		self.frappe.get_doc.side_effect = self.frappe.DoesNotExistError
		self.refuse()

	def test_missing_before_save_falls_back_to_locked_database_read(self):
		self.doc.before = None
		self.check.require_workflow_approval(self.doc)
		self.frappe.get_doc.assert_called_once_with("Purchase Invoice", "ZZ Approval PI", for_update=True)

	def test_database_fallback_unchanged_state_refused(self):
		self.doc.before = None
		self.doc.set("workflow_state", "Pending Approval")
		self.refuse()

	def test_unnamed_insert_as_submitted_refused(self):
		self.doc.before = None
		self.doc.set("name", None)
		self.refuse()

	def test_ignore_validate_does_not_disable_before_validate_guard(self):
		self.doc.flags.ignore_validate = True
		self.doc.set("workflow_state", "Pending Approval")
		with self.assertRaises(PermissionError):
			self.check.require_workflow_approval(self.doc, "before_validate")

	def test_self_approval_denied_by_core_helper_refused(self):
		self.before.set("owner", self.user)
		self.wf_module.has_approval_access.return_value = False
		self.refuse()

	def test_self_approval_allowed_by_core_helper_passes(self):
		self.before.set("owner", self.user)
		self.transition.allow_self_approval = 1
		self.check.require_workflow_approval(self.doc)

	def test_any_eligible_matching_transition_can_authorize(self):
		second = Row(self.transition, allow_self_approval=1)
		self.wf_module.get_transitions.return_value = [self.transition, second]
		self.wf_module.has_approval_access.side_effect = [False, True]
		self.check.require_workflow_approval(self.doc)

	def test_administrator_has_no_blanket_direct_submit_exemption(self):
		self.frappe.session.user = "Administrator"
		self.doc.set("workflow_state", "Pending Approval")
		self.refuse()

	def test_custom_workflow_state_field_and_integer_doc_status(self):
		self.workflow.workflow_state_field = "custom_approval_state"
		self.before.set("custom_approval_state", "Pending Approval")
		self.doc.set("custom_approval_state", "Approved")
		self.workflow.states[2].doc_status = 1
		self.check.require_workflow_approval(self.doc)

	def test_draft_edits_and_cancel_do_not_run_approval_check(self):
		for status in (0, 2):
			self.doc.set("docstatus", status)
			self.check.require_workflow_approval(self.doc)
		self.wf_module.get_workflow_name.assert_not_called()

	def test_submitted_updates_do_not_run_approval_transition_check(self):
		self.before.set("docstatus", 1)
		self.doc.set("workflow_state", "Pending Approval")
		self.check.require_workflow_approval(self.doc)
		self.wf_module.get_transitions.assert_not_called()

	def test_inactive_or_absent_workflow_leaves_submit_unchanged(self):
		self.wf_module.get_workflow_name.return_value = ""
		self.doc.set("workflow_state", "Pending Approval")
		self.check.require_workflow_approval(self.doc)
		self.frappe.get_cached_doc.assert_not_called()

	def test_other_doctypes_untouched_even_if_workflow_exists(self):
		for doctype in ("Payment Entry", "Stock Entry", "ZZ Controlled Document"):
			self.doc.set("doctype", doctype)
			self.check.require_workflow_approval(self.doc)
		self.wf_module.get_workflow_name.assert_not_called()

	def test_po_hold_close_update_after_submit_is_not_submission(self):
		self.doc.set("doctype", "Purchase Order")
		self.before.set("docstatus", 1)
		self.doc._action = "update_after_submit"
		for status in ("On Hold", "Closed"):
			self.doc.set("status", status)
			self.check.require_workflow_approval(self.doc)
			self.check.restrict_service_bill_update(self.doc)
		self.wf_module.get_transitions.assert_not_called()

	def test_both_services_can_update_bill_fields_and_bookkeeping(self):
		for role in self.check.SERVICE_ROLES:
			with self.subTest(role=role):
				self.service(role)
				self.doc.set("custom_bill_status", "Synced")
				self.doc.set("custom_bill_new_field", "future field")
				self.doc.set("modified", "2026-11-29 19:00:00")
				self.doc.set("modified_by", "svc.bill@cpi-staging.test")
				self.check.restrict_service_bill_update(self.doc)

	def test_service_cannot_change_non_bill_fields(self):
		for role in self.check.SERVICE_ROLES:
			for field, value in dict(
				cost_center="Other", project="Other", workflow_state="Cancelled",
				owner="svc.bill@cpi-staging.test", creation="2026-11-29", docstatus=2,
				status="Paid", custom_billing_status="near miss", title="Other",
			).items():
				with self.subTest(role=role, field=field):
					self.service(role)
					self.doc.set(field, value)
					self.service_refuse()

	def test_service_cannot_clear_a_protected_value(self):
		self.service()
		self.doc.set("cost_center", None)
		self.service_refuse()

	def test_service_bill_change_does_not_hide_protected_change(self):
		self.service()
		self.doc.set("custom_bill_status", "Synced")
		self.doc.set("project", "Other")
		self.service_refuse()

	def test_service_child_change_addition_deletion_or_reorder_refused(self):
		for items in (
			[dict(name="item-1", qty=2, rate=5, idx=1)],
			[],
			[dict(name="item-1", qty=1, rate=5, idx=1), dict(name="new")],
			[dict(name="item-1", qty=1, rate=5, idx=2)],
		):
			with self.subTest(items=items):
				self.service()
				self.doc.set("items", items)
				self.service_refuse()

	def test_service_child_bookkeeping_is_allowed(self):
		self.service()
		self.doc.values["items"][0]["modified"] = "2026-11-29 19:00:00"
		self.doc.values["items"][0]["modified_by"] = "svc.bill@cpi-staging.test"
		self.check.restrict_service_bill_update(self.doc)

	def check_typed_service_value(self, field, stored, incoming, changed):
		for role in self.check.SERVICE_ROLES:
			for child in (False, True):
				with self.subTest(role=role, child=child, field=field, incoming=incoming):
					self.service(role)
					old = self.before.values["items"][0] if child else self.before.values
					new = self.doc.values["items"][0] if child else self.doc.values
					old[field] = stored
					new[field] = incoming
					self.doc.set("custom_bill_status", "Synced")
					self.check.restrict_service_bill_update(self.doc)
					new[field] = changed
					self.service_refuse()

	def test_service_time_json_seconds_under_ten_and_trailing_zeroes(self):
		for seconds, micros in [(second, 123456) for second in range(10)] + [(33, 120000)]:
			with self.subTest(seconds=seconds, microseconds=micros):
				stored = datetime.timedelta(hours=10, minutes=5, seconds=seconds, microseconds=micros)
				incoming = f"10:05:{seconds}.{str(micros).rstrip('0')}"
				self.check_typed_service_value("posting_time", stored, incoming, "10:06:00")

	def test_service_postgres_time_matches_json(self):
		self.check_typed_service_value(
			"posting_time", datetime.time(10, 5, 3, 123456), "10:05:3.123456", "10:05:4.123456",
		)

	def test_service_date_text_matches_date_but_changed_date_is_refused(self):
		self.check_typed_service_value(
			"posting_date", datetime.date(2026, 11, 29), "2026-11-29", "2026-11-30",
		)

	def test_service_datetime_text_matches_datetime_but_changed_value_is_refused(self):
		self.check_typed_service_value(
			"custom_checked_at", datetime.datetime(2026, 11, 29, 10, 5, 3, 120000),
			"2026-11-29T10:05:03.12", "2026-11-29 10:05:04.12",
		)

	def test_service_float_and_currency_precision_text_matches_number(self):
		for field in ("qty", "rate", "grand_total"):
			self.check_typed_service_value(field, 1234.5, "1234.500000", "1234.500001")
		self.check_typed_service_value("qty", 0.123456789012345, "0.123456789012345000", "0.123456789012346")

	def test_service_check_zero_one_text_and_bool(self):
		for stored, incoming, changed in ((0, False, True), (1, True, False), (0, "0", "1"), (1, "1", "0")):
			self.check_typed_service_value("is_paid", stored, incoming, changed)

	def test_service_standard_creation_field_uses_datetime_cast(self):
		self.check_typed_service_value(
			"creation", datetime.datetime(2026, 11, 29, 10, 5, 3, 120000),
			"2026-11-29T10:05:03.12", "2026-11-29 10:05:04.12",
		)

	def test_service_standard_integer_fields_use_cast(self):
		for field in ("docstatus", "idx"):
			self.check_typed_service_value(field, 1, "1", "2")

	def test_service_empty_date_datetime_time_values_compare_equal(self):
		for field in ("posting_date", "custom_checked_at", "posting_time", "creation"):
			for stored in (None, ""):
				for incoming in (None, ""):
					for role in self.check.SERVICE_ROLES:
						for child in (False, True):
							with self.subTest(field=field, stored=stored, incoming=incoming, role=role, child=child):
								self.service(role)
								old = self.before.values["items"][0] if child else self.before.values
								new = self.doc.values["items"][0] if child else self.doc.values
								old[field], new[field] = stored, incoming
								self.doc.set("custom_bill_status", "Synced")
								self.check.restrict_service_bill_update(self.doc)
								old_doc = self.before.get("items")[0] if child else self.before
								new_doc = self.doc.get("items")[0] if child else self.doc
								self.assertIsNone(self.check._field_value(old_doc, field))
								self.assertIsNone(self.check._field_value(new_doc, field))

	def check_empty_allow_on_submit_dates(self, today):
		# These are Date fields with allow_on_submit=1 at ERPNext v16.26.2.
		for field, child in (("from_date", False), ("to_date", False), ("service_stop_date", True)):
			for stored in (None, ""):
				for incoming in (today, today.isoformat(), today + datetime.timedelta(days=1)):
					for role in self.check.SERVICE_ROLES:
						with self.subTest(field=field, stored=stored, incoming=incoming, role=role):
							self.service(role)
							old = self.before.values["items"][0] if child else self.before.values
							new = self.doc.values["items"][0] if child else self.doc.values
							old[field], new[field] = stored, incoming
							self.doc.set("custom_bill_status", "Synced")
							self.service_refuse()

	def test_service_cannot_fill_empty_allow_on_submit_dates(self):
		self.check_empty_allow_on_submit_dates(datetime.date.today())

	def test_service_empty_date_datetime_time_changes_use_normal_refusal(self):
		for field, filled in (
			("posting_date", "2026-11-30"),
			("custom_checked_at", "2026-11-30 10:05:03"),
			("posting_time", "10:05:03"),
			("creation", "2026-11-30 10:05:03"),
		):
			for empty in (None, ""):
				for stored, incoming in ((empty, filled), (filled, empty)):
					for role in self.check.SERVICE_ROLES:
						for child in (False, True):
							with self.subTest(field=field, stored=stored, incoming=incoming, role=role, child=child):
								self.service(role)
								old = self.before.values["items"][0] if child else self.before.values
								new = self.doc.values["items"][0] if child else self.doc.values
								old[field], new[field] = stored, incoming
								self.doc.set("custom_bill_status", "Synced")
								self.service_refuse()

	def two_service_children(self):
		self.before.values["items"] = [
			dict(name="item-1", qty=1, rate=5, idx=1),
			dict(name="item-2", qty=2, rate=6, idx=2),
		]
		self.service()

	def test_service_child_rows_reordered_with_original_indices_refused(self):
		self.two_service_children()
		self.doc.values["items"].reverse()
		self.service_refuse()

	def test_service_child_rows_reordered_and_reindexed_refused(self):
		self.two_service_children()
		self.doc.values["items"].reverse()
		for index, row in enumerate(self.doc.values["items"], 1):
			row["idx"] = index
		self.service_refuse()

	def test_service_child_row_added_refused(self):
		self.two_service_children()
		self.doc.values["items"].append(dict(name="item-3", qty=1, rate=5, idx=3))
		self.service_refuse()

	def test_service_child_row_removed_refused(self):
		self.two_service_children()
		self.doc.values["items"].pop()
		self.service_refuse()

	def test_service_child_row_replaced_with_same_content_refused(self):
		self.two_service_children()
		self.doc.values["items"][0]["name"] = "replacement"
		self.service_refuse()

	def test_service_child_duplicate_or_missing_name_refused(self):
		for name in (None, "", "item-2"):
			with self.subTest(name=name):
				self.two_service_children()
				self.doc.values["items"][0]["name"] = name
				self.service_refuse()

	def test_service_child_bill_prefix_does_not_allow_child_edit(self):
		self.service()
		self.doc.values["items"][0]["custom_bill_status"] = "Synced"
		self.service_refuse()

	def test_service_bill_prefix_does_not_allow_child_table_edit(self):
		self.before.set("custom_bill_rows", [dict(name="bill-row-1", qty=1, idx=1)])
		self.service()
		self.doc.values["custom_bill_rows"][0]["qty"] = 2
		self.service_refuse()

	def test_service_child_protected_bookkeeping_is_not_ignored(self):
		for field in ("creation", "owner", "parent", "parenttype", "parentfield", "doctype"):
			with self.subTest(field=field):
				self.service()
				self.before.values["items"][0][field] = "2026-11-29" if field == "creation" else "Original"
				self.doc.values["items"][0][field] = "2026-11-30" if field == "creation" else "Other"
				self.service_refuse()

	def test_service_update_with_missing_snapshot_falls_back_to_db(self):
		self.service()
		self.doc.before = None
		self.doc.set("custom_bill_status", "Synced")
		self.check.restrict_service_bill_update(self.doc)
		self.frappe.get_doc.assert_called_once()

	def test_service_update_without_stored_document_refused(self):
		self.service()
		self.doc.before = None
		self.frappe.get_doc.side_effect = self.frappe.DoesNotExistError
		self.service_refuse()

	def test_staff_without_service_roles_is_unchanged(self):
		self.doc.set("cost_center", "Other")
		self.check.restrict_service_bill_update(self.doc)
		self.wf_module.get_workflow_name.assert_not_called()

	def test_service_plus_actual_approver_role_is_exempt(self):
		self.service()
		self.roles.append("System Manager")
		self.doc.set("cost_center", "Other")
		self.check.restrict_service_bill_update(self.doc)

	def test_service_approver_role_follows_workflow_configuration(self):
		self.service()
		self.transition.allowed = "CPI Purchasing Approver"
		self.roles.append("CPI Purchasing Approver")
		self.doc.set("project", "Other")
		self.check.restrict_service_bill_update(self.doc)

	def test_cancel_only_role_is_not_an_approver_role(self):
		self.service()
		self.roles.append("Cancel Manager")
		self.workflow.transitions.append(Row(state="Approved", next_state="Cancelled", allowed="Cancel Manager"))
		self.doc.set("cost_center", "Other")
		self.service_refuse()

	def test_service_restriction_remains_without_active_workflow(self):
		self.service()
		self.wf_module.get_workflow_name.return_value = ""
		self.doc.set("cost_center", "Other")
		self.service_refuse()

	def test_hooks_cover_the_single_doctype_list_and_both_events(self):
		with patch.dict(sys.modules, {"cpi_branding.approval_check": self.check}):
			hooks = load_module("hooks_under_test", ROOT / "cpi_branding/hooks.py")
		self.assertEqual(set(hooks.doc_events), set(self.check.APPROVAL_DOCTYPES))
		for doctype in self.check.APPROVAL_DOCTYPES:
			for event in ("before_validate", "before_submit"):
				self.assertEqual(hooks.doc_events[doctype][event], "cpi_branding.approval_check.require_workflow_approval")
		self.assertEqual(hooks.doc_events["Purchase Invoice"]["before_update_after_submit"],
			"cpi_branding.approval_check.restrict_service_bill_update")
		self.assertNotIn("before_update_after_submit", hooks.doc_events["Purchase Order"])
		self.assertEqual(hooks.app_include_css, "/assets/cpi_branding/css/cpi_theme.css")
		self.assertEqual(hooks.web_include_css, "/assets/cpi_branding/css/cpi_theme.css")


def tagged_functions(repo, tag, path, names, namespace):
	"""Execute only selected functions from the local, pinned source; no bench imports."""
	source = subprocess.run(
		["git", "-C", repo, "show", f"{tag}:{path}"], check=True, capture_output=True, text=True,
	).stdout
	tree = ast.parse(source)
	functions = [
		node for node in tree.body
		if isinstance(node, ast.FunctionDef) and node.name in names
		and not any(
			(isinstance(decorator, ast.Name) and decorator.id == "overload")
			or (isinstance(decorator, ast.Attribute) and decorator.attr == "overload")
			for decorator in node.decorator_list
		)
	]
	if len(functions) != len(names):
		raise AssertionError(f"Missing reference functions in {path}: {names}")
	for node in functions:
		node.decorator_list = []
	exec(compile(ast.Module(body=functions, type_ignores=[]), f"{tag}:{path}", "exec"), namespace)
	return namespace


class DocStatus(int):
	def __new__(cls, value):
		return super().__new__(cls, int(value))

	def is_draft(self):
		return self == 0

	def is_submitted(self):
		return self == 1

	def is_cancelled(self):
		return self == 2


@unittest.skipUnless(os.environ.get("FRAPPE_REFERENCE_REPO"), "Set FRAPPE_REFERENCE_REPO for pinned-source checks")
class FrappeReferenceTests(unittest.TestCase):
	"""Check Frappe's real transition and self-approval helpers.

	Execute its actual apply_workflow and run_before_save_methods functions
	with a small in-memory document. These remain offline compatibility checks.
	"""

	refuse = ApprovalCheckTests.refuse
	service = ApprovalCheckTests.service
	service_refuse = ApprovalCheckTests.service_refuse
	check_typed_service_value = ApprovalCheckTests.check_typed_service_value
	check_empty_allow_on_submit_dates = ApprovalCheckTests.check_empty_allow_on_submit_dates
	_throw = staticmethod(ApprovalCheckTests._throw)

	def setUp(self):
		ApprovalCheckTests.setUp(self)
		repo = os.environ["FRAPPE_REFERENCE_REPO"]
		namespace = dict(
			frappe=self.frappe, _=self.frappe._, Document=Document, Workflow=Row, DocStatus=DocStatus,
			WorkflowTransitionError=self.frappe.ValidationError,
			WorkflowStateError=self.frappe.ValidationError,
			get_workflow_safe_globals=lambda: {},
		)
		self.frappe.safe_eval = Mock(return_value=False)
		self.reference = tagged_functions(repo, "v16.26.3", "frappe/model/workflow.py", {
			"get_transitions", "has_approval_access", "apply_workflow",
			"is_transition_condition_satisfied",
		}, namespace)
		self.reference["get_workflow"] = lambda doctype: self.workflow
		for name in ("get_transitions", "has_approval_access"):
			mock = getattr(self.wf_module, name)
			mock.side_effect = self.reference[name]
		self.transition.as_dict = lambda: self.transition
		self.reference_lifecycle = {}
		# This is a class method, so extract it separately.
		source = subprocess.run(["git", "-C", repo, "show", "v16.26.3:frappe/model/document.py"],
			check=True, capture_output=True, text=True).stdout
		tree = ast.parse(source)
		method = next(node for cls in tree.body if isinstance(cls, ast.ClassDef) and cls.name == "Document"
			for node in cls.body if isinstance(node, ast.FunctionDef) and node.name == "run_before_save_methods")
		exec(compile(ast.Module(body=[method], type_ignores=[]), "v16.26.3:document.py", "exec"), self.reference_lifecycle)
		document_module = types.ModuleType("frappe.model.document")
		document_module.Document = Document
		patch.dict(sys.modules, {"frappe.model.document": document_module}).start()

	def use_reference_field_casts(self):
		"""Run pinned get_value/cast plus the real type conversion functions.

		Only dateutil's Time parser boundary uses a standard-library double;
		these remain offline function checks, not full-document persistence.
		"""
		repo = os.environ["FRAPPE_REFERENCE_REPO"]
		self.frappe.as_unicode = lambda value, encoding="utf-8": "" if value is None else str(value)
		self.frappe.get_system_settings = Mock(return_value="America/New_York")
		namespace = dict(
			frappe=self.frappe, datetime=datetime, Literal=Literal,
			ZoneInfo=ZoneInfo,
			NumericType=int | float, DateTimeLikeObject=str | datetime.date | datetime.datetime,
			parser=Row(parse=parse_time),
		)
		tagged_functions(repo, "v16.26.3", "frappe/utils/data.py", {
			"cast_fieldtype", "to_timedelta", "getdate", "get_datetime", "is_invalid_date_string",
			"flt", "cint", "cstr", "format_timedelta",
			"now_datetime", "get_system_timezone",
		}, namespace)
		# Bind the actual standard field definitions, rather than accepting the
		# portable double's idea of creation, idx or docstatus types.
		source = subprocess.run(["git", "-C", repo, "show", "v16.26.3:frappe/model/__init__.py"],
			check=True, capture_output=True, text=True).stdout
		standard_fields = next(node.value for node in ast.parse(source).body
			if isinstance(node, ast.Assign) and any(isinstance(target, ast.Name) and target.id == "std_fields"
				for target in node.targets))
		self.check.STANDARD_FIELD_TYPES = {
			field["fieldname"]: field["fieldtype"] for field in ast.literal_eval(standard_fields)
		}
		source = subprocess.run(["git", "-C", repo, "show", "v16.26.3:frappe/model/base_document.py"],
			check=True, capture_output=True, text=True).stdout
		methods = [node for cls in ast.parse(source).body if isinstance(cls, ast.ClassDef) and cls.name == "BaseDocument"
			for node in cls.body if isinstance(node, ast.FunctionDef) and node.name in {"get_value", "cast"}]
		self.assertEqual(len(methods), 2)
		exec(compile(ast.Module(body=methods, type_ignores=[]), "v16.26.3:base_document.py", "exec"), namespace)
		patch.object(Document, "get_value", namespace["get_value"]).start()
		patch.object(Document, "cast", namespace["cast"], create=True).start()
		self.check.cast_fieldtype = namespace["cast_fieldtype"]
		return namespace

	def test_real_time_cast_accepts_json_roundtrip_and_refuses_changed_time(self):
		reference = self.use_reference_field_casts()
		for second in range(10):
			for micros in (0, 120000, 123456):
				stored = datetime.timedelta(hours=10, minutes=5, seconds=second, microseconds=micros)
				incoming = reference["format_timedelta"](stored)
				self.check_typed_service_value("posting_time", stored, incoming, "10:06:00")
		self.check_typed_service_value("posting_time", datetime.time(10, 5, 3, 120000), "10:05:3.12", "10:05:4.12")

	def test_real_date_datetime_numeric_and_check_casts(self):
		self.use_reference_field_casts()
		for method in (
			"test_service_date_text_matches_date_but_changed_date_is_refused",
			"test_service_datetime_text_matches_datetime_but_changed_value_is_refused",
			"test_service_float_and_currency_precision_text_matches_number",
			"test_service_check_zero_one_text_and_bool",
			"test_service_standard_creation_field_uses_datetime_cast",
			"test_service_standard_integer_fields_use_cast",
		):
			with self.subTest(method=method):
				getattr(ApprovalCheckTests, method)(self)

	def test_real_empty_date_datetime_time_values_compare_equal(self):
		reference = self.use_reference_field_casts()
		reference["parser"].parse = Mock(wraps=parse_time)
		ApprovalCheckTests.test_service_empty_date_datetime_time_values_compare_equal(self)
		reference["parser"].parse.assert_not_called()

	def test_real_empty_allow_on_submit_dates_cannot_be_filled(self):
		reference = self.use_reference_field_casts()
		self.check_empty_allow_on_submit_dates(reference["getdate"]())

	def test_real_empty_date_datetime_time_changes_use_normal_refusal(self):
		self.use_reference_field_casts()
		ApprovalCheckTests.test_service_empty_date_datetime_time_changes_use_normal_refusal(self)

	def test_real_apply_workflow_passes_both_hooks(self):
		for doctype in self.check.APPROVAL_DOCTYPES:
			with self.subTest(doctype=doctype):
				self.doc = Document(self.before.values, self.before)
				self.doc.set("doctype", doctype)
				self.doc.set("docstatus", DocStatus(0))
				self.doc.load_from_db = Mock()
				self.doc.add_comment = Mock()
				self.frappe.get_doc.return_value = self.doc
				self.frappe.parse_json = lambda doc: doc
				queue = types.ModuleType("frappe.core.doctype.submission_queue.submission_queue")
				queue.queue_submission = Mock()
				scheduler = types.ModuleType("frappe.utils.scheduler")
				scheduler.is_scheduler_inactive = lambda: True
				with patch.dict(sys.modules, {
					"frappe.core.doctype.submission_queue.submission_queue": queue,
					"frappe.utils.scheduler": scheduler,
				}):
					def submit():
						self.doc.set("docstatus", DocStatus(1))
						self.check.require_workflow_approval(self.doc, "before_validate")
						self.check.require_workflow_approval(self.doc, "before_submit")
					self.doc.submit = submit
					self.reference["apply_workflow"](self.doc, "Approve")
				self.assertEqual(self.doc.docstatus, 1)
				self.assertEqual(self.doc.workflow_state, "Approved")
				self.doc.add_comment.assert_called_once_with("Workflow", "Approved")

	def test_real_lifecycle_ignore_validate_still_refuses_submit(self):
		self.doc.flags.ignore_validate = True
		self.doc.set("workflow_state", "Pending Approval")
		self.doc.reset_seen = Mock()
		self.doc.set_title_field = Mock()
		events = []
		def run_method(event):
			events.append(event)
			if event in ("before_validate", "before_submit"):
				self.check.require_workflow_approval(self.doc, event)
		self.doc.run_method = run_method
		with self.assertRaises(PermissionError):
			self.reference_lifecycle["run_before_save_methods"](self.doc)
		self.assertEqual(events, ["before_validate"])

	def test_real_role_filter_refuses_service_forged_approved_state(self):
		for role in self.check.SERVICE_ROLES:
			self.roles = [role]
			self.refuse()

	def test_real_self_approval_and_administrator_semantics(self):
		self.before.set("owner", self.user)
		self.refuse()
		self.transition.allow_self_approval = 1
		self.check.require_workflow_approval(self.doc)
		self.transition.allow_self_approval = 0
		self.frappe.session.user = "Administrator"
		self.before.set("owner", "Administrator")
		self.check.require_workflow_approval(self.doc)

	def test_real_condition_filter_refuses_disallowed_transition(self):
		self.transition.condition = "doc.grand_total > 1000"
		self.refuse()
		self.frappe.safe_eval.assert_called_once_with(
			self.transition.condition, {}, dict(doc=self.before.as_dict()))

	def test_real_condition_filter_allows_satisfied_transition(self):
		self.transition.condition = "doc.grand_total > 1000"
		self.frappe.safe_eval.return_value = True
		self.check.require_workflow_approval(self.doc)

	def test_real_lifecycle_approver_runs_both_hooks(self):
		self.doc.reset_seen = Mock()
		self.doc.set_title_field = Mock()
		events = []
		def run_method(event):
			events.append(event)
			if event in ("before_validate", "before_submit"):
				self.check.require_workflow_approval(self.doc, event)
		self.doc.run_method = run_method
		self.reference_lifecycle["run_before_save_methods"](self.doc)
		self.assertEqual(events, ["before_validate", "validate", "before_submit"])

	def test_real_get_transitions_uses_stored_state(self):
		self.before.set("workflow_state", "Draft")
		self.refuse()

	@unittest.skipUnless(os.environ.get("ERPNEXT_REFERENCE_REPO"), "Set ERPNEXT_REFERENCE_REPO for PO checks")
	def test_real_po_update_status_keeps_submit_permission_and_does_not_submit(self):
		po = Mock()
		self.frappe.get_lazy_doc = Mock(return_value=po)
		reference = tagged_functions(os.environ["ERPNEXT_REFERENCE_REPO"], "v16.26.2",
			"erpnext/buying/doctype/purchase_order/purchase_order.py", {"update_status"},
			dict(frappe=self.frappe))
		for status in ("On Hold", "Closed"):
			reference["update_status"](status, "ZZ Approval PO")
			self.frappe.get_lazy_doc.assert_called_with("Purchase Order", "ZZ Approval PO", check_permission="submit")
			po.update_status.assert_called_with(status)
		po.submit.assert_not_called()


if __name__ == "__main__":
	unittest.main()
