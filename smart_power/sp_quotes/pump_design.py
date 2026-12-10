"""The pump station's design, worked out from Eng. Mohamed's rules (rules file, version 45).

    derive(values) -> (values, picks, notes)

Runs before a pump template is priced, only for a template that has the irrigation input. Anything
the user typed is kept; only the empty inputs are worked out:

1. the installation depth: the depth typed, else the static water level + 25 m; then the nearest
   multiple of the pipe length (3 m plastic, 6 m seamless steel; a half rounds up). The rounded
   depth is the one the pipes, the cable and the rope are counted on (rules 2 and 5);
2. the design head: the depth + 15 m (basin), + 35 m (drip or sprinkler, the default) or + 45 m
   (pivot) (rule 2, version 39);
3. the pump: the power asked, or, when only the flow is asked (9-12-2026), the smallest power in
   the price list whose rule pump gives that flow at the design head. Shakti from 5.5 to 40 HP,
   Ferat above 40 up to 300 HP, a submersible model of exactly the pump's power whose table puts the design head at its best efficiency: in the middle of the
   table or to its left (its first flows), never past it (rule 2). The expected flow is the
   flow the pump gives at the design head, read on its curve;
4. the motor: the pump's brand, the pump's power below 50 HP and one size up from 50 HP; the main
   motor has cast-iron caps and the full-stainless one is the alternative (rule 3);
5. the inverter: Sanch S3100 380 V, the smallest at or above the pump's kW (rule 3);
6. the strings: 15 panels a string with each panel type in stock, then 16, so the panels come to
   1.4 to 1.5 times the pump's kW; else the nearest, with a warning (rule 6, version 40);
7. the well fittings (the reference sheet of 1-12-2026): the column pipes by the pipe size the
   flow needs at 2.5 m/s, heavy above 17 bar; the start, the end and the elbow of that size; the
   well-head flange 50 cm 15 mm; the cable's section by the HP and the run (one cable, DOL);
   the rope by the motor's HP. Each is the cheapest priced item of its kind; with none, the
   line waits for a pick by hand, with a note.

Nothing is saved: the values feed the template's formulas and the picks its lines, and the notes
say what was worked out so the user can check it.
"""

import math
import re
from itertools import pairwise

import frappe
from frappe import _
from frappe.utils import cint, flt
from frappe.utils.nestedset import get_descendants_of

from smart_power.sp_core.setup.seed import defaults
from smart_power.sp_quotes.formulas import mround, pump_kw
from smart_power.sp_stock.on_hand import on_hand
from smart_power.sp_stock.prices import COST, latest_price, price_lists
from smart_power.sp_stock.pump_curve import POINT

INFO, WARN = "info", "warn"
WATTS_PER_KW = 1000  # sp-allow-number: watts in a kilowatt
EPSILON = 0.001  # sp-allow-number: float tolerance on a drive's kW
TINY = 1e-9  # sp-allow-number: float tolerance on the panels' ratio

# inputs (template keys)
HP, DEPTH, WATER_LEVEL, IRRIGATION = "hp", "pump_depth", "water_level_m", "irrigation"
HEAD, FLOW, PIPE_TYPE = "required_head_m", "required_flow_m3h", "pipe_type"
STRINGS, PER_STRING, PANEL_WATT = "strings", "panels_per_string", "panel_watt"

# the rules' numbers live in defaults.json (pump_design), not here
RULES = defaults()["pump_design"]

# rule 2: depth when none is given, and the head above the depth for each way of irrigating
DEPTH_OVER_WATER_LEVEL = RULES["depth_over_water_level_m"]
STEEL = "حديد"
PIPE_LENGTH = {STEEL: RULES["pipe_length_m"]["steel"]}  # anything else is plastic
PLASTIC_PIPE_LENGTH = RULES["pipe_length_m"]["plastic"]
DRIP, BASIN, PIVOT = "تنقيط أو رش", "حوض أو بركة", "بيفوت"
HEAD_OVER_DEPTH = {
	BASIN: RULES["head_over_depth_m"]["basin"],
	DRIP: RULES["head_over_depth_m"]["drip"],
	PIVOT: RULES["head_over_depth_m"]["pivot"],
}

# rule 2: the design head sits in the middle of the pump's table or to its left
HALF = 0.5  # sp-allow-number: the very middle of the table
MIDDLE = RULES["middle_share"]  # share of the table's flow range: up to here counts as the middle or the left

# rules 1 and 3: the brand by the pump's power
SHAKTI, FERAT, SANCH = "SHAKTI", "FERAT", "SANCH"
BRAND_BY_HP = tuple(tuple(row) for row in RULES["brand_by_hp"])
MOTOR_UP_FROM_HP = RULES["motor_up_from_hp"]
CAST_IRON, STAINLESS = "-CI", "-SS"
PUMPS, MOTORS, DRIVES, PANELS = "طلمبات غاطس", "مواتير غاطس", "إنفرترات ودرايفات", "ألواح شمسية"
SANCH_380V = "-4T"  # Sanch S3100 three-phase 380 V models (the -2T ones are 220 V)


# rule 6: the panels' kW over the pump's kW, and the panels a string tried in order
RATIO_MIN, RATIO_MAX = RULES["panel_ratio"]
PER_STRING_TRIED = tuple(RULES["panels_per_string_tried"])

# rule 7: the well fittings, by the codes the item coding gives them (SP-165)
WELL = RULES["well_fittings"]
PIPE_FLOW = tuple(tuple(row) for row in WELL["pipe_flow_m3h"])
HEAVY_OVER_BAR = WELL["heavy_over_bar"]
METRES_PER_BAR = 10  # sp-allow-number: a bar of pressure is about 10 m of water
CABLE_SECTIONS = tuple(WELL["cable_sections_mm2"])
CABLE_MAX_M = tuple((row[0], tuple(row[1:])) for row in WELL["cable_max_m"])
FLANGE = WELL["flange"]
ROPE_MM_BY_HP = tuple(tuple(row) for row in WELL["rope_mm_by_hp"])
PIPES, CABLES, FITTINGS, ACCESSORIES = "مواسير", "كابلات", "مشتملات البئر", "إكسسوارات"
CABLE_ALLOWANCE = "cable_allowance"


def applies(values: dict) -> bool:
	return IRRIGATION in values


def derive(values: dict) -> tuple[dict, dict, list]:
	"""The values with the empty design inputs worked out, the items to pick and the notes."""
	if not applies(values):
		return values, {}, []
	values, picks, notes = dict(values), {}, []
	hp = flt(values.get(HP))

	depth = install_depth(values, notes)
	values[DEPTH] = depth
	if not flt(values.get(HEAD)):
		irrigation = values.get(IRRIGATION) or DRIP
		values[HEAD] = depth + HEAD_OVER_DEPTH.get(irrigation, HEAD_OVER_DEPTH[DRIP])
		notes.append(
			note(
				"pump",
				INFO,
				_("Design head {0} m = depth {1} m + {2} m ({3}).").format(
					f"{values[HEAD]:g}", f"{depth:g}", f"{values[HEAD] - depth:g}", irrigation
				),
			)
		)

	if not hp:
		# the flow asked instead of the power (9-12-2026): the smallest pump that gives it
		if not flt(values.get(FLOW)):
			frappe.throw(
				_("Enter the pump power or the required flow."), frappe.MandatoryError, title=_("Pump power")
			)
		hp = hp_for_flow(flt(values[FLOW]), flt(values[HEAD]), notes)
		values[HP] = hp
		if not hp:
			return values, picks, notes  # nothing is sized without a power: the note says so

	brand = brand_for(hp) if hp else None
	if hp and not brand:
		notes.append(
			note("pump", WARN, _("No default brand for {0} HP: ask Eng. Mohamed.").format(f"{hp:g}"))
		)
	elif brand:
		pump = pick_pump(hp, brand, flt(values[HEAD]), notes)
		if pump:
			picks["pump"] = pump["item_code"]
			if not flt(values.get(FLOW)):
				values[FLOW] = pump["flow"]
			motor = pick_motor(hp, brand, pump["diameter"])
			if motor:
				picks["motor"] = motor
				if frappe.db.exists("Item", motor.replace(CAST_IRON, STAINLESS)):
					picks["stainless_motor"] = motor.replace(CAST_IRON, STAINLESS)
	drive = pick_drive(pump_kw(hp))
	if drive:
		picks["inverter"] = drive
	picks.update(well_fittings(values, hp, notes))

	if not cint(values.get(STRINGS)):
		size_strings(values, hp, notes)
	return values, picks, notes


# --- depth and head -------------------------------------------------------------------------


def install_depth(values: dict, notes: list) -> float:
	"""The installation depth, rounded to the pipe length (a half rounds up)."""
	typed, level = flt(values.get(DEPTH)), flt(values.get(WATER_LEVEL))
	if not typed and not level:
		frappe.throw(
			_("Enter the pump depth or the static water level."), frappe.MandatoryError, title=_("Pump depth")
		)
	depth = typed or level + DEPTH_OVER_WATER_LEVEL
	step = PIPE_LENGTH.get(values.get(PIPE_TYPE), PLASTIC_PIPE_LENGTH)
	rounded = mround(depth, step)
	if not typed:
		notes.append(
			note(
				"pump",
				INFO,
				_("Pump depth {0} m = water level {1} m + {2} m.").format(
					f"{rounded:g}", f"{level:g}", DEPTH_OVER_WATER_LEVEL
				),
			)
		)
	if rounded != depth:
		notes.append(
			note(
				"pump",
				INFO,
				_("Depth {0} m rounded to {1} m, a multiple of the {2} m pipe.").format(
					f"{depth:g}", f"{rounded:g}", step
				),
			)
		)
	return rounded


def brand_for(hp: float) -> str | None:
	return next((brand for low, high, brand in BRAND_BY_HP if low <= flt(hp) <= high), None)


# --- the pump -------------------------------------------------------------------------------


def flow_at(points, head: float) -> tuple[float | None, float | None]:
	"""(flow, share of the table) where the curve gives the head. The share is 0 at the table's
	first flow and 1 at its last; below 0 or above 1 the head is outside the table. The zero-flow
	point (the shut-off head) is not part of the table."""
	table = sorted(
		(flt(p.get("flow_m3h")), flt(p.get("head_m"))) for p in points if flt(p.get("flow_m3h")) > 0
	)
	if len(table) < 2:  # sp-allow-number: a curve needs two points
		return None, None
	low, high = table[0][0], table[-1][0]
	if head > table[0][1]:
		return None, -1.0
	if head < table[-1][1]:
		return None, 2.0  # sp-allow-number: any share past the table's end
	for (f1, h1), (f2, h2) in pairwise(table):
		if h2 <= head <= h1:
			flow = f1 if h1 == h2 else f1 + (h1 - head) / (h1 - h2) * (f2 - f1)
			return flt(flow, 1), (flow - low) / (high - low)
	return None, None


def pump_powers() -> list[float]:
	"""The powers of the submersible pumps in the price list, smallest first: the request's choices
	(9-12-2026) and the powers tried when only the flow is asked."""
	if not frappe.db.exists("Item Group", PUMPS):
		return []
	groups = [PUMPS, *get_descendants_of("Item Group", PUMPS)]
	items = frappe.get_all(
		"Item", {"item_group": ("in", groups), "disabled": 0, "sp_hp": (">", 0)}, ["name", "sp_hp"]
	)
	return sorted({flt(i.sp_hp) for i in items if "-SP" in i.name.upper()})


def hp_for_flow(flow: float, head: float, notes: list) -> float:
	"""The smallest power whose rule pump gives the flow at the design head; 0 when none does."""
	for hp in pump_powers():
		brand = brand_for(hp)
		pump = pick_pump(hp, brand, head, []) if brand else None
		if pump and flt(pump.flow) >= flow:
			notes.append(
				note(
					"pump",
					INFO,
					_("Pump power {0} HP: the smallest pump that gives {1} m³/h at {2} m.").format(
						f"{hp:g}", f"{flow:g}", f"{head:g}"
					),
				)
			)
			return hp
	notes.append(
		note(
			"pump",
			WARN,
			_("No pump in the price list gives {0} m³/h at {1} m: enter the pump power.").format(
				f"{flow:g}", f"{head:g}"
			),
		)
	)
	return 0


def submersibles(hp: float, brand: str) -> list:
	"""The brand's submersible pumps (model SP …) of exactly this power."""
	groups = [PUMPS, *get_descendants_of("Item Group", PUMPS)]
	items = frappe.get_all(
		"Item",
		{"item_group": ("in", groups), "disabled": 0, "brand": brand, "sp_hp": flt(hp)},
		["name", "item_name"],
		order_by="name asc",
	)
	return [i for i in items if "-SP" in i.name.upper()]


def pick_pump(hp: float, brand: str, head: float, notes: list) -> dict | None:
	"""The pump whose table puts the design head in its middle or to its left; else, of those that
	reach it, the one nearest the middle."""
	items = submersibles(hp, brand)
	points = {}
	for p in frappe.get_all(
		POINT, {"parent": ("in", [i.name for i in items] or [""])}, ["parent", "flow_m3h", "head_m"]
	):
		points.setdefault(p.parent, []).append(p)
	inside = []
	for item in items:
		flow, share = flow_at(points.get(item.name, []), head)
		if flow is not None:
			inside.append(frappe._dict(item_code=item.name, name=item.item_name, flow=flow, share=share))
	if not inside:
		notes.append(
			note(
				"pump",
				WARN,
				_("No {0} {1} HP pump has {2} m inside its table: pick the pump by hand.").format(
					brand, f"{hp:g}", f"{head:g}"
				),
			)
		)
		return None
	left = [p for p in inside if p.share <= MIDDLE]
	best = min(left, key=lambda p: abs(p.share - HALF)) if left else min(inside, key=lambda p: p.share)
	if not left:
		notes.append(
			note(
				"pump",
				WARN,
				_("{0}: {1} m falls past the middle of its table: check it with Eng. Mohamed.").format(
					best.item_code, f"{head:g}"
				),
			)
		)
	notes.append(
		note(
			"pump",
			INFO,
			_("Pump {0}: {1} m³/h at {2} m ({3}% along its table).").format(
				best.item_code, f"{best.flow:g}", f"{head:g}", round(best.share * 100)
			),
		)
	)
	best.diameter = diameter(best.name)
	return best


def diameter(item_name: str | None) -> str | None:
	"""The pump's size in inches from its name, e.g. «… 8'' موديل SP 72/09» gives 8."""
	found = re.search(r"(\d+)\s*(?:''|\"|”|بوصة)", item_name or "")
	return found.group(1) if found else None


def pick_motor(hp: float, brand: str, size: str | None) -> str | None:
	"""The brand's cast-iron-capped motor: the pump's power below 50 HP, one size up from 50 HP,
	the pump's diameter when there is a choice."""
	motors = frappe.get_all(
		"Item",
		{"item_group": MOTORS, "disabled": 0, "brand": brand, "name": ("like", f"%{CAST_IRON}")},
		["name", "sp_hp"],
		order_by="sp_hp asc, name asc",
	)
	if flt(hp) >= MOTOR_UP_FROM_HP:
		bigger = sorted({flt(m.sp_hp) for m in motors if flt(m.sp_hp) > flt(hp)})
		power = bigger[0] if bigger else None
	else:
		power = flt(hp)
	sized = [m.name for m in motors if flt(m.sp_hp) == power]
	same_size = [m for m in sized if size and f"-{size}IN-" in m.upper()] or sized
	priced = set(
		frappe.get_all(
			"Item Price",
			{"item_code": ("in", same_size or [""]), "price_list": price_lists().get(COST) or ""},
			pluck="item_code",
		)
	)
	return next((m for m in same_size if m in priced), next(iter(same_size), None))


def pick_drive(kw: float) -> str | None:
	"""Sanch S3100 380 V, the smallest at or above the pump's kW."""
	drives = frappe.get_all(
		"Item",
		{"item_group": DRIVES, "disabled": 0, "brand": SANCH, "sp_kw": (">=", flt(kw) - EPSILON)},
		["name", "sp_kw"],
		order_by="sp_kw asc, name asc",
	)
	return next((d.name for d in drives if SANCH_380V in d.name.upper()), None)


# --- the well fittings ---------------------------------------------------------------------


def well_fittings(values: dict, hp: float, notes: list) -> dict:
	"""The column pipes, the start, the end, the elbow, the flange, the cable and the rope."""
	picks = {}

	def pick(line_key: str, group: str, patterns: list[str], what: str) -> None:
		item = cheapest(group, patterns)
		if item:
			picks[line_key] = item
		else:
			notes.append(
				note(line_key, WARN, _("No priced {0} in {1}: pick it by hand.").format(what, group))
			)

	size = pipe_size(flt(values.get(FLOW)))
	if size:
		bar = flt(values.get(HEAD)) / METRES_PER_BAR
		heavy = bar > HEAVY_OVER_BAR
		n = f"{size:g}"
		if values.get(PIPE_TYPE) == STEEL:
			pipes = [rf"PIP-GEN-IRON-{n}IN-[\d.]+MM"]
		else:
			pipes = [
				rf"PIP-(?!GEN-|MISR)[A-Z]+-{n}IN-\d+BAR-(SUPER)?HEAVY"
				if heavy
				else rf"PIP-(?!GEN-|MISR)[A-Z]+-{n}IN-\d+BAR"
			]
		pick("column_pipes", PIPES, pipes, _("{0} inch pipe").format(n))
		heavy_first = (
			[rf"WFT-GEN-START-{n}X{n}-26BAR-IRON-HV", rf"WFT-GEN-START-{n}X{n}-IRON-HV"]
			if heavy
			else [rf"WFT-GEN-START-{n}X{n}-IRON"]
		)
		pick(
			"well_start",
			FITTINGS,
			[*heavy_first, rf"WFT-GEN-START-{n}X{n}(-26BAR)?-IRON(-HV)?"],
			_("{0}/{0} start").format(n),
		)
		heavy_first = (
			[rf"WFT-GEN-END-{n}-26BAR-IRON-HV", rf"WFT-GEN-END-{n}-IRON-HV"]
			if heavy
			else [rf"WFT-GEN-END-{n}-IRON"]
		)
		pick(
			"well_end",
			FITTINGS,
			[*heavy_first, rf"WFT-GEN-END-{n}(-26BAR)?-IRON(-HV)?"],
			_("{0} inch end").format(n),
		)
		pick("elbow", FITTINGS, [rf"WFT-GEN-ELBOW-{n}"], _("{0} inch elbow").format(n))
		notes.append(
			note(
				"column_pipes",
				INFO,
				_(
					"{0} inch pipes: {1} m³/h at 2.5 m/s; {2} bar, {3}. The start is taken as {0}/{0}: check the pump's outlet."
				).format(n, f"{flt(values.get(FLOW)):g}", f"{bar:.1f}", _("heavy") if heavy else _("normal")),
			)
		)
	pick("flange", FITTINGS, [re.escape(FLANGE)], FLANGE)

	run = flt(values.get(DEPTH)) + flt(values.get(CABLE_ALLOWANCE))
	section = cable_section(hp, run)
	if section:
		pick("cable", CABLES, [rf"CBL-[A-Z]+-3X{section:g}MM"], f"3x{section:g}")
		notes.append(
			note(
				"cable",
				INFO,
				_("Cable 3x{0}: {1} m at {2} HP (one cable, DOL).").format(
					f"{section:g}", f"{run:g}", f"{hp:g}"
				),
			)
		)
	else:
		notes.append(
			note(
				"cable",
				WARN,
				_("No single cable carries {0} HP over {1} m: pick it by hand.").format(
					f"{hp:g}", f"{run:g}"
				),
			)
		)

	rope = next((mm for up_to, mm in ROPE_MM_BY_HP if flt(hp) <= up_to), None)
	if rope:
		pick("rope", ACCESSORIES, [rf"ACC-GEN-ROPE-{rope:g}MM"], _("{0} mm rope").format(f"{rope:g}"))
	return picks


def pipe_size(flow: float) -> float | None:
	"""The smallest pipe (inches) that carries the flow at 2.5 m/s."""
	if not flow:
		return None
	return next((inches for inches, most in PIPE_FLOW if flow <= most), None)


def cable_section(hp: float, run: float) -> float | None:
	"""The smallest section (mm²) of one cable that carries the HP over the run: the table's row of
	the HP, or the next one up."""
	row = next((runs for row_hp, runs in CABLE_MAX_M if flt(hp) <= row_hp), None)
	if not row:
		return None
	return next((s for s, most in zip(CABLE_SECTIONS, row, strict=True) if most and most >= run), None)


def cheapest(group: str, patterns: list[str]) -> str | None:
	"""The first pattern's cheapest item with a P1 price (the item codes, SP-165)."""
	groups = [group, *get_descendants_of("Item Group", group)]
	codes = frappe.get_all("Item", {"item_group": ("in", groups), "disabled": 0}, pluck="name")
	for pattern in patterns:
		priced = []
		for code in codes:
			if re.fullmatch(pattern, code.upper()):
				price = latest_price(code, COST)
				if price and flt(price.rate):
					priced.append((flt(price.rate), code))
		if priced:
			return min(priced)[1]
	return None


# --- the strings ----------------------------------------------------------------------------


def stock_panels(default_watt: float) -> list[tuple[str, float]]:
	"""The panels in stock (the «خردوات» sheet), the default panel first; with none in stock, the
	smallest panel at or above the default watts."""
	panels = frappe.get_all(
		"Item",
		{"item_group": PANELS, "disabled": 0, "sp_watt": (">", 0)},
		["name", "sp_watt"],
		order_by="sp_watt asc",
	)
	stock = on_hand([p.name for p in panels])
	held = [(p.name, flt(p.sp_watt)) for p in panels if stock.get(p.name, {}).get("company", 0) > 0]
	if not held:
		held = [next(((p.name, flt(p.sp_watt)) for p in panels if flt(p.sp_watt) >= flt(default_watt)), None)]
		held = [h for h in held if h]
	return sorted(held, key=lambda p: (p[1] != flt(default_watt), p[1]))


def strings_for(kw: float, panels: list[tuple[str, float]]) -> dict | None:
	"""15 panels a string with each panel in turn, then 16, until the panels come within 1.4 to
	1.5 times the pump's kW; else the nearest (fits = False)."""
	low, high = RATIO_MIN * kw, RATIO_MAX * kw
	nearest = None
	for per_string in PER_STRING_TRIED:
		for code, watt in panels:
			string_kw = per_string * watt / WATTS_PER_KW
			for strings in sorted({max(1, math.floor(low / string_kw)), math.ceil(low / string_kw)}):
				plant = strings * string_kw
				option = frappe._dict(
					item_code=code,
					watt=watt,
					per_string=per_string,
					strings=strings,
					kw=plant,
					ratio=plant / kw,
				)
				if low - TINY <= plant <= high + TINY:
					option.fits = True
					return option
				gap = min(abs(plant - low), abs(plant - high))
				if nearest is None or gap < nearest.gap:
					nearest = frappe._dict(option, gap=gap, fits=False)
	return nearest


def size_strings(values: dict, hp: float, notes: list) -> None:
	kw = pump_kw(hp)
	option = strings_for(kw, stock_panels(values.get(PANEL_WATT)))
	if not option:
		return
	values[STRINGS], values[PER_STRING], values[PANEL_WATT] = option.strings, option.per_string, option.watt
	message = _("{0} strings x {1} panels of {2} W = {3} kW, {4} times the pump's {5} kW.").format(
		option.strings,
		option.per_string,
		f"{option.watt:g}",
		f"{option.kw:g}",
		f"{option.ratio:.2f}",
		f"{kw:g}",
	)
	if not option.fits:
		message += " " + _("Outside 1.4 to 1.5: the nearest; check it with Eng. Mohamed.")
	elif option.per_string > PER_STRING_TRIED[0]:
		message += " " + _("16 a string: check the string's cold Voc against the inverter.")
	notes.append(note("panels", INFO if option.fits else WARN, message))


def note(line_key: str, level: str, message: str) -> dict:
	return {"line_key": line_key, "level": level, "message": message}
