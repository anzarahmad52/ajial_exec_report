"""
Buying module - Purchase analytics and supplier spend
"""
import frappe
from frappe.utils import getdate, flt

def _buying_filter_sql(filters, params):
    """Build SQL conditions for buying filters"""
    where_conditions = [
        "pi.docstatus = 1",
        "pi.posting_date BETWEEN %(from_date)s AND %(to_date)s",
        "pi.company = %(company)s"
    ]
    
    # Filter by supplier if specified
    if filters.get("supplier"):
        where_conditions.append("pi.supplier = %(supplier)s")
        params["supplier"] = filters["supplier"]
    
    # Filter by item group (requires joining with Purchase Invoice Item)
    join_clauses = []
    if filters.get("item_group"):
        join_clauses.append("INNER JOIN `tabPurchase Invoice Item` pii ON pii.parent = pi.name")
        join_clauses.append("INNER JOIN `tabItem` it ON it.name = pii.item_code")
        where_conditions.append("it.item_group = %(item_group)s")
        params["item_group"] = filters["item_group"]
    
    return where_conditions, join_clauses, params

def get_buying_data(from_date, to_date, company, filters):
    """Get all buying/purchase analytics data"""
    
    params = {
        "from_date": from_date,
        "to_date": to_date,
        "company": company,
    }
    
    where_conditions, join_clauses, filter_params = _buying_filter_sql(filters, params)
    where_sql = " AND ".join(where_conditions)
    join_sql = "\n".join(join_clauses)
    
    # 1. PURCHASES (Positive amounts only)
    purchases = frappe.db.sql(f"""
        SELECT IFNULL(SUM(pi.grand_total),0)
        FROM `tabPurchase Invoice` pi
        {join_sql}
        WHERE {where_sql}
          AND IFNULL(pi.grand_total,0) > 0
    """, filter_params)[0][0] or 0
    
    # 2. PURCHASE RETURNS (Negative amounts or is_return=1)
    purchase_returns = frappe.db.sql(f"""
        SELECT IFNULL(SUM(ABS(pi.grand_total)),0)
        FROM `tabPurchase Invoice` pi
        {join_sql}
        WHERE {where_sql}
          AND (IFNULL(pi.is_return,0)=1 OR IFNULL(pi.grand_total,0) < 0)
    """, filter_params)[0][0] or 0
    
    # 3. PAYABLES (AP)
    payables = frappe.db.sql(f"""
        SELECT IFNULL(SUM(pi.outstanding_amount),0)
        FROM `tabPurchase Invoice` pi
        WHERE pi.docstatus = 1
          AND pi.company = %(company)s
          AND pi.outstanding_amount > 0
    """, (company,))[0][0] or 0
    
    # 4. OPEN PURCHASE ORDERS
    open_po = frappe.db.count(
        "Purchase Order",
        {
            "docstatus": 1, 
            "company": company, 
            "status": ("not in", ["Completed", "Closed", "Cancelled"])
        }
    ) or 0
    
    # 5. PURCHASE RECEIPTS PENDING BILLING
    pr_pending_billing = 0
    if frappe.db.exists("DocField", {"parent": "Purchase Receipt", "fieldname": "per_billed"}):
        pr_pending_billing = frappe.db.count(
            "Purchase Receipt",
            {
                "docstatus": 1, 
                "company": company, 
                "per_billed": ("<", 100)
            }
        ) or 0
    else:
        pr_pending_billing = frappe.db.count(
            "Purchase Receipt",
            {"docstatus": 1, "company": company}
        ) or 0
    
    # 6. PURCHASE TREND
    purchase_trend = frappe.db.sql(f"""
        SELECT pi.posting_date as date,
               IFNULL(SUM(pi.grand_total),0) as amount
        FROM `tabPurchase Invoice` pi
        {join_sql}
        WHERE {where_sql}
          AND IFNULL(pi.grand_total,0) > 0
        GROUP BY pi.posting_date
        ORDER BY pi.posting_date
    """, filter_params, as_dict=True)
    
    # 7. TOP SUPPLIERS
    top_suppliers = frappe.db.sql(f"""
        SELECT pi.supplier,
               IFNULL(SUM(pi.grand_total),0) as amount
        FROM `tabPurchase Invoice` pi
        {join_sql}
        WHERE {where_sql}
          AND IFNULL(pi.grand_total,0) > 0
        GROUP BY pi.supplier
        ORDER BY amount DESC
        LIMIT 10
    """, filter_params, as_dict=True)
    
    # 8. PURCHASE BY ITEM GROUP
    purchase_by_item_group = frappe.db.sql(f"""
        SELECT IFNULL(it.item_group,'(Not Set)') AS item_group,
               IFNULL(SUM(pii.amount),0) AS amount
        FROM `tabPurchase Invoice` pi
        INNER JOIN `tabPurchase Invoice Item` pii ON pii.parent = pi.name
        INNER JOIN `tabItem` it ON it.name = pii.item_code
        WHERE pi.docstatus=1
          AND pi.company=%(company)s
          AND pi.posting_date BETWEEN %(from_date)s AND %(to_date)s
          AND IFNULL(pi.grand_total,0) > 0
          {("AND pi.supplier=%(supplier)s" if filters.get("supplier") else "")}
        GROUP BY it.item_group
        ORDER BY amount DESC
        LIMIT 10
    """, filter_params, as_dict=True)
    
    # 9. AVERAGE PURCHASE VALUE
    invoice_count = frappe.db.sql(f"""
        SELECT IFNULL(COUNT(DISTINCT pi.name),0)
        FROM `tabPurchase Invoice` pi
        {join_sql}
        WHERE {where_sql}
          AND IFNULL(pi.grand_total,0) > 0
    """, filter_params)[0][0] or 0
    
    avg_purchase = 0
    if invoice_count:
        avg_purchase = flt(purchases) / flt(invoice_count)
    
    # 10. OVERDUE PAYABLES
    overdue_ap = frappe.db.sql("""
        SELECT IFNULL(SUM(outstanding_amount),0)
        FROM `tabPurchase Invoice`
        WHERE docstatus=1
          AND outstanding_amount > 0
          AND company = %s
          AND due_date < CURDATE()
    """, (company,))[0][0] or 0
    
    return {
        "kpis": {
            "purchases": purchases,
            "returns": purchase_returns,
            "net_purchases": flt(purchases) - flt(purchase_returns),
            "payables": payables,
            "overdue_payables": overdue_ap,
            "open_purchase_orders": open_po,
            "pr_pending_billing": pr_pending_billing,
            "invoice_count": invoice_count,
            "avg_purchase": avg_purchase,
        },
        "purchase_trend": purchase_trend,
        "top_suppliers": top_suppliers,
        "purchase_by_item_group": purchase_by_item_group,
        "filters_applied": filters,
        "period": {
            "from_date": str(from_date),
            "to_date": str(to_date),
        }
    }