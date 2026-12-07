"""The pump station's technical and financial offer, laid out as Eng. Mohamed's approved offers.

    pump_offer(doc, rows, names) -> dict | None

Only for a quote that has a pump line. It follows the rules file (version 45, item 10) and the
offers on his Drive (e.g. «عرض سعر م أشرف أبو صديرة - طلمبة 50 حصان», 3-12-2026):

1. the client's data and a summary of the system (pump, motor, design head, expected flow, plant,
   panels, inverter);
2. first: the solar plant, items and quantities without unit prices, its total and the price a kW;
3. second: the motor, the pump and the well's fittings, with unit prices;
4. the grand total, in figures and in words;
5. the alternative offer: the full-stainless motor in place of the cast-iron-capped one;
6. the technical offer: the design basis, the pump's data, its performance table with the two
   points in bold (the installation depth and the design head) and its curve with the two points
   in red, the motor's data;
7. the general terms (payment, execution, validity, warranty, maintenance, what is not included,
   what the client provides) and the signatures.

Nothing here reads a cost, a profit or a margin.
"""

import re

import frappe
from frappe.model.document import Document
from frappe.utils import flt
from markupsafe import Markup

from smart_power.sp_core.printing import ar_words
from smart_power.sp_quotes import pump_design as pd
from smart_power.sp_quotes.formulas import excel_round
from smart_power.sp_stock.pump_curve import curve_of

PUMP, MOTOR, PANELS, INVERTER, PIPES = "pump", "motor", "panels", "inverter", "column_pipes"
MOTORS = "مواتير غاطس"
WATTS_PER_KW = 1000  # sp-allow-number: watts in a kilowatt
# the parts of the design head as the offer prints them (defaults.json pump_design)
_PARTS = pd.RULES["head_parts_m"]
FRICTION_M, ABOVE_GROUND_M = _PARTS["friction"], _PARTS["above_ground"]
NETWORK_M, PIVOT_M = _PARTS["network"], _PARTS["pivot"]
PRESENTED_BY = "سمارت باور للطاقة الشمسية والمقاولات"
SIGNED_BY = "م/ محمد سليمان"
PANEL_UOM = "لوح"
RPM = 2900  # sp-allow-number: two-pole motors at 50 Hz, as in the offers


def pump_offer(doc, rows, names: dict) -> dict | None:
	from smart_power.sp_quotes.engine import TEMPLATE, resolve_inputs
	from smart_power.sp_quotes.quote_calc import loads

	by_key = {r.get("sp_line_key"): r for r in rows if r.get("sp_line_key")}
	if PUMP not in by_key:
		return None
	values = loads(doc.get("sp_design_inputs"))
	if doc.get("sp_calc_template") and frappe.db.exists(TEMPLATE, doc.sp_calc_template):
		try:
			values = resolve_inputs(frappe.get_cached_doc(TEMPLATE, doc.sp_calc_template), values)
		except frappe.ValidationError:
			pass  # a draft whose inputs are incomplete still prints what it has
	if pd.applies(values):
		try:
			values, _picks, _notes = pd.derive(values)
		except frappe.ValidationError:
			pass

	pump_section = by_key[PUMP].get("sp_line_section")
	panels = by_key.get(PANELS)
	watt = _panel_watt(panels, values)
	# the panels line is priced by the watt; the offer counts panels, as Eng. Mohamed's offers do
	shown = [_as_panels(r, watt) if r is panels else r for r in rows if not r.get("sp_is_hidden")]
	solar = [r for r in shown if r.get("sp_line_section") != pump_section]
	well = [r for r in shown if r.get("sp_line_section") == pump_section]
	solar_lines = _lines(solar, names)
	well_lines = _lines(well, names)
	solar_total = sum(line["amount"] for line in solar_lines)
	well_total = sum(line["amount"] for line in well_lines)
	plant_kw = flt(panels.get("qty")) / WATTS_PER_KW if panels else 0.0
	total = flt(doc.get("rounded_total") or doc.get("grand_total"))

	depth, head = flt(values.get(pd.DEPTH)), flt(values.get(pd.HEAD))
	pump_code = by_key[PUMP].get("item_code")
	curve = curve_of(pump_code) if pump_code else []
	depth_flow = pd.flow_at(curve, depth)[0] if curve and depth else None
	# what the chosen pump gives at the design head, read on its table; the typed flow only without a table
	flow = flt(pd.flow_at(curve, head)[0]) if curve and head else 0.0
	flow = flow or flt(values.get(pd.FLOW))
	pump_item = _item(pump_code)
	motor_code = (by_key.get(MOTOR) or {}).get("item_code")
	motor_item = _item(motor_code)
	irrigation = values.get(pd.IRRIGATION) or (pd.DRIP if head - depth == pd.HEAD_OVER_DEPTH[pd.DRIP] else "")
	return frappe._dict(
		title=_title(values, plant_kw, solar_lines),
		client=_client(doc, values, depth, irrigation),
		cards=_cards(values, by_key, pump_item, motor_item, head, flow, plant_kw, watt),
		solar=frappe._dict(
			lines=solar_lines,
			total=solar_total,
			kw=flt(plant_kw, 3),  # sp-allow-number: three decimals
			per_kw=excel_round(solar_total / plant_kw, -1) if plant_kw else 0,
		),
		well=frappe._dict(lines=well_lines, total=well_total),
		total=total,
		words=ar_words(total),
		alternative=_alternative(doc, by_key, names, total),
		basis=_basis(depth, head, flow, irrigation),
		pump=_pump_data(pump_item, names.get(pump_code), curve, head, flow, depth, depth_flow),
		motor=_motor_data(motor_item, names.get(motor_code), values),
		has_solar=bool(solar_lines),
		signed_by=SIGNED_BY,
	)


def _lines(rows, names) -> list[dict]:
	from smart_power.sp_quotes.quote_print import print_lines

	return print_lines(rows, names)


def _item(code: str | None) -> frappe._dict:
	if not code:
		return frappe._dict()
	return (
		frappe.get_cached_value("Item", code, ["name", "item_name", "brand", "sp_hp", "sp_kw"], as_dict=True)
		or frappe._dict()
	)


def _title(values: dict, plant_kw: float, solar_lines: list) -> str:
	hp = f"{flt(values.get(pd.HP)):g}"
	if solar_lines and plant_kw:
		kw = flt(plant_kw, 3)  # sp-allow-number: three decimals
		return f"توريد وتركيب محطة طاقة شمسية قدرة {kw:g} ك.وات لتشغيل موتور وطلمبة غاطسة قدرة {hp} حصان ومشتملات البئر"
	return f"توريد وتركيب موتور وطلمبة غاطسة قدرة {hp} حصان ومشتملات البئر"


def _client(doc, values: dict, depth: float, irrigation: str) -> list[tuple[str, str]]:
	case = frappe.get_cached_doc("SP Case", doc.sp_case) if doc.get("sp_case") else frappe._dict()
	level = flt(values.get(pd.WATER_LEVEL))
	return [
		("السيد / العميل", doc.get("customer_name") or doc.get("party_name") or ""),
		("رقم الموبايل", doc.get("sp_customer_mobile") or case.get("mobile") or "—"),
		("الموقع", doc.get("sp_site") or case.get("location_text") or "—"),
		("وش المياه", f"{level:g} متر" if level else "—"),
		("عمق تركيب الغاطس", f"{depth:g} متر" if depth else "—"),
		("طريقة الاستخدام", _irrigation_text(irrigation)),
		("مقدم من", PRESENTED_BY),
	]


def _irrigation_text(irrigation: str) -> str:
	return {
		pd.DRIP: "الري بالتنقيط أو الرش",
		pd.BASIN: "التصريف في حوض / بركة",
		pd.PIVOT: "الري بالبيفوت",
	}.get(irrigation, "—")


def _size(code: str | None) -> str:
	found = re.search(r"-(\d+)(?:SD|D\.O\.L)?IN-", code or "", re.IGNORECASE)
	return f'{found.group(1)}"' if found else ""


def _panel_watt(panels, values: dict) -> float:
	"""The panel's watt from its code (PNL-JA-635), else the template's panel watt."""
	found = re.search(r"-(\d{3,4})(?:W)?$", (panels or {}).get("item_code") or "", re.IGNORECASE)
	return flt(found.group(1)) if found else flt(values.get(pd.PANEL_WATT))


def _as_panels(row, watt: float):
	"""The panels line counted in panels, at the price of one panel."""
	count = round(flt(row.get("qty")) / watt) if watt else 0
	if not count:
		return row
	# a frappe._dict answers None for any attribute, so hasattr(row, "as_dict") is no test
	line = frappe._dict(row.as_dict() if isinstance(row, Document) else row)
	line.update(qty=count, uom=PANEL_UOM, rate=flt(line.get("amount")) / count)
	return line


def _cards(values, by_key, pump_item, motor_item, head, flow, plant_kw, watt) -> list[tuple[str, str]]:
	cards = [
		("الطلمبة", f"{flt(values.get(pd.HP)):g} HP {(pump_item.get('brand') or '').title()}".strip()),
		(
			"الموتور",
			f"{flt(motor_item.get('sp_hp')):g} HP · {_size(motor_item.get('name'))}".strip(" ·")
			if motor_item
			else "—",
		),
		("الرفع التصميمي", f"{head:g} m" if head else "—"),
		("التصرف المتوقع", f"{flt(flow, 1):g} m³/h" if flow else "—"),
	]
	panels = by_key.get(PANELS)
	if panels and plant_kw:
		count = round(flt(panels.get("qty")) / watt) if watt else 0
		cards += [
			("قدرة المحطة", f"{flt(plant_kw, 3):g} kWp"),  # sp-allow-number: three decimals
			("الألواح", f"{count} x {watt:g} W" if count else "—"),
		]
	inverter = by_key.get(INVERTER)
	if inverter and inverter.get("item_code"):
		drive = _item(inverter.get("item_code"))
		cards.append(
			("الإنفرتر", f"{flt(drive.get('sp_kw')):g} kW {(drive.get('brand') or '').title()}".strip())
		)
	return cards


def _alternative(doc, by_key, names, total) -> dict | None:
	"""The full-stainless motor, an optional line, in place of the main motor."""
	motor = by_key.get(MOTOR)
	optional = [
		r
		for r in doc.get("sp_optional_lines") or []
		if r.get("item_code") and frappe.get_cached_value("Item", r.item_code, "item_group") == MOTORS
	]
	if not motor or not optional:
		return None
	alt = optional[0]
	price = flt(alt.get("amount")) or flt(alt.get("rate")) * flt(alt.get("qty") or 1)
	difference = price - flt(motor.get("amount"))
	alt_total = total + difference
	return frappe._dict(
		description=names.get(alt.item_code) or alt.get("item_name") or alt.item_code,
		price=price,
		difference=difference,
		total=alt_total,
		words=ar_words(alt_total),
	)


def _basis(depth: float, head: float, flow: float, irrigation: str) -> list[tuple[str, str]]:
	rows = [("مستوى نزول الطلمبة", f"{depth:g} م"), ("فقد الاحتكاك (تقريبي)", f"{FRICTION_M} م")]
	if irrigation == pd.PIVOT:
		rows.append(("ضغط البيفوت (4 بار)", f"{PIVOT_M} م"))
	else:
		if irrigation == pd.DRIP:
			rows.append(("ضغط الشبكة (2 بار)", f"{NETWORK_M} م"))
		rows.append(("الرفع فوق سطح الأرض", f"{ABOVE_GROUND_M} م"))
	rows.append(("الرفع التصميمي", f"{head:g} م"))
	rows.append(("التصرف المتوقع عند الرفع التصميمي", f"حوالي {flt(flow, 1):g} م³/ساعة" if flow else "—"))
	return rows


def _pump_data(item, name, curve, head, flow, depth, depth_flow) -> dict:
	model = re.search(r"SP\s*([\d.]+)\s*/\s*(\d+)", name or item.get("item_name") or "")
	table = sorted((flt(p.flow_m3h), flt(p.head_m)) for p in curve if flt(p.flow_m3h) > 0)
	marks = {}
	if depth_flow and depth:
		marks[flt(depth_flow, 1)] = ("مستوى التنزيل", depth)
	if flow and head:
		marks[flt(flow, 1)] = ("الرفع التصميمي", head)
	points = {f: (h, "") for f, h in table}
	for f, (label, h) in marks.items():
		points[f] = (h, label)
	shutoff = next((flt(p.head_m) for p in curve if flt(p.flow_m3h) == 0), None)
	specs = [
		("الطلمبة", name or item.get("item_name") or ""),
		(
			"قدرة الطلمبة",
			f"{flt(item.get('sp_kw')) or pd.pump_kw(item.get('sp_hp')):g} kW ({flt(item.get('sp_hp')):g} HP)",
		),
		("عدد المراحل", model.group(2) if model else "—"),  # sp-allow-number: regex group
		("الرفع عند زيرو تصرف", f"{shutoff:g} m" if shutoff else "—"),
		("الرفع التصميمي", f"{head:g} m" if head else "—"),
		("التصرف عند الرفع التصميمي", f"{flt(flow, 1):g} m³/h" if flow else "—"),
		("التصرف عند مستوى التنزيل", f"{flt(depth_flow, 1):g} m³/h" if depth_flow else "—"),
		("الخامات", "استانلس ستيل"),
		("السرعة", f"{RPM} rpm"),
	]
	return frappe._dict(
		specs=specs,
		table=[{"flow": f, "head": h, "label": label} for f, (h, label) in sorted(points.items())],
		svg=curve_svg(table, marks),
	)


def _motor_data(item, name, values) -> dict | None:
	if not item:
		return None
	hp = flt(item.get("sp_hp"))
	pump_hp = flt(values.get(pd.HP))
	power = f"{hp:g} حصان ({pd.pump_kw(hp):g} ك.وات)"
	if hp > pump_hp:
		power += f" بهامش أمان فوق قدرة الطلمبة ({pump_hp:g} حصان)"
	body = (
		"استانلس ستيل بالكامل"
		if (item.get("name") or "").upper().endswith(pd.STAINLESS)
		else "استانلس ستيل، والكاب العلوي والسفلي من الزهر (متاح بديل استانلس بالكامل - انظر العرض البديل)"
	)
	return frappe._dict(
		name=name or item.get("item_name") or "",
		specs=[
			("القدرة الاسمية", power),
			("الجهد / التردد / الأوجه", "380 V / 50 Hz / 3 Phase"),
			("السرعة", f"{RPM} لفة/دقيقة"),
			("درجة الحماية", "IP68"),
			("الجسم", body),
		],
	)


def curve_svg(table: list[tuple[float, float]], marks: dict) -> str:
	"""The pump's head-flow curve with each marked point in red and red lines down to the axes."""
	if len(table) < 2:  # sp-allow-number: a curve needs two points
		return ""
	w, h, left, bottom, top, right = 520, 300, 48, 36, 14, 14  # sp-allow-number: drawing size
	flows = [f for f, _ in table] + list(marks)
	heads = [hd for _, hd in table] + [hd for _, hd in marks.values()]
	f0, f1 = min(flows) * 0.9, max(flows) * 1.05  # sp-allow-number: margins around the curve
	h0, h1 = 0.0, max(heads) * 1.1  # sp-allow-number: margin above the curve

	def x(f):
		return left + (f - f0) / (f1 - f0) * (w - left - right)

	def y(hd):
		return h - bottom - (hd - h0) / (h1 - h0) * (h - bottom - top)

	path = " ".join(f"{x(f):.1f},{y(hd):.1f}" for f, hd in table)
	parts = [
		f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="100%" direction="ltr">',
		f'<line x1="{left}" y1="{h - bottom}" x2="{w - right}" y2="{h - bottom}" stroke="#1f4678"/>',
		f'<line x1="{left}" y1="{top}" x2="{left}" y2="{h - bottom}" stroke="#1f4678"/>',
		f'<polyline points="{path}" fill="none" stroke="#1f4678" stroke-width="2.5"/>',
		f'<text x="{w / 2}" y="{h - 6}" font-size="12" text-anchor="middle">Q (m³/h)</text>',  # sp-allow-number: drawing offsets
		f'<text x="12" y="{top + 10}" font-size="12">H (m)</text>',  # sp-allow-number: drawing offsets
	]
	for f, hd in table:
		parts.append(
			f'<text x="{x(f):.1f}" y="{h - bottom + 14}" font-size="10" text-anchor="middle">{f:g}</text>'  # sp-allow-number: drawing offsets
		)
		parts.append(f'<circle cx="{x(f):.1f}" cy="{y(hd):.1f}" r="2.5" fill="#1f4678"/>')
	for f, (_label, hd) in marks.items():
		cx, cy = x(f), y(hd)
		parts += [
			f'<line x1="{cx:.1f}" y1="{cy:.1f}" x2="{cx:.1f}" y2="{h - bottom}" stroke="#e03131" stroke-dasharray="4 3"/>',
			f'<line x1="{left}" y1="{cy:.1f}" x2="{cx:.1f}" y2="{cy:.1f}" stroke="#e03131" stroke-dasharray="4 3"/>',
			f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="5" fill="#e03131"/>',
			f'<text x="{cx + 7:.1f}" y="{cy - 7:.1f}" font-size="11" fill="#e03131" font-weight="bold">'  # sp-allow-number: drawing offsets
			f"{f:g} m³/h - {hd:g} m</text>",
		]
	parts.append("</svg>")
	return Markup("".join(parts))  # numbers and fixed labels only
