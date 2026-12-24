"""Quote requests (SP-47, C3): each system type asks only its own fields.

The fields live in the System Type's Extra Data (SP List Value meta_json, X4) under
"request_fields". The admin edits them in the Request Fields table on the System Type (SP-182),
which is kept in that Extra Data; SP-132 (R2) may give them a screen of their own:

    {"request_fields": [{"fieldname": "well_depth_m", "label": "Well Depth (m)",
                          "label_ar": "عمق البئر (متر)", "fieldtype": "Float", "reqd": 0}]}

The answers are stored on the case as Request Details (JSON).

The C3 form calls three methods: `check_mobile` while the mobile is typed (a returning
customer's file opens instead of a duplicate), `followup_owners` for the owner picker, and
`create_quote_request`, which finds or creates the customer and opens the case, both or
neither.
"""

import json
import mimetypes

import frappe
from frappe import _
from frappe.utils import cint, cstr, flt

from smart_power.sp_core.services import lists
from smart_power.sp_core.setup.seed import defaults
from smart_power.sp_sales.customer import find_by_mobile, is_valid_mobile, normalize_mobile
from smart_power.sp_sales.followers import check_follower

CASE = "SP Case"
LIST_VALUE = "SP List Value"
FOLLOWUP_ROLE = "SP Customer Followup"
CLOSED_STATUSES = ("Won", "Lost")
ADMIN_ROLE = "SP Admin"
QUOTE_CREATOR_ROLE = "SP Quote Creator"
FOLLOWUP_ALL_ROLE = "SP Followup All"
SYSTEM_USER = "System User"
NOT_TEAM = ("Administrator", "Guest")
INSTALLATION_MANAGER_ROLE = "SP Installation Manager"
MARKETING_ROLE = "SP Marketing Agent"
MARKETING_CHANNEL = "Marketing"
SOURCE_LIST = "Lead Source"
INVALID, NEW, MINE, FEATURED, COLLEAGUE = "invalid", "new", "mine", "featured", "colleague"
SYSTEM_TYPE_LIST = "System Type"
META_KEY = "request_fields"
PUMP_HP = "Pump HP"  # a power picked from the submersible pumps in the price list (9-12-2026)
NUMBER_TYPES = {"Float": flt, "Int": cint, PUMP_HP: flt}
TEXT_TYPES = {"Data", "Small Text", "Select"}
LOAD_TABLE = "Load Table"  # shows the case's load table (SP Load Line) instead of a single value
LIST = "List"  # the values of a list (X4), read when the form opens (SP-132)
FIELD_TYPES = set(NUMBER_TYPES) | TEXT_TYPES | {"Check", LOAD_TABLE, LIST}
REQD_UNLESS = "reqd_unless"  # required unless this other field is filled (the flow for the power)
PAYMENT_LIST = "Financing Type"
QUOTE_REQUEST_TASK, SITE_SURVEY_TASK = "Quote Request", "Site Survey"
TASK_OPEN, TASK_CANCELLED = "Open", "Cancelled"


def request_fields(system_type: str | None) -> list[dict]:
	"""The request fields of a system type (an SP List Value name), in order."""
	if not system_type:
		return []
	meta = _meta(system_type)
	fields = [f for f in meta.get(META_KEY) or [] if f.get("fieldname") and f.get("fieldtype") in FIELD_TYPES]
	return [_as_select(f) if f["fieldtype"] == LIST else f for f in fields]


def list_choices(list_name: str) -> list[str]:
	"""The active values of a list, as the form shows them (Arabic, then English, then the code)."""
	rows = frappe.get_all(
		LIST_VALUE,
		{"list_name": list_name, "is_active": 1},
		["value_ar", "value_en", "code"],
		order_by="sort_order asc, value_ar asc",
	)
	return [r.value_ar or r.value_en or r.code for r in rows]


def _as_select(field: dict) -> dict:
	"""A List field asks like a Select of the list's values, read now so list edits show at once."""
	return {
		**field,
		"fieldtype": "Select",
		"options": "\n".join(list_choices(field.get("options") or "")),
		"list": field.get("options"),
	}


def clean_details(system_type: str | None, details) -> dict:
	"""Keep only the system type's fields, as numbers where they are numbers; check required ones."""
	if isinstance(details, str):
		details = json.loads(details or "{}")
	details = details or {}
	cleaned = {}
	for field in request_fields(system_type):
		name, kind = field["fieldname"], field["fieldtype"]
		if kind == LOAD_TABLE:
			continue  # the loads are rows on the case, checked by check_loads
		value = details.get(name)
		if value in (None, ""):
			if cint(field.get("reqd")) and not _filled(details.get(field.get(REQD_UNLESS) or "")):
				frappe.throw(
					_("{0} is required for this system type.").format(_label(field)), frappe.MandatoryError
				)
			continue
		if kind in NUMBER_TYPES:
			value = NUMBER_TYPES[kind](value)
			if value < 0:
				frappe.throw(_("{0} cannot be negative.").format(_label(field)))
		elif kind == "Check":
			value = cint(value)
		elif (
			kind == "Select"
			and field.get("options")
			and cstr(value) not in cstr(field["options"]).split("\n")
		):
			frappe.throw(_("{0}: {1} is not one of the choices.").format(_label(field), value))
		else:
			value = cstr(value).strip()
		cleaned[name] = value
	return cleaned


def _filled(value) -> bool:
	return value not in (None, "") and not (isinstance(value, int | float) and not value)


def summarize_request(system_type: str | None, details, load_count: int = 0) -> dict:
	"""For the Q3 queue (SP-48): the request's answers as "label: value" lines (key data), and
	the labels of the type's fields left empty (missing fields). Read at display time, so a
	field the admin adds later shows as missing on older requests."""
	if isinstance(details, str):
		details = json.loads(details or "{}")
	details = details or {}
	key_data, missing = [], []
	for field in request_fields(system_type):
		label = _label(field)
		if field["fieldtype"] == LOAD_TABLE:
			if load_count:
				key_data.append(f"{label}: {load_count}")
			else:
				missing.append(label)
			continue
		value = details.get(field["fieldname"])
		if value in (None, ""):
			missing.append(label)
		elif field["fieldtype"] == "Check":
			key_data.append(f"{label}: {_('Yes') if cint(value) else _('No')}")
		else:
			key_data.append(f"{label}: {value}")
	return {"key_data": key_data, "missing_fields": missing}


@frappe.whitelist()
def get_request_fields(system_type: str) -> list[dict]:
	"""The fields the form shows for a system type."""
	frappe.has_permission(CASE, "create", throw=True)
	return [_as_pump_hp(f) if f["fieldtype"] == PUMP_HP else f for f in request_fields(system_type)]


def _as_pump_hp(field: dict) -> dict:
	"""A Pump HP field asks like a Select of the pumps' powers in the price list, read now."""
	from smart_power.sp_quotes.pump_design import pump_powers

	return {**field, "fieldtype": "Select", "options": "\n".join(["", *(f"{hp:g}" for hp in pump_powers())])}


@frappe.whitelist()
def check_mobile(mobile: str) -> dict:
	"""Look a mobile up for the request form (SP-47).

	status: invalid, new, mine, featured or colleague. A colleague's customer (owned by
	someone else and not featured) returns only the owner's name, never the customer's
	details; the form offers "ask the admin to reassign" instead of saving.
	"""
	frappe.has_permission(CASE, "create", throw=True)
	number = normalize_mobile(mobile)
	if not is_valid_mobile(number):
		return {"mobile": number, "valid": False, "status": INVALID, "customer": None}
	customer = find_by_mobile(number)
	if not customer:
		return {"mobile": number, "valid": True, "status": NEW, "customer": None}
	status, owner = customer_status(customer)
	if status == COLLEAGUE:
		return {
			"mobile": number,
			"valid": True,
			"status": COLLEAGUE,
			"customer": None,
			"owner_name": frappe.utils.get_fullname(owner),
		}
	info = frappe.db.get_value("Customer", customer, ["customer_name", "sp_tier", "sp_region"], as_dict=True)
	return {
		"mobile": number,
		"valid": True,
		"status": status,
		"customer": customer,
		"customer_name": info.customer_name,
		"tier": info.sp_tier,
		"region": info.sp_region,
		"open_cases": frappe.db.count(CASE, {"customer": customer, "status": ("not in", CLOSED_STATUSES)}),
	}


def customer_owner(customer: str) -> str | None:
	"""Who follows the customer up: its Follow-up Owner, else the owner of its latest case."""
	owner = frappe.db.get_value("Customer", customer, "sp_owner_user")
	if owner:
		return owner
	latest = frappe.get_all(
		CASE, {"customer": customer}, ["follow_up_owner"], order_by="creation desc", limit=1
	)
	return latest[0].follow_up_owner if latest else None


def customer_status(customer: str, user: str | None = None) -> tuple[str, str | None]:
	"""(mine | featured | colleague, owner) for the user taking the request."""
	user = user or frappe.session.user
	owner = customer_owner(customer)
	if frappe.db.get_value("Customer", customer, "sp_featured"):
		return FEATURED, owner
	if not owner or owner == user or _sees_all_customers(user):
		return MINE, owner
	return COLLEAGUE, owner


@frappe.whitelist(methods=["POST"])
def request_reassign(mobile: str) -> int:
	"""Ask the admins to move a colleague's customer to me (SP-47): one task per admin."""
	frappe.has_permission(CASE, "create", throw=True)
	customer = find_by_mobile(normalize_mobile(mobile))
	if not customer:
		frappe.throw(_("No customer has this mobile."))
	owner = customer_owner(customer)
	requester = frappe.utils.get_fullname(frappe.session.user)
	admins = _users_with(ADMIN_ROLE)
	for admin in admins:
		frappe.get_doc(
			{
				"doctype": "SP Task",
				"subject": _("{0} asks to take over customer {1} from {2}").format(
					requester, customer, frappe.utils.get_fullname(owner)
				),
				"task_type": "Reassign Request",
				"assigned_to": admin,
				"reference_doctype": "Customer",
				"reference_name": customer,
			}
		).insert(ignore_permissions=True)
	return len(admins)


def _sees_all_customers(user: str) -> bool:
	"""The admin can reassign directly, so a colleague's customer is not hidden from them."""
	return user == "Administrator" or bool({ADMIN_ROLE, "System Manager"} & set(frappe.get_roles(user)))


def _users_with(role: str) -> list[str]:
	users = frappe.get_all("Has Role", {"role": role, "parenttype": "User"}, pluck="parent")
	return frappe.get_all("User", {"name": ("in", users or [""]), "enabled": 1}, pluck="name")


@frappe.whitelist()
def followup_owners() -> list[dict]:
	"""The whole team (enabled system users): the choices for the case's follow-up owner and its
	co-followers (10-12-2026: whoever takes the request picks any colleague; one picked gets the
	follow-up role). `lead` marks the follow-up lead (SP Followup All, كاميليا), marketing's default."""
	frappe.has_permission(CASE, "create", throw=True)
	return team()


def team() -> list[dict]:
	"""The enabled system users: [{name, full_name, lead}]."""
	leads = set(_users_with(FOLLOWUP_ALL_ROLE))
	owners = frappe.get_all(
		"User",
		filters={"user_type": SYSTEM_USER, "enabled": 1, "name": ("not in", NOT_TEAM)},
		fields=["name", "full_name"],
		order_by="full_name asc",
	)
	for owner in owners:
		owner["lead"] = int(owner.name in leads)
	return owners


@frappe.whitelist(methods=["POST"])
def create_quote_request(request: dict | str) -> dict:
	"""Find or create the customer by mobile, then open a case in "Quote request".

	request: system_type, mobile, customer_name, tier, region (new customers), channel,
	follow_up_owner, co_followers (users, in order), location_text, geo, payment_method,
	site_visit_needed, request_notes,
	campaign (SP-52), lead (SP-51: the lead it came from), details ({fieldname: value}), loads ([{device, qty, watts, day_hours, night_hours}]),
	photos (optional: names of image Files the user has just uploaded, attached to the case) and
	indicative_inputs (optional, SP-49: the specs priced on the indicative page, recorded with
	their price on the case).
	"""
	frappe.has_permission(CASE, "create", throw=True)
	request = frappe.parse_json(request) if isinstance(request, str) else frappe._dict(request)
	if not request.get("system_type"):
		frappe.throw(_("Choose the system type first."), frappe.MandatoryError)
	mobile = normalize_mobile(request.get("mobile"))
	if not is_valid_mobile(mobile):
		frappe.throw(
			_("{0} is not a valid Egyptian mobile.").format(frappe.bold(request.get("mobile") or ""))
		)

	if request.get("channel") == MARKETING_CHANNEL and not request.get("source"):
		frappe.throw(_("A marketing request needs its source."), frappe.MandatoryError)
	details = clean_details(request.system_type, request.get("details"))
	check_loads(request.system_type, request.get("loads"))

	# the customer and the case are saved together or not at all
	frappe.db.savepoint("sp_quote_request")
	try:
		customer, new_customer = find_by_mobile(mobile), False
		if customer and customer_status(customer)[0] == COLLEAGUE:
			frappe.throw(
				_("This customer is followed up by {0}. Ask the admin to reassign them.").format(
					frappe.bold(frappe.utils.get_fullname(customer_owner(customer)))
				),
				frappe.PermissionError,
			)
		if not customer:
			if not cstr(request.get("customer_name")).strip():
				frappe.throw(_("Enter the customer's name: this mobile is new."), frappe.MandatoryError)
			customer = (
				frappe.get_doc(
					{
						"doctype": "Customer",
						"customer_name": cstr(request.customer_name).strip(),
						"sp_mobile": mobile,
						"sp_tier": request.get("tier") or None,
						"sp_region": request.get("region") or None,
					}
				)
				.insert()
				.name
			)
			new_customer = True

		owner = request.get("follow_up_owner") or _default_followup_owner()
		if request.get("follow_up_owner"):
			check_follower(owner)  # any member of the team; gives them the follow-up role (10-12-2026)
		case = frappe.get_doc(
			{
				"doctype": CASE,
				"customer": customer,
				"channel": request.get("channel"),
				"requested_by": frappe.session.user,
				"follow_up_owner": owner,
				# follower 2, 3 … in the order picked (co-followers, 9-12-2026)
				"co_followers": [{"user": u} for u in _user_list(request.get("co_followers"))],
				"source": request.get("source") or None,
				"campaign": request.get("campaign") or None,
				"system_types": [{"system_type": request.system_type}],
				"request_details": details,
				"site_visit_needed": cint(request.get("site_visit_needed")),
				"request_notes": request.get("request_notes"),
				"location_text": request.get("location_text"),
				"geo": request.get("geo"),
				"payment_method": request.get("payment_method") or None,
				"loads": request.get("loads") or [],
			}
		)
		if request.get("indicative_inputs"):
			# priced first on the indicative page (SP-49): the value, date and specs go on the case
			from smart_power.sp_quotes.indicative import record

			record(case, request.system_type, frappe.parse_json(request.indicative_inputs))
		case.insert()
		attach_photos(case, request.get("photos"))
		# from a marketing lead (SP-51): the lead points to its request
		from smart_power.sp_sales.leads import link_request

		link_request(request.get("lead"), case)
	except Exception:
		frappe.db.rollback(save_point="sp_quote_request")
		raise
	after_request(case)
	return {"case": case.name, "customer": customer, "new_customer": new_customer}


def _user_list(value) -> list[str]:
	"""Users from a list, or a JSON list, or a comma-separated text."""
	if not value:
		return []
	if isinstance(value, str):
		value = frappe.parse_json(value) if value.strip().startswith("[") else value.split(",")
	return [cstr(u).strip() for u in value if cstr(u).strip()]


def attach_photos(case, photos) -> None:
	"""Attach the request's photos to the case. Only the user's own unattached images qualify."""
	for name in photos or []:
		file = frappe.get_doc("File", name)
		if file.owner != frappe.session.user or file.attached_to_doctype or file.is_folder:
			frappe.throw(_("Photo {0} cannot be added to this request.").format(frappe.bold(file.file_name)))
		if not (mimetypes.guess_type(file.file_url or file.file_name or "")[0] or "").startswith("image/"):
			frappe.throw(_("{0} is not a photo.").format(frappe.bold(file.file_name)))
		file.attached_to_doctype, file.attached_to_name = CASE, case.name
		file.save(ignore_permissions=True)


def after_request(case) -> None:
	"""A saved request: tell the admins and quote creators, give each quote creator a
	"Quote Request" task (the first to take it closes the others, SP-48), and ask the
	installation managers for a site survey when one is needed (SP-95 adds the survey)."""
	from smart_power.notify import send

	subject = _("New quote request: {0} ({1})").format(case.customer_name or case.customer, case.name)
	send(
		"new_request",
		sorted(set(_users_with(ADMIN_ROLE)) | set(_users_with(QUOTE_CREATOR_ROLE))),
		CASE,
		case.name,
		subject,
		from_user=frappe.session.user,
	)
	for user in _users_with(QUOTE_CREATOR_ROLE):
		_task(
			case,
			QUOTE_REQUEST_TASK,
			user,
			_("Quote request: {0}").format(case.customer_name or case.customer),
		)
	if case.site_visit_needed:
		from smart_power.sp_site.site_survey import ask

		ask(case)  # the survey and its tasks (SP-95)


def hand_over_request(case) -> None:
	"""The request has a quote creator: the other "Quote Request" tasks close, and the quote
	creator keeps (or gets) their own."""
	open_tasks = frappe.get_all(
		"SP Task",
		filters={
			"reference_doctype": CASE,
			"reference_name": case.name,
			"task_type": QUOTE_REQUEST_TASK,
			"status": TASK_OPEN,
		},
		fields=["name", "assigned_to"],
	)
	for task in open_tasks:
		if task.assigned_to != case.quote_creator:
			frappe.db.set_value("SP Task", task.name, "status", TASK_CANCELLED)
	if not any(t.assigned_to == case.quote_creator for t in open_tasks):
		_task(
			case,
			QUOTE_REQUEST_TASK,
			case.quote_creator,
			_("Quote request: {0}").format(case.customer_name or case.customer),
		)


def _task(case, task_type: str, user: str, subject: str) -> None:
	frappe.get_doc(
		{
			"doctype": "SP Task",
			"subject": subject,
			"task_type": task_type,
			"assigned_to": user,
			"due_at": case.get("quote_due_at"),
			"reference_doctype": CASE,
			"reference_name": case.name,
		}
	).insert(ignore_permissions=True)


def _default_followup_owner() -> str | None:
	"""The person taking the request when they follow up customers; marketing hands its
	requests to كاميليا (the follow-up lead, SP Followup All) unless another owner is picked."""
	roles = frappe.get_roles()
	if FOLLOWUP_ROLE in roles:
		return frappe.session.user
	if MARKETING_ROLE in roles:
		leads = _users_with(FOLLOWUP_ALL_ROLE)
		return leads[0] if leads else None
	return None


def needs_loads(system_type: str | None) -> dict | None:
	"""The system type's load-table field, if it asks for one."""
	return next((f for f in request_fields(system_type) if f["fieldtype"] == LOAD_TABLE), None)


def check_loads(system_type: str | None, loads) -> None:
	"""A type whose load table is required needs at least one load line."""
	field = needs_loads(system_type)
	if field and cint(field.get("reqd")) and not loads:
		frappe.throw(_("{0} is required for this system type.").format(_label(field)), frappe.MandatoryError)


ROW_KEYS = ("fieldname", "label", "label_ar", "fieldtype", "reqd", REQD_UNLESS, "options")


def seed_request_fields() -> None:
	"""Give each seeded system type its request fields, unless the admin has set them already, so
	a deploy never overwrites the admin's own (SP-182)."""
	seeds = {k: v for k, v in defaults().get(META_KEY, {}).items() if not k.startswith("_")}
	for code, fields in seeds.items():
		name = frappe.db.get_value(LIST_VALUE, {"list_name": SYSTEM_TYPE_LIST, "code": code})
		if not name or META_KEY in _meta(name):
			continue
		doc = frappe.get_doc(LIST_VALUE, name)
		doc.set("request_fields", [{k: f.get(k) for k in ROW_KEYS if f.get(k) is not None} for f in fields])
		doc.flags.ignore_permissions = True
		doc.save()


def sync_request_fields(doc) -> None:
	"""SP List Value validate: a System Type's Request Fields table is what its quote request asks,
	kept in the Extra Data the form reads. A type set up before the table gets its rows from there."""
	if doc.list_name != SYSTEM_TYPE_LIST:
		return
	meta = _parse(doc.meta_json)
	before = None if doc.is_new() else doc.get_doc_before_save()
	had_rows = bool(before and before.get("request_fields"))
	# the Extra Data edited by hand (or a type set up before the table) wins over an unchanged table
	json_changed = meta.get(META_KEY) != (_parse(before.meta_json).get(META_KEY) if before else None)
	table_changed = _rows(doc) != (_rows(before) if before else [])
	if meta.get(META_KEY) and (
		(json_changed and not table_changed) or not (doc.get("request_fields") or had_rows)
	):
		doc.set(
			"request_fields",
			[
				{k: field.get(k) for k in ROW_KEYS if field.get(k) is not None}
				| {"label": field.get("label") or field.get("fieldname")}
				for field in meta[META_KEY]
			],
		)
	fields, seen = [], set()
	for row in doc.get("request_fields") or []:
		row.fieldname = row.fieldname or frappe.scrub(row.label or "")
		if not row.fieldname:
			frappe.throw(_("Request field row {0}: enter its label.").format(row.idx))
		if row.fieldname in seen:
			frappe.throw(_("Request field row {0}: {1} is already asked.").format(row.idx, row.label))
		if row.fieldtype not in FIELD_TYPES:
			frappe.throw(_("Request field row {0}: {1} is not a field type.").format(row.idx, row.fieldtype))
		if row.fieldtype == "Select" and not (row.options or "").strip():
			frappe.throw(_("Request field row {0}: enter its choices, one per line.").format(row.idx))
		if row.fieldtype == LIST and (row.options or "").strip() not in lists.list_names():
			frappe.throw(_("Request field row {0}: {1} is not a list.").format(row.idx, row.options or ""))
		seen.add(row.fieldname)
		field = {
			"fieldname": row.fieldname,
			"label": row.label,
			"fieldtype": row.fieldtype,
			"reqd": cint(row.reqd),
		}
		if row.label_ar:
			field["label_ar"] = row.label_ar
		if cint(row.reqd) and (row.get(REQD_UNLESS) or "").strip():
			field[REQD_UNLESS] = row.get(REQD_UNLESS).strip()
		if row.fieldtype in ("Select", LIST):
			field["options"] = row.options.strip()
		fields.append(field)
	if fields or had_rows or META_KEY in meta:
		meta[META_KEY] = fields
	doc.meta_json = json.dumps(meta, ensure_ascii=False) if meta else None


def _parse(raw) -> dict:
	return raw if isinstance(raw, dict) else (json.loads(raw) if raw else {})


def _rows(doc) -> list[tuple]:
	return [tuple(row.get(k) or None for k in ROW_KEYS) for row in doc.get("request_fields") or []]


def _meta(system_type: str) -> dict:
	raw = frappe.db.get_value(LIST_VALUE, system_type, "meta_json")
	if isinstance(raw, dict):
		return raw
	return json.loads(raw) if raw else {}


def _label(field: dict) -> str:
	if frappe.local.lang == "ar" and field.get("label_ar"):
		return field["label_ar"]
	return _(field.get("label") or field["fieldname"])
