# /home/frappe/frappe-bench/apps/ajial_exec_report/ajial_exec_report/api/ceo_dashboard.py

import frappe
from frappe.utils import getdate

from ajial_exec_report.api import selling, buying, stock, finance, hr
from ajial_exec_report.api import filters as filters_api

ALLOWED_ROLES = {"CEO", "CFO", "System Manager"}

# UI default suggestion only (DO NOT enforce in backend)
DEFAULT_ITEM_GROUP = "02-Products"


def _check_access():
    if frappe.session.user == "Guest":
        frappe.throw("Login required")

    roles = set(frappe.get_roles(frappe.session.user))
    if not (roles & ALLOWED_ROLES):
        frappe.throw("Not permitted")


def _get_company(filters=None):
    filters = filters or {}
    return (
        filters.get("company")
        or frappe.defaults.get_user_default("company")
        or frappe.db.get_single_value("Global Defaults", "default_company")
    )


def _safe_getdate(v):
    if v in (None, ""):
        return None
    if isinstance(v, str) and v.strip().lower() in ("null", "none", "undefined"):
        return None
    return getdate(v)


def _normalize_filters(filters):
    if isinstance(filters, str):
        try:
            filters = frappe.parse_json(filters)
        except Exception:
            filters = {}

    filters = filters or {}
    if not isinstance(filters, dict):
        filters = {}

    cleaned = {}
    for k, v in filters.items():
        if not k:
            continue

        if isinstance(v, str):
            vv = v.strip()
            if vv == "" or vv.lower() in ("null", "none", "undefined"):
                cleaned[k] = None
            else:
                cleaned[k] = vv
        else:
            cleaned[k] = v

    return cleaned


def _attach_meta(data, module, company, from_date, to_date, filters, ok=True, error=None):
    """
    IMPORTANT UI-SAFE:
    - Keep existing keys at root (kpis, trend, etc.)
    - Add meta keys at root (ok, module, company, period, defaults, filters_applied)
    """
    data = data or {}
    if not isinstance(data, dict):
        data = {"data": data}

    data["ok"] = bool(ok)
    data["module"] = module
    data["company"] = company
    data["period"] = {
        "from_date": str(from_date) if from_date else None,
        "to_date": str(to_date) if to_date else None,
    }
    data["filters_applied"] = filters or {}
    data.setdefault("defaults", {})
    data["defaults"]["item_group"] = DEFAULT_ITEM_GROUP

    if error:
        data["error"] = str(error)

    return data


@frappe.whitelist()
def get_dashboard(module, from_date, to_date, filters=None):
    """
    Main dashboard endpoint
    module: selling | buying | stock | finance | hr
    filters: dict (json from JS)
    """
    _check_access()

    module = (module or "").strip().lower()
    filters = _normalize_filters(filters)

    fd = _safe_getdate(from_date)
    td = _safe_getdate(to_date)

    company = _get_company(filters)

    # if missing dates -> return visible error (UI can show message)
    if not fd or not td:
        return _attach_meta(
            {"kpis": {}, "trend": {}, "note": "Missing from_date/to_date"},
            module,
            company,
            fd,
            td,
            filters,
            ok=False,
            error="Missing from_date/to_date",
        )

    # swap if user selected wrong order
    if fd > td:
        fd, td = td, fd

    if not company:
        return _attach_meta(
            {"kpis": {}, "trend": {}, "note": "Company is not set"},
            module,
            company,
            fd,
            td,
            filters,
            ok=False,
            error="Company is not set (User Default or Global Defaults)",
        )

    try:
        if module == "selling":
            data = selling.get_selling_data(fd, td, company, filters)
            return _attach_meta(data, module, company, fd, td, filters, ok=True)

        if module == "buying":
            data = buying.get_buying_data(fd, td, company, filters)
            return _attach_meta(data, module, company, fd, td, filters, ok=True)

        if module == "stock":
            data = stock.get_stock_data(fd, td, company, filters)
            return _attach_meta(data, module, company, fd, td, filters, ok=True)

        if module == "finance":
            data = finance.get_finance_data(fd, td, company, filters)
            return _attach_meta(data, module, company, fd, td, filters, ok=True)

        if module == "hr":
            data = hr.get_hr_data(fd, td, company, filters)
            return _attach_meta(data, module, company, fd, td, filters, ok=True)

        return _attach_meta(
            {"kpis": {}, "trend": {}, "note": "Invalid module"},
            module,
            company,
            fd,
            td,
            filters,
            ok=False,
            error="Invalid module",
        )

    except Exception as e:
        frappe.log_error(title="ajial_exec_report.get_dashboard failed", message=frappe.get_traceback())
        return _attach_meta(
            {"kpis": {}, "trend": {}, "note": "Server error"},
            module,
            company,
            fd,
            td,
            filters,
            ok=False,
            error=e,
        )


@frappe.whitelist()
def get_filter_options(module="selling"):
    _check_access()
    module = (module or "selling").strip().lower()
    company = _get_company()
    if not company:
        frappe.throw("Company is not set")
    return filters_api.get_filter_options(module=module, company=company)


@frappe.whitelist()
def selling_drilldown_customers(from_date, to_date, filters=None, territory=None, limit=50):
    _check_access()

    filters = _normalize_filters(filters)
    fd = _safe_getdate(from_date)
    td = _safe_getdate(to_date)
    if not fd or not td:
        return []
    if fd > td:
        fd, td = td, fd

    company = _get_company(filters)
    if not company:
        return []

    if territory:
        filters["territory"] = territory

    try:
        return selling.drilldown_customers(fd, td, company, filters, limit=limit)
    except Exception:
        frappe.log_error(title="ajial_exec_report.selling_drilldown_customers failed", message=frappe.get_traceback())
        return []


@frappe.whitelist()
def selling_drilldown_salesmen(from_date, to_date, filters=None, territory=None, limit=50):
    _check_access()

    filters = _normalize_filters(filters)
    fd = _safe_getdate(from_date)
    td = _safe_getdate(to_date)
    if not fd or not td:
        return []
    if fd > td:
        fd, td = td, fd

    company = _get_company(filters)
    if not company:
        return []

    if territory:
        filters["territory"] = territory

    try:
        return selling.drilldown_salesmen(fd, td, company, filters, limit=limit)
    except Exception:
        frappe.log_error(title="ajial_exec_report.selling_drilldown_salesmen failed", message=frappe.get_traceback())
        return []



# # /home/frappe/frappe-bench/apps/ajial_exec_report/ajial_exec_report/api/ceo_dashboard.py

# import frappe
# from frappe.utils import getdate

# from ajial_exec_report.api import selling, buying, stock, finance, hr
# from ajial_exec_report.api import filters as filters_api

# ALLOWED_ROLES = {"CEO", "CFO", "System Manager"}

# # UI default suggestion only (DO NOT enforce in backend)
# DEFAULT_ITEM_GROUP = "02-Products"


# def _check_access():
#     if frappe.session.user == "Guest":
#         frappe.throw("Login required")

#     roles = set(frappe.get_roles(frappe.session.user))
#     if not (roles & ALLOWED_ROLES):
#         frappe.throw("Not permitted")


# def _get_company(filters=None):
#     filters = filters or {}
#     return (
#         filters.get("company")
#         or frappe.defaults.get_user_default("company")
#         or frappe.db.get_single_value("Global Defaults", "default_company")
#     )


# def _safe_getdate(v):
#     if v in (None, ""):
#         return None
#     if isinstance(v, str) and v.strip().lower() in ("null", "none", "undefined"):
#         return None
#     return getdate(v)


# def _normalize_filters(filters):
#     if isinstance(filters, str):
#         try:
#             filters = frappe.parse_json(filters)
#         except Exception:
#             filters = {}

#     filters = filters or {}
#     if not isinstance(filters, dict):
#         filters = {}

#     cleaned = {}
#     for k, v in filters.items():
#         if not k:
#             continue

#         if isinstance(v, str):
#             vv = v.strip()
#             if vv == "" or vv.lower() in ("null", "none", "undefined"):
#                 cleaned[k] = None
#             else:
#                 cleaned[k] = vv
#         else:
#             cleaned[k] = v
#     return cleaned


# def _attach_meta(data, module, company, from_date, to_date, filters, defaults=None, ok=True, error=None):
#     """
#     IMPORTANT: do not break UI
#     - keep existing keys (kpis, trend, etc.)
#     - add meta keys alongside
#     """
#     data = data or {}
#     data["ok"] = bool(ok)
#     data["module"] = module
#     data["company"] = company
#     data["period"] = {"from_date": str(from_date) if from_date else None, "to_date": str(to_date) if to_date else None}
#     data["filters_applied"] = filters or {}
#     data.setdefault("defaults", {})
#     if defaults:
#         data["defaults"].update(defaults)
#     if error:
#         data["error"] = str(error)
#     return data


# @frappe.whitelist()
# def get_dashboard(module, from_date, to_date, filters=None):
#     _check_access()

#     module = (module or "").strip().lower()
#     filters = _normalize_filters(filters)

#     fd = _safe_getdate(from_date)
#     td = _safe_getdate(to_date)

#     company = _get_company(filters)

#     if not fd or not td:
#         return _attach_meta(
#             {"kpis": {}, "trend": {}},
#             module,
#             company,
#             fd,
#             td,
#             filters,
#             defaults={"item_group": DEFAULT_ITEM_GROUP},
#             ok=False,
#             error="Missing from_date/to_date",
#         )

#     if fd > td:
#         fd, td = td, fd

#     if not company:
#         return _attach_meta(
#             {"kpis": {}, "trend": {}},
#             module,
#             company,
#             fd,
#             td,
#             filters,
#             defaults={"item_group": DEFAULT_ITEM_GROUP},
#             ok=False,
#             error="Company is not set (User Default or Global Defaults)",
#         )

#     defaults = {"item_group": DEFAULT_ITEM_GROUP}

#     try:
#         if module == "selling":
#             data = selling.get_selling_data(fd, td, company, filters)
#             return _attach_meta(data, module, company, fd, td, filters, defaults=defaults, ok=True)

#         if module == "buying":
#             data = buying.get_buying_data(fd, td, company, filters)
#             return _attach_meta(data, module, company, fd, td, filters, defaults=defaults, ok=True)

#         if module == "stock":
#             data = stock.get_stock_data(fd, td, company, filters)
#             return _attach_meta(data, module, company, fd, td, filters, defaults=defaults, ok=True)

#         if module == "finance":
#             data = finance.get_finance_data(fd, td, company, filters)
#             return _attach_meta(data, module, company, fd, td, filters, ok=True)

#         if module == "hr":
#             data = hr.get_hr_data(fd, td, company, filters)
#             return _attach_meta(data, module, company, fd, td, filters, ok=True)

#         return _attach_meta(
#             {"kpis": {}, "trend": {}, "note": "Invalid module"},
#             module,
#             company,
#             fd,
#             td,
#             filters,
#             ok=False,
#             error="Invalid module",
#         )

#     except Exception as e:
#         frappe.log_error(title="ajial_exec_report.get_dashboard failed", message=frappe.get_traceback())
#         return _attach_meta(
#             {"kpis": {}, "trend": {}},
#             module,
#             company,
#             fd,
#             td,
#             filters,
#             defaults=defaults,
#             ok=False,
#             error=e,
#         )


# @frappe.whitelist()
# def get_filter_options(module="selling"):
#     _check_access()
#     module = (module or "selling").strip().lower()
#     company = _get_company()
#     if not company:
#         frappe.throw("Company is not set")
#     return filters_api.get_filter_options(module=module, company=company)


# @frappe.whitelist()
# def selling_drilldown_customers(from_date, to_date, filters=None, territory=None, limit=50):
#     _check_access()
#     filters = _normalize_filters(filters)
#     fd = _safe_getdate(from_date)
#     td = _safe_getdate(to_date)
#     if not fd or not td:
#         return []
#     if fd > td:
#         fd, td = td, fd

#     company = _get_company(filters)
#     if not company:
#         return []

#     if territory:
#         filters["territory"] = territory

#     try:
#         return selling.drilldown_customers(fd, td, company, filters, limit=limit)
#     except Exception:
#         frappe.log_error(title="ajial_exec_report.selling_drilldown_customers failed", message=frappe.get_traceback())
#         return []


# @frappe.whitelist()
# def selling_drilldown_salesmen(from_date, to_date, filters=None, territory=None, limit=50):
#     _check_access()
#     filters = _normalize_filters(filters)
#     fd = _safe_getdate(from_date)
#     td = _safe_getdate(to_date)
#     if not fd or not td:
#         return []
#     if fd > td:
#         fd, td = td, fd

#     company = _get_company(filters)
#     if not company:
#         return []

#     if territory:
#         filters["territory"] = territory

#     try:
#         return selling.drilldown_salesmen(fd, td, company, filters, limit=limit)
#     except Exception:
#         frappe.log_error(title="ajial_exec_report.selling_drilldown_salesmen failed", message=frappe.get_traceback())
#         return []




# # import frappe
# # from frappe.utils import getdate

# # from ajial_exec_report.api import selling, buying, stock, finance, hr
# # from ajial_exec_report.api import filters as filters_api

# # ALLOWED_ROLES = {"CEO", "CFO", "System Manager"}

# # # Keep as a UI default only (DO NOT enforce in backend)
# # DEFAULT_ITEM_GROUP = "02-Products"


# # def _check_access():
# #     if frappe.session.user == "Guest":
# #         frappe.throw("Login required")

# #     roles = set(frappe.get_roles(frappe.session.user))
# #     if not (roles & ALLOWED_ROLES):
# #         frappe.throw("Not permitted")


# # def _get_company(filters=None):
# #     # allow overriding from filters (optional)
# #     filters = filters or {}
# #     return (
# #         filters.get("company")
# #         or frappe.defaults.get_user_default("company")
# #         or frappe.db.get_single_value("Global Defaults", "default_company")
# #     )


# # def _normalize_filters(filters):
# #     # filters may arrive as string JSON from frappe.call
# #     if isinstance(filters, str):
# #         try:
# #             filters = frappe.parse_json(filters)
# #         except Exception:
# #             filters = {}

# #     filters = filters or {}
# #     if not isinstance(filters, dict):
# #         filters = {}

# #     # Normalize empty strings to None (helps SQL)
# #     for k, v in list(filters.items()):
# #         if v == "":
# #             filters[k] = None

# #     return filters


# # @frappe.whitelist()
# # def get_dashboard(module, from_date, to_date, filters=None):
# #     """
# #     Main dashboard endpoint
# #     module: selling | buying | stock | finance | hr
# #     filters: dict (json from JS)
# #     """
# #     _check_access()

# #     module = (module or "").strip().lower()
# #     from_date = getdate(from_date)
# #     to_date = getdate(to_date)

# #     filters = _normalize_filters(filters)
# #     company = _get_company(filters)

# #     # IMPORTANT:
# #     # Do NOT enforce item_group here.
# #     # Let the UI decide default value, and only filter when user selects.
# #     # If you want a "default suggestion", return it in response meta.

# #     if module == "selling":
# #         data = selling.get_selling_data(from_date, to_date, company, filters)
# #         data.setdefault("defaults", {})["item_group"] = DEFAULT_ITEM_GROUP
# #         return data

# #     if module == "buying":
# #         data = buying.get_buying_data(from_date, to_date, company, filters)
# #         data.setdefault("defaults", {})["item_group"] = DEFAULT_ITEM_GROUP
# #         return data

# #     if module == "stock":
# #         data = stock.get_stock_data(from_date, to_date, company, filters)
# #         data.setdefault("defaults", {})["item_group"] = DEFAULT_ITEM_GROUP
# #         return data

# #     if module == "finance":
# #         return finance.get_finance_data(from_date, to_date, company, filters)

# #     if module == "hr":
# #         return hr.get_hr_data(from_date, to_date, company, filters)

# #     return {"kpis": {}, "note": "Invalid module"}


# # @frappe.whitelist()
# # def get_filter_options(module="selling"):
# #     """
# #     Returns dropdown options for filters UI
# #     """
# #     _check_access()
# #     module = (module or "selling").strip().lower()
# #     company = _get_company()
# #     return filters_api.get_filter_options(module=module, company=company)


# # # -------------------------
# # # SELLING DRILLDOWN ENDPOINTS
# # # -------------------------
# # @frappe.whitelist()
# # def selling_drilldown_customers(from_date, to_date, filters=None, territory=None, limit=50):
# #     _check_access()
# #     from_date = getdate(from_date)
# #     to_date = getdate(to_date)

# #     filters = _normalize_filters(filters)
# #     company = _get_company(filters)

# #     # territory clicked overrides filter territory
# #     if territory:
# #         filters["territory"] = territory

# #     return selling.drilldown_customers(from_date, to_date, company, filters, limit=limit)


# # @frappe.whitelist()
# # def selling_drilldown_salesmen(from_date, to_date, filters=None, territory=None, limit=50):
# #     _check_access()
# #     from_date = getdate(from_date)
# #     to_date = getdate(to_date)

# #     filters = _normalize_filters(filters)
# #     company = _get_company(filters)

# #     if territory:
# #         filters["territory"] = territory

# #     return selling.drilldown_salesmen(from_date, to_date, company, filters, limit=limit)
