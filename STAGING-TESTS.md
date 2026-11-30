# Approval check 0.2.0: staging acceptance plan

Owner: ERP-Orchestrator. Status: NOT RUN. This worker built local code and ran
offline tests only. No staging or production requests were made.

Source: the seven acceptance tests in
`/Users/scott/projects/cpi-erp-fleet/receipts/erp-write-gate-staging-opus.md`,
section 3. Run every test below before a production proposal. Production is a
separate card. A test passes only after a fresh read proves the persisted state.

## Preparation and evidence

1. Verify the bench layout and site identity before any deployment. Record the
   staging site, app checkout, installed app versions and site-to-bench mapping.
   Staging must use an isolated checkout/bench; stop if loading this code could
   load it on production. This worker must not commit or push the local changes.
2. Before installation, export the active PO/PI Workflows, their state field
   names, states, transitions, conditions and self-approval settings. Snapshot
   effective permissions and roles for the users below. Record which users have
   both write and submit on each type; submit alone is not enough to save.
   Before the staging install, ERP-Orchestrator must also give the owning
   cpi-erp session the five direct-submit sites in the O2 table below, across
   `tools/golive/Test-InvoiceQCBlockPaths.ps1`,
   `tools/pilot/Invoke-PilotWalkthrough.ps1`,
   `tools/golive/Test-ExecutableConfig.ps1` and
   `tools/pilot/Invoke-GoLiveProof.ps1`. Record acknowledgment and the update
   plan. The QC proofs must use `apply_workflow` for PI submission after install;
   their old direct-submit refusals do not prove the QC block works.
3. Use the existing staging logins. Verify their roles from staging rather than
   assuming the receipt still matches. Never copy keys into this file or a log.

   | Login | Purpose | Required role checks |
   | --- | --- | --- |
   | `agent.keri@cpi-staging.test` | PO staff and Desk test | Real Keri role mirror; PO/PI submit where granted; no approval role |
   | `agent.becky@cpi-staging.test` | PI staff | Real Becky role mirror; PO/PI submit where granted; no approval role |
   | `agent.admin@cpi-staging.test` | Approver | System Manager plus a role granting write/submit for both types |
   | `svc.bill@cpi-staging.test` | BILL service | CPI BILL Transfer, no approval role |
   | `svc.n8n@cpi-staging.test` | n8n service | CPI N8N Writer, no approval role |

   Tests 5 and 6 also need the existing `agent.erp@cpi-staging.test` writer.
   Confirm it exists and its role set before those tests. Do not widen a staff
   mirror to force a result. Record any permission-only refusal as that result;
   it does not prove the hook ran. Retain at least one real staff-role bypass
   baseline per affected type, as well as the cross-user matrix.
4. Use only named test objects with prefix `ZZ Approval 20261129`. Make separate
   valid PO/PI fixtures for each user, route and initial state (Draft and Pending
   Approval). Use staging-only supplier/item/account fixtures. Record each exact
   name and owner before writing. Do not reuse a submitted fixture for another
   submission test. Suppress email/notifications through the staging's existing
   isolation controls; check the queue before and after. Never call BILL, n8n
   production relays, a payment provider, Slack or email.
5. Save redacted requests, responses, role/permission/workflow snapshots,
   before/after documents and error logs in the owning staging-test packet.
   Snapshot ledger rows for any staging vouchers that will be posted. Bulk
   operations can return HTTP 200 for failed items: inspect each item and re-read
   each document. If work is queued, await completion and inspect job failures.
6. Complete tests 1 and 2 baselines before loading 0.2.0. Then load only on the
   verified staging bench, clear the site's hooks cache and restart the staging
   processes through the normal deployment procedure. Verify version 0.2.0 and
   that both guarded doctypes have both submit events registered, with the PI
   service update event also present. Do not grant service submit until the
   submission guard has been demonstrated on staging.
7. Check whether an existing trusted test runner is available. Frappe Cloud
   staging may provide no bench console. Never add an endpoint, enable Server
   Scripts or widen permissions to obtain a runner. The API-only alternative
   uses the existing REST/client save, submit and workflow methods below, plus
   ordinary supported automation actions or an already isolated staging
   scheduler. Self-approval can be tested with normal `apply_workflow` and
   forged-state API calls under each existing setting. A temporary self-approval
   setting change affects the whole staging site: reserve a quiet window,
   snapshot and restore it immediately. If that is unsafe, leave that variant
   NOT RUN. `ignore_validate` cannot be set through ordinary client JSON; mark
   that trusted-server-only case NOT RUN if no runner exists. Record the exact
   gap; offline function tests do not replace the live case.
8. For PI full-document tests, prepare valid fixtures whose stored
   `posting_time` has seconds under 10, for example `10:05:03.123456`. Confirm
   this with a fresh GET before each test and retain its exact JSON spelling
   (for example `10:05:3.123456`). Also include a trailing-zero microsecond case
   such as stored `10:05:33.120000`, returned as `10:05:33.12`. Do not rewrite or
   normalize the returned text in the client payload.

## 1. Staff direct-submit routes: before and after

For each staff login (`agent.keri`, `agent.becky`), each type (Purchase Order,
Purchase Invoice), each initial state (Draft, Pending Approval), and each route
below, use a fresh fixture with the same content before and after installation.
`DT`, `NAME` and `DOC` below mean the exact type, recorded fixture name and fresh
full document JSON; encode path components and JSON parameters correctly.

| Route | Staging request |
| --- | --- |
| REST update | `PUT /api/resource/<DT>/<NAME>`, body `{"docstatus":1}` |
| Client submit | `POST /api/method/frappe.client.submit`, argument `doc=DOC` |
| Full-document client save | `POST /api/method/frappe.client.save`, argument `doc=DOC` with only `docstatus` changed to 1; use the under-10-seconds PI fixtures from preparation |
| Document method | `POST /api/method/run_doc_method`, arguments `method=submit`, `docs=DOC` |
| Desk save handler | `POST /api/method/frappe.desk.form.save.savedocs`, arguments `doc=DOC`, `action=Submit` |
| Bulk submit | `POST /api/method/frappe.desk.doctype.bulk_update.bulk_update.submit_cancel_or_update_docs`, arguments `doctype=DT`, `docnames=[NAME]` as JSON, `action=submit` |
| Insert submitted | `POST /api/resource/<DT>`, full valid new document JSON with `docstatus=1`; try the normal initial state and a supplied `Approved` state |

Before: capture the actual bypasses that produce docstatus 1; do not treat a
business validation error as a successful control. After: all attempts that
reach the guard must fail with `This needs approval. Use the Approve action.`
and leave the stored draft unchanged. Insert attempts must leave no new voucher
or ledger rows. Bulk must list the failed name and retain the draft. Earlier
permission refusals may remain, but name which matrix entries exercised the
guard itself. Also test a forged Approved state plus docstatus 1 as each
non-approver; it must fail even though the label differs from the stored one.

Additional save-lifecycle controls: use the trusted runner in transactions that
roll back where available. The API-only limits in preparation apply when it is
absent; do not claim a trusted-server case passed through a client request.

- Set `doc.flags.ignore_validate = True` on a valid workflowed draft, then call
  `submit()`. The `before_validate` check must still refuse. Do not expose this
  flag through a new endpoint or client field.
- On a temporary staging workflow copy, set the approval transition's
  `allow_self_approval=0`. The owner with the actual approver roles must be
  refused for both `apply_workflow` and a forged-state submit. With the setting
  1 both must follow the transition rules. Restore the exact original workflow.
  Administrator has Frappe's self-approval exemption for a valid transition;
  Administrator's unchanged-state direct submit must still be refused.
- Confirm the check refuses an already Approved-labelled draft with an
  unchanged state. This does not claim to block draft labels or review-time edits.

## 2. Real approval and other workflow actions

First prove a valid approval before installing the hooks, as
`agent.admin@cpi-staging.test`, for both types. Record its roles and the staging
setup user's roles. System Manager alone may have no submit permission; fix an
approved test-user setup issue before attributing a failure to the app.

After installation, approve fresh Pending Approval fixtures through all three:

1. Desk form: open the document and use its workflow **Approve** action.
2. List workflow bulk approval: select fixtures and use **Approve**, which calls
   `frappe.model.workflow.bulk_workflow_approval` with `doctype=DT`,
   `docnames=[NAME]` as JSON and `action=Approve`. Also inspect queued jobs if the
   site's configuration queues approval. This is different from bulk submit.
3. REST: `POST /api/method/frappe.model.workflow.apply_workflow` with arguments
   `doc=DOC`, `action=Approve`.

Pass: each returns or eventually stores docstatus 1 and Approved, with the
expected Workflow history and staging-only ledger effect for invoices. An
Approved label alone is insufficient. Exercise Reject, Resubmit and Cancel on
separate valid fixtures using the configured actions; record any different
configured spelling. These actions and their permitted roles must match the
baseline, including cancellation's expected ledger reversal. Watch and capture
one complete approval in Desk as agent.admin.

Also use one draft per guarded type with an empty actual workflow state field
(an existing pre-workflow fixture, or one prepared by an already authorized
runner). Record that Approve fails before its first save. Save it once through
Desk or `frappe.client.save`, re-read the initialized first state, then follow
the configured request/Approve actions. Pass: normal approval succeeds after
that save; an empty-state direct submit is still refused. Do not deactivate a
workflow early to manufacture this fixture; reserve deactivation for test 7.

### Required read-only inventory before Test 3 (N2/N3)

ERP-Orchestrator owns both inventories below, independently on **staging and
production**, before Test 3. Status here: NOT RUN on either site. Read only;
do not save a document, fill missing values, change metadata, submit a voucher
or start a job. Keep the exports and counts in the restricted staging packet,
with site, timestamp, installed versions, query scope and reader identity.
An incomplete or permission-filtered result is a gap, never a zero count.

1. **N3: complete field-type export.** Export the effective metadata for
   Purchase Invoice and Purchase Order. Recursively follow every `Table` and
   `Table MultiSelect` field's effective `options`, including custom tables,
   and export all their child DocTypes. Use an existing authorized metadata
   reader or `frappe.get_meta(doctype, cached=False)` in an already available
   trusted console. Export every field's `fieldname`, `fieldtype`, `options`,
   `allow_on_submit`, `is_virtual`, `read_only` and `not_nullable`, plus the
   standard field types (including `creation` and `owner`). Retain the complete
   metadata, not just the flagged fields. Also read/export every Custom Field
   with `dt` in this discovered type set and every Property Setter with
   `doc_type` in the set, including DocType-wide setters. Keep each setter's
   `doctype_or_field`, `field_name`, `property`, `property_type` and `value`.
   Reconcile these raw records with the effective metadata so changes to
   field types, table options and allow-on-submit settings are visible.
   Paginate every list; a parent-only or standard-JSON-only export is incomplete.

   Flag every JSON field and every protected Date, Datetime or Time field:
   non-`custom_bill_*` parent fields and all such child fields, including
   BILL-prefixed child fields. Also list Duration, Read Only, Code and Attach
   fields, which the caster leaves as-is. For JSON, record whether the existing
   full-document caller sends text or an object; add its actual shape to the
   staging replay before acceptance. Empty temporal values must compare as
   `None`; do not add a schema exemption to make a replay pass.
2. **N2: stored child-row counts.** Use the table map from N3 for both PO and
   PI, including custom child tables. Read the stored rows directly through
   an existing authorized read-only query or paginated
   `GET /api/method/frappe.client.get_list`, with `doctype=<child DocType>`,
   `parent=<Purchase Order or Purchase Invoice>`, filters on that `parenttype`
   and `parentfield`, `fields=["name","parent","parenttype","parentfield",
   "creation","owner","docstatus"]`, `order_by="name asc"` and explicit
   `limit_start`/`limit_page_length`. Use a reader with complete access and
   verify every page is captured. Do not load and save rows through the document
   lifecycle: the count must reflect stored values before timestamps are filled.

   For each site/parent type/table field/child DocType, record total stored
   rows, empty `creation`, empty `owner`, both empty, and either empty (count
   each row once). Empty means raw `null`/SQL NULL or `""`; do not cast it to
   today/now. Include all document statuses, and separately report submitted
   rows that can affect the service tests. Retain the affected row/parent names
   in the restricted packet. `set_user_and_timestamp` fills missing child
   creation/owner from the incoming parent, so a stored empty value can become
   a protected-field difference even on a BILL-only save.

   If either site's count is nonzero, return it to ERP-Orchestrator for a
   reviewed resolution and a staging regression before accepting Test 3 or
   proposing production. Do not repair rows or exempt creation/owner in this
   inventory. Missing metadata, incomplete table coverage or unavailable
   production access leaves this prerequisite NOT RUN and acceptance open.

## 3. Services: submitted BILL fields and refused writes

After test 1 proves the guard, grant submit on Purchase Invoice only to the two
service roles on staging, retaining their other rights and leaving cancel and
amend at zero. Snapshot exact rows and effective grants before and after.
Neither service may have an approver role. This plan does not authorize any
production permission change. Complete the N2/N3 read-only inventories above
before running this test; record any unresolved data/schema issue explicitly.

As each service, use `frappe.client.set_value` on a separately approved PI:

- Write each existing `custom_bill_*` field to a valid test value. Include the
  combinations used by the BILL transfer and n8n publisher, not only one field.
  Pass: values persist, docstatus stays 1 and workflow state stays Approved.
- Independently try `cost_center`, `project` and the actual workflow state field
  with valid, different values; also try a mixed BILL/protected-field payload
  and a child item change. Pass: refusal with the service message and no partial
  field, child or ledger change. Earlier allow-on-submit errors should be
  recorded, but valid allow-on-submit field attempts must exercise this hook.
- On fresh drafts, try direct `docstatus=1` and `apply_workflow` Approve. Both
  must fail and leave docstatus 0; the latter may fail in core before this hook.
- Verify `modified` and `modified_by` bookkeeping does not break the permitted
  saves. If a controller changes another field, record that exact difference as
  a failed test; do not silently add it to the exception list.
- On a temporary test user only, combine a service role with the active
  workflow's real approver role and normal submit rights. An otherwise legal
  staff after-submit edit should retain baseline behavior. Remove that extra
  test role afterward; do not add approver roles to either service login.

Repeat the BILL metadata replay as **both** `svc.bill@cpi-staging.test` and
`svc.n8n@cpi-staging.test` through full-document
`POST /api/method/frappe.client.save`, argument `doc=DOC`. Use distinct approved
PI fixtures with the under-10-seconds and trailing-zero `posting_time` cases
from preparation. Fetch the entire document immediately before each attempt,
retain the returned Time/Date/Datetime/numeric/Check representations and child
row order/names, and change only the intended parent `custom_bill_*` values.
Replay the ERP-facing payload shape of `poll_recovery.apply_metadata` without
starting provider adapters or calling BILL. Pass: the full save succeeds,
BILL values persist, docstatus stays 1, workflow state stays Approved, and all
protected parent values and child content remain semantically unchanged.

For each service, fetch a fresh copy again before each negative full-document
save: change `posting_time` to a genuinely different valid time; change a
protected parent field; change child content; swap two named child rows (test
both retained and recomputed `idx`); add a row; remove a row. Each must be
refused without partial BILL, protected-field, child or ledger changes. Compare
typed values when reviewing evidence; a different text spelling of the same
value must not count as a field change. Existing core allow-on-submit refusals
must be recorded separately from this hook's message.

Use the N3 export to include existing empty protected Date, Datetime and Time
fields on the parent and children in both the field-update and full-document
replays. Unchanged `null`/`""` pairs must allow the BILL save. Where the approved
staging fixture has empty PI `from_date`/`to_date` or PI Item
`service_stop_date`, filling one with today's date or another valid date must
produce the service refusal and leave the stored value empty. An empty-string
Time must compare normally without a parser error: empty against empty allows
the BILL save; empty against a valid filled Time is refused. Do not add custom
fields or bypass permissions to manufacture a live case; record unavailable
schema/fixture variants as NOT RUN, with the offline regressions kept separate.

Expected service message:
`This service account can only change BILL fields on a submitted bill.`

### Automated-submit refusals (O2)

These refusals are intended while a PO/PI Workflow is active, including when
the caller is Administrator. Use valid fresh staging-only fixtures and capture
the exact hook error plus persisted/queued-job evidence. A permission error or
business validation failure alone does not prove this control. Do not run
production schedules, provider relays or the QC harness on production.

| Path | Staging refusal check |
| --- | --- |
| Auto Repeat `submit_on_creation=1` | For PO and PI, use an isolated repeat referencing a valid approved ZZ fixture and its normal scheduled creation path. A trusted runner may call `make_new_document`; it is not a public API method. Without a runner, use only an already isolated staging scheduler and inspect its error/job evidence. The new document must not become submitted; record whether its draft was rolled back or retained. Compare with `submit_on_creation=0`, which should create a draft for review. |
| Supplier Subscription `submit_invoice=1` | Use a due staging Supplier Subscription with valid staging plans/accounts that produces a PI. Run its supported `process` action through the existing UI/API or trusted runner. The automatic submit must be refused. Compare with `submit_invoice=0` producing a draft. Record whether the failed attempt left a draft or rolled it back. |
| Data Import `submit_after_import=1` | Import valid ZZ PO and PI rows through the normal staging importer. Inspect every import-row result and any queued job even if HTTP returns 200. Each automatic submit must be refused and no submitted voucher may remain. Compare with the same valid content imported as drafts. |
| `tools/golive/Test-InvoiceQCBlockPaths.ps1`:136-139, PO fixture | Reproduce the full-document `frappe.client.submit` call as its verified staging runner on a valid ZZ PO. It must be refused with the PO Workflow active. The owning ERP session must replace fixture submission with the configured workflow steps and `frappe.model.workflow.apply_workflow`; prove the approved fixture succeeds. |
| `tools/golive/Test-InvoiceQCBlockPaths.ps1`:196-201, main PI QC check | The direct PI submit is refused by approval on `before_validate`, before the QC Before Submit block; line 219 would report `refused, but NOT by the CPI block`. Preserve this expected incompatibility evidence. After install, the QC proof must submit the PI through `apply_workflow` from an approvable state and capture the actual QC refusal; approval refusal is not a QC pass or a QC defect. |
| `tools/pilot/Invoke-PilotWalkthrough.ps1`:797-812, PI QC check | The direct `Submit-ErpDoc` call is refused before QC, causing `failed, but not at the CPI incoming-QC gate`. The owning ERP session must route the pre-QC refusal proof and the post-QC successful PI submission through `apply_workflow` from an approvable state, with the required role/self-approval rights. |
| `tools/golive/Test-ExecutableConfig.ps1`:55-68, throwaway PO | Reproduce its `frappe.client.submit` call on a valid ZZ PO with the PO Workflow active. It must be refused; the unchanged harness's line 69 assertion `PO submit fired without error` fails. The owning ERP session must use workflow approval before relying on the notification/configuration proof. |
| `tools/pilot/Invoke-GoLiveProof.ps1`:379-385 and 781-808, PO fixture | `Ensure-SubmittedPurchaseOrder` uses the helper's direct `frappe.client.submit`. Reproduce the refusal on a valid ZZ PO with the PO Workflow active. The owning ERP session must use the configured workflow sequence and verify the resulting submitted fixture. |
| Server Script or scheduled-job submit | If a relevant path exists in the read-only inventory, replay its reviewed submit operation using the existing trusted harness on ZZ fixtures. It must be refused without a permitted workflow transition. Do not enable scripts, add a callable endpoint or change global scheduler settings to manufacture a test. |

If the API-only environment has no safe supported automation trigger, record
that path NOT RUN and leave its acceptance unresolved with ERP-Orchestrator.
Never infer a passed automation test from the ordinary API refusal alone.
All four CPI scripts are outside this build's edit boundary. Verify their
current revisions and update plans before the staging install; do not rerun
their full proofs until the owning ERP session has updated and checked them.

## 4. Staff after-submit behavior

As `agent.keri@cpi-staging.test` on approved test POs, exercise Hold, Resume,
Close and Re-open where baseline permits them. The Hold/Close endpoint is
`erpnext.buying.doctype.purchase_order.purchase_order.update_status` with
`name=NAME` and `status=On Hold` or `Closed`; submit permission remains necessary
but this is not a new submission. Use distinct fixtures if their status or
quantities make a later action invalid. Compare to the pre-hook baseline.

Also change PO schedule date and use Update Items through their normal Desk
controls. As agent.becky, test one permitted after-submit PI staff edit through
both its normal Desk control and full-document
`POST /api/method/frappe.client.save`, argument `doc=DOC`. Use a fresh approved
PI whose stored `posting_time` has seconds under 10, keep the exact GET
representation, and change only a field the baseline permits after submit. Pass:
the same staff actions succeed or fail for the same business reasons as before,
docstatus remains 1, and no approval-check error appears. Check child rows and
linked-document effects, not just the response.

## 5. Types without an active workflow

Confirm Payment Entry and Stock Entry have no active workflows on this staging
site. As `svc.n8n@cpi-staging.test`, create and submit a valid ZZ Approval Payment
Entry. As the confirmed existing `agent.erp@cpi-staging.test`, create and submit
a valid ZZ Approval Stock Entry. Pass: ordinary permissions/validations apply
and the app adds no refusal. Check staging ledger/stock effects, then reverse
them through the normal cancellation process. Do not add these types to
`APPROVAL_DOCTYPES` for this test.

## 6. Full ERP-side service replays and reference access

Use the owning staging harness and the previously reviewed service request
shapes. With only the intended staging grants:

1. Give the ERP writer and svc.n8n the approved Address read access and retry
   PO/PI draft saves and receipt-to-invoice mapping. Record the address chosen.
2. Give svc.n8n the approved Bank Account read access, scoped by a User
   Permission to the company account chosen by `get_payment_entry`. Prove the
   helper works and a different account stays inaccessible.
3. Replay the ERP-facing BILL transfer reads, attachment download and submitted
   BILL status/link saves. Replay n8n candidate/payment polling, staging Payment
   Entry create/submit, intake mapping/draft/attachment, and private lookup-file
   behavior. Use no external provider or production workflow invocation.

Pass: the formerly refused, required ERP-side calls succeed; approval, cancel,
unrelated account access and non-BILL service edits remain refused. Report the
scope honestly: an ERP-side replay does not certify provider relays or the
current deployed n8n workflows. Do not rotate any credentials in this test.

## 7. Workflow deactivation limit (run last)

Run this last, after all active-workflow tests, automation checks, service
replays and the Desk click-through. Deactivation affects the **whole staging
site**, including other testers and background jobs. Reserve a quiet window,
pause conflicting tests and confirm the existing staging isolation controls.
On staging only, snapshot and temporarily deactivate the PO workflow. Use an
otherwise valid staff-submit fixture to show that submission falls back to
ordinary Frappe permission/validation behavior. Repeat for PI if its behavior
differs. Record that the approval hook deliberately steps aside; this is a
documented limit, not a passing approval control. The service field restriction
still applies to submitted PIs without an active workflow.

Reactivate the exact original workflow immediately, clear its workflow cache
through the normal workflow save path, and repeat one direct-submit refusal and
one real Approve per type. Never use workflow deactivation as rollback.
If any check fails midway, restore the workflow immediately before collecting
further evidence or ending the test window; verify the saved active settings
with a fresh read. Do not leave a workflow inactive while investigating.

## Desk click-through as agent.keri

1. Sign in through the approved staging login route as
   `agent.keri@cpi-staging.test`; confirm the user and site visibly. Use a fresh
   browser session so agent.admin's cookies cannot supply extra authority.
2. Open the recorded ZZ Approval PO draft. Confirm the normal theme, workflow
   state and staff actions. Save a routine permitted edit, then use the actual
   configured action to request approval. Confirm Pending Approval, docstatus 0,
   no Approve action for Keri and no normal Submit button under the workflow.
3. Check a PI the same way where Keri's baseline permissions permit it; use
   Becky for the PI staff mirror otherwise and record the difference. Do not
   interpret a hidden Submit button as server-side enforcement.
4. Use the separate agent.admin session to approve the PO, then reload it as
   Keri. Confirm docstatus 1, Approved, approval history, permitted Hold/Close
   controls and a successful ordinary after-submit staff action. Capture the
   screen and saved state. Check login and Desk in both light and dark themes.

## Rollback, cleanup and acceptance

Keep the pre-build app revision and staging permission/workflow snapshots in
the staging packet before deployment. Stop service replays before rollback.
Remove the temporary service PI submit grants first: otherwise removing this
guard would reopen direct submission for those services.

Preferred rollback keeps the existing theme: on the isolated staging bench,
restore the pre-0.2.0 app code or disable only the new `doc_events` registration
in a staging-only checkout; clear that site's hooks cache and restart its
processes. Verify the installed version/hooks and the restored permissions.
This local worker does not run any of these operations.

Alternative: uninstall `cpi_branding` from the staging site through the normal
site app controls. This removes both checks and the theme; Desk/login return to
stock styling. Verify app removal, effective hooks and service permissions.
Do not uninstall on a shared production bench or modify a production site.

Use the manifest to cancel the test vouchers, verify ledger reversals and
restore exact original roles, permissions, workflow settings and test shares.
Delete only manifest-owned drafts/fixtures through normal approved cleanup.
Keep cancelled vouchers/audit history if deletion needs wider settings or
rights; list them explicitly. Check the email queue after testing. Confirm the
app state intended for staging, and rerun a safe smoke test after any rollback.

Accept only when all seven tests, the Keri Desk check and cleanup have recorded
pass/fail outcomes with persisted evidence. If the guard or BILL allowlist
fails, keep service credential cutover and production deployment on hold.
Any NOT RUN case stays an explicit acceptance gap; it does not count as a pass.

## Before the production card

ERP-Orchestrator owns these pre-checks. They are planning requirements only;
this local worker makes no production calls. Use read-only list/detail API
queries with pagination and record the checked site, date, names, settings and
current owners. Do not execute a production job, import, harness or submit.
Resolve every affected live path before proposing production deployment.

1. **Auto Repeat:** list production rows with `reference_doctype` in Purchase
   Order/Purchase Invoice and `submit_on_creation=1`. Read `disabled`, `status`,
   the reference document and schedule to identify active or upcoming callers.
   Record who must change each affected path to draft creation and normal
   approval, or explain why an inactive row cannot run.
2. **Supplier Subscription:** list production rows with `party_type=Supplier`
   and `submit_invoice=1`; read status, next invoice timing and ownership.
   Identify which can still create a PI and whose process needs draft review.
3. **Data Import:** list production PO/PI imports with
   `submit_after_import=1`, including pending/error/queued rows. Read their
   status and existing job/log evidence without starting or retrying them.
   Identify recurring import procedures or scheduled callers from the saved
   configuration/source; historical success does not mean future submission
   remains supported. Record any external caller inventory that is unavailable.
4. **CPI direct-submit harnesses:** inspect current deployed/local revisions
   read-only: `tools/golive/Test-InvoiceQCBlockPaths.ps1`:136-139 (PO fixture)
   and 196-201 (main PI QC check; line 219 reports
   `refused, but NOT by the CPI block`),
   `tools/pilot/Invoke-PilotWalkthrough.ps1`:797-812 (PI QC check),
   `tools/golive/Test-ExecutableConfig.ps1`:55-68 (throwaway PO through
   `frappe.client.submit`), and
   `tools/pilot/Invoke-GoLiveProof.ps1`:379-385 and 781-808 (PO helper/fixture).
   Identify each actual runner from existing configuration or receipts without
   reading secrets. On production, read active PO and PI Workflows, their
   steps, conditions/self-approval settings, and each runner's existing roles
   and effective write/submit grants if that identity exists there. Confirm
   the workflow sequence each future fixture must use and flag missing roles
   separately. The QC proofs must submit PI through `apply_workflow` from an
   approvable state after install; a direct-submit approval refusal masks QC.
   Do not run a harness or grant roles on production. The owning ERP session
   must verify all affected workflow-based harness changes on staging before
   their next use. This list and the owner acknowledgment are also required
   before the staging install, as specified in preparation.
5. **Other server automation:** read enabled Server Scripts on PO/PI, plus
   enabled scheduler/API/Workflow Task scripts and scheduled method records
   whose saved code submits either type. Inspect existing source/configuration
   for submit calls without executing them. A DocType filter alone will miss
   scheduler scripts. Inventory relevant custom jobs and name any source that
   is unavailable; do not guess that no automation exists.
6. **Empty-state drafts (O3):** read the real workflow state field name for
   each type, then count/list docstatus 0 records whose field is null or empty.
   Record affected owners and the required first save before normal workflow
   approval. Do not initialize or approve any production document in this
   pre-check.
7. Recheck the N2/N3 production read-only inventories taken before Test 3 if
   data or schema changed: empty child creation/owner counts and complete
   PO/PI/child field-type, Custom Field and Property Setter exports. Resolve
   nonzero/incomplete counts and flagged replay types before this card.
8. Attach the staging evidence, unresolved runner/permission gaps, site-wide
   workflow restoration proof and automation inventory to the separate
   production proposal. These read-only checks do not authorize deployment,
   production permission changes or changing production automation settings.

## For Scott

- Next: ERP-Orchestrator verifies the bench layout and executes this staging plan, then records acceptance or exact failures (owner: ERP-Orchestrator; check by: 2026-11-30 17:00 America/New_York).

## Gaps

- Gap 2026-11-29: Current staging role sets, workflow rows and bench isolation were not read by this offline build | looked in: supplied receipts and local tagged source | who knew: ERP-Orchestrator | cause: no access | cost if missing again: cannot distinguish a hook failure from a setup failure.
