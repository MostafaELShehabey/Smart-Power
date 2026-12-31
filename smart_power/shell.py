"""The app shell (SP-37): Smart Power's dock of module-group sidebars.

The groups are shipped as `Sidebar` documents (<module>/sidebar) on the app's `Dock`
(smart_power/dock). Frappe already drops a sidebar item the user cannot open, but ERPNext's base
roles read most masters (Item, Customer, Sales Order ...), so that alone would show almost every
group to almost everyone. A group is therefore shown only to the roles that work in it
(GROUP_ROLES), and a few items only to the roles that use them (ITEM_ROLES). This is navigation
only: what a user may open is still decided by the permissions.

    apply_to_boot(bootinfo)   boot_session: drop the groups and items this user does not work in
    get_new_menu()            "+ New": only what the user may start (NEW_ACTIONS)
    get_counts()              unread notifications and waiting tasks, for the dock

sp_shell.js puts "+ New" and My Tasks (with its count) in the dock; the count follows every task
change at once (realtime sp_tasks).
"""

import frappe
from frappe import _

APP = "smart_power"
ADMIN = ("SP Admin", "System Manager")
EVERYONE = None

# group (Sidebar title) → the roles that see it; EVERYONE for all desk users. In the order of the menu
# (Eng. Mohamed, 26-12-2026), as the dock has them; sp_shell.js puts the rows of the first group on top
GROUP_ROLES = {
	"Smart Power": EVERYONE,
	"Follow-up": ("SP Customer Followup", "SP Followup All", "SP Collection Officer", *ADMIN),
	"Quotes": (
		"SP Quote Creator",
		"SP System Designer",
		"SP Customer Followup",  # the customer's file is there only (Eng. Mohamed, 28-12-2026)
		"SP Followup All",
		"SP Pricing Manager",
		*ADMIN,
	),
	"Requests & Customers": (
		"SP Lead Intake",
		"SP Customer Followup",
		"SP Followup All",
		"SP Marketing Agent",
		"SP Quote Creator",
		"SP Showroom Sales",
		*ADMIN,
	),
	"Stations": (
		"SP Project Manager",
		"SP Installation Manager",
		"SP Contract Manager",
		"SP Collection Officer",
		"SP Customer Followup",
		"SP Followup All",
		"SP Accountant",
		"SP Regulatory Compliance",
		*ADMIN,
	),
	# whoever deals with the suppliers, apart from the buying itself (Eng. Mohamed, 26-12-2026)
	"Suppliers File": ("SP Purchase Officer", "SP Supplier Accounts", *ADMIN),
	# the calculation tools apart from the quotes, until each is reviewed (Eng. Mohamed, 24-12-2026)
	"Design and Pricing Tools": (
		"SP Quote Creator",
		"SP System Designer",
		"SP Followup All",
		"SP Pricing Manager",
		*ADMIN,
	),
	"Purchasing": (
		"SP Purchase Officer",
		"SP Receipt Confirmer",
		"SP Main Store Keeper",
		"SP Showroom Store Keeper",
		"SP Site Receiver",
		"SP Supplier Accounts",
		*ADMIN,
	),
	"Inventory": (
		"SP Installation Manager",
		"SP Main Store Keeper",
		"SP Showroom Store Keeper",
		"SP Site Receiver",
		"SP Purchase Officer",
		"SP Catalog Manager",
		"SP Project Manager",
		*ADMIN,
	),
	"Winch": ("SP Winch Manager", "SP Winch Reviewer", *ADMIN),
	"Finance": (
		"SP Accountant",
		"SP HR Payroll",
		"SP Tax Insurance",
		"SP Collection Officer",
		"SP Showroom Cashier",
		"SP Custody Holder",
		"SP Bank Financing",
		"SP Supplier Accounts",
		"SP Commission Manager",
		*ADMIN,
	),
	"Reports": ("SP Accountant", *ADMIN),
	"Admin Studio": ADMIN,
}

# (group, item label) → the roles that see that item inside its group
ITEM_ROLES = {
	("Requests & Customers", "Campaigns"): ("SP Marketing Agent", "SP Followup All", *ADMIN),
	("Requests & Customers", "Leads"): ("SP Marketing Agent", "SP Lead Intake", "SP Followup All", *ADMIN),
	("Requests & Customers", "Import Leads"): ("SP Marketing Agent", "SP Lead Intake", *ADMIN),
	("Purchasing", "Purchase Orders"): ("SP Purchase Officer", "SP Supplier Accounts", *ADMIN),
	("Suppliers File", "Suppliers"): ("SP Purchase Officer", "SP Supplier Accounts", *ADMIN),
	("Suppliers File", "Supplier Ledger"): ("SP Supplier Accounts", "SP Accountant", *ADMIN),
	("Purchasing", "Consignment Containers"): ("SP Purchase Officer", "SP Main Store Keeper", *ADMIN),
	# the staff's payroll and the taxes' file (20-12-2026)
	("Finance", "Staff Payroll"): ("SP HR Payroll", "SP Accountant", *ADMIN),
	("Finance", "Tax Filings"): ("SP Tax Insurance", "SP Accountant", *ADMIN),
	# design tools (T1, SP-65)
	("Design and Pricing Tools", "Design Tools"): ("SP System Designer", "SP Quote Creator", *ADMIN),
	("Design and Pricing Tools", "Template Calibration"): ADMIN,  # SP-183, it shows costs
}

# (group, item label) hidden from everyone, the admin too: screens the company does not use now
# (Eng. Mohamed, 24-12-2026). The screens and their data stay; take a line out to show it again.
HIDDEN_ITEMS = (
	("Requests & Customers", "Cases"),  # each request is read in «عروض الأسعار» (28-12-2026)
	("Requests & Customers", "Campaigns"),
	("Requests & Customers", "Import Leads"),
	("Requests & Customers", "Media Library"),
	# «عروض الأسعار» is one screen, the quotes by year and month; its button opens this list. Not named
	# «عروض الأسعار» too: an item is hidden by its Arabic name as well
	("Quotes", "All Quotations"),
	# «المشروعات» is one screen too (Eng. Mohamed, 30-12-2026): the contract, the changes, the payments and
	# the site's days are in each project, the surveys in «عروض الأسعار», the installed kW in the total
	("Stations", "Executed Projects"),
	("Stations", "Site Surveys"),
	("Stations", "Site Daily Log"),
	("Stations", "Settings Library"),
	("Stations", "Contracts"),
	("Stations", "Change Orders"),
	("Stations", "Installed Capacity"),
	# the qualification file gets a place of its own later
	("Stations", "Compliance Documents"),
	("Stations", "Compliance Reports"),
)


# {menu: the menu that has its work} (Eng. Mohamed, 24-12-2026): the requests are the top of «عروض الأسعار»
# and the customers open from its lists, so «الطلبات والعملاء» shows only to whoever has no quotes menu
IN_MENU = {"Requests & Customers": "Quotes"}


def _allowed(roles, user_roles: set) -> bool:
	return roles is EVERYONE or bool(set(roles) & user_roles)


def _hidden_in(group: str) -> set[str]:
	return {label for g, label in HIDDEN_ITEMS if g == group}


def _without_repeats(groups: dict[str, set]) -> dict[str, set]:
	return {g: labels for g, labels in groups.items() if IN_MENU.get(g) not in groups}


def visible_groups(user: str | None = None) -> dict[str, set]:
	"""{group: the item labels hidden in it} for each group the user works in."""
	user = user or frappe.session.user
	if user == "Administrator":
		return _without_repeats({group: _hidden_in(group) for group in GROUP_ROLES})
	groups = groups_for_roles(set(frappe.get_roles(user)))
	if not _sees_projects(user):
		groups.pop("Stations", None)
	return groups


def _sees_projects(user: str) -> bool:
	"""By the admin's table (Eng. Mohamed, 30-12-2026): the roles of the group are not enough."""
	from smart_power.sp_stations.project_rights import scope

	return bool(scope(user))


def _matrix_reads(roles: set) -> set[str]:
	"""The document types that the roles made in the permissions matrix (X2, SP-131; Role
	is_custom) may read. The roles of the catalogue keep the menus set above."""
	custom = set(frappe.get_all("Role", {"name": ("in", list(roles) or [""]), "is_custom": 1}, pluck="name"))
	if not custom:
		return set()
	return set(
		frappe.get_all(
			"Custom DocPerm", {"role": ("in", list(custom)), "permlevel": 0, "read": 1}, pluck="parent"
		)
	)


def groups_for_roles(roles: set) -> dict[str, set]:
	"""visible_groups for a set of roles (the matrix's menu preview uses it too). A role made in
	the matrix opens the groups whose document types it may read (SP Module Map), and their
	items for those types."""
	reads = _matrix_reads(roles)
	opened, links = set(), {}
	if reads:
		from smart_power.sp_core.permissions_matrix import module_map, sidebars

		opened = {group for group, doctypes in module_map() if reads & set(doctypes)}
		links = {
			(group, i.get("label")): i.get("link_to")
			for group, items in sidebars().items()
			for i in items
			if i.get("link_type") == "DocType"
		}
	shown = {
		group: {
			label
			for (g, label), item_roles in ITEM_ROLES.items()
			if g == group and not _allowed(item_roles, roles) and links.get((g, label)) not in reads
		}
		| _hidden_in(group)
		for group, group_roles in GROUP_ROLES.items()
		if _allowed(group_roles, roles) or group in opened
	}
	return _without_repeats(shown)


def apply_to_boot(bootinfo) -> None:
	"""boot_session: keep only the groups (and items) the user works in, everywhere the desk reads
	them: the sidebars, the dock, the app's entry set, and the shells routes open in."""
	visible = visible_groups()
	if "Stations" not in visible:
		(bootinfo.get("page_info") or {}).pop("sp-projects", None)  # no buttons to it on other screens
	hidden = set(GROUP_ROLES) - set(visible)
	sidebars = bootinfo.get("module_sidebars") or {}
	listed = {group: list((sidebars.get(group) or {}).get("items") or []) for group in visible}
	for group, instead in IN_MENU.items():  # its screens open in the menu that has its work
		if group in hidden and instead in listed:
			listed[instead] += (sidebars.get(group) or {}).get("items") or []
	for group in hidden:
		sidebars.pop(group, None)
	for group, labels in visible.items():
		if labels and group in sidebars:
			# the boot's labels are already in the user's language
			labels = labels | {_(label) for label in labels}
			sidebars[group]["items"] = [i for i in sidebars[group]["items"] if i.get("label") not in labels]

	def keep(row) -> bool:
		return not (row.get("link_type") == "Sidebar" and row.get("link_to") in hidden)

	dock = bootinfo.get("dock") or {}
	if dock.get(APP):
		dock[APP] = [row for row in dock[APP] if keep(row)]
	for app in bootinfo.get("app_data") or []:
		if app.get("app_name", app.get("name")) == APP and app.get("dock"):
			app["dock"] = [row for row in app["dock"] if keep(row)]
	if bootinfo.get("home_shell") in hidden:
		bootinfo.home_shell = "Smart Power"
	for shells in (bootinfo.get("canonical_shell") or {}).values():
		if isinstance(shells, dict):
			for entity in [e for e, shell in shells.items() if shell in hidden]:
				shells.pop(entity)
	_open_in_our_groups(bootinfo, listed)


def _open_in_our_groups(bootinfo, listed: dict[str, list]) -> None:
	"""A screen that one of our groups lists opens in that group (Eng. Mohamed, 24-12-2026). Frappe
	gives ERPNext's screens to ERPNext's menus: opening the quotes swapped every Smart Power menu
	for Selling's. sp_shell.js keeps an address with ERPNext's menu in it here too.
	`listed`: each group's items, those hidden in it too: their screens still open in it."""
	canonical, sidebars = bootinfo.get("canonical_shell"), bootinfo.get("module_sidebars") or {}
	if not canonical:
		return
	shown = [(group, item) for group in listed for item in (sidebars.get(group) or {}).get("items") or []]
	every = [(group, item) for group, items in listed.items() for item in items]
	for group, item in shown + every:  # where it is shown first
		shells = canonical.get(item.get("link_type"))
		if isinstance(shells, dict) and shells.get(item.get("link_to")) not in listed:
			shells[item["link_to"]] = group


# --- "+ New" and the counts ------------------------------------------------------------------------

# What "+ New" can start, in order: (key, label, kind, target, doctype checked for create, roles).
# kind: page (open it), new (a new document), dialog (the module's own dialog, in sp_shell.js).
# Showroom sale, expense and winch booking join here when those stories land.
NEW_ACTIONS = (
	(
		"quote_request",
		"Quote Request",
		"page",
		"sp-quote-request",
		None,
		("SP Lead Intake", "SP Customer Followup", "SP Marketing Agent", *ADMIN),
	),
	# a quick sale price for a walk-in or a caller (SP-49)
	(
		"indicative_price",
		"Indicative Price",
		"page",
		"sp-indicative-price",
		None,
		("SP Lead Intake", "SP Customer Followup", "SP Marketing Agent", *ADMIN),
	),
	("staff_task", "Task for an Employee", "page", "sp-staff-tasks", None, ADMIN),
	("payment", "Payment on a Station", "dialog", "payment", "SP Customer Payment", None),
	("transfer", "Deposit or Transfer", "dialog", "transfer", "SP Transfer", None),
	# a one-off record with its own simple entry: a storage fee, a small income (SP-43)
	("simple_record", "Simple Record", "new", "SP Simple Record", "SP Simple Record", None),
	("customer", "Customer", "new", "Customer", "Customer", None),
	(
		"purchase_order",
		"Purchase Order",
		"new",
		"Purchase Order",
		"Purchase Order",
		("SP Purchase Officer", *ADMIN),
	),
)


def new_actions_for_roles(roles: set) -> list[str]:
	"""The "+ New" labels a user with only these roles gets (the matrix's menu preview)."""
	out = []
	for _key, label, _kind, _target, doctype, action_roles in NEW_ACTIONS:
		if action_roles and not set(action_roles) & roles:
			continue
		if doctype and not any(
			p.role in roles and not p.permlevel and p.create for p in frappe.get_meta(doctype).permissions
		):
			continue
		out.append(_(label))
	return out


@frappe.whitelist()
def get_new_menu() -> list[dict]:
	"""The "+ New" menu: only what this user may start."""
	user = frappe.session.user
	roles = set(frappe.get_roles(user))
	menu = []
	for key, label, kind, target, doctype, action_roles in NEW_ACTIONS:
		if action_roles and user != "Administrator" and not set(action_roles) & roles:
			continue
		if doctype and not (
			frappe.db.exists("DocType", doctype) and frappe.has_permission(doctype, "create", user=user)
		):
			continue
		menu.append({"key": key, "label": _(label), "kind": kind, "target": target})
	return menu


@frappe.whitelist()
def get_counts() -> dict:
	"""The shell's counts: unread notifications and the tasks waiting now."""
	from smart_power.notify import unread
	from smart_power.sp_core.inbox import open_count
	from smart_power.sp_core.staff_tasks import waiting

	return {"notifications": unread(frappe.session.user), "tasks": open_count(), "staff": waiting()}
