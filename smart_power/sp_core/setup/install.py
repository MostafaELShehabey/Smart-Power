"""Install and migrate hooks."""

import frappe
from frappe.utils import cint

from smart_power.constants import ADMIN_MODULE


def ensure_admin_module() -> None:
	"""The custom module that holds the admin's own customizations (SP-164)."""
	if frappe.db.exists("Module Def", ADMIN_MODULE):
		return
	frappe.get_doc(
		{"doctype": "Module Def", "module_name": ADMIN_MODULE, "app_name": "smart_power", "custom": 1}
	).insert(ignore_permissions=True)


# the largest file one upload takes, in MB: the database's videos and catalogues (Eng. Mohamed, 21-12-2026).
# Frappe's own is 25 MB. Nginx's client_max_body_size and the proxy in front of the site must take
# as much (docs/server-runbook.md).
UPLOAD_LIMIT_MB = 100  # sp-allow-number: a server limit, not a business value


def ensure_upload_limit() -> None:
	"""The site takes files up to UPLOAD_LIMIT_MB; a larger limit the site already has stays."""
	from frappe.installer import update_site_config

	limit = UPLOAD_LIMIT_MB * 1024 * 1024  # sp-allow-number: bytes in a megabyte
	# a site_config written by hand or by `bench set-config` keeps the number as a text
	if cint(frappe.conf.get("max_file_size")) < limit:
		update_site_config("max_file_size", limit)
		frappe.conf.max_file_size = limit


def after_install() -> None:
	from smart_power.rules import sync_rule_settings
	from smart_power.sp_core.documents import (
		seed_contract_template,
		seed_quote_template,
		seed_warranty_template,
	)
	from smart_power.sp_core.setup.locale import apply_branding, apply_locale
	from smart_power.sp_core.setup.print_setup import setup_printing
	from smart_power.sp_core.setup.seed import seed_list_values, seed_settings
	from smart_power.sp_quotes.quote_print import make_desk_default, seed_default_print_format
	from smart_power.sp_sales.case_workflow import ensure_workflow_masters
	from smart_power.sp_sales.quote_request import seed_request_fields
	from smart_power.sp_sales.setup import allow_repeated_items, apply_customer_naming
	from smart_power.sp_stations.setup import enable_stock_reservation
	from smart_power.sp_stations.station_workflow import ensure_workflow_masters as station_masters
	from smart_power.sp_stock.po_print import make_desk_default as make_po_desk_default
	from smart_power.sp_stock.prices import seed_price_lists
	from smart_power.sp_stock.purchase_orders import enable_batches
	from smart_power.sp_stock.warehouses import seed_warehouse_types

	ensure_admin_module()
	ensure_upload_limit()
	# before fixtures sync: the SP Case workflow fixture needs its states and actions (SP-46)
	ensure_workflow_masters()
	station_masters()  # and the SP Station workflow's (SP-73)
	from smart_power.sp_core.workflows import seed_workflows

	seed_workflows()  # the SP workflows, once: the admin's changes are kept (SP-133)
	apply_locale()
	apply_branding()
	from smart_power.sp_core.login import apply_login_settings

	apply_login_settings()  # SP-36
	frappe.db.set_single_value("System Settings", "default_app", "smart_power")  # SP-37
	seed_list_values()
	from smart_power.lists import seed_list_views

	seed_list_views()  # SP-45
	seed_request_fields()
	from smart_power.sp_site.commissioning import seed_commissioning_templates

	seed_commissioning_templates()  # SP-97
	from smart_power.sp_stations.task_templates import seed_task_templates

	seed_task_templates()  # SP-173: the on-grid grid-connection steps
	from smart_power.sp_core.guides import seed_guides

	seed_guides()  # the users' guides (SP-162)
	from smart_power.sp_core.permissions_matrix import seed_module_map

	seed_module_map()  # the permissions matrix's menu groups (SP-131)
	seed_settings()
	sync_rule_settings()
	apply_customer_naming()
	allow_repeated_items()
	enable_stock_reservation()
	enable_batches()
	seed_price_lists()
	seed_warehouse_types()
	setup_printing()
	seed_quote_template()
	seed_contract_template()
	seed_warranty_template()  # SP-80
	seed_default_print_format()
	make_desk_default()
	from smart_power.sp_quotes.bank_formats import seed_bank_formats

	seed_bank_formats()  # SP-171
	from smart_power.sp_quotes.chassis_calc import seed_factories

	seed_factories()  # SP-166
	make_po_desk_default()
	from smart_power.notify import sync_events

	sync_events()  # the notification event catalogue (SP-40)


def after_sync() -> None:
	"""Runs on install after the fixtures (the SP roles) are in."""
	sync_role_profiles()
	from smart_power.sp_stations.station_tabs import seed_tab_access

	seed_tab_access()  # SP-76: the map names the SP roles
	from smart_power.sp_stations.setup import seed_list_settings

	seed_list_settings()  # SP-77: the stations list's columns
	from smart_power.sp_stations.close import ensure_invoice_series

	ensure_invoice_series()  # SP-80: the final invoice's SINV-.YYYY.-.#### series
	from smart_power.sp_finance.invoices import ensure_default_series

	ensure_default_series()  # SP-125: every internal invoice takes it
	from smart_power.sp_sales.showroom_sale import ensure_series

	ensure_series()  # SP-102: the showroom receipt's SHR-.YYYY.-.##### series


def sync_role_profiles() -> None:
	"""Create or correct the person-type role profiles from the role catalogue.

	A profile is saved only when its roles differ, because saving one queues a job that
	rewrites the roles of every user who has it.
	"""
	from smart_power.sp_core.setup.role_catalogue import PROFILES

	for p in PROFILES:
		expected = {r for r in p.roles() if frappe.db.exists("Role", r)}
		if frappe.db.exists("Role Profile", p.name):
			doc = frappe.get_doc("Role Profile", p.name)
			if {r.role for r in doc.roles} == expected:
				continue
		else:
			doc = frappe.new_doc("Role Profile")
			doc.role_profile = p.name
		doc.set("roles", [{"role": r} for r in sorted(expected)])
		doc.flags.ignore_permissions = True
		doc.save()


def before_migrate() -> None:
	from smart_power.devtools.fixtures import preflight

	preflight(raise_on_conflict=True)


def after_migrate() -> None:
	from smart_power.permissions import sync_cost_permissions, sync_cost_reports
	from smart_power.rules import sync_rule_settings

	ensure_admin_module()
	ensure_upload_limit()
	sync_role_profiles()
	sync_rule_settings()
	sync_cost_permissions()
	sync_cost_reports()  # stock value reports for the cost roles only (BUG-28)
	from smart_power.sp_sales.quote_list import sync_export_permissions

	sync_export_permissions()  # Q1 export (SP-64)
	from smart_power.notify import sync_events

	sync_events()  # the notification event catalogue (SP-40)
	from smart_power.sp_core.guides import seed_guides

	seed_guides()  # the users' guides, where missing (SP-162)
	from smart_power.sp_core.permissions_matrix import seed_module_map

	seed_module_map()  # the permissions matrix's menu groups, where missing (SP-131)
	from smart_power.sp_core.workflows import seed_workflows

	seed_workflows()  # only the missing ones: the admin's workflows stay as they are (SP-133)
