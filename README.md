### CPI Branding

Desk theming and purchase approval checks for Custom Profiles Inc.'s ERPNext v16
sites. Version 0.2.0 adds synchronous Python document hooks. The theme still uses
cobalt/ink brand tokens and self-hosted Archivo (headings) and IBM Plex Sans (body).

**Theme discipline:** one stylesheet, no JavaScript, no template overrides and no
core string renames. It overrides Frappe's CSS custom properties wherever one exists;
element/class selectors appear only where no variable exists (there are 4, each
commented in the stylesheet with the reason). Status, indicator, and danger
colors keep Frappe's semantics — deliberately left stock.

The theme lives in:

- `cpi_branding/public/css/cpi_theme.css` — the theme (header comment carries
  the token table and the WCAG contrast math)
- `cpi_branding/public/fonts/` — latin-subset woff2 files (~94 KB total) with
  OFL 1.1 license copies

Both `app_include_css` (desk) and `web_include_css` (login page) point at the
same stylesheet.

#### Purchase approval checks

`cpi_branding/approval_check.py` contains the checks, registered in `hooks.py`.
`APPROVAL_DOCTYPES` is the single list of guarded types: Purchase Order and
Purchase Invoice. An active Workflow is required for the approval check to act.

On a draft-to-submitted write, the incoming workflow state must differ from the
stored state and match a permitted transition into a submitted state. Frappe's
helpers check the session roles, transition conditions and self-approval setting.
Administrator keeps the core self-approval exception, but cannot directly submit
without a valid state transition. The check runs on both `before_validate` and
`before_submit`, so `ignore_validate` cannot skip it during submission.

Automated submission is refused by design for either guarded type with an
active Workflow. This includes Auto Repeat with `submit_on_creation=1`, Supplier
Subscriptions with `submit_invoice=1`, Data Import with `submit_after_import=1`,
and Server Scripts or scheduled jobs that call `submit()` without a permitted
workflow transition. Administrator has no blanket automation exemption. Use
draft creation and the normal review/Approve process instead.

Before the staging install, ERP-Orchestrator must review these affected
`/Users/scott/projects/cpi-erp` scripts with the session that owns them. All
six submit sites below use `frappe.client.submit`, directly or through a
helper, and will be refused while the relevant PO/PI Workflow is active.
Line ranges were read from the local files on 2026-11-30.

| Script | Direct submit and effect after install |
| --- | --- |
| `tools/golive/Test-InvoiceQCBlockPaths.ps1` | Lines 136-139 submit the fixture PO. Lines 196-201 submit the PI for the main QC check; approval refusal runs before the QC Before Submit block, so line 219 reports `refused, but NOT by the CPI block`. This is a false QC proof failure. |
| `tools/pilot/Invoke-PilotWalkthrough.ps1` | Lines 797-812 directly submit the PI through `Submit-ErpDoc` and expect the QC message. Approval refusal instead produces `failed, but not at the CPI incoming-QC gate`. |
| `tools/pilot/Invoke-PilotWalkthrough.ps1`, `Ensure-SubmittedPurchaseInvoice` | Directly submits the PI after QC passes (about line 978 as reviewed 2026-11-30). After install this post-QC submit must also go through `apply_workflow`. |
| `tools/golive/Test-ExecutableConfig.ps1` | Lines 55-68 create a throwaway PO and call `frappe.client.submit`. With an active PO Workflow, the `PO submit fired without error` assertion at line 69 fails. |
| `tools/pilot/Invoke-GoLiveProof.ps1` | Lines 379-385 define the direct-submit helper; `Ensure-SubmittedPurchaseOrder` at lines 781-808 calls it for the PO. That fixture can no longer submit directly. |

After installation, QC proofs must submit the PI through
`frappe.model.workflow.apply_workflow` from an approvable state, using an
identity with the required transition role and self-approval rights. Follow
the configured workflow steps first. Both the expected pre-QC refusal and
the post-QC successful submission must reach the QC block through that route;
the approval message alone proves no QC result. PO fixtures in the affected
harnesses also need normal workflow approval. The owning ERP session must
update and verify these scripts on staging before relying on their proofs.
They are outside this repository and were not edited here. The staging plan
includes refusal checks and read-only production pre-checks for these paths.

A draft created before its Workflow was enabled may have an empty workflow
state. Save it once to initialize the first state, then follow the configured
workflow steps before using **Approve**. Approve cannot initialize that empty
state itself; direct submit remains refused.

On Purchase Invoice updates after submit, a user holding `CPI BILL Transfer` or
`CPI N8N Writer` can change only parent `custom_bill_*` fields and
`modified`/`modified_by`. Values are compared using Frappe's field-type casts,
so equivalent JSON text and stored Date, Datetime, Time, numeric or Check values
do not count as edits. Empty Date, Datetime and Time values (`null` or `""`)
compare as `None`, matching Frappe's stored null handling; filling an empty
protected date still counts as an edit, including filling it with today's date.
Child rows are matched by name; changed content, added,
removed, replaced or reordered rows are refused, including child tables with a
`custom_bill_*` name. Only `modified` and `modified_by` are ignored on children.
The prefix automatically allows future parent scalar `custom_bill_*` fields.
Users who also hold a role on an active draft-to-submitted workflow transition
keep normal staff behavior. Other staff are unaffected. No permissions are
granted by this app.

The hooks enforce transition rules; they do not prove that a particular button
was clicked or freeze the reviewed content. Deactivating a workflow removes the
approval check for that doctype. Direct database writes bypass document events.
Trusted server code using `ignore_validate` also skips the service update hook,
because Frappe runs neither update hook nor `before_validate` on that path.
Changing those server paths is outside this build.

Run the portable tests without a bench or third-party dependencies:

```sh
python3 -B -m unittest discover -s tests -v
```

To include compatibility checks against the local deployed-source tags:

```sh
FRAPPE_REFERENCE_REPO=/Users/scott/cloned-repos/frappe ERPNEXT_REFERENCE_REPO=/Users/scott/cloned-repos/erpnext python3 -B -m unittest discover -s tests -v
```

The optional checks execute selected functions from Frappe v16.26.3 and ERPNext
v16.26.2 with mocked infrastructure. They are not a live staging or full bench
test. Follow [STAGING-TESTS.md](STAGING-TESTS.md) for the staging acceptance plan.

#### Install (Frappe Cloud)

ERP-Orchestrator must verify that staging has a separate app checkout/bench
before deploying this build. A shared checkout can affect production. This local
build does not authorize a commit, push or deployment. Production needs its own
card after staging passes. Before installing on staging, deliver the affected
script list above to the owning cpi-erp session and record its acknowledgment
and harness-update plan in the staging packet.

1. Frappe Cloud dashboard → your bench → **Apps → Add App → From GitHub** →
   this repository, branch `main`.
2. Deploy the bench (this builds/symlinks `/assets/cpi_branding/...`).
3. On the site: **Apps → cpi_branding → Install** (or
   `bench --site <site> install-app cpi_branding`).
4. Hard-refresh the browser (Ctrl/Cmd-Shift-R). Verify: view page source and
   confirm `/assets/cpi_branding/css/cpi_theme.css` is in `<head>`, and the
   stylesheet's first line reads `/* cpi_branding v0.1.0 */`.

Install and test on `cpi-staging` first. Check the approval tests and desk/login
in both themes. Promotion to production requires the separate production card.

#### Rollback

Uninstall the app from the site (**Apps → cpi_branding → Uninstall**, or
`bench --site <site> uninstall-app cpi_branding`) and deploy. The site returns
to stock ERPNext styling — the app carries no data, so uninstall is clean and
complete. Uninstall also removes the approval and service-field checks. To keep
the theme during rollback, restore the pre-0.2.0 app code on the isolated staging
bench, clear its hooks cache and restart its processes instead. Do not deactivate
the workflows as a rollback method; that would remove their own approval rules.

#### Upgrade-drift maintenance

The theme targets Frappe v16's espresso variable names
(`--btn-primary`, `--primary`, `--focus-default`, `--sidebar-active-color`, …).
Frappe renames or restructures these between major versions. After any **major**
framework upgrade, re-check the variable names against
`frappe/public/scss/espresso/` + `frappe/public/scss/common/css_variables.scss`
and re-verify desk + login in light and dark. The 4 no-variable selector rules
(headings font, primary-button hover, switch on-state, login logo size) are the
most likely to drift — they are all marked `NO-VARIABLE EXCEPTION` in the
stylesheet. Theme drift can cause elements to fall back to stock styling.
After a Frappe upgrade, also rerun the approval checks and staging acceptance
plan before updating the source version used by the compatibility tests.

#### License

mit
