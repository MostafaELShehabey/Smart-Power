// App shell (SP-37): "+ New" and My Tasks in the dock, beside Frappe's search and bell.
// "+ New" lists only what this user may start (smart_power.shell.get_new_menu); My Tasks shows how
// many tasks wait now and follows every change at once (realtime sp_tasks, from the task inbox).
frappe.provide("smart_power.shell");

// every opening of the program starts with the menu on the right open (Eng. Mohamed, 21-12-2026): Frappe keeps
// a menu closed by hand closed on the device for good; now it stays closed only until the program is opened
// again. Read before the desk draws its sidebar, as this file loads first.
try {
	localStorage.removeItem("desk-sidebar-collapsed");
} catch (e) {
	// the browser keeps nothing (private window): the menu opens anyway
}

smart_power.shell = {
	API: "smart_power.shell",
	INBOX: "/desk/smart-power/sp-task-inbox",

	init() {
		const $utilities = $(".dock-utilities");
		if (!$utilities.length || $utilities.find(".sp-dock-new").length) return;
		const icon = (name) => `<span class="dock-item-icon">${frappe.utils.icon(name, "sm")}</span>`;
		this.$new = $(`<button class="dock-item sp-dock-new" aria-label="${__("New")}" title="${__("New")}">
			${icon("add")}</button>`).on("click", (e) => this.toggle_menu(e));
		this.$tasks = $(`<button class="dock-item sp-dock-tasks" aria-label="${__("My Tasks")}" title="${__("My Tasks")}">
			${icon("check")}<span class="sp-dock-count hidden" aria-live="polite"></span></button>`).on("click", () =>
			frappe.set_route(this.INBOX)
		);
		$utilities.append(this.$new, this.$tasks);
		this.refresh_counts();
		frappe.realtime.on("sp_tasks", () => this.refresh_counts());
		frappe.realtime.on("sp_counts", () => this.refresh_counts());
		// an action in the inbox on this page (realtime covers the other tabs and other users' changes)
		$(document).on("sp_tasks_changed", () => this.refresh_counts());
	},

	async refresh_counts() {
		const { message } = await frappe.call({ method: `${this.API}.get_counts`, type: "GET" });
		const { tasks = 0, notifications = 0, staff = 0 } = message || {};
		this.counts = { tasks, notifications, staff, all: tasks + notifications };
		this.draw_counts();
	},

	// the waiting tasks, the unread notifications, or both (the menu's row of all of them)
	draw_counts() {
		if (!this.counts) return;
		$(".sp-dock-count").each((i, badge) => {
			const count = this.counts[badge.dataset.count || "tasks"];
			$(badge)
				.text(count > 99 ? "99+" : count) // sp-allow-number: the badge's widest number
				.toggleClass("hidden", !count);
		});
	},

	async toggle_menu(e) {
		e.stopPropagation();
		if (this.$menu) return this.close_menu();
		const { message: actions } = await frappe.call(`${this.API}.get_new_menu`);
		const esc = frappe.utils.escape_html;
		this.$menu = $(`<div class="sp-new-menu dropdown-menu show" role="menu"></div>`).appendTo("body");
		if (!actions.length) {
			$(`<span class="dropdown-item text-muted">${esc(__("Nothing to start here."))}</span>`).appendTo(this.$menu);
		}
		actions.forEach((a) =>
			$(`<a class="dropdown-item" role="menuitem" href="#">${esc(a.label)}</a>`)
				.on("click", (ev) => {
					ev.preventDefault();
					this.close_menu();
					this.start(a);
				})
				.appendTo(this.$menu)
		);
		// beside the button pressed: the dock's, or the one in the single menu (the dock is hidden then)
		const rect = e.currentTarget.getBoundingClientRect();
		const rtl = frappe.utils.is_rtl();
		this.$menu.css({
			position: "fixed",
			top: rect.top,
			[rtl ? "right" : "left"]: rtl ? window.innerWidth - rect.left + 8 : rect.right + 8, // sp-allow-number: gap px
		});
		$(document).one("click", () => this.close_menu());
	},

	close_menu() {
		this.$menu && this.$menu.remove();
		this.$menu = null;
	},

	start(action) {
		if (action.kind === "page") return frappe.set_route(action.target);
		if (action.kind === "new") return frappe.new_doc(action.target);
		if (action.target === "transfer") return smart_power.transfer_dialog({});
		if (action.target === "payment") {
			// a payment is recorded on a station: pick it first
			const d = new frappe.ui.Dialog({
				title: __("Payment on a Station"),
				fields: [{ fieldname: "station", fieldtype: "Link", options: "SP Station", label: __("Station"), reqd: 1 }],
				primary_action_label: __("Next"),
				primary_action: (v) => {
					d.hide();
					smart_power.record_payment_dialog({ station: v.station });
				},
			});
			d.show();
		}
	},
};

$(document).on("app_ready", () => smart_power.shell.init());
$(document).on("page-change", () => smart_power.shell.init());

// One menu (Eng. Mohamed, 20-12-2026): Frappe shows the menus as icons only in the dock, with the open
// menu's items in a second column beside it, and a name shows only under the mouse. Here the dock is
// hidden and the sidebar becomes one list of names, in his order (26-12-2026): the company's page, the
// tasks with the notifications and the follow-up as one row, + New, my profile, help, the price list,
// the database, then the dock's menus in the dock's order. A menu with screens inside it has an arrow:
// a press shows them under it and another hides them, without leaving the page. A menu that is one
// screen opens it.
smart_power.menu = {
	TRIES: 40, // sp-allow-number: times it looks for the sidebar and the dock on a fresh load
	WAIT: 250, // sp-allow-number: ms between two looks
	// The program's own menu is not one to open (Eng. Mohamed, 26-12-2026: nothing inside something): its
	// screens are rows of their own, always at hand.
	HOME: "Smart Power",
	HOME_PAGE: "sp-home",
	SHORTCUTS: ["sp-profile", "sp-help", "sp-price-list", "sp-library"],
	OPEN: "sp-menu-open", // the menus left open, kept on the device

	init() {
		if (!document.querySelector(".body-sidebar-container")) return;
		this.keep_our_menus();
		// Frappe draws the sidebar again for each menu, and moves "active" between the dock's buttons
		if (!this.observer) {
			this.observer = new MutationObserver(() => this.queue());
			// from one report to another there is no new page: the open screen's mark moves by the route
			frappe.router.on("change", () => this.queue());
		}
		this.init_observer();
		this.draw();
		this.retry();
	},

	// A screen that one of our menus lists opens in that menu, also from an address that names ERPNext's
	// (desk/selling/quotation, a saved link): there its menus took the place of all of ours.
	keep_our_menus() {
		const sidebar = frappe.app.sidebar;
		if (!sidebar || !sidebar.shell_for_route || sidebar.sp_keeps_menus) return;
		sidebar.sp_keeps_menus = true;
		const ours = new Set(((frappe.boot.dock || {}).smart_power || []).map((row) => row.link_to));
		const shell_for_route = sidebar.shell_for_route;
		sidebar.shell_for_route = function (route) {
			const shell = shell_for_route.call(this, route);
			if (ours.has(shell)) return shell;
			const own = this.canonical_shell_for(route);
			return ours.has(own) ? own : shell;
		};
		sidebar.refresh(); // the page open now was placed before this
	},

	items_of(group) {
		return ((frappe.boot.module_sidebars || {})[group] || {}).items || [];
	},

	// with the menu in the address: the page alone would stay in the menu open now
	address(group, page) {
		return `/desk/${frappe.router.slug(group)}/${page}`;
	},

	// Whether this screen of a menu is the one open now
	is_open(item) {
		const [view, name] = frappe.get_route();
		if (item.link_type === "Page") return view === item.link_to;
		if (item.link_type === "Report") return view === "query-report" && name === item.link_to;
		return ["List", "Form", "Tree"].includes(view) && name === item.link_to;
	},

	row(icon, label, press) {
		return $(`<a href="#" class="sp-menu" role="button"></a>`)
			.append(
				$(`<span class="dock-item-icon"></span>`).html(icon),
				$(`<span class="sp-menu-label sidebar-item-label"></span>`).text(label)
			)
			.on("click", (e) => {
				e.preventDefault();
				press(e);
			});
	},

	go(address) {
		frappe.set_route(address);
		if (frappe.is_mobile()) frappe.app.sidebar.close(); // on a phone the menu covers the page
	},

	// these screens of the program's own menu, as rows; `label` instead of the screen's own name
	shortcuts(screens, label) {
		const items = this.items_of(this.HOME);
		return screens
			.map((screen) => items.find((item) => item.link_to === screen))
			.filter(Boolean)
			.map((item) =>
				this.row(frappe.utils.icon(item.icon, "sm"), label || __(item.label), () =>
					this.go(this.address(this.HOME, item.link_to))
				).toggleClass("active", this.is_open(item))
			);
	},

	// The tasks, the notifications and the follow-up as one row (smart_power.work)
	work_row() {
		const row = this.row(frappe.utils.icon("list-checks", "sm"), __("Tasks and Follow-up"), () =>
			this.go(this.address(this.HOME, "sp-task-inbox"))
		);
		row.toggleClass("active", smart_power.work.tabs().some(({ item }) => this.is_open(item)));
		return row.append(`<span class="sp-dock-count hidden" data-count="all" aria-live="polite"></span>`);
	},

	// «مهام الموظفين» (Eng. Mohamed, 30-12-2026): a row of its own, clear to see. The admin's has the
	// tasks of all and counts what waits for the tick; each employee's has their own not finished yet
	staff_row() {
		const reviewer = ["SP Admin", "System Manager", "SP Project Manager"].some((role) => frappe.user.has_role(role));
		const label = reviewer ? __("Staff Tasks") : __("Tasks Asked of Me");
		return this.shortcuts(["sp-staff-tasks"], label).map((row) =>
			row
				.addClass("sp-menu-staff")
				.append(`<span class="sp-dock-count hidden" data-count="staff" aria-live="polite"></span>`)
		);
	},

	opened() {
		try {
			return JSON.parse(localStorage.getItem(this.OPEN)) || [];
		} catch (e) {
			return this.open_now || []; // the browser keeps nothing: until the page is loaded again
		}
	},

	toggle(group) {
		const open = this.opened();
		this.open_now = open.includes(group) ? open.filter((name) => name !== group) : [...open, group];
		try {
			localStorage.setItem(this.OPEN, JSON.stringify(this.open_now));
		} catch (e) {
			// kept in open_now
		}
		this.draw();
	},

	// The screens inside a menu, under its row
	screens(group) {
		const $list = $(`<div class="sp-menu-items"></div>`);
		this.items_of(group).forEach((item) => {
			if (item.type !== "Link") {
				$(`<div class="sp-menu-section"></div>`).text(__(item.label)).appendTo($list);
				return;
			}
			const address = frappe.ui.sidebar_item.get_route(item, false, group);
			if (!address) return;
			$(`<a class="sp-menu-item"></a>`)
				.attr("href", address)
				.toggleClass("active", this.is_open(item))
				.text(__(item.label))
				.on("click", () => {
					// returns nothing: a handler that returns false keeps the link from opening
					if (frappe.is_mobile()) frappe.app.sidebar.close();
				})
				.appendTo($list);
		});
		return $list;
	},

	// The screen of a menu that is one screen of its own name (the quotes; Eng. Mohamed, 24-12-2026):
	// pressing the menu opens it, and it is not written again under it.
	own_screen(group, label) {
		const links = this.items_of(group).filter((item) => item.type === "Link");
		const one = links.length === 1 && links[0];
		if (!one || one.link_type !== "Page" || __(one.label) !== label) return null;
		return this.address(group, one.link_to);
	},

	// A form opened directly (a link, a refresh) gets its dock's buttons after its sidebar, and
	// nothing in the sidebar changes after that: the menu was never drawn there. Until it has been
	// drawn once, look again; later changes are the observer's.
	retry(tries = 0) {
		if (this.key !== undefined || this.retrying || tries >= this.TRIES) return;
		this.retrying = setTimeout(() => {
			this.retrying = null;
			this.init_observer();
			this.draw();
			this.retry(tries + 1);
		}, this.WAIT);
	},

	queue() {
		if (this.waiting) return;
		this.waiting = true;
		requestAnimationFrame(() => {
			this.waiting = false;
			this.draw();
		});
	},

	draw() {
		const $sidebar = $(".body-sidebar");
		const $items = $sidebar.find(".body-sidebar-top");
		const $buttons = $(".dock .dock-items > .dock-item");
		if (!$sidebar.length || !$items.length || !$buttons.length) return;
		const active = $buttons.filter(".active").attr("aria-label") || "";
		const route = (frappe.get_route() || []).slice(0, 2).join("/"); // sp-allow-number: the view and its name
		const key = `${active}|${$buttons.length}|${route}|${this.opened().join()}`;
		// already drawn for this page, above the items Frappe drew now
		if (this.key === key && $items.prev(".sp-menus").length) return;
		this.key = key;
		this.observer && this.observer.disconnect();
		$sidebar.find(".sp-menus").remove();
		const $menus = $(`<div class="sp-menus"></div>`);
		const add = frappe.utils.icon("add", "sm");
		$menus.append(
			this.shortcuts([this.HOME_PAGE], __(this.HOME)),
			this.staff_row(),
			this.work_row(),
			this.row(add, __("New"), (e) => smart_power.shell.toggle_menu(e)),
			this.shortcuts(this.SHORTCUTS)
		);
		const ours = (frappe.boot.dock || {}).smart_power || [];
		let known = false; // the menu open now is one of ours: its screens are under its row here
		$buttons.each((i, button) => {
			const $button = $(button);
			const label = $button.find(".dock-item-label").text().trim();
			const menu = ours.find((row) => __(row.title) === label);
			const group = menu && menu.link_to;
			const is_active = $button.hasClass("active");
			if (is_active && menu) known = true;
			if (group === this.HOME || group === smart_power.work.GROUP) return; // the rows above
			const icon = $button.find(".dock-item-icon").html();
			const screen = group && this.own_screen(group, label);
			const $row = this.row(icon, label, () => {
				if (!group) button.click();
				else if (screen) this.go(screen);
				else this.toggle(group);
			}).toggleClass("active", is_active);
			$menus.append($row);
			if (!group || screen) return;
			const is_shown = this.opened().includes(group);
			$row.attr("aria-expanded", is_shown).append(
				$(`<span class="sp-menu-arrow"></span>`).html(frappe.utils.icon("chevron-down", "sm"))
			);
			if (is_shown) $menus.append(this.screens(group));
		});
		$items.css("display", known ? "none" : "").before($menus);
		$("body").addClass("sp-one-menu");
		smart_power.shell.draw_counts();
		if (!smart_power.shell.counts) smart_power.shell.refresh_counts();
		this.init_observer();
	},

	init_observer() {
		const container = document.querySelector(".body-sidebar-container");
		const dock = document.querySelector(".dock");
		if (!this.observer || !container) return;
		this.observer.observe(container, { childList: true, subtree: true });
		if (!dock) return;
		// its buttons are made after the page (childList), and "active" moves between them (class)
		this.observer.observe(dock, {
			childList: true,
			subtree: true,
			attributes: true,
			attributeFilter: ["class"],
		});
	},
};

$(document).on("app_ready", () => smart_power.menu.init());
$(document).on("page-change", () => smart_power.menu.init());

// «المهام والمتابعة» (Eng. Mohamed, 26-12-2026): my tasks, the notifications and the customers' follow-up
// were three rows of the menu; they are one, and tabs on top of each of its screens open the others.
smart_power.work = {
	GROUP: "Follow-up",
	PAGES: { "sp-task-inbox": "tasks", "sp-notifications": "notifications" }, // {screen: its count}

	// [{item, group, count}]: only what the user's own menus have
	tabs() {
		const menu = smart_power.menu;
		const of = (group, items) => items.map((item) => ({ item, group, count: this.PAGES[item.link_to] }));
		return [
			...of(
				menu.HOME,
				menu.items_of(menu.HOME).filter((item) => item.link_to in this.PAGES)
			),
			...of(
				this.GROUP,
				menu.items_of(this.GROUP).filter((item) => item.type === "Link")
			),
		];
	},

	draw() {
		const page = frappe.container && frappe.container.page;
		const $body = $(page).find(".page-body").first();
		const tabs = this.tabs();
		const view = frappe.get_route()[0];
		$body.children(".sp-work-tabs").remove();
		// on the screens and their lists, not on a record opened from them
		if (view === "Form" || !tabs.some(({ item }) => smart_power.menu.is_open(item))) return;
		const $tabs = $(`<div class="sp-work-tabs" role="tablist"></div>`);
		tabs.forEach(({ item, group, count }) => {
			const $tab = $(`<a class="btn btn-default btn-sm" role="tab"></a>`)
				.attr("href", frappe.ui.sidebar_item.get_route(item, false, group))
				.toggleClass("active", smart_power.menu.is_open(item))
				.text(__(item.label))
				.appendTo($tabs);
			if (count) $(`<span class="sp-dock-count hidden"></span>`).attr("data-count", count).appendTo($tab);
		});
		$body.prepend($tabs);
		smart_power.shell.draw_counts();
	},
};

$(document).on("page-change", () => smart_power.work.draw());

// Global search (SP-41): Frappe's search box also offers "Find … in Smart Power", which opens
// the grouped results (sp-search) for what was typed.
$(document).on("app_ready", () => {
	const AwesomeBar = frappe.search && frappe.search.AwesomeBar;
	if (!AwesomeBar || AwesomeBar.prototype.sp_search_added) return;
	const add_defaults = AwesomeBar.prototype.add_defaults;
	AwesomeBar.prototype.add_defaults = function (txt) {
		add_defaults.call(this, txt);
		if (!txt || txt.trim().length < 2 || txt.charAt(0) === "#") return; // sp-allow-number: minimum
		const safe = frappe.utils.xss_sanitise(txt);
		this.options.push({
			label: `<span class="ellipsis">${__("Find {0} in Smart Power", [safe.bold()])}</span>`,
			value: __("Find {0} in Smart Power", [safe]),
			match: txt,
			index: 110, // sp-allow-number: above Frappe's own "Search for" (100)
			default: "Search",
			onclick: () => {
				frappe.route_options = { q: txt };
				frappe.set_route("sp-search");
			},
		});
	};
	AwesomeBar.prototype.sp_search_added = true;
});
