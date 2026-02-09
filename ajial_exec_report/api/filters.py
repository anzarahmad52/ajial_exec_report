"""
Filter Options API for CEO Dashboard
Path: apps/ajial_exec_report/ajial_exec_report/api/filters.py

Returns dropdown options in the format:
[
  {"label": "Qassim", "value": "Qassim"},
  ...
]

Expected keys by ceo-dashboard.js:
- territories
- customer_groups
- salesman_users
"""

import frappe

ALLOWED_ROLES = {"CEO", "CFO", "System Manager"}


def _check_access():
    if frappe.session.user == "Guest":
        frappe.throw("Login required")

    roles = set(frappe.get_roles(frappe.session.user))
    if not (roles & ALLOWED_ROLES):
        frappe.throw("Not permitted")


def _opt(label, value=None):
    return {"label": label, "value": value if value is not None else label}


def _get_company(company=None):
    return (
        company
        or frappe.defaults.get_user_default("company")
        or frappe.db.get_single_value("Global Defaults", "default_company")
    )


def _get_territories():
    rows = frappe.get_all(
        "Territory",
        filters={"is_group": 0},
        fields=["name"],
        order_by="name asc",
        limit_page_length=5000,
    )
    return [_opt(r.name, r.name) for r in rows]


def _get_customer_groups():
    rows = frappe.get_all(
        "Customer Group",
        filters={"is_group": 0},
        fields=["name"],
        order_by="name asc",
        limit_page_length=5000,
    )
    return [_opt(r.name, r.name) for r in rows]


def _get_salesman_users():
    """
    We use ERPNext Users who have role 'Sales User'
    """
    # NOTE: `tabHas Role` is standard in Frappe
    rows = frappe.db.sql(
        """
        SELECT u.name, IFNULL(u.full_name, u.name) AS full_name
        FROM `tabUser` u
        INNER JOIN `tabHas Role` hr ON hr.parent = u.name
        WHERE u.enabled = 1
          AND u.name != 'Guest'
          AND hr.role = 'Sales User'
        ORDER BY full_name ASC
        """,
        as_dict=True,
    )

    return [{"label": r["full_name"], "value": r["name"]} for r in rows]


@frappe.whitelist()
def get_filter_options(module="selling", company=None):
    """
    Returns filter dropdown options.
    module currently not used heavily, but kept for future.
    """
    _check_access()

    company = _get_company(company)
    module = (module or "selling").strip().lower()

    # Basic filters used across dashboard
    result = {
        "company": company,
        "territories": _get_territories(),
        "customer_groups": _get_customer_groups(),
        "salesman_users": _get_salesman_users(),
    }

    return result
