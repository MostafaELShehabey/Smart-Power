// Supplier and customer search in one spelling (BUG-45): party fields on purchase and sales
// forms use ERPNext's party query; they ask smart_power's wrapper instead, which keeps ERPNext's
// filters and results and adds the records whose search key matches («اعمار» finds «إعمار»).
(() => {
	const ERPNEXT_PARTY_QUERY = "erpnext.controllers.queries.party_query";
	const SP_PARTY_QUERY = "smart_power.sp_core.search_key.party_query";
	const Link = frappe.ui.form.ControlLink;
	if (!Link || Link.prototype.sp_party_search) return;
	const get_search_args = Link.prototype.get_search_args;
	Link.prototype.get_search_args = function (txt) {
		const args = get_search_args.call(this, txt);
		if (args && args.query === ERPNEXT_PARTY_QUERY) {
			args.query = SP_PARTY_QUERY;
		}
		return args;
	};
	Link.prototype.sp_party_search = true;
})();
