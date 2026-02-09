import frappe

ALLOWED_ROLES = {"CEO", "CFO", "System Manager"}

def get_context(context):
    # Require login
    if frappe.session.user == "Guest":
        frappe.local.flags.redirect_location = "/login?redirect-to=/ceo"
        raise frappe.Redirect

    # Role based access
    roles = set(frappe.get_roles(frappe.session.user))
    if not (roles & ALLOWED_ROLES):
        frappe.throw("Not permitted")

    context.no_cache = 1
    context.page_title = "Ajial Water | CEO Executive Dashboard"
    return context
