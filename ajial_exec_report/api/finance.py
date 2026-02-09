"""
Finance module - AR/AP, Cash Flow, and Financial Health
"""
import frappe
from frappe.utils import flt, today, getdate

def _finance_filter_sql(filters, doctype, params):
    """Build SQL conditions for finance filters"""
    where_conditions = [
        "doc.docstatus = 1",
        "doc.company = %(company)s",
        "doc.outstanding_amount > 0"
    ]
    
    # Common filters for both AR and AP
    if filters.get("party"):
        party_field = "customer" if doctype == "Sales Invoice" else "supplier"
        where_conditions.append(f"doc.{party_field} = %(party)s")
        params["party"] = filters["party"]
    
    # Date range filters for trend data
    if "from_date" in params and "to_date" in params:
        where_conditions.append("doc.posting_date BETWEEN %(from_date)s AND %(to_date)s")
    
    return where_conditions, params

def get_finance_data(from_date, to_date, company, filters):
    """Get all financial analytics data"""
    
    params = {
        "from_date": from_date,
        "to_date": to_date,
        "company": company,
        "today": today()
    }
    
    # 1. ACCOUNTS RECEIVABLE (AR)
    ar_where, ar_params = _finance_filter_sql(filters, "Sales Invoice", params.copy())
    ar_sql = " AND ".join(ar_where)
    
    ar_total = frappe.db.sql(f"""
        SELECT IFNULL(SUM(doc.outstanding_amount),0)
        FROM `tabSales Invoice` doc
        WHERE {ar_sql}
    """, ar_params)[0][0] or 0
    
    # 2. ACCOUNTS PAYABLE (AP)
    ap_where, ap_params = _finance_filter_sql(filters, "Purchase Invoice", params.copy())
    ap_sql = " AND ".join(ap_where)
    
    ap_total = frappe.db.sql(f"""
        SELECT IFNULL(SUM(doc.outstanding_amount),0)
        FROM `tabPurchase Invoice` doc
        WHERE {ap_sql}
    """, ap_params)[0][0] or 0
    
    # 3. OVERDUE AR
    overdue_ar = frappe.db.sql(f"""
        SELECT IFNULL(SUM(outstanding_amount),0)
        FROM `tabSales Invoice`
        WHERE docstatus=1
          AND outstanding_amount > 0
          AND company = %(company)s
          AND due_date < %(today)s
          {("AND customer=%(party)s" if filters.get("party") else "")}
    """, params)[0][0] or 0
    
    # 4. OVERDUE AP
    overdue_ap = frappe.db.sql(f"""
        SELECT IFNULL(SUM(outstanding_amount),0)
        FROM `tabPurchase Invoice`
        WHERE docstatus=1
          AND outstanding_amount > 0
          AND company = %(company)s
          AND due_date < %(today)s
          {("AND supplier=%(party)s" if filters.get("party") else "")}
    """, params)[0][0] or 0
    
    # 5. CASH & BANK BALANCE
    cash_bank = 0
    if frappe.db.exists("DocField", {"parent": "Account", "fieldname": "account_type"}):
        cash_bank = frappe.db.sql("""
            SELECT IFNULL(SUM(IFNULL(balance,0)),0)
            FROM `tabAccount`
            WHERE company = %s
              AND is_group = 0
              AND account_type IN ('Bank','Cash')
        """, (company,))[0][0] or 0
    
    # 6. AR AGING
    ar_aging = frappe.db.sql(f"""
        SELECT
          SUM(CASE WHEN DATEDIFF(%(today)s, due_date) BETWEEN 0 AND 30 THEN outstanding_amount ELSE 0 END) AS b0_30,
          SUM(CASE WHEN DATEDIFF(%(today)s, due_date) BETWEEN 31 AND 60 THEN outstanding_amount ELSE 0 END) AS b31_60,
          SUM(CASE WHEN DATEDIFF(%(today)s, due_date) BETWEEN 61 AND 90 THEN outstanding_amount ELSE 0 END) AS b61_90,
          SUM(CASE WHEN DATEDIFF(%(today)s, due_date) > 90 THEN outstanding_amount ELSE 0 END) AS b90p,
          COUNT(*) AS invoice_count
        FROM `tabSales Invoice`
        WHERE docstatus=1
          AND outstanding_amount > 0
          AND company = %(company)s
          {("AND customer=%(party)s" if filters.get("party") else "")}
    """, params, as_dict=True)[0]
    
    # 7. AP AGING
    ap_aging = frappe.db.sql(f"""
        SELECT
          SUM(CASE WHEN DATEDIFF(%(today)s, due_date) BETWEEN 0 AND 30 THEN outstanding_amount ELSE 0 END) AS b0_30,
          SUM(CASE WHEN DATEDIFF(%(today)s, due_date) BETWEEN 31 AND 60 THEN outstanding_amount ELSE 0 END) AS b31_60,
          SUM(CASE WHEN DATEDIFF(%(today)s, due_date) BETWEEN 61 AND 90 THEN outstanding_amount ELSE 0 END) AS b61_90,
          SUM(CASE WHEN DATEDIFF(%(today)s, due_date) > 90 THEN outstanding_amount ELSE 0 END) AS b90p,
          COUNT(*) AS invoice_count
        FROM `tabPurchase Invoice`
        WHERE docstatus=1
          AND outstanding_amount > 0
          AND company = %(company)s
          {("AND supplier=%(party)s" if filters.get("party") else "")}
    """, params, as_dict=True)[0]
    
    # 8. TOP OVERDUE CUSTOMERS
    top_overdue_customers = frappe.db.sql(f"""
        SELECT customer as party,
               SUM(outstanding_amount) as amount,
               COUNT(*) as invoice_count,
               MAX(due_date) as oldest_due_date
        FROM `tabSales Invoice`
        WHERE docstatus=1
          AND outstanding_amount > 0
          AND company=%(company)s
          AND due_date < %(today)s
          {("AND customer=%(party)s" if filters.get("party") else "")}
        GROUP BY customer
        ORDER BY amount DESC
        LIMIT 10
    """, params, as_dict=True)
    
    # 9. TOP OVERDUE SUPPLIERS
    top_overdue_suppliers = frappe.db.sql(f"""
        SELECT supplier as party,
               SUM(outstanding_amount) as amount,
               COUNT(*) as invoice_count,
               MAX(due_date) as oldest_due_date
        FROM `tabPurchase Invoice`
        WHERE docstatus=1
          AND outstanding_amount > 0
          AND company=%(company)s
          AND due_date < %(today)s
          {("AND supplier=%(party)s" if filters.get("party") else "")}
        GROUP BY supplier
        ORDER BY amount DESC
        LIMIT 10
    """, params, as_dict=True)
    
    # 10. CASH INFLOW (Payment Entries - Receive)
    cash_in = frappe.db.sql(f"""
        SELECT posting_date as date, 
               IFNULL(SUM(paid_amount),0) as amount,
               COUNT(*) as transaction_count
        FROM `tabPayment Entry`
        WHERE docstatus=1
          AND company=%(company)s
          AND payment_type='Receive'
          AND posting_date BETWEEN %(from_date)s AND %(to_date)s
        GROUP BY posting_date
        ORDER BY posting_date
    """, params, as_dict=True)
    
    # 11. CASH OUTFLOW (Payment Entries - Pay)
    cash_out = frappe.db.sql(f"""
        SELECT posting_date as date, 
               IFNULL(SUM(paid_amount),0) as amount,
               COUNT(*) as transaction_count
        FROM `tabPayment Entry`
        WHERE docstatus=1
          AND company=%(company)s
          AND payment_type='Pay'
          AND posting_date BETWEEN %(from_date)s AND %(to_date)s
        GROUP BY posting_date
        ORDER BY posting_date
    """, params, as_dict=True)
    
    # 12. NET CASH FLOW
    net_cash_flow = 0
    cash_in_total = sum([item["amount"] for item in cash_in]) if cash_in else 0
    cash_out_total = sum([item["amount"] for item in cash_out]) if cash_out else 0
    net_cash_flow = flt(cash_in_total) - flt(cash_out_total)
    
    # 13. AR TURNOVER (Days Sales Outstanding estimate)
    dso = 0
    if ar_total > 0 and cash_in_total > 0:
        # Simple DSO calculation: (AR / Total Credit Sales) * Days in period
        days_in_period = (getdate(to_date) - getdate(from_date)).days + 1
        if cash_in_total > 0:
            dso = (flt(ar_total) / flt(cash_in_total)) * days_in_period
    
    # 14. AP TURNOVER (Days Payable Outstanding estimate)
    dpo = 0
    if ap_total > 0 and cash_out_total > 0:
        days_in_period = (getdate(to_date) - getdate(from_date)).days + 1
        if cash_out_total > 0:
            dpo = (flt(ap_total) / flt(cash_out_total)) * days_in_period
    
    # 15. WORKING CAPITAL
    working_capital = flt(cash_bank) + flt(ar_total) - flt(ap_total)
    
    # 16. CASH FLOW TREND (Combine in/out)
    cash_flow_trend = []
    all_dates = sorted(set([item["date"] for item in cash_in + cash_out]))
    
    for date in all_dates:
        inflow = next((item["amount"] for item in cash_in if item["date"] == date), 0)
        outflow = next((item["amount"] for item in cash_out if item["date"] == date), 0)
        cash_flow_trend.append({
            "date": date,
            "inflow": inflow,
            "outflow": outflow,
            "net": inflow - outflow
        })
    
    return {
        "kpis": {
            "ar_total": ar_total,
            "ap_total": ap_total,
            "overdue_ar": overdue_ar,
            "overdue_ap": overdue_ap,
            "cash_bank": cash_bank,
            "working_capital": working_capital,
            "dso": round(dso, 1),
            "dpo": round(dpo, 1),
            "net_cash_flow": net_cash_flow,
            "cash_in_total": cash_in_total,
            "cash_out_total": cash_out_total,
        },
        "aging": {
            "ar": ar_aging,
            "ap": ap_aging,
        },
        "top_overdue": {
            "customers": top_overdue_customers,
            "suppliers": top_overdue_suppliers,
        },
        "cash_flow": {
            "in": cash_in,
            "out": cash_out,
            "trend": cash_flow_trend,
        },
        "filters_applied": filters,
        "period": {
            "from_date": str(from_date),
            "to_date": str(to_date),
        }
    }