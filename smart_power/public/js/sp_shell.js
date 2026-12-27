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
		// an action in the inbox on this page (realtime covers the other tabs and other users' changes)
		$(document).on("sp_tasks_changed", () => this.refresh_counts());
	},

	async refresh_counts() {
		const { message } = await frappe.call({ method: `${this.API}.get_counts`, type: "GET" });
		const tasks = (message && message.tasks) || 0;
		$(".sp-dock-tasks .sp-dock-count, .sp-menu-tasks .sp-dock-count")
			.text(tasks > 99 ? "99+" : tasks) // sp-allow-number: the badge's widest number
			.toggleClass("hidden", !tasks);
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
// hidden and the sidebar becomes one list: every menu with its icon and name, and the open menu's items
// under it. A menu's row presses the dock's own button, so Frappe still opens it (and its roles).
smart_power.menu = {
	TRIES: 40, // sp-allow-number: times it looks for the sidebar and the dock on a fresh load
	WAIT: 250, // sp-allow-number: ms between two looks
	// The program's own menu is not one to open (Eng. Mohamed, 26-12-2026: nothing inside something): its
	// screens are rows of their own, always at hand. Its search, tasks and notifications are the rows on
	// top of the list already, and the profile is in the user's menu at the bottom.
	HOME: "Smart Power",
	SHORTCUTS: ["sp-home", "sp-price-list", "sp-library"],
	LAST: ["sp-help"], // under the menus

	init() {
		if (!document.querySelector(".body-sidebar-container")) return;
		this.keep_our_menus();
		// Frappe draws the sidebar again for each menu, and moves "active" between the dock's buttons
		if (!this.observer) this.observer = new MutationObserver(() => this.queue());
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

	// these screens of the program's own menu, as rows
	shortcuts(screens) {
		const { items = [] } = (frappe.boot.module_sidebars || {})[this.HOME] || {};
		return screens
			.map((screen) => items.find((item) => item.link_to === screen))
			.filter(Boolean)
			.map((item) =>
				$(`<a href="#" class="sp-menu" role="button"></a>`)
					.toggleClass("active", frappe.get_route()[0] === item.link_to)
					.append(
						$(`<span class="dock-item-icon"></span>`).html(frappe.utils.icon(item.icon, "sm")),
						$(`<span class="sp-menu-label sidebar-item-label"></span>`).text(__(item.label))
					)
					.on("click", (e) => {
						e.preventDefault();
						// with the menu in the address: the page alone would stay in the menu open now
						frappe.set_route(`/desk/${frappe.router.slug(this.HOME)}/${item.link_to}`);
					})
			);
	},

	// The screen of a menu that is one screen of its own name (the quotes; Eng. Mohamed, 24-12-2026):
	// pressing the menu opens it, and it is not written again under it.
	own_screen(label) {
		const menu = ((frappe.boot.dock || {}).smart_power || []).find((row) => __(row.title) === label);
		const sidebar = menu && (frappe.boot.module_sidebars || {})[menu.link_to];
		const links = ((sidebar && sidebar.items) || []).filter((item) => item.type === "Link");
		const one = links.length === 1 && links[0];
		if (!one || one.link_type !== "Page" || __(one.label) !== label) return null;
		// with the menu in the address: the page alone would stay in the menu open now
		return `/desk/${frappe.router.slug(menu.link_to)}/${one.link_to}`;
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
		const page = [...this.SHORTCUTS, ...this.LAST].find((name) => name === frappe.get_route()[0]) || "";
		const key = `${active}|${$buttons.length}|${page}`;
		// already drawn for this menu, around the items Frappe drew now
		if ($sidebar.find(".sp-menus").length && this.key === key && $items.prev(".sp-menus").length) return;
		this.key = key;
		this.observer && this.observer.disconnect();
		$sidebar.find(".sp-menus").remove();
		const $before = $(`<div class="sp-menus"></div>`);
		const $after = $(`<div class="sp-menus"></div>`);
		$before.append(this.shortcuts(this.SHORTCUTS));
		let passed = false;
		$buttons.each((i, button) => {
			const $button = $(button);
			const is_active = $button.hasClass("active");
			const label = $button.find(".dock-item-label").text();
			const screen = this.own_screen(label.trim());
			const home = label.trim() === __(this.HOME);
			if (is_active) $items.css("display", screen || home ? "none" : "");
			if (home) return; // its screens are the rows above
			const $row = $(`<a href="#" class="sp-menu${is_active ? " active" : ""}" role="button"></a>`)
				.append(
					$button.find(".dock-item-icon").clone(),
					$(`<span class="sp-menu-label sidebar-item-label"></span>`).text(label)
				)
				.on("click", (e) => {
					e.preventDefault();
					if (screen) frappe.set_route(screen);
					else button.click();
				});
			(passed ? $after : $before).append($row);
			if (is_active) passed = true;
		});
		(passed ? $after : $before).append(this.shortcuts(this.LAST));
		$items.before($before).after($after);
		this.add_actions($sidebar);
		$("body").addClass("sp-one-menu");
		this.init_observer();
	},

	// "+ New" and My Tasks lived in the dock: here they sit under the search and the bell
	add_actions($sidebar) {
		const $band = $sidebar.find(".standard-items-band");
		if (!$band.length || $band.find(".sp-menu-new").length) return;
		const row = (cls, icon, label) =>
			$(`<div class="standard-sidebar-item ${cls}"><a href="#" class="item-anchor" role="button">
				<span class="sidebar-item-icon">${frappe.utils.icon(icon, "sm")}</span>
				<span class="sidebar-item-label">${frappe.utils.escape_html(label)}</span></a></div>`);
		const $new = row("sp-menu-new", "add", __("New")).on("click", "a", (e) => {
			e.preventDefault();
			smart_power.shell.toggle_menu(e);
		});
		const $tasks = row("sp-menu-tasks", "check", __("My Tasks")).on("click", "a", (e) => {
			e.preventDefault();
			frappe.set_route(smart_power.shell.INBOX);
		});
		$tasks.find("a").append(`<span class="sp-dock-count hidden" aria-live="polite"></span>`);
		$band.append($new, $tasks);
		smart_power.shell.refresh_counts();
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
