// User (SP-26): on your own profile, your own transit and custody balances (G6), never an
// official account's. The admin ticks "Create Transit / Custody Account" to make a person's account.
frappe.ui.form.on("User", {
	async refresh(frm) {
		if (frm.is_new() || frm.doc.name !== frappe.session.user) return;
		const { message: rows } = await frappe.call("smart_power.sp_finance.accounts.my_balances");
		if (!rows || !rows.length) return;
		const esc = frappe.utils.escape_html;
		// SP-116: cash held past the limit shows red until it is deposited
		const over = rows.some((r) => r.over);
		frm.dashboard.set_headline(
			rows
				.map((r) => {
					const since = r.held_since ? frappe.datetime.str_to_user(r.held_since) : "";
					const held = since ? ` · ${esc(__("since {0}", [since]))}` : "";
					return `${esc(__(r.sp_account_kind === "Custody" ? "My custody" : "My cash"))}: <b>${esc(
						format_currency(r.balance, r.account_currency)
					)}</b> (${esc(r.account_name)}${held})`;
				})
				.join(" · ") + (over ? ` — <b>${esc(__("Deposit it into an official account."))}</b>` : ""),
			over ? "red" : "blue"
		);
		// SP-117: deposit your cash into an official account (pending the admin's confirmation)
		if (rows.some((r) => r.sp_account_kind === "Transit" && r.balance > 0)) {
			frm.add_custom_button(__("Deposit my cash"), () => smart_power.transfer_dialog({}, () => frm.reload_doc()));
		}
	},
});

// SP-36: an account locked by failed sign-ins; only the admin unlocks it.
frappe.ui.form.on("User", {
	refresh(frm) {
		if (frm.is_new() || !frm.doc.sp_login_locked) return;
		frm.set_intro(__("Locked after {0} failed sign-ins. Only the admin unlocks it.", [frm.doc.sp_failed_logins]), "red");
		const admin = ["SP Admin", "System Manager"].some((r) => frappe.user.has_role(r));
		if (!admin) return;
		frm.add_custom_button(__("Unlock Login"), async () => {
			await frappe.xcall("smart_power.sp_core.login.unlock_login", { user: frm.doc.name });
			frappe.show_alert({ message: __("Unlocked"), indicator: "green" });
			frm.reload_doc();
		});
	},
});
