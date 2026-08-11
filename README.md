### CPI Branding

CSS-only desk theming for Custom Profiles Inc.'s ERPNext v16 sites — cobalt/ink
brand tokens plus self-hosted Archivo (headings) and IBM Plex Sans (body).

**The discipline:** this app is one stylesheet and nothing else. No JavaScript,
no Python beyond Frappe's app boilerplate, no template overrides, no core string
renames. It overrides Frappe's CSS custom properties wherever one exists;
element/class selectors appear only where no variable exists (there are 4, each
commented in the stylesheet with the reason). Status, indicator, and danger
colors keep Frappe's semantics — deliberately left stock.

Everything lives in:

- `cpi_branding/public/css/cpi_theme.css` — the theme (header comment carries
  the token table and the WCAG contrast math)
- `cpi_branding/public/fonts/` — latin-subset woff2 files (~94 KB total) with
  OFL 1.1 license copies

Both `app_include_css` (desk) and `web_include_css` (login page) point at the
same stylesheet.

#### Install (Frappe Cloud)

1. Frappe Cloud dashboard → your bench → **Apps → Add App → From GitHub** →
   this repository, branch `main`.
2. Deploy the bench (this builds/symlinks `/assets/cpi_branding/...`).
3. On the site: **Apps → cpi_branding → Install** (or
   `bench --site <site> install-app cpi_branding`).
4. Hard-refresh the browser (Ctrl/Cmd-Shift-R). Verify: view page source and
   confirm `/assets/cpi_branding/css/cpi_theme.css` is in `<head>`, and the
   stylesheet's first line reads `/* cpi_branding v0.1.0 */`.

Staging first, per the standing rule — install on `cpi-staging`, eyeball desk +
login in both themes, then promote the identical commit to production.

#### Rollback

Uninstall the app from the site (**Apps → cpi_branding → Uninstall**, or
`bench --site <site> uninstall-app cpi_branding`) and deploy. The site returns
to stock ERPNext styling — the app carries no data, so uninstall is clean and
complete.

#### Upgrade-drift maintenance

The theme targets Frappe v16's espresso variable names
(`--btn-primary`, `--primary`, `--focus-default`, `--sidebar-active-color`, …).
Frappe renames or restructures these between major versions. After any **major**
framework upgrade, re-check the variable names against
`frappe/public/scss/espresso/` + `frappe/public/scss/common/css_variables.scss`
and re-verify desk + login in light and dark. The 4 no-variable selector rules
(headings font, primary-button hover, switch on-state, login logo size) are the
most likely to drift — they are all marked `NO-VARIABLE EXCEPTION` in the
stylesheet. Worst case on drift: some elements fall back to stock styling; the
app cannot break function, only looks.

#### License

mit
