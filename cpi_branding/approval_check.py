"""Synchronous approval and service-field checks for the document save lifecycle.

These checks enforce workflow rules, not the HTTP route used to save a document.
Frappe still enforces its normal document permissions and allow-on-submit rules.
"""

import frappe
from frappe import _
from frappe.model import std_fields
from frappe.model.workflow import get_transitions, get_workflow_name, has_approval_access
from frappe.utils import cast_fieldtype, cint

# Extend this one list when controlled-document doctypes are ready.
APPROVAL_DOCTYPES = ("Purchase Order", "Purchase Invoice")
SERVICE_ROLES = frozenset({"CPI BILL Transfer", "CPI N8N Writer"})
BOOKKEEPING_FIELDS = frozenset({"modified", "modified_by"})
STANDARD_FIELD_TYPES = {field["fieldname"]: field["fieldtype"] for field in std_fields}
APPROVAL_MESSAGE = "This needs approval. Use the Approve action."
SERVICE_MESSAGE = "This service account can only change BILL fields on a submitted bill."


def _stored_document(doc):
	# An insert must never borrow the history of a supplied name.
	if doc.is_new():
		return None
	before = doc.get_doc_before_save()
	if before is not None:
		return before
	if not doc.name:
		return None
	try:
		return frappe.get_doc(doc.doctype, doc.name, for_update=True)
	except frappe.DoesNotExistError:
		return None


def _active_workflow(doctype):
	name = get_workflow_name(doctype)
	return frappe.get_cached_doc("Workflow", name) if name else None


def require_workflow_approval(doc, method=None):
	"""Check only draft-to-submitted writes, including insert-as-submitted.

	Run on before_validate as well as before_submit: ignore_validate skips the
	latter in Frappe v16.26.3. Do not use request commands or flags as approval.
	"""
	if doc.doctype not in APPROVAL_DOCTYPES or cint(doc.docstatus) != 1:
		return
	workflow = _active_workflow(doc.doctype)
	if workflow is None:
		return
	before = _stored_document(doc)
	if before is not None and cint(before.docstatus) != 0:
		return

	field = workflow.workflow_state_field
	stored_state = before.get(field) if before is not None else None
	next_state = doc.get(field)
	submitted_states = {row.state for row in workflow.states if cint(row.doc_status) == 1}
	if before is None or not stored_state or next_state == stored_state or next_state not in submitted_states:
		frappe.throw(_(APPROVAL_MESSAGE), frappe.PermissionError)

	# Core filters by the stored state, session roles, read permission and the
	# transition condition evaluated against the stored content. Its approval
	# helper supplies exactly its Administrator/self-approval exception.
	for transition in get_transitions(before, workflow):
		if transition.next_state == next_state and has_approval_access(
			frappe.session.user, before, transition
		):
			return
	frappe.throw(_(APPROVAL_MESSAGE), frappe.PermissionError)


def _has_approver_role(roles, workflow):
	if workflow is None:
		return False
	draft_states = {row.state for row in workflow.states if cint(row.doc_status) == 0}
	submitted_states = {row.state for row in workflow.states if cint(row.doc_status) == 1}
	return any(
		row.state in draft_states and row.next_state in submitted_states and row.allowed in roles
		for row in workflow.transitions
	)


def _field_value(doc, field):
	df = doc.meta.get_field(field)
	fieldtype = df.fieldtype if df else STANDARD_FIELD_TYPES.get(field)
	value = doc.get(field)
	# Match get_valid_dict's null handling before casts can turn an empty date
	# into today, an empty datetime into now, or an empty time into a parse error.
	if fieldtype in ("Date", "Datetime", "Time") and (value is None or value == ""):
		return None
	if df:
		return doc.get_value(field)
	# Standard fields are absent from meta.get_field. Cast them with core's
	# definitions too, including creation, docstatus and child idx.
	return cast_fieldtype(fieldtype, value, show_warning=False)


def _children_changed(before, incoming):
	old_rows = {row.name: row for row in before}
	new_rows = {row.name: row for row in incoming}
	# A persisted child must have a unique name. Do not let a duplicate hide a
	# changed row, or let a new unnamed row borrow another row's history.
	if not all(old_rows) or not all(new_rows) or len(old_rows) != len(before) or len(new_rows) != len(incoming):
		return True
	if old_rows.keys() != new_rows.keys():
		return True  # Added, removed or replaced rows.
	if list(old_rows) != list(new_rows):
		return True  # Reordered rows, even if the client kept their old idx.
	return any(_protected_fields_changed(old_rows[name], row) for name, row in new_rows.items())


def _protected_fields_changed(before, doc, allow_bill_fields=False):
	# Use serialized keys only to enumerate fields, never to compare their
	# text representations. get_value casts both sides with the field's meta.
	fields = before.as_dict(no_private_properties=True).keys() | doc.as_dict(no_private_properties=True).keys()
	for field in fields:
		if field in BOOKKEEPING_FIELDS:
			continue
		df = doc.meta.get_field(field) or before.meta.get_field(field)
		if df and df.fieldtype in ("Table", "Table MultiSelect"):
			if _children_changed(before.get(field) or [], doc.get(field) or []):
				return True
		elif allow_bill_fields and field.startswith("custom_bill_"):
			continue
		elif _field_value(before, field) != _field_value(doc, field):
			return True
	return False


def restrict_service_bill_update(doc, method=None):
	"""Limit service-only users to parent custom_bill_* fields after submit.

	An approver role means a role on an active draft-to-submitted transition.
	It is a role exemption, independent of this bill's owner or conditions.
	"""
	if doc.doctype != "Purchase Invoice":
		return
	roles = set(frappe.get_roles())
	if not roles.intersection(SERVICE_ROLES) or _has_approver_role(roles, _active_workflow(doc.doctype)):
		return
	before = _stored_document(doc)
	if before is None:
		frappe.throw(_(SERVICE_MESSAGE), frappe.PermissionError)

	if _protected_fields_changed(before, doc, allow_bill_fields=True):
		frappe.throw(_(SERVICE_MESSAGE), frappe.PermissionError)
