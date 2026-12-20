"""قاعدة بيانات سمارت باور: the ten main sections and the folders inside each (Eng. Mohamed,
20-12-2026). The sections the site has are moved and named again by their folder on the device; the
folders no longer listed are deleted when empty."""

# the folders of the first sections (12-12-2026) that the main sections no longer list
DROPPED = (
	"solar/عقود وفواتير",
	"solar/قاعدة بيانات",
	"solar/شهادات ضمان",
	"power/NOTE",
	"power/NOTE/note power 2024",
	"power/NOTE/notes power 2021",
	"power/NOTE/notes power 2022",
	"power/NOTE/notes power 2023",
	"power/شركات",
	"power/شهادات اختبار",
	"power/قاعدة بيانات",
	"power/العدد والادوات المطلوبة",
	"شبكات ري وحفر ابار/notes",
	"شبكات ري وحفر ابار/قاعدة بيانات",
)


def execute():
	from smart_power.sp_core.library import arrange_sections

	kept = arrange_sections(DROPPED)
	if kept:
		print("Library folders kept, they hold files:", ", ".join(kept))
