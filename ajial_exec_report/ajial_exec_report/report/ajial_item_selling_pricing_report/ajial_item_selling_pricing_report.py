import json
import frappe
from frappe.utils import getdate
from frappe.utils.data import flt


def execute(filters=None):
    filters = frappe._dict(filters or {})

    # -------------------------
    # Defaults (must load without filters)
    # -------------------------
    company = filters.get("company") or frappe.defaults.get_user_default("company")
    if not company:
        frappe.throw("Company is required")

    as_of_date = getdate(filters.get("as_of_date") or frappe.utils.getdate())

    price_list = (
        filters.get("price_list")
        or frappe.db.get_single_value("Selling Settings", "selling_price_list")
        or "Standard Selling"
    )

    promo_applied = (filters.get("promo_applied") or "All").strip()  # All / Yes / No

    # How many items to load (items list)
    max_rows = int(filters.get("max_rows") or 200)

    # VAT % (keep as filter; default 15)
    vat_rate = flt(filters.get("vat_rate") or 15)

    # qty affects pricing rule matching in ERPNext
    qty = flt(filters.get("qty") or 1)
    if qty <= 0:
        qty = 1

    # item filters (NO hard-code)
    item_group = (filters.get("item_group") or "").strip() or None
    include_child_item_groups = int(filters.get("include_child_item_groups") or 0)
    item = (filters.get("item") or "").strip() or None

    # customer group filters (multi)
    customer_groups = _parse_multi(filters.get("customer_groups"))
    include_child_customer_groups = int(filters.get("include_child_customer_groups") or 0)

    # Optional audit (matching rules) - OFF by default to avoid freeze
    show_matching_rules = int(filters.get("show_matching_rules") or 0)

    # Safety caps (avoid freezing)
    max_customer_groups = int(filters.get("max_customer_groups") or 50)
    hard_cap_rows = int(filters.get("hard_cap_rows") or 5000)

    columns = _get_columns(show_matching_rules=show_matching_rules, vat_rate=vat_rate)

    # -------------------------
    # Customer group selection
    # ✅ If none selected -> ALL customer groups (NOT leaf only)
    # -------------------------
    if not customer_groups:
        customer_groups = _get_all_customer_groups()

    # Expand children (optional)
    if include_child_customer_groups and customer_groups:
        expanded = []
        for cg in customer_groups:
            expanded.append(cg)
            expanded += _get_descendants("Customer Group", cg)
        customer_groups = list(dict.fromkeys(expanded))

    # Apply max customer groups cap
    if max_customer_groups and len(customer_groups) > max_customer_groups:
        customer_groups = customer_groups[:max_customer_groups]

    # -------------------------
    # Allowed item groups list
    # -------------------------
    allowed_item_groups = None
    if item_group:
        allowed_item_groups = [item_group]
        if include_child_item_groups:
            allowed_item_groups += _get_descendants("Item Group", item_group)

    # -------------------------
    # Fetch items
    # Must load even if filters are too restrictive:
    # if no items found, fallback to all item groups.
    # -------------------------
    items = _get_items(item=item, allowed_item_groups=allowed_item_groups, max_rows=max_rows)
    if not items and (item_group or allowed_item_groups):
        items = _get_items(item=item, allowed_item_groups=None, max_rows=max_rows)

    if not items:
        return columns, []

    # -------------------------
    # Preload rules index (only if audit enabled)
    # -------------------------
    rules_index = None
    if show_matching_rules:
        rules_index = _build_pricing_rules_index(price_list=price_list, as_of_date=as_of_date)

    # -------------------------
    # Build rows (CustomerGroup x Items)
    # -------------------------
    data = []

    for cg in customer_groups:
        for it in items:
            item_code = it["item_code"]
            item_name = it["item_name"]
            it_group = it["item_group"]

            # ✅ pricing engine
            pricing = _get_pricing_from_engine(
                company=company,
                price_list=price_list,
                as_of_date=as_of_date,
                item_code=item_code,
                customer_group=cg,
                qty=qty,
            )

            base_rate = flt(pricing.get("base_rate"))
            discount_percent = flt(pricing.get("discount_percent"))
            discount_amount = flt(pricing.get("discount_amount"))
            pricing_rule = pricing.get("pricing_rule") or ""

            # ✅ Final rate rule (your requirement)
            final_rate = base_rate - discount_amount
            if final_rate < 0:
                final_rate = 0

            final_rate_with_vat = final_rate * (1 + (flt(vat_rate) / 100.0))

            promo_flag = 1 if (pricing_rule or discount_percent > 0 or discount_amount > 0) else 0

            # promo filter
            if promo_applied == "Yes" and not promo_flag:
                continue
            if promo_applied == "No" and promo_flag:
                continue

            row = {
                "customer_group": cg,
                "item_code": item_code,
                "item_name": item_name,
                "item_group": it_group,
                "price_list": price_list,
                "base_rate": base_rate,
                "promo_applied": promo_flag,
                "pricing_rule": pricing_rule,
                "discount_percent": discount_percent,
                "discount_amount": discount_amount,
                "final_rate": flt(final_rate),
                "final_rate_with_vat": flt(final_rate_with_vat),
            }

            # Optional audit: matching rules list
            if show_matching_rules and rules_index:
                matching_rules = _get_matching_rules_from_index(
                    rules_index=rules_index,
                    customer_group=cg,
                    item_code=item_code,
                    item_group=it_group,
                )
                row.update({
                    "matching_rules": ", ".join(matching_rules[:10]),
                    "matching_rule_count": len(matching_rules),
                })

            data.append(row)

            if len(data) >= hard_cap_rows:
                break
        if len(data) >= hard_cap_rows:
            break

    return columns, data


# --------------------------------------------------------------------
# Columns
# --------------------------------------------------------------------
def _get_columns(show_matching_rules=0, vat_rate=15):
    cols = [
        {"label": "Customer Group", "fieldname": "customer_group", "fieldtype": "Link", "options": "Customer Group", "width": 190},
        {"label": "Item Code", "fieldname": "item_code", "fieldtype": "Link", "options": "Item", "width": 160},
        {"label": "Item Name", "fieldname": "item_name", "fieldtype": "Data", "width": 240},
        {"label": "Item Group", "fieldname": "item_group", "fieldtype": "Link", "options": "Item Group", "width": 170},
        {"label": "Price List", "fieldname": "price_list", "fieldtype": "Data", "width": 140},
        {"label": "Base Rate", "fieldname": "base_rate", "fieldtype": "Currency", "width": 120},

        {"label": "Promo Applied", "fieldname": "promo_applied", "fieldtype": "Check", "width": 110},

        # NOTE: Link sometimes fails if engine returns a non-existing name; keep as Data safe.
        # {"label": "Applied Pricing Rule", "fieldname": "pricing_rule", "fieldtype": "Data", "width": 240},

        {"label": "Discount %", "fieldname": "discount_percent", "fieldtype": "Percent", "width": 110},
        {"label": "Discount Amount", "fieldname": "discount_amount", "fieldtype": "Currency", "width": 130},

        {"label": "Final Rate", "fieldname": "final_rate", "fieldtype": "Currency", "width": 120},
        {"label": f"Final Rate (VAT {flt(vat_rate)}%)", "fieldname": "final_rate_with_vat", "fieldtype": "Currency", "width": 170},
    ]

    if show_matching_rules:
        cols.insert(8, {"label": "Matching Rules", "fieldname": "matching_rules", "fieldtype": "Data", "width": 320})
        cols.insert(9, {"label": "Rule Count", "fieldname": "matching_rule_count", "fieldtype": "Int", "width": 90})

    return cols


# --------------------------------------------------------------------
# Item fetch
# --------------------------------------------------------------------
def _get_items(item=None, allowed_item_groups=None, max_rows=200):
    filters = {"disabled": 0}

    if item:
        filters["name"] = item

    if allowed_item_groups:
        filters["item_group"] = ("in", tuple(allowed_item_groups))

    return frappe.get_all(
        "Item",
        filters=filters,
        fields=["name as item_code", "item_name", "item_group"],
        order_by="modified desc",
        limit_page_length=max_rows,
    ) or []


# --------------------------------------------------------------------
# Pricing via ERPNext pricing engine
# --------------------------------------------------------------------
def _get_pricing_from_engine(company, price_list, as_of_date, item_code, customer_group=None, qty=1):
    """
    Uses ERPNext pricing engine to compute:
    - base rate
    - discount %
    - discount amount
    - applied pricing rule
    """
    try:
        from erpnext.stock.get_item_details import get_item_details
    except Exception:
        return {"base_rate": 0, "discount_percent": 0, "discount_amount": 0, "pricing_rule": ""}

    args = frappe._dict({
        "doctype": "Sales Order",
        "company": company,
        "transaction_date": as_of_date,
        "selling_price_list": price_list,
        "price_list": price_list,
        "item_code": item_code,
        "qty": qty,
        "conversion_factor": 1,
        "conversion_rate": 1,
        "plc_conversion_rate": 1,
        "customer_group": customer_group,
        "ignore_pricing_rule": 0,
    })

    out = get_item_details(args) or {}

    base_rate = flt(out.get("price_list_rate") or out.get("base_price_list_rate") or out.get("rate") or 0)
    discount_percent = flt(out.get("discount_percentage") or out.get("discount_percent") or 0)

    # key differences between builds
    discount_amount = flt(out.get("discount_amount") or out.get("discount_amount_on_rate") or 0)

    # engine key can differ
    pricing_rule = out.get("pricing_rule") or out.get("pricing_rule_name") or ""

    return {
        "base_rate": base_rate,
        "discount_percent": discount_percent,
        "discount_amount": discount_amount,
        "pricing_rule": pricing_rule,
    }


# --------------------------------------------------------------------
# Pricing Rules index (ONLY for audit, schema-safe)
# --------------------------------------------------------------------
def _build_pricing_rules_index(price_list, as_of_date):
    if not frappe.db.exists("DocType", "Pricing Rule"):
        return {"rules": []}

    meta = frappe.get_meta("Pricing Rule")

    fields = ["name", "priority"]
    for fn in ["customer_group", "item_code", "item_group", "discount_percentage", "discount_amount", "valid_from", "valid_upto"]:
        if any(df.fieldname == fn for df in meta.fields):
            fields.append(fn)

    rules = frappe.get_all(
        "Pricing Rule",
        filters={"disable": 0, "selling": 1},
        fields=fields,
        order_by="priority desc, name desc",
        limit_page_length=5000,
    ) or []

    filtered = []
    for r in rules:
        vf = getdate(r.get("valid_from")) if r.get("valid_from") else None
        vu = getdate(r.get("valid_upto")) if r.get("valid_upto") else None
        if vf and as_of_date < vf:
            continue
        if vu and as_of_date > vu:
            continue
        filtered.append(r)

    return {"rules": filtered, "price_list": price_list, "as_of_date": as_of_date}


def _get_matching_rules_from_index(rules_index, customer_group, item_code, item_group):
    rules = rules_index.get("rules") or []
    if not rules:
        return []

    matches = []
    for r in rules:
        # customer group restriction
        rcg = r.get("customer_group")
        if rcg and customer_group and rcg != customer_group:
            continue

        # item restriction
        ric = r.get("item_code")
        rig = r.get("item_group")
        if ric and ric != item_code:
            continue
        if rig and item_group and rig != item_group:
            continue

        dp = flt(r.get("discount_percentage"))
        da = flt(r.get("discount_amount"))
        if dp <= 0 and da <= 0:
            continue

        matches.append(r["name"])

    return matches


# --------------------------------------------------------------------
# Tree helpers
# --------------------------------------------------------------------
def _get_descendants(doctype, parent):
    parent_row = frappe.db.get_value(doctype, parent, ["lft", "rgt"], as_dict=True)
    if not parent_row:
        return []

    return frappe.get_all(
        doctype,
        filters={"lft": (">", parent_row.lft), "rgt": ("<", parent_row.rgt)},
        pluck="name",
        order_by="lft asc",
    ) or []


def _get_all_customer_groups():
    # ✅ All groups, not leaf only (fixes “03-Home Delivery not show”)
    try:
        return frappe.get_all("Customer Group", pluck="name", order_by="lft asc") or []
    except Exception:
        return []


def _parse_multi(val):
    """
    Supports MultiSelectList values:
    - list
    - JSON string list
    - comma separated
    """
    if not val:
        return []

    if isinstance(val, (list, tuple)):
        return [v for v in val if v]

    if isinstance(val, str):
        s = val.strip()
        if not s:
            return []
        if s.startswith("[") and s.endswith("]"):
            try:
                out = json.loads(s)
                if isinstance(out, list):
                    return [v for v in out if v]
            except Exception:
                pass
        return [x.strip() for x in s.split(",") if x.strip()]

    return []




# import json
# import frappe
# from frappe.utils import getdate
# from frappe.utils.data import flt


# def execute(filters=None):
#     filters = frappe._dict(filters or {})

#     # -------------------------
#     # Defaults (must load without filters)
#     # -------------------------
#     company = filters.get("company") or frappe.defaults.get_user_default("company")
#     if not company:
#         frappe.throw("Company is required")

#     as_of_date = getdate(filters.get("as_of_date") or frappe.utils.getdate())
#     price_list = filters.get("price_list") or "Standard Selling"

#     promo_applied = (filters.get("promo_applied") or "All").strip()  # All / Yes / No
#     max_rows = int(filters.get("max_rows") or 200)  # item rows to fetch

#     # item filters
#     item_group = (filters.get("item_group") or "02-Products").strip()
#     include_child_item_groups = int(filters.get("include_child_item_groups") or 0)
#     item = (filters.get("item") or "").strip() or None

#     # customer group filters (multi)
#     customer_groups = _parse_multi(filters.get("customer_groups"))
#     include_child_customer_groups = int(filters.get("include_child_customer_groups") or 0)

#     # If no customer groups selected -> show ALL leaf customer groups
#     if not customer_groups:
#         customer_groups = _get_leaf_customer_groups()

#     # Expand children (optional)
#     if include_child_customer_groups and customer_groups:
#         expanded = []
#         for cg in customer_groups:
#             expanded.append(cg)
#             expanded += _get_descendants("Customer Group", cg)
#         customer_groups = sorted(list(set(expanded)))

#     # -------------------------
#     # Build allowed item groups list
#     # -------------------------
#     allowed_item_groups = None
#     if item_group:
#         allowed_item_groups = [item_group]
#         if include_child_item_groups:
#             allowed_item_groups += _get_descendants("Item Group", item_group)

#     # -------------------------
#     # Fetch items (fallback if 02-Products has no items)
#     # -------------------------
#     items = _get_items(item=item, allowed_item_groups=allowed_item_groups, max_rows=max_rows)

#     if not items and item_group == "02-Products":
#         # fallback so report always loads
#         items = _get_items(item=item, allowed_item_groups=None, max_rows=max_rows)

#     if not items:
#         return _get_columns(), []

#     columns = _get_columns()

#     # -------------------------
#     # Preload candidate rules (for Matching Rules list)
#     # -------------------------
#     rules_index = _build_pricing_rules_index(price_list=price_list, as_of_date=as_of_date)

#     # -------------------------
#     # Build rows (CustomerGroup x Items)
#     # -------------------------
#     data = []
#     hard_cap_rows = 5000  # safety cap to avoid freezing if someone selects huge lists

#     for cg in customer_groups:
#         for it in items:
#             item_code = it["item_code"]
#             item_name = it["item_name"]
#             it_group = it["item_group"]

#             # ✅ pricing engine (applied rule, discount, etc.)
#             pricing = _get_pricing_from_engine(
#                 company=company,
#                 price_list=price_list,
#                 as_of_date=as_of_date,
#                 item_code=item_code,
#                 customer_group=cg,
#             )

#             base_rate = flt(pricing.get("base_rate"))
#             discount_percent = flt(pricing.get("discount_percent"))
#             discount_amount = flt(pricing.get("discount_amount"))
#             pricing_rule = pricing.get("pricing_rule") or ""

#             # ✅ Final rate must be Base - Discount Amount (your rule)
#             final_rate = base_rate - discount_amount
#             if final_rate < 0:
#                 final_rate = 0

#             final_rate_with_vat = final_rate * 1.15

#             promo_flag = 1 if (pricing_rule or discount_percent > 0 or discount_amount > 0) else 0

#             # promo filter
#             if promo_applied == "Yes" and not promo_flag:
#                 continue
#             if promo_applied == "No" and promo_flag:
#                 continue

#             # ✅ Matching rules list (audit: show all rules that can match this context)
#             matching_rules = _get_matching_rules_from_index(
#                 rules_index=rules_index,
#                 customer_group=cg,
#                 item_code=item_code,
#                 item_group=it_group,
#             )

#             data.append({
#                 "customer_group": cg,
#                 "item_code": item_code,
#                 "item_name": item_name,
#                 "item_group": it_group,
#                 "price_list": price_list,
#                 "base_rate": base_rate,
#                 "promo_applied": promo_flag,
#                 "pricing_rule": pricing_rule,  # applied rule from engine
#                 "matching_rules": ", ".join(matching_rules[:10]),
#                 "matching_rule_count": len(matching_rules),
#                 "discount_percent": discount_percent,
#                 "discount_amount": discount_amount,
#                 "final_rate": flt(final_rate),
#                 "final_rate_with_vat": flt(final_rate_with_vat),
#             })

#             if len(data) >= hard_cap_rows:
#                 break
#         if len(data) >= hard_cap_rows:
#             break

#     return columns, data


# # --------------------------------------------------------------------
# # Columns
# # --------------------------------------------------------------------
# def _get_columns():
#     return [
#         {"label": "Customer Group", "fieldname": "customer_group", "fieldtype": "Link", "options": "Customer Group", "width": 180},
#         {"label": "Item Code", "fieldname": "item_code", "fieldtype": "Link", "options": "Item", "width": 160},
#         {"label": "Item Name", "fieldname": "item_name", "fieldtype": "Data", "width": 240},
#         {"label": "Item Group", "fieldname": "item_group", "fieldtype": "Link", "options": "Item Group", "width": 170},
#         {"label": "Price List", "fieldname": "price_list", "fieldtype": "Data", "width": 140},
#         {"label": "Base Rate", "fieldname": "base_rate", "fieldtype": "Currency", "width": 120},

#         {"label": "Promo Applied", "fieldname": "promo_applied", "fieldtype": "Check", "width": 110},

#         {"label": "Applied Pricing Rule", "fieldname": "pricing_rule", "fieldtype": "Link", "options": "Pricing Rule", "width": 220},

#         {"label": "Matching Rules", "fieldname": "matching_rules", "fieldtype": "Data", "width": 320},
#         {"label": "Rule Count", "fieldname": "matching_rule_count", "fieldtype": "Int", "width": 90},

#         {"label": "Discount %", "fieldname": "discount_percent", "fieldtype": "Percent", "width": 110},
#         {"label": "Discount Amount", "fieldname": "discount_amount", "fieldtype": "Currency", "width": 130},

#         {"label": "Final Rate", "fieldname": "final_rate", "fieldtype": "Currency", "width": 120},
#         {"label": "Final Rate (VAT 15%)", "fieldname": "final_rate_with_vat", "fieldtype": "Currency", "width": 150},
#     ]


# # --------------------------------------------------------------------
# # Item fetch
# # --------------------------------------------------------------------
# def _get_items(item=None, allowed_item_groups=None, max_rows=200):
#     filters = {"disabled": 0}
#     if item:
#         filters["name"] = item

#     if allowed_item_groups:
#         filters["item_group"] = ("in", tuple(allowed_item_groups))

#     rows = frappe.get_all(
#         "Item",
#         filters=filters,
#         fields=["name as item_code", "item_name", "item_group"],
#         order_by="modified desc",
#         limit_page_length=max_rows,
#     )
#     return rows or []


# # --------------------------------------------------------------------
# # Pricing via ERPNext pricing engine
# # --------------------------------------------------------------------
# def _get_pricing_from_engine(company, price_list, as_of_date, item_code, customer_group=None):
#     """
#     Uses ERPNext pricing engine to compute:
#     - base rate (price list rate)
#     - discount %
#     - discount amount
#     - applied pricing rule
#     """
#     try:
#         from erpnext.stock.get_item_details import get_item_details
#     except Exception:
#         return {
#             "base_rate": 0,
#             "discount_percent": 0,
#             "discount_amount": 0,
#             "pricing_rule": "",
#         }

#     args = frappe._dict({
#         "doctype": "Sales Order",
#         "company": company,
#         "transaction_date": as_of_date,

#         "selling_price_list": price_list,
#         "price_list": price_list,

#         "item_code": item_code,
#         "qty": 1,
#         "conversion_factor": 1,

#         "conversion_rate": 1,
#         "plc_conversion_rate": 1,

#         "customer_group": customer_group,
#         "ignore_pricing_rule": 0,
#     })

#     out = get_item_details(args) or {}

#     base_rate = flt(out.get("price_list_rate") or out.get("base_price_list_rate") or out.get("rate") or 0)
#     discount_percent = flt(out.get("discount_percentage") or out.get("discount_percent") or 0)

#     # different builds keys
#     discount_amount = flt(out.get("discount_amount") or out.get("discount_amount_on_rate") or 0)
#     pricing_rule = out.get("pricing_rule") or ""

#     return {
#         "base_rate": base_rate,
#         "discount_percent": discount_percent,
#         "discount_amount": discount_amount,
#         "pricing_rule": pricing_rule,
#     }


# # --------------------------------------------------------------------
# # Pricing Rules index (FAST + schema-safe)
# # --------------------------------------------------------------------
# def _build_pricing_rules_index(price_list, as_of_date):
#     """
#     Creates an in-memory index of pricing rules + their child table details (if exist).
#     This avoids slow per-row DB calls and avoids schema errors on missing tables/fields.
#     """
#     if not frappe.db.exists("DocType", "Pricing Rule"):
#         return {"rules": []}

#     # base rules list
#     base_filters = {
#         "disable": 0,
#         "selling": 1,
#     }

#     # valid_from/valid_upto can be missing in some custom systems, so check safely
#     meta = frappe.get_meta("Pricing Rule")
#     has_valid_from = any(df.fieldname == "valid_from" for df in meta.fields)
#     has_valid_upto = any(df.fieldname == "valid_upto" for df in meta.fields)

#     fields = ["name", "priority"]
#     if any(df.fieldname == "customer_group" for df in meta.fields):
#         fields.append("customer_group")

#     # discount fields may vary
#     if any(df.fieldname == "discount_percentage" for df in meta.fields):
#         fields.append("discount_percentage")
#     if any(df.fieldname == "discount_amount" for df in meta.fields):
#         fields.append("discount_amount")

#     if has_valid_from:
#         fields.append("valid_from")
#     if has_valid_upto:
#         fields.append("valid_upto")

#     rules = frappe.get_all("Pricing Rule", filters=base_filters, fields=fields, order_by="priority desc, name desc") or []
#     if not rules:
#         return {"rules": []}

#     # apply date filter in python (safe even if fields absent)
#     filtered = []
#     for r in rules:
#         vf = getdate(r.get("valid_from")) if r.get("valid_from") else None
#         vu = getdate(r.get("valid_upto")) if r.get("valid_upto") else None
#         if vf and as_of_date < vf:
#             continue
#         if vu and as_of_date > vu:
#             continue
#         filtered.append(r)
#     rules = filtered

#     rule_names = [r["name"] for r in rules]
#     if not rule_names:
#         return {"rules": []}

#     # detect child tables from meta (best-effort)
#     child_tables = []
#     for df in meta.fields:
#         if df.fieldtype == "Table" and df.options:
#             if frappe.db.exists("DocType", df.options):
#                 child_tables.append((df.fieldname, df.options))

#     # pull child rows in bulk
#     children_map = {}  # { (parent, child_doctype): [rows] }
#     for parentfield, child_dt in child_tables:
#         try:
#             child_meta = frappe.get_meta(child_dt)
#             child_fields = ["parent"]
#             # include common fields if exist
#             for fn in ["price_list", "item_code", "item_group", "customer_group"]:
#                 if any(x.fieldname == fn for x in child_meta.fields):
#                     child_fields.append(fn)

#             rows = frappe.get_all(
#                 child_dt,
#                 filters={"parent": ("in", rule_names)},
#                 fields=child_fields,
#                 limit_page_length=5000,
#             ) or []
#             for row in rows:
#                 key = (row["parent"], child_dt)
#                 children_map.setdefault(key, []).append(row)
#         except Exception:
#             # ignore missing/invalid table
#             continue

#     return {
#         "rules": rules,
#         "children_map": children_map,
#         "child_tables": child_tables,
#         "price_list": price_list,
#         "as_of_date": as_of_date,
#     }


# def _get_matching_rules_from_index(rules_index, customer_group, item_code, item_group):
#     """
#     Returns matching pricing rules (names) for audit.
#     This does NOT replace ERPNext engine; it only shows candidates.
#     """
#     rules = rules_index.get("rules") or []
#     if not rules:
#         return []

#     price_list = rules_index.get("price_list")
#     children_map = rules_index.get("children_map") or {}
#     child_tables = rules_index.get("child_tables") or []

#     matches = []

#     for r in rules:
#         rn = r["name"]

#         # 1) customer group match (if field exists; else treat as global)
#         rule_cg = r.get("customer_group")
#         if rule_cg and customer_group and rule_cg != customer_group:
#             continue

#         # 2) price list match: check any child table row containing price_list
#         if not _rule_has_price_list(child_tables, children_map, rn, price_list):
#             # if rule has no price_list table configured, treat as global price list (do not block)
#             pass

#         # 3) item match: if child tables specify item_code/item_group
#         if not _rule_matches_item(child_tables, children_map, rn, item_code, item_group):
#             continue

#         # 4) must have some discount to be meaningful (otherwise ignore)
#         dp = flt(r.get("discount_percentage"))
#         da = flt(r.get("discount_amount"))
#         if dp <= 0 and da <= 0:
#             continue

#         matches.append(rn)

#     return matches


# def _rule_has_price_list(child_tables, children_map, rule_name, price_list):
#     # if any child row contains price_list and matches -> True
#     for _, child_dt in child_tables:
#         rows = children_map.get((rule_name, child_dt)) or []
#         for row in rows:
#             if row.get("price_list") and row.get("price_list") == price_list:
#                 return True
#     return False


# def _rule_matches_item(child_tables, children_map, rule_name, item_code, item_group):
#     """
#     If rule has item_code / item_group restriction in any child table, enforce it.
#     If no restriction found, treat as global (match True).
#     """
#     found_restriction = False
#     ok = False

#     for _, child_dt in child_tables:
#         rows = children_map.get((rule_name, child_dt)) or []
#         for row in rows:
#             if row.get("item_code"):
#                 found_restriction = True
#                 if row.get("item_code") == item_code:
#                     ok = True
#             if row.get("item_group"):
#                 found_restriction = True
#                 if item_group and row.get("item_group") == item_group:
#                     ok = True

#     if not found_restriction:
#         return True
#     return ok


# # --------------------------------------------------------------------
# # Tree helpers
# # --------------------------------------------------------------------
# def _get_descendants(doctype, parent):
#     parent_row = frappe.db.get_value(doctype, parent, ["lft", "rgt"], as_dict=True)
#     if not parent_row:
#         return []

#     rows = frappe.get_all(
#         doctype,
#         filters={
#             "lft": (">", parent_row.lft),
#             "rgt": ("<", parent_row.rgt),
#         },
#         pluck="name",
#         order_by="lft asc",
#     )
#     return rows or []


# def _get_leaf_customer_groups():
#     # leaf groups = is_group = 0
#     try:
#         return frappe.get_all("Customer Group", filters={"is_group": 0}, pluck="name", order_by="name asc") or []
#     except Exception:
#         return []


# def _parse_multi(val):
#     """
#     Supports MultiSelectList filter values:
#     - list
#     - JSON string list
#     - comma separated
#     """
#     if not val:
#         return []

#     if isinstance(val, (list, tuple)):
#         return [v for v in val if v]

#     if isinstance(val, str):
#         s = val.strip()
#         if not s:
#             return []
#         # json list?
#         if s.startswith("[") and s.endswith("]"):
#             try:
#                 out = json.loads(s)
#                 if isinstance(out, list):
#                     return [v for v in out if v]
#             except Exception:
#                 pass
#         # comma separated
#         return [x.strip() for x in s.split(",") if x.strip()]

#     return []



# import json
# import frappe
# from frappe.utils import getdate
# from frappe.utils.data import flt

# DEFAULT_ITEM_GROUP = "02-Products"
# DEFAULT_PRICE_LIST = "Standard Selling"
# DEFAULT_MAX_ROWS = 500
# VAT_RATE = 15.0  # KSA VAT


# def execute(filters=None):
#     filters = frappe._dict(filters or {})

#     # -------------------------
#     # Defaults (report must load always)
#     # -------------------------
#     company = (
#         filters.get("company")
#         or frappe.defaults.get_user_default("company")
#         or frappe.db.get_single_value("Global Defaults", "default_company")
#     )
#     if not company:
#         frappe.throw("Please set Default Company in Global Defaults or select Company filter.")

#     as_of_date = getdate(filters.get("as_of_date") or frappe.utils.getdate())
#     price_list = (filters.get("price_list") or DEFAULT_PRICE_LIST).strip()

#     # ✅ Multi-select customer groups comes as list or JSON string depending on report runner
#     customer_groups = _parse_multi(filters.get("customer_groups"))
#     include_child_customer_groups = _as_int(filters.get("include_child_customer_groups"))

#     item_group = (filters.get("item_group") or DEFAULT_ITEM_GROUP).strip()
#     include_child_item_groups = _as_int(filters.get("include_child_item_groups"))

#     item = (filters.get("item") or "").strip() or None
#     promo_applied = _normalize_promo(filters.get("promo_applied"))

#     max_rows = _as_int(filters.get("max_rows") or DEFAULT_MAX_ROWS) or DEFAULT_MAX_ROWS

#     columns = _get_columns()

#     # -------------------------
#     # Expand customer groups (if include children)
#     # -------------------------
#     if customer_groups and include_child_customer_groups:
#         expanded = []
#         for cg in customer_groups:
#             expanded.append(cg)
#             expanded += _get_descendants("Customer Group", cg)
#         # unique preserve order
#         customer_groups = list(dict.fromkeys([x for x in expanded if x]))

#     # -------------------------
#     # Allowed item groups
#     # -------------------------
#     allowed_item_groups = None
#     if item_group:
#         allowed_item_groups = [item_group]
#         if include_child_item_groups:
#             allowed_item_groups += _get_descendants("Item Group", item_group)

#     # -------------------------
#     # Fetch items
#     # -------------------------
#     items = _get_items(item=item, allowed_item_groups=allowed_item_groups, max_rows=max_rows)
#     if not items:
#         return columns, []

#     # -------------------------
#     # Decide which customer group contexts to run
#     # - If none selected => run once with customer_group=None
#     # - If many selected => run per customer group
#     # -------------------------
#     cg_contexts = customer_groups if customer_groups else [None]

#     data = []
#     for cg in cg_contexts:
#         for it in items:
#             item_code = it["item_code"]
#             item_name = it["item_name"]
#             it_group = it["item_group"]

#             pricing = _get_pricing_from_engine(
#                 company=company,
#                 price_list=price_list,
#                 as_of_date=as_of_date,
#                 item_code=item_code,
#                 customer_group=cg,
#             )

#             base_rate = flt(pricing.get("base_rate"))
#             discount_percent = flt(pricing.get("discount_percent"))
#             discount_amount = flt(pricing.get("discount_amount"))
#             final_rate = flt(pricing.get("final_rate"))
#             pricing_rule = pricing.get("pricing_rule") or ""

#             promo_flag = 1 if (pricing_rule or discount_percent > 0 or discount_amount > 0) else 0

#             # promo filter
#             if promo_applied == "Yes" and not promo_flag:
#                 continue
#             if promo_applied == "No" and promo_flag:
#                 continue

#             final_rate_with_vat = flt(final_rate * (1 + (VAT_RATE / 100.0)))

#             data.append({
#                 "customer_group": cg or "",
#                 "item_code": item_code,
#                 "item_name": item_name,
#                 "item_group": it_group,
#                 "price_list": price_list,
#                 "base_rate": base_rate,
#                 "promo_applied": promo_flag,
#                 "pricing_rule": pricing_rule,
#                 "discount_percent": discount_percent,
#                 "discount_amount": discount_amount,
#                 "final_rate": final_rate,
#                 "final_rate_with_vat": final_rate_with_vat,
#             })

#     return columns, data


# # --------------------------------------------------------------------
# # Columns
# # --------------------------------------------------------------------
# def _get_columns():
#     return [
#         {"label": "Customer Group", "fieldname": "customer_group", "fieldtype": "Link", "options": "Customer Group", "width": 180},
#         {"label": "Item Code", "fieldname": "item_code", "fieldtype": "Link", "options": "Item", "width": 160},
#         {"label": "Item Name", "fieldname": "item_name", "fieldtype": "Data", "width": 240},
#         {"label": "Item Group", "fieldname": "item_group", "fieldtype": "Link", "options": "Item Group", "width": 170},
#         {"label": "Price List", "fieldname": "price_list", "fieldtype": "Data", "width": 140},
#         {"label": "Base Rate", "fieldname": "base_rate", "fieldtype": "Currency", "width": 120},
#         {"label": "Promo Applied", "fieldname": "promo_applied", "fieldtype": "Check", "width": 110},
#         {"label": "Pricing Rule", "fieldname": "pricing_rule", "fieldtype": "Link", "options": "Pricing Rule", "width": 220},
#         {"label": "Discount %", "fieldname": "discount_percent", "fieldtype": "Percent", "width": 110},
#         {"label": "Discount Amount", "fieldname": "discount_amount", "fieldtype": "Currency", "width": 130},
#         {"label": "Final Rate", "fieldname": "final_rate", "fieldtype": "Currency", "width": 120},
#         {"label": "Final Rate (VAT 15%)", "fieldname": "final_rate_with_vat", "fieldtype": "Currency", "width": 150},
#     ]


# # --------------------------------------------------------------------
# # Item fetch
# # --------------------------------------------------------------------
# def _get_items(item=None, allowed_item_groups=None, max_rows=200):
#     f = {"disabled": 0}
#     if item:
#         f["name"] = item
#     if allowed_item_groups:
#         f["item_group"] = ("in", tuple(allowed_item_groups))

#     return frappe.get_all(
#         "Item",
#         filters=f,
#         fields=["name as item_code", "item_name", "item_group"],
#         order_by="modified desc",
#         limit_page_length=max_rows,
#     ) or []


# # --------------------------------------------------------------------
# # Pricing via ERPNext pricing engine
# # --------------------------------------------------------------------
# def _get_pricing_from_engine(company, price_list, as_of_date, item_code, customer_group=None):
#     try:
#         from erpnext.stock.get_item_details import get_item_details
#     except Exception:
#         return {"base_rate": 0, "discount_percent": 0, "discount_amount": 0, "final_rate": 0, "pricing_rule": ""}

#     args = frappe._dict({
#         "doctype": "Sales Order",
#         "company": company,
#         "transaction_date": as_of_date,

#         "selling_price_list": price_list,
#         "price_list": price_list,

#         "item_code": item_code,
#         "qty": 1,
#         "conversion_factor": 1,

#         "conversion_rate": 1,
#         "plc_conversion_rate": 1,

#         "customer_group": customer_group,
#         "ignore_pricing_rule": 0,
#     })

#     out = get_item_details(args) or {}

#     base_rate = flt(out.get("price_list_rate") or out.get("base_price_list_rate") or out.get("rate") or 0)
#     discount_percent = flt(out.get("discount_percentage") or out.get("discount_percent") or 0)

#     discount_amount = flt(
#         out.get("discount_amount")
#         or out.get("discount_amount_on_rate")
#         or out.get("discount_amount_on_price_list_rate")
#         or 0
#     )

#     # ✅ Final Rate = base - discount amount (preferred)
#     if discount_amount:
#         final_rate = base_rate - discount_amount
#     elif discount_percent:
#         final_rate = base_rate * (1 - (discount_percent / 100.0))
#     else:
#         final_rate = base_rate

#     if final_rate < 0:
#         final_rate = 0

#     pricing_rule = out.get("pricing_rule") or ""

#     return {
#         "base_rate": flt(base_rate),
#         "discount_percent": flt(discount_percent),
#         "discount_amount": flt(discount_amount),
#         "final_rate": flt(final_rate),
#         "pricing_rule": pricing_rule,
#     }


# # --------------------------------------------------------------------
# # Tree helpers
# # --------------------------------------------------------------------
# def _get_descendants(doctype, parent):
#     parent_row = frappe.db.get_value(doctype, parent, ["lft", "rgt"], as_dict=True)
#     if not parent_row:
#         return []
#     return frappe.get_all(
#         doctype,
#         filters={"lft": (">", parent_row.lft), "rgt": ("<", parent_row.rgt)},
#         pluck="name",
#         order_by="lft asc",
#     ) or []


# def _as_int(v):
#     try:
#         return int(v)
#     except Exception:
#         return 0


# def _normalize_promo(v):
#     if v is None:
#         return "All"
#     s = str(v).strip()
#     if not s:
#         return "All"
#     s_low = s.lower()
#     if s_low in ("all",):
#         return "All"
#     if s_low in ("yes", "1", "true", "y"):
#         return "Yes"
#     if s_low in ("no", "0", "false", "n"):
#         return "No"
#     return "All"


# def _parse_multi(v):
#     """
#     MultiSelectList returns list in UI,
#     but Prepared Report / background may send JSON string.
#     """
#     if not v:
#         return []
#     if isinstance(v, (list, tuple)):
#         return [x for x in v if x]

#     if isinstance(v, str):
#         s = v.strip()
#         if not s:
#             return []
#         # try json list
#         try:
#             out = json.loads(s)
#             if isinstance(out, list):
#                 return [x for x in out if x]
#         except Exception:
#             pass
#         # fallback: comma separated
#         if "," in s:
#             return [x.strip() for x in s.split(",") if x.strip()]
#         return [s]

#     return []



# import frappe
# from frappe.utils import getdate
# from frappe.utils.data import flt


# DEFAULT_ITEM_GROUP = "02-Products"
# DEFAULT_PRICE_LIST = "Standard Selling"
# DEFAULT_MAX_ROWS = 500


# def execute(filters=None):
#     filters = frappe._dict(filters or {})

#     # -------------------------
#     # Defaults (report must load even without manual filters)
#     # -------------------------
#     company = (
#         filters.get("company")
#         or frappe.defaults.get_user_default("company")
#         or frappe.db.get_single_value("Global Defaults", "default_company")
#     )
#     if not company:
#         frappe.throw("Please set Default Company in Global Defaults or select Company filter.")

#     as_of_date = getdate(filters.get("as_of_date") or frappe.utils.getdate())
#     price_list = (filters.get("price_list") or DEFAULT_PRICE_LIST).strip()

#     customer_group_mode = (filters.get("customer_group_mode") or "All (No Group Context)").strip()
#     customer_group = (filters.get("customer_group") or "").strip() or None
#     include_child_customer_groups = _as_int(filters.get("include_child_customer_groups"))

#     item_group = (filters.get("item_group") or DEFAULT_ITEM_GROUP).strip()
#     include_child_item_groups = _as_int(filters.get("include_child_item_groups"))

#     item = (filters.get("item") or "").strip() or None
#     promo_applied = _normalize_promo(filters.get("promo_applied"))

#     max_rows = _as_int(filters.get("max_rows") or DEFAULT_MAX_ROWS) or DEFAULT_MAX_ROWS
#     max_customer_groups = _as_int(filters.get("max_customer_groups") or 50) or 50

#     columns = _get_columns(show_customer_group=True)

#     # -------------------------
#     # Build allowed item groups
#     # -------------------------
#     allowed_item_groups = None
#     if item_group:
#         allowed_item_groups = [item_group]
#         if include_child_item_groups:
#             allowed_item_groups += _get_descendants("Item Group", item_group)

#     # -------------------------
#     # Items
#     # -------------------------
#     items = _get_items(item=item, allowed_item_groups=allowed_item_groups, max_rows=max_rows)
#     if not items:
#         return columns, []

#     # -------------------------
#     # Customer Group list to iterate
#     # -------------------------
#     customer_groups_to_run = []

#     if customer_group_mode == "Selected Group":
#         # only selected group context
#         if not customer_group:
#             # still allow report: no customer group context
#             customer_groups_to_run = [None]
#         else:
#             customer_groups_to_run = [customer_group]
#             if include_child_customer_groups:
#                 customer_groups_to_run += _get_descendants("Customer Group", customer_group)

#     elif customer_group_mode == "All Customer Groups":
#         # IMPORTANT: this can be heavy, so we limit by max_customer_groups
#         customer_groups_to_run = _get_customer_groups(limit=max_customer_groups)
#         if not customer_groups_to_run:
#             # fallback
#             customer_groups_to_run = [None]

#     else:
#         # All (No Group Context)
#         customer_groups_to_run = [None]

#     # -------------------------
#     # Build rows
#     # -------------------------
#     data = []
#     for cg in customer_groups_to_run:
#         for it in items:
#             item_code = it["item_code"]
#             item_name = it["item_name"]
#             it_group = it["item_group"]

#             pricing = _get_pricing_from_engine(
#                 company=company,
#                 price_list=price_list,
#                 as_of_date=as_of_date,
#                 item_code=item_code,
#                 customer_group=cg,
#             )

#             base_rate = flt(pricing.get("base_rate"))
#             discount_percent = flt(pricing.get("discount_percent"))
#             discount_amount = flt(pricing.get("discount_amount"))
#             final_rate = flt(pricing.get("final_rate"))
#             pricing_rule = pricing.get("pricing_rule") or ""

#             promo_flag = 1 if (pricing_rule or discount_percent > 0 or discount_amount > 0) else 0

#             # promo filter
#             if promo_applied == "Yes" and not promo_flag:
#                 continue
#             if promo_applied == "No" and promo_flag:
#                 continue

#             data.append({
#                 "customer_group": cg or "",
#                 "item_code": item_code,
#                 "item_name": item_name,
#                 "item_group": it_group,
#                 "price_list": price_list,
#                 "base_rate": base_rate,
#                 "promo_applied": promo_flag,
#                 "pricing_rule": pricing_rule,
#                 "discount_percent": discount_percent,
#                 "discount_amount": discount_amount,
#                 "final_rate": final_rate,
#             })

#     return columns, data


# # --------------------------------------------------------------------
# # Columns
# # --------------------------------------------------------------------
# def _get_columns(show_customer_group=True):
#     cols = []
#     if show_customer_group:
#         cols.append({
#             "label": "Customer Group",
#             "fieldname": "customer_group",
#             "fieldtype": "Link",
#             "options": "Customer Group",
#             "width": 180
#         })

#     cols += [
#         {"label": "Item Code", "fieldname": "item_code", "fieldtype": "Link", "options": "Item", "width": 160},
#         {"label": "Item Name", "fieldname": "item_name", "fieldtype": "Data", "width": 240},
#         {"label": "Item Group", "fieldname": "item_group", "fieldtype": "Link", "options": "Item Group", "width": 170},
#         {"label": "Price List", "fieldname": "price_list", "fieldtype": "Data", "width": 140},
#         {"label": "Base Rate", "fieldname": "base_rate", "fieldtype": "Currency", "width": 120},
#         {"label": "Promo Applied", "fieldname": "promo_applied", "fieldtype": "Check", "width": 110},
#         {"label": "Pricing Rule", "fieldname": "pricing_rule", "fieldtype": "Link", "options": "Pricing Rule", "width": 220},
#         {"label": "Discount %", "fieldname": "discount_percent", "fieldtype": "Percent", "width": 110},
#         {"label": "Discount Amount", "fieldname": "discount_amount", "fieldtype": "Currency", "width": 130},
#         {"label": "Final Rate", "fieldname": "final_rate", "fieldtype": "Currency", "width": 120},
#     ]
#     return cols


# # --------------------------------------------------------------------
# # Item fetch
# # --------------------------------------------------------------------
# def _get_items(item=None, allowed_item_groups=None, max_rows=200):
#     filters = {"disabled": 0}
#     if item:
#         filters["name"] = item
#     if allowed_item_groups:
#         filters["item_group"] = ("in", tuple(allowed_item_groups))

#     return frappe.get_all(
#         "Item",
#         filters=filters,
#         fields=["name as item_code", "item_name", "item_group"],
#         order_by="modified desc",
#         limit_page_length=max_rows,
#     ) or []


# def _get_customer_groups(limit=50):
#     # You can adjust this ordering to your preference
#     return frappe.get_all(
#         "Customer Group",
#         fields=["name"],
#         order_by="lft asc",
#         limit_page_length=limit,
#         pluck="name"
#     ) or []


# # --------------------------------------------------------------------
# # Pricing via ERPNext pricing engine
# # --------------------------------------------------------------------
# def _get_pricing_from_engine(company, price_list, as_of_date, item_code, customer_group=None):
#     try:
#         from erpnext.stock.get_item_details import get_item_details
#     except Exception:
#         return {"base_rate": 0, "discount_percent": 0, "discount_amount": 0, "final_rate": 0, "pricing_rule": ""}

#     args = frappe._dict({
#         "doctype": "Sales Order",
#         "company": company,
#         "transaction_date": as_of_date,

#         "selling_price_list": price_list,
#         "price_list": price_list,

#         "item_code": item_code,
#         "qty": 1,
#         "conversion_factor": 1,

#         "conversion_rate": 1,
#         "plc_conversion_rate": 1,

#         "customer_group": customer_group,
#         "ignore_pricing_rule": 0,
#     })

#     out = get_item_details(args) or {}

#     base_rate = flt(out.get("price_list_rate") or out.get("base_price_list_rate") or out.get("rate") or 0)
#     discount_percent = flt(out.get("discount_percentage") or out.get("discount_percent") or 0)

#     discount_amount = flt(
#         out.get("discount_amount")
#         or out.get("discount_amount_on_rate")
#         or out.get("discount_amount_on_price_list_rate")
#         or 0
#     )

#     # Final Rate = Base - Discount Amount (your required logic)
#     if discount_amount:
#         final_rate = base_rate - discount_amount
#     elif discount_percent:
#         final_rate = base_rate * (1 - (discount_percent / 100.0))
#     else:
#         final_rate = base_rate

#     if final_rate < 0:
#         final_rate = 0

#     pricing_rule = out.get("pricing_rule") or ""

#     return {
#         "base_rate": flt(base_rate),
#         "discount_percent": flt(discount_percent),
#         "discount_amount": flt(discount_amount),
#         "final_rate": flt(final_rate),
#         "pricing_rule": pricing_rule,
#     }


# # --------------------------------------------------------------------
# # Tree helpers
# # --------------------------------------------------------------------
# def _get_descendants(doctype, parent):
#     parent_row = frappe.db.get_value(doctype, parent, ["lft", "rgt"], as_dict=True)
#     if not parent_row:
#         return []

#     return frappe.get_all(
#         doctype,
#         filters={"lft": (">", parent_row.lft), "rgt": ("<", parent_row.rgt)},
#         pluck="name",
#         order_by="lft asc",
#     ) or []


# def _as_int(v):
#     try:
#         return int(v)
#     except Exception:
#         return 0


# def _normalize_promo(v):
#     if v is None:
#         return "All"
#     s = str(v).strip()
#     if not s:
#         return "All"
#     s_low = s.lower()
#     if s_low in ("all",):
#         return "All"
#     if s_low in ("yes", "1", "true", "y"):
#         return "Yes"
#     if s_low in ("no", "0", "false", "n"):
#         return "No"
#     return "All"



# import frappe
# from frappe.utils import getdate
# from frappe.utils.data import flt

# VAT_RATE = 0.15


# def execute(filters=None):
#     filters = frappe._dict(filters or {})

#     # -------------------------
#     # Defaults
#     # -------------------------
#     company = filters.get("company") or frappe.defaults.get_user_default("company")
#     if not company:
#         frappe.throw("Company is required")

#     as_of_date = getdate(filters.get("as_of_date") or frappe.utils.getdate())
#     price_list = filters.get("price_list") or "Standard Selling"

#     customer_group = filters.get("customer_group")
#     include_child_customer_groups = int(filters.get("include_child_customer_groups") or 0)

#     item_group = filters.get("item_group") or "02-Products"
#     include_child_item_groups = int(filters.get("include_child_item_groups") or 0)

#     item = filters.get("item")  # optional item filter
#     promo_applied = filters.get("promo_applied") or "All"  # All / Yes / No
#     max_rows = int(filters.get("max_rows") or 200)

#     columns = _get_columns(show_customer_group=True)

#     # -------------------------
#     # Build allowed groups lists
#     # -------------------------
#     allowed_customer_groups = None
#     if customer_group:
#         allowed_customer_groups = [customer_group]
#         if include_child_customer_groups:
#             allowed_customer_groups += _get_descendants("Customer Group", customer_group)

#     allowed_item_groups = None
#     if item_group:
#         allowed_item_groups = [item_group]
#         if include_child_item_groups:
#             allowed_item_groups += _get_descendants("Item Group", item_group)

#     # -------------------------
#     # Fetch items
#     # -------------------------
#     items = _get_items(
#         item=item,
#         allowed_item_groups=allowed_item_groups,
#         max_rows=max_rows,
#     )

#     if not items:
#         return columns, []

#     # -------------------------
#     # Build rows
#     # -------------------------
#     data = []

#     # simple cache to reduce slowness
#     pricing_cache = {}

#     for it in items:
#         item_code = it["item_code"]
#         item_name = it["item_name"]
#         it_group = it["item_group"]

#         cache_key = f"{company}|{price_list}|{as_of_date}|{item_code}|{customer_group or ''}"
#         if cache_key in pricing_cache:
#             pricing = pricing_cache[cache_key]
#         else:
#             pricing = _get_pricing_from_engine(
#                 company=company,
#                 price_list=price_list,
#                 as_of_date=as_of_date,
#                 item_code=item_code,
#                 customer_group=customer_group,
#             )
#             pricing_cache[cache_key] = pricing

#         base_rate = flt(pricing.get("base_rate"))
#         discount_percent = flt(pricing.get("discount_percent"))
#         discount_amount = flt(pricing.get("discount_amount"))
#         final_rate = flt(pricing.get("final_rate"))
#         pricing_rule = pricing.get("pricing_rule") or ""
#         promo_flag = 1 if (pricing_rule or discount_percent > 0 or discount_amount > 0) else 0

#         # promo filter
#         if promo_applied == "Yes" and not promo_flag:
#             continue
#         if promo_applied == "No" and promo_flag:
#             continue

#         final_rate_with_vat = flt(final_rate * (1 + VAT_RATE))

#         cg_display = customer_group or ""

#         data.append({
#             "customer_group": cg_display,
#             "item_code": item_code,
#             "item_name": item_name,
#             "item_group": it_group,
#             "price_list": price_list,
#             "base_rate": base_rate,
#             "promo_applied": promo_flag,
#             "pricing_rule": pricing_rule,
#             "discount_percent": discount_percent,
#             "discount_amount": discount_amount,
#             "final_rate": final_rate,
#             "final_rate_with_vat": final_rate_with_vat,
#         })

#     return columns, data


# # --------------------------------------------------------------------
# # Columns
# # --------------------------------------------------------------------
# def _get_columns(show_customer_group=True):
#     cols = []
#     if show_customer_group:
#         cols.append({
#             "label": "Customer Group",
#             "fieldname": "customer_group",
#             "fieldtype": "Link",
#             "options": "Customer Group",
#             "width": 170
#         })

#     cols += [
#         {"label": "Item Code", "fieldname": "item_code", "fieldtype": "Link", "options": "Item", "width": 160},
#         {"label": "Item Name", "fieldname": "item_name", "fieldtype": "Data", "width": 240},
#         {"label": "Item Group", "fieldname": "item_group", "fieldtype": "Link", "options": "Item Group", "width": 170},
#         {"label": "Price List", "fieldname": "price_list", "fieldtype": "Data", "width": 140},
#         {"label": "Base Rate", "fieldname": "base_rate", "fieldtype": "Currency", "width": 120},
#         {"label": "Promo Applied", "fieldname": "promo_applied", "fieldtype": "Check", "width": 110},
#         {"label": "Pricing Rule", "fieldname": "pricing_rule", "fieldtype": "Link", "options": "Pricing Rule", "width": 220},
#         {"label": "Discount %", "fieldname": "discount_percent", "fieldtype": "Percent", "width": 110},
#         {"label": "Discount Amount", "fieldname": "discount_amount", "fieldtype": "Currency", "width": 130},
#         {"label": "Final Rate", "fieldname": "final_rate", "fieldtype": "Currency", "width": 120},
#         {"label": "Final Rate + VAT (15%)", "fieldname": "final_rate_with_vat", "fieldtype": "Currency", "width": 170},
#     ]
#     return cols


# # --------------------------------------------------------------------
# # Item fetch
# # --------------------------------------------------------------------
# def _get_items(item=None, allowed_item_groups=None, max_rows=200):
#     filters = {"disabled": 0}
#     if item:
#         filters["name"] = item

#     if allowed_item_groups:
#         filters["item_group"] = ("in", tuple(allowed_item_groups))

#     rows = frappe.get_all(
#         "Item",
#         filters=filters,
#         fields=["name as item_code", "item_name", "item_group"],
#         order_by="modified desc",
#         limit_page_length=max_rows,
#     )
#     return rows or []


# # --------------------------------------------------------------------
# # Pricing via ERPNext pricing engine
# # --------------------------------------------------------------------
# def _get_pricing_from_engine(company, price_list, as_of_date, item_code, customer_group=None):
#     """
#     ✅ Accurate pricing using ERPNext engine
#     ✅ Always produces Discount % and Discount Amount even when engine doesn't return them.
#     ✅ Final Rate always equals: Base Rate - Discount Amount
#     """
#     try:
#         from erpnext.stock.get_item_details import get_item_details
#     except Exception:
#         return {
#             "base_rate": 0,
#             "discount_percent": 0,
#             "discount_amount": 0,
#             "final_rate": 0,
#             "pricing_rule": "",
#         }

#     args = frappe._dict({
#         "doctype": "Sales Order",
#         "company": company,
#         "transaction_date": as_of_date,

#         # Selling price list
#         "selling_price_list": price_list,
#         "price_list": price_list,

#         "item_code": item_code,
#         "qty": 1,
#         "conversion_factor": 1,

#         "conversion_rate": 1,
#         "plc_conversion_rate": 1,

#         "customer_group": customer_group,
#         "ignore_pricing_rule": 0,
#     })

#     out = get_item_details(args) or {}

#     # Base rate from engine
#     base_rate = flt(
#         out.get("price_list_rate")
#         or out.get("base_price_list_rate")
#         or out.get("base_rate")
#         or 0
#     )

#     # Final rate from engine (this is AFTER discount)
#     engine_rate = flt(
#         out.get("rate")
#         or out.get("net_rate")
#         or out.get("price_list_rate")
#         or 0
#     )

#     # Pricing rule name (key differs sometimes)
#     pricing_rule = (
#         out.get("pricing_rule")
#         or out.get("pricing_rules")
#         or out.get("pricing_rule_name")
#         or ""
#     )

#     # Discount values:
#     # Some versions return discount_amount / discount_percentage, many do NOT.
#     # So compute from base_rate - engine_rate (always works).
#     computed_discount_amount = flt(base_rate - engine_rate)
#     if computed_discount_amount < 0:
#         computed_discount_amount = 0.0

#     # Try reading discount % from engine, else compute
#     discount_percent = flt(out.get("discount_percentage") or out.get("discount_percent") or 0)
#     if not discount_percent and base_rate:
#         discount_percent = flt((computed_discount_amount / base_rate) * 100)

#     discount_amount = flt(out.get("discount_amount") or out.get("discount_amount_on_rate") or 0)
#     if not discount_amount:
#         discount_amount = computed_discount_amount

#     # ✅ Final Rate must be base - discount amount
#     final_rate = flt(base_rate - discount_amount)
#     if final_rate < 0:
#         final_rate = 0.0

#     return {
#         "base_rate": flt(base_rate),
#         "discount_percent": flt(discount_percent),
#         "discount_amount": flt(discount_amount),
#         "final_rate": flt(final_rate),
#         "pricing_rule": pricing_rule,
#     }


# # --------------------------------------------------------------------
# # Tree helpers
# # --------------------------------------------------------------------
# def _get_descendants(doctype, parent):
#     """
#     Returns all descendants of a tree doctype node.
#     Works for Item Group / Customer Group.
#     """
#     parent_row = frappe.db.get_value(doctype, parent, ["lft", "rgt"], as_dict=True)
#     if not parent_row:
#         return []

#     rows = frappe.get_all(
#         doctype,
#         filters={
#             "lft": (">", parent_row.lft),
#             "rgt": ("<", parent_row.rgt),
#         },
#         pluck="name",
#         order_by="lft asc",
#     )
#     return rows or []
