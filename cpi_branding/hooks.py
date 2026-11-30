app_name = "cpi_branding"
app_title = "CPI Branding"
app_publisher = "Custom Profiles Inc."
app_description = "CPI desk theming and purchase approval checks"
app_email = "scott@customprofiles.com"
app_license = "mit"

# Apps
# ------------------

# required_apps = []

# Includes in <head>
# ------------------

# include js, css files in header of desk.html
app_include_css = "/assets/cpi_branding/css/cpi_theme.css"
# app_include_js = "/assets/cpi_branding/js/cpi_branding.js"

# include js, css files in header of web template
# (this is what styles the login page — it renders via the website template chain)
web_include_css = "/assets/cpi_branding/css/cpi_theme.css"
# web_include_js = "/assets/cpi_branding/js/cpi_branding.js"

# Purchase approval and service-field checks
# ------------------------------------------
from cpi_branding.approval_check import APPROVAL_DOCTYPES

doc_events = {
	doctype: {
		"before_validate": "cpi_branding.approval_check.require_workflow_approval",
		"before_submit": "cpi_branding.approval_check.require_workflow_approval",
	}
	for doctype in APPROVAL_DOCTYPES
}
doc_events["Purchase Invoice"]["before_update_after_submit"] = (
	"cpi_branding.approval_check.restrict_service_bill_update"
)
