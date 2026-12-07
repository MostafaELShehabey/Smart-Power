"""The pump template asks for the static water level and the way of irrigating, so the depth, the
design head, the flow and the strings are worked out from Eng. Mohamed's rules (new version)."""

from smart_power.sp_quotes.calc_templates import add_design_inputs


def execute():
	add_design_inputs()
