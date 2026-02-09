# /home/frappe/frappe-bench/apps/ajial_exec_report/ajial_exec_report/api/selling.py

"""
Selling module - Advanced sales analytics with filters (User-based salesman)
"""

import frappe
from frappe.utils import add_days, date_diff, flt


# -------------------------
# INTERNAL HELPERS
# -------------------------
def _previous_period(from_date, to_date):
    days = max(date_diff(to_date, from_date) + 1, 1)
    prev_to = add_days(from_date, -1)
    prev_from = add_days(prev_to, -(days - 1))
    return prev_from, prev_to


def _need_customer_join(filters):
    return bool(filters.get("territory") or filters.get("customer_group"))


def _need_item_join(filters):
    return bool(filters.get("item_group"))


def _build_joins_and_conditions(filters, params, *, for_customer=False, for_item=False):
    filters = filters or {}

    where = [
        "si.docstatus = 1",
        "si.company = %(company)s",
        "si.posting_date BETWEEN %(from_date)s AND %(to_date)s",
    ]

    joins = []
    p = dict(params or {})

    if for_customer:
        joins.append("LEFT JOIN `tabCustomer` cust ON cust.name = si.customer")

    if for_item:
        joins.append("INNER JOIN `tabSales Invoice Item` sii ON sii.parent = si.name")
        joins.append("INNER JOIN `tabItem` it ON it.name = sii.item_code")

    if filters.get("territory"):
        if not for_customer:
            joins.append("LEFT JOIN `tabCustomer` cust ON cust.name = si.customer")
            for_customer = True
        where.append("cust.territory = %(territory)s")
        p["territory"] = filters["territory"]

    if filters.get("customer_group"):
        if not for_customer:
            joins.append("LEFT JOIN `tabCustomer` cust ON cust.name = si.customer")
            for_customer = True
        where.append("cust.customer_group = %(customer_group)s")
        p["customer_group"] = filters["customer_group"]

    if filters.get("salesman_user"):
        where.append("si.owner = %(salesman_user)s")
        p["salesman_user"] = filters["salesman_user"]

    if filters.get("item_group"):
        if not for_item:
            joins.append("INNER JOIN `tabSales Invoice Item` sii ON sii.parent = si.name")
            joins.append("INNER JOIN `tabItem` it ON it.name = sii.item_code")
            for_item = True
        where.append("it.item_group = %(item_group)s")
        p["item_group"] = filters["item_group"]

    join_sql = "\n".join(dict.fromkeys(joins))
    where_sql = " AND ".join(where)
    return join_sql, where_sql, p


def _invoice_distinct_subquery(filters, params):
    """
    DISTINCT invoice subquery to avoid duplicates when item joins exist
    """
    join_sql, where_sql, p = _build_joins_and_conditions(
        filters,
        params,
        for_customer=True,
        for_item=_need_item_join(filters),
    )

    subq = f"""
        SELECT DISTINCT
            si.name,
            si.customer,
            cust.customer_name AS customer_name,
            si.owner,
            si.posting_date,
            si.grand_total,
            si.outstanding_amount,
            IFNULL(si.is_return,0) AS is_return,
            IFNULL(cust.territory,'(Not Set)') AS territory,
            IFNULL(cust.customer_group,'(Not Set)') AS customer_group
        FROM `tabSales Invoice` si
        {join_sql}
        WHERE {where_sql}
    """
    return subq, p


def _sum_sales(filters, params, *, returns=False):
    # item join => use distinct
    if _need_item_join(filters):
        subq, p = _invoice_distinct_subquery(filters, params)
        if returns:
            row = frappe.db.sql(
                f"""
                SELECT IFNULL(SUM(ABS(x.grand_total)),0)
                FROM ({subq}) x
                WHERE (x.is_return=1 OR IFNULL(x.grand_total,0) < 0)
                """,
                p,
            )
        else:
            row = frappe.db.sql(
                f"""
                SELECT IFNULL(SUM(x.grand_total),0)
                FROM ({subq}) x
                WHERE x.is_return=0
                """,
                p,
            )
        return row[0][0] or 0

    join_sql, where_sql, p = _build_joins_and_conditions(filters, params, for_customer=_need_customer_join(filters))

    if returns:
        row = frappe.db.sql(
            f"""
            SELECT IFNULL(SUM(ABS(si.grand_total)),0)
            FROM `tabSales Invoice` si
            {join_sql}
            WHERE {where_sql}
              AND (IFNULL(si.is_return,0)=1 OR IFNULL(si.grand_total,0) < 0)
            """,
            p,
        )
    else:
        row = frappe.db.sql(
            f"""
            SELECT IFNULL(SUM(si.grand_total),0)
            FROM `tabSales Invoice` si
            {join_sql}
            WHERE {where_sql}
              AND IFNULL(si.is_return,0)=0
            """,
            p,
        )
    return row[0][0] or 0


def _count_invoices(filters, params):
    if _need_item_join(filters):
        subq, p = _invoice_distinct_subquery(filters, params)
        row = frappe.db.sql(
            f"""
            SELECT IFNULL(COUNT(*),0)
            FROM ({subq}) x
            WHERE x.is_return=0
            """,
            p,
        )
        return row[0][0] or 0

    join_sql, where_sql, p = _build_joins_and_conditions(filters, params, for_customer=_need_customer_join(filters))
    row = frappe.db.sql(
        f"""
        SELECT IFNULL(COUNT(DISTINCT si.name),0)
        FROM `tabSales Invoice` si
        {join_sql}
        WHERE {where_sql}
          AND IFNULL(si.is_return,0)=0
        """,
        p,
    )
    return row[0][0] or 0


def _trend_sales_by_date(filters, params):
    if _need_item_join(filters):
        subq, p = _invoice_distinct_subquery(filters, params)
        return frappe.db.sql(
            f"""
            SELECT x.posting_date AS date,
                   IFNULL(SUM(x.grand_total),0) AS amount
            FROM ({subq}) x
            WHERE x.is_return=0
            GROUP BY x.posting_date
            ORDER BY x.posting_date
            """,
            p,
            as_dict=True,
        )

    join_sql, where_sql, p = _build_joins_and_conditions(filters, params, for_customer=_need_customer_join(filters))
    return frappe.db.sql(
        f"""
        SELECT si.posting_date AS date,
               IFNULL(SUM(si.grand_total),0) AS amount
        FROM `tabSales Invoice` si
        {join_sql}
        WHERE {where_sql}
          AND IFNULL(si.is_return,0)=0
        GROUP BY si.posting_date
        ORDER BY si.posting_date
        """,
        p,
        as_dict=True,
    )


def _trend_returns_by_date(filters, params):
    if _need_item_join(filters):
        subq, p = _invoice_distinct_subquery(filters, params)
        return frappe.db.sql(
            f"""
            SELECT x.posting_date AS date,
                   IFNULL(SUM(ABS(x.grand_total)),0) AS amount
            FROM ({subq}) x
            WHERE (x.is_return=1 OR IFNULL(x.grand_total,0) < 0)
            GROUP BY x.posting_date
            ORDER BY x.posting_date
            """,
            p,
            as_dict=True,
        )

    join_sql, where_sql, p = _build_joins_and_conditions(filters, params, for_customer=_need_customer_join(filters))
    return frappe.db.sql(
        f"""
        SELECT si.posting_date AS date,
               IFNULL(SUM(ABS(si.grand_total)),0) AS amount
        FROM `tabSales Invoice` si
        {join_sql}
        WHERE {where_sql}
          AND (IFNULL(si.is_return,0)=1 OR IFNULL(si.grand_total,0) < 0)
        GROUP BY si.posting_date
        ORDER BY si.posting_date
        """,
        p,
        as_dict=True,
    )


# -------------------------
# EXTRA GRAPHS
# -------------------------
def _sales_by_payment_mode(filters, params, limit=8):
    limit = int(limit or 8)
    # use DISTINCT invoices safe
    subq, p = _invoice_distinct_subquery(filters, params)
    return frappe.db.sql(
        f"""
        SELECT IFNULL(sip.mode_of_payment,'(Not Set)') AS mode_of_payment,
               IFNULL(SUM(sip.amount),0) AS amount
        FROM ({subq}) x
        INNER JOIN `tabSales Invoice Payment` sip ON sip.parent = x.name
        WHERE x.is_return=0
        GROUP BY sip.mode_of_payment
        ORDER BY amount DESC
        LIMIT {limit}
        """,
        p,
        as_dict=True,
    )


def _salesman_qty_amount(filters, params, limit=15):
    limit = int(limit or 15)
    join_sql, where_sql, p = _build_joins_and_conditions(filters, params, for_customer=True, for_item=True)
    return frappe.db.sql(
        f"""
        SELECT
            si.owner AS salesman_user,
            IFNULL(u.full_name, si.owner) AS salesman_name,
            IFNULL(SUM(sii.qty),0) AS qty,
            IFNULL(SUM(sii.amount),0) AS amount
        FROM `tabSales Invoice` si
        {join_sql}
        LEFT JOIN `tabUser` u ON u.name = si.owner
        WHERE {where_sql}
          AND IFNULL(si.is_return,0)=0
        GROUP BY si.owner
        ORDER BY amount DESC
        LIMIT {limit}
        """,
        p,
        as_dict=True,
    )


def _item_qty_amount(filters, params, limit=15):
    limit = int(limit or 15)
    join_sql, where_sql, p = _build_joins_and_conditions(filters, params, for_customer=True, for_item=True)
    return frappe.db.sql(
        f"""
        SELECT
            sii.item_code AS item_code,
            IFNULL(it.item_name, sii.item_code) AS item_name,
            IFNULL(SUM(sii.qty),0) AS qty,
            IFNULL(SUM(sii.amount),0) AS amount
        FROM `tabSales Invoice` si
        {join_sql}
        WHERE {where_sql}
          AND IFNULL(si.is_return,0)=0
        GROUP BY sii.item_code
        ORDER BY amount DESC
        LIMIT {limit}
        """,
        p,
        as_dict=True,
    )


def _customer_group_qty_amount(filters, params, limit=15):
    limit = int(limit or 15)
    join_sql, where_sql, p = _build_joins_and_conditions(filters, params, for_customer=True, for_item=True)
    return frappe.db.sql(
        f"""
        SELECT
            IFNULL(cust.customer_group,'(Not Set)') AS customer_group,
            IFNULL(SUM(sii.qty),0) AS qty,
            IFNULL(SUM(sii.amount),0) AS amount
        FROM `tabSales Invoice` si
        {join_sql}
        WHERE {where_sql}
          AND IFNULL(si.is_return,0)=0
        GROUP BY cust.customer_group
        ORDER BY amount DESC
        LIMIT {limit}
        """,
        p,
        as_dict=True,
    )


def _customer_outstanding_cash_sales(filters, params, limit=15):
    limit = int(limit or 15)
    subq, p = _invoice_distinct_subquery(filters, params)
    return frappe.db.sql(
        f"""
        SELECT
            x.customer AS customer,
            IFNULL(MAX(x.customer_name), x.customer) AS customer_name,
            IFNULL(SUM(IFNULL(x.outstanding_amount,0)),0) AS outstanding,
            IFNULL(SUM(
                CASE
                    WHEN LOWER(IFNULL(sip.mode_of_payment,'')) LIKE '%%cash%%'
                      OR LOWER(IFNULL(sip.mode_of_payment,'')) LIKE '%%cash in hand%%'
                    THEN IFNULL(sip.amount,0)
                    ELSE 0
                END
            ),0) AS cash_sales
        FROM ({subq}) x
        LEFT JOIN `tabSales Invoice Payment` sip ON sip.parent = x.name
        WHERE x.is_return=0
        GROUP BY x.customer
        ORDER BY outstanding DESC
        LIMIT {limit}
        """,
        p,
        as_dict=True,
    )


# ✅ NEW: Temp Credit report (Outstanding + Aging)
def _temp_credit_report(filters, params, limit=100):
    """
    Outstanding duration report:
    - total_outstanding
    - oldest_unpaid_date
    - max_age_days (based on to_date)
    - bucket: 0-30 / 31-60 / 61-90 / 90+
    Notes:
    - Ignores item_group because outstanding is invoice-level.
    """
    limit = int(limit or 100)
    filters = filters or {}

    p = dict(params or {})

    cond = [
        "si.docstatus=1",
        "IFNULL(si.is_return,0)=0",
        "si.company=%(company)s",
        "si.posting_date <= %(to_date)s",
        "IFNULL(si.outstanding_amount,0) > 0",
    ]

    joins = ["LEFT JOIN `tabCustomer` cust ON cust.name = si.customer"]

    if filters.get("territory"):
        cond.append("cust.territory=%(territory)s")
        p["territory"] = filters["territory"]

    if filters.get("customer_group"):
        cond.append("cust.customer_group=%(customer_group)s")
        p["customer_group"] = filters["customer_group"]

    if filters.get("salesman_user"):
        cond.append("si.owner=%(salesman_user)s")
        p["salesman_user"] = filters["salesman_user"]

    rows = frappe.db.sql(
        f"""
        SELECT
            si.customer AS customer,
            IFNULL(cust.customer_name, si.customer) AS customer_name,
            IFNULL(cust.customer_group,'(Not Set)') AS customer_group,
            IFNULL(cust.territory,'(Not Set)') AS territory,
            IFNULL(SUM(si.outstanding_amount),0) AS total_outstanding,
            MIN(si.posting_date) AS oldest_unpaid_date,
            DATEDIFF(%(to_date)s, MIN(si.posting_date)) AS max_age_days,
            COUNT(si.name) AS unpaid_invoices
        FROM `tabSales Invoice` si
        {' '.join(joins)}
        WHERE {' AND '.join(cond)}
        GROUP BY si.customer
        ORDER BY total_outstanding DESC, max_age_days DESC
        LIMIT {limit}
        """,
        p,
        as_dict=True,
    )

    # add bucket
    for r in rows:
        days = int(r.get("max_age_days") or 0)
        if days <= 30:
            r["bucket"] = "0-30"
        elif days <= 60:
            r["bucket"] = "31-60"
        elif days <= 90:
            r["bucket"] = "61-90"
        else:
            r["bucket"] = "90+"

    return rows


# -------------------------
# MAIN
# -------------------------
def get_selling_data(from_date, to_date, company, filters):
    filters = filters or {}

    params = {"from_date": from_date, "to_date": to_date, "company": company}

    gross_sales = _sum_sales(filters, params, returns=False)
    returns = _sum_sales(filters, params, returns=True)
    invoice_count = _count_invoices(filters, params)
    avg_invoice = flt(gross_sales) / flt(invoice_count) if invoice_count else 0

    prev_from, prev_to = _previous_period(from_date, to_date)
    prev_params = {"from_date": prev_from, "to_date": prev_to, "company": company}
    prev_sales = _sum_sales(filters, prev_params, returns=False)

    pct_change = 0
    if flt(prev_sales) > 0:
        pct_change = ((flt(gross_sales) - flt(prev_sales)) / flt(prev_sales)) * 100

    this_trend = _trend_sales_by_date(filters, params)
    prev_trend = _trend_sales_by_date(filters, prev_params)
    returns_trend = _trend_returns_by_date(filters, params)

    # net trend
    net_map = {}
    for r in this_trend:
        key = str(r["date"])
        net_map[key] = {"date": r["date"], "sales": flt(r["amount"]), "returns": 0, "net": flt(r["amount"])}
    for r in returns_trend:
        key = str(r["date"])
        if key not in net_map:
            net_map[key] = {"date": r["date"], "sales": 0, "returns": flt(r["amount"]), "net": 0 - flt(r["amount"])}
        else:
            net_map[key]["returns"] = flt(r["amount"])
            net_map[key]["net"] = flt(net_map[key]["sales"]) - flt(r["amount"])
    net_trend = sorted(net_map.values(), key=lambda x: x["date"])

    # Sales by territory (safe)
    subq, p = _invoice_distinct_subquery(filters, params)
    sales_by_territory = frappe.db.sql(
        f"""
        SELECT x.territory AS territory,
               IFNULL(SUM(x.grand_total),0) AS amount
        FROM ({subq}) x
        WHERE x.is_return=0
        GROUP BY x.territory
        ORDER BY amount DESC
        LIMIT 12
        """,
        p,
        as_dict=True,
    )

    # Top customers WITH NAME ✅
    top_customers = frappe.db.sql(
        f"""
        SELECT x.customer AS customer,
               IFNULL(MAX(x.customer_name), x.customer) AS customer_name,
               IFNULL(SUM(x.grand_total),0) AS amount
        FROM ({subq}) x
        WHERE x.is_return=0
        GROUP BY x.customer
        ORDER BY amount DESC
        LIMIT 10
        """,
        p,
        as_dict=True,
    )

    # Top items
    top_items = frappe.db.sql(
        """
        SELECT sii.item_code AS item,
               IFNULL(SUM(sii.qty),0) AS qty,
               IFNULL(SUM(sii.amount),0) AS amount
        FROM `tabSales Invoice` si
        INNER JOIN `tabSales Invoice Item` sii ON sii.parent = si.name
        INNER JOIN `tabItem` it ON it.name = sii.item_code
        LEFT JOIN `tabCustomer` cust ON cust.name = si.customer
        WHERE si.docstatus=1
          AND IFNULL(si.is_return,0)=0
          AND si.company=%(company)s
          AND si.posting_date BETWEEN %(from_date)s AND %(to_date)s
          {territory_cond}
          {salesman_cond}
          {customer_group_cond}
          {item_group_cond}
        GROUP BY sii.item_code
        ORDER BY amount DESC
        LIMIT 10
        """.format(
            territory_cond=("AND cust.territory=%(territory)s" if filters.get("territory") else ""),
            salesman_cond=("AND si.owner=%(salesman_user)s" if filters.get("salesman_user") else ""),
            customer_group_cond=("AND cust.customer_group=%(customer_group)s" if filters.get("customer_group") else ""),
            item_group_cond=("AND it.item_group=%(item_group)s" if filters.get("item_group") else ""),
        ),
        {**params, **{k: v for k, v in filters.items() if k in ("territory", "salesman_user", "customer_group", "item_group")}},
        as_dict=True,
    )

    # KPI: top salesman
    top_salesman = frappe.db.sql(
        """
        SELECT si.owner AS salesman,
               IFNULL(SUM(si.grand_total),0) AS amount
        FROM `tabSales Invoice` si
        LEFT JOIN `tabCustomer` cust ON cust.name = si.customer
        WHERE si.docstatus=1
          AND IFNULL(si.is_return,0)=0
          AND si.company=%(company)s
          AND si.posting_date BETWEEN %(from_date)s AND %(to_date)s
          {territory_cond}
          {customer_group_cond}
        GROUP BY si.owner
        ORDER BY amount DESC
        LIMIT 1
        """.format(
            territory_cond=("AND cust.territory=%(territory)s" if filters.get("territory") else ""),
            customer_group_cond=("AND cust.customer_group=%(customer_group)s" if filters.get("customer_group") else ""),
        ),
        {**params, **{k: v for k, v in filters.items() if k in ("territory", "customer_group")}},
        as_dict=True,
    )

    top_salesman_name = "-"
    top_salesman_amt = 0
    if top_salesman:
        user_id = top_salesman[0]["salesman"]
        top_salesman_amt = top_salesman[0]["amount"]
        top_salesman_name = frappe.db.get_value("User", user_id, "full_name") or user_id

    top_territory = sales_by_territory[0]["territory"] if sales_by_territory else "-"

    # payment mode graph
    sales_by_payment_mode = _sales_by_payment_mode(filters, params, limit=8)

    # requested graphs
    salesman_qty_amount = _salesman_qty_amount(filters, params, limit=15)
    item_qty_amount = _item_qty_amount(filters, params, limit=15)
    customer_group_qty_amount = _customer_group_qty_amount(filters, params, limit=15)
    customer_outstanding_cash_sales = _customer_outstanding_cash_sales(filters, params, limit=15)

    # ✅ temp credit report
    temp_credit_report = _temp_credit_report(filters, params, limit=100)

    return {
        "kpis": {
            "gross_sales": gross_sales,
            "returns": returns,
            "net_sales": flt(gross_sales) - flt(returns),
            "invoices": invoice_count,
            "avg_invoice": avg_invoice,
            "prev_sales": prev_sales,
            "pct_change": pct_change,
            "top_salesman": top_salesman_name,
            "top_salesman_amount": top_salesman_amt,
            "top_territory": top_territory,
        },
        "trend": {
            "this": this_trend,
            "previous": prev_trend,
            "prev_from": str(prev_from),
            "prev_to": str(prev_to),
        },
        "sales_by_territory": sales_by_territory,
        "top_customers": top_customers,
        "top_items": top_items,

        "sales_by_payment_mode": sales_by_payment_mode,
        "returns_trend": returns_trend,
        "net_trend": net_trend,

        "salesman_qty_amount": salesman_qty_amount,
        "item_qty_amount": item_qty_amount,
        "customer_group_qty_amount": customer_group_qty_amount,
        "customer_outstanding_cash_sales": customer_outstanding_cash_sales,

        # ✅ NEW REPORT
        "temp_credit_report": temp_credit_report,

        "filters_applied": filters,
        "period": {"from_date": str(from_date), "to_date": str(to_date)},
    }




# # /home/frappe/frappe-bench/apps/ajial_exec_report/ajial_exec_report/api/selling.py

# """
# Selling module - Advanced sales analytics with filters (User-based salesman)
# Path: apps/ajial_exec_report/ajial_exec_report/api/selling.py
# """

# import frappe
# from frappe.utils import add_days, date_diff, flt


# # -------------------------
# # INTERNAL HELPERS
# # -------------------------
# def _previous_period(from_date, to_date):
#     """Calculate previous period dates"""
#     days = max(date_diff(to_date, from_date) + 1, 1)
#     prev_to = add_days(from_date, -1)
#     prev_from = add_days(prev_to, -(days - 1))
#     return prev_from, prev_to


# def _need_customer_join(filters):
#     return bool(filters.get("territory") or filters.get("customer_group"))


# def _need_item_join(filters):
#     return bool(filters.get("item_group"))


# def _build_joins_and_conditions(filters, params, *, for_customer=False, for_item=False):
#     """
#     Build joins + conditions for Sales Invoice queries.
#     """
#     filters = filters or {}

#     where = [
#         "si.docstatus = 1",
#         "si.company = %(company)s",
#         "si.posting_date BETWEEN %(from_date)s AND %(to_date)s",
#     ]

#     joins = []
#     p = dict(params or {})

#     if for_customer:
#         joins.append("LEFT JOIN `tabCustomer` cust ON cust.name = si.customer")

#     if for_item:
#         joins.append("INNER JOIN `tabSales Invoice Item` sii ON sii.parent = si.name")
#         joins.append("INNER JOIN `tabItem` it ON it.name = sii.item_code")

#     if filters.get("territory"):
#         if not for_customer:
#             joins.append("LEFT JOIN `tabCustomer` cust ON cust.name = si.customer")
#             for_customer = True
#         where.append("cust.territory = %(territory)s")
#         p["territory"] = filters["territory"]

#     if filters.get("customer_group"):
#         if not for_customer:
#             joins.append("LEFT JOIN `tabCustomer` cust ON cust.name = si.customer")
#             for_customer = True
#         where.append("cust.customer_group = %(customer_group)s")
#         p["customer_group"] = filters["customer_group"]

#     if filters.get("salesman_user"):
#         where.append("si.owner = %(salesman_user)s")
#         p["salesman_user"] = filters["salesman_user"]

#     if filters.get("item_group"):
#         if not for_item:
#             joins.append("INNER JOIN `tabSales Invoice Item` sii ON sii.parent = si.name")
#             joins.append("INNER JOIN `tabItem` it ON it.name = sii.item_code")
#             for_item = True
#         where.append("it.item_group = %(item_group)s")
#         p["item_group"] = filters["item_group"]

#     join_sql = "\n".join(dict.fromkeys(joins))
#     where_sql = " AND ".join(where)
#     return join_sql, where_sql, p


# def _invoice_distinct_subquery(filters, params):
#     """
#     DISTINCT invoice subquery (prevents duplicates when item_group join exists).
#     Includes territory & customer_group fields for grouping.
#     """
#     join_sql, where_sql, p = _build_joins_and_conditions(
#         filters,
#         params,
#         for_customer=True,
#         for_item=_need_item_join(filters),
#     )

#     subq = f"""
#         SELECT DISTINCT
#             si.name,
#             si.customer,
#             si.owner,
#             si.posting_date,
#             si.grand_total,
#             si.outstanding_amount,
#             IFNULL(si.is_return,0) AS is_return,
#             IFNULL(cust.territory,'(Not Set)') AS territory,
#             IFNULL(cust.customer_group,'(Not Set)') AS customer_group
#         FROM `tabSales Invoice` si
#         {join_sql}
#         WHERE {where_sql}
#     """
#     return subq, p


# def _sum_sales(filters, params, *, returns=False):
#     """
#     Sum invoice grand_total.
#     - Sales: is_return=0
#     - Returns: is_return=1 OR grand_total < 0, returned as POSITIVE
#     """
#     if _need_item_join(filters):
#         subq, p = _invoice_distinct_subquery(filters, params)
#         if returns:
#             row = frappe.db.sql(
#                 f"""
#                 SELECT IFNULL(SUM(ABS(x.grand_total)),0)
#                 FROM ({subq}) x
#                 WHERE (x.is_return=1 OR IFNULL(x.grand_total,0) < 0)
#                 """,
#                 p,
#             )
#         else:
#             row = frappe.db.sql(
#                 f"""
#                 SELECT IFNULL(SUM(x.grand_total),0)
#                 FROM ({subq}) x
#                 WHERE x.is_return=0
#                 """,
#                 p,
#             )
#         return row[0][0] or 0

#     join_sql, where_sql, p = _build_joins_and_conditions(
#         filters, params, for_customer=_need_customer_join(filters), for_item=False
#     )

#     if returns:
#         row = frappe.db.sql(
#             f"""
#             SELECT IFNULL(SUM(ABS(si.grand_total)),0)
#             FROM `tabSales Invoice` si
#             {join_sql}
#             WHERE {where_sql}
#               AND (IFNULL(si.is_return,0)=1 OR IFNULL(si.grand_total,0) < 0)
#             """,
#             p,
#         )
#     else:
#         row = frappe.db.sql(
#             f"""
#             SELECT IFNULL(SUM(si.grand_total),0)
#             FROM `tabSales Invoice` si
#             {join_sql}
#             WHERE {where_sql}
#               AND IFNULL(si.is_return,0)=0
#             """,
#             p,
#         )

#     return row[0][0] or 0


# def _count_invoices(filters, params):
#     """Count distinct non-return invoices."""
#     if _need_item_join(filters):
#         subq, p = _invoice_distinct_subquery(filters, params)
#         row = frappe.db.sql(
#             f"""
#             SELECT IFNULL(COUNT(*),0)
#             FROM ({subq}) x
#             WHERE x.is_return=0
#             """,
#             p,
#         )
#         return row[0][0] or 0

#     join_sql, where_sql, p = _build_joins_and_conditions(filters, params, for_customer=_need_customer_join(filters))
#     row = frappe.db.sql(
#         f"""
#         SELECT IFNULL(COUNT(DISTINCT si.name),0)
#         FROM `tabSales Invoice` si
#         {join_sql}
#         WHERE {where_sql}
#           AND IFNULL(si.is_return,0)=0
#         """,
#         p,
#     )
#     return row[0][0] or 0


# def _trend_sales_by_date(filters, params):
#     """Daily sales trend (non-return)."""
#     if _need_item_join(filters):
#         subq, p = _invoice_distinct_subquery(filters, params)
#         return frappe.db.sql(
#             f"""
#             SELECT x.posting_date AS date,
#                    IFNULL(SUM(x.grand_total),0) AS amount
#             FROM ({subq}) x
#             WHERE x.is_return=0
#             GROUP BY x.posting_date
#             ORDER BY x.posting_date
#             """,
#             p,
#             as_dict=True,
#         )

#     join_sql, where_sql, p = _build_joins_and_conditions(filters, params, for_customer=_need_customer_join(filters))
#     return frappe.db.sql(
#         f"""
#         SELECT si.posting_date AS date,
#                IFNULL(SUM(si.grand_total),0) AS amount
#         FROM `tabSales Invoice` si
#         {join_sql}
#         WHERE {where_sql}
#           AND IFNULL(si.is_return,0)=0
#         GROUP BY si.posting_date
#         ORDER BY si.posting_date
#         """,
#         p,
#         as_dict=True,
#     )


# def _trend_returns_by_date(filters, params):
#     """Daily returns trend (POSITIVE)."""
#     if _need_item_join(filters):
#         subq, p = _invoice_distinct_subquery(filters, params)
#         return frappe.db.sql(
#             f"""
#             SELECT x.posting_date AS date,
#                    IFNULL(SUM(ABS(x.grand_total)),0) AS amount
#             FROM ({subq}) x
#             WHERE (x.is_return=1 OR IFNULL(x.grand_total,0) < 0)
#             GROUP BY x.posting_date
#             ORDER BY x.posting_date
#             """,
#             p,
#             as_dict=True,
#         )

#     join_sql, where_sql, p = _build_joins_and_conditions(filters, params, for_customer=_need_customer_join(filters))
#     return frappe.db.sql(
#         f"""
#         SELECT si.posting_date AS date,
#                IFNULL(SUM(ABS(si.grand_total)),0) AS amount
#         FROM `tabSales Invoice` si
#         {join_sql}
#         WHERE {where_sql}
#           AND (IFNULL(si.is_return,0)=1 OR IFNULL(si.grand_total,0) < 0)
#         GROUP BY si.posting_date
#         ORDER BY si.posting_date
#         """,
#         p,
#         as_dict=True,
#     )


# # -------------------------
# # EXISTING NEW GRAPH HELPERS
# # -------------------------
# def _sales_by_month(filters, params, limit=12):
#     limit = int(limit or 12)

#     if _need_item_join(filters):
#         subq, p = _invoice_distinct_subquery(filters, params)
#         return frappe.db.sql(
#             f"""
#             SELECT DATE_FORMAT(x.posting_date, '%%Y-%%m') AS month,
#                    IFNULL(SUM(x.grand_total),0) AS amount
#             FROM ({subq}) x
#             WHERE x.is_return=0
#             GROUP BY DATE_FORMAT(x.posting_date, '%%Y-%%m')
#             ORDER BY month
#             LIMIT {limit}
#             """,
#             p,
#             as_dict=True,
#         )

#     join_sql, where_sql, p = _build_joins_and_conditions(filters, params, for_customer=_need_customer_join(filters))
#     return frappe.db.sql(
#         f"""
#         SELECT DATE_FORMAT(si.posting_date, '%%Y-%%m') AS month,
#                IFNULL(SUM(si.grand_total),0) AS amount
#         FROM `tabSales Invoice` si
#         {join_sql}
#         WHERE {where_sql}
#           AND IFNULL(si.is_return,0)=0
#         GROUP BY DATE_FORMAT(si.posting_date, '%%Y-%%m')
#         ORDER BY month
#         LIMIT {limit}
#         """,
#         p,
#         as_dict=True,
#     )


# def _sales_by_weekday(filters, params):
#     weekday_labels = {1: "Sun", 2: "Mon", 3: "Tue", 4: "Wed", 5: "Thu", 6: "Fri", 7: "Sat"}

#     if _need_item_join(filters):
#         subq, p = _invoice_distinct_subquery(filters, params)
#         rows = frappe.db.sql(
#             f"""
#             SELECT DAYOFWEEK(x.posting_date) AS dow,
#                    IFNULL(SUM(x.grand_total),0) AS amount
#             FROM ({subq}) x
#             WHERE x.is_return=0
#             GROUP BY DAYOFWEEK(x.posting_date)
#             ORDER BY DAYOFWEEK(x.posting_date)
#             """,
#             p,
#             as_dict=True,
#         )
#     else:
#         join_sql, where_sql, p = _build_joins_and_conditions(filters, params, for_customer=_need_customer_join(filters))
#         rows = frappe.db.sql(
#             f"""
#             SELECT DAYOFWEEK(si.posting_date) AS dow,
#                    IFNULL(SUM(si.grand_total),0) AS amount
#             FROM `tabSales Invoice` si
#             {join_sql}
#             WHERE {where_sql}
#               AND IFNULL(si.is_return,0)=0
#             GROUP BY DAYOFWEEK(si.posting_date)
#             ORDER BY DAYOFWEEK(si.posting_date)
#             """,
#             p,
#             as_dict=True,
#         )

#     out = []
#     for r in rows:
#         d = int(r.get("dow") or 0)
#         out.append({"day": weekday_labels.get(d, str(d)), "dow": d, "amount": r.get("amount") or 0})
#     return out


# def _sales_by_payment_mode(filters, params, limit=8):
#     """
#     Uses Sales Invoice Payment table (POS). If not available, result will be [].
#     """
#     limit = int(limit or 8)

#     if _need_item_join(filters):
#         subq, p = _invoice_distinct_subquery(filters, params)
#         return frappe.db.sql(
#             f"""
#             SELECT IFNULL(sip.mode_of_payment,'(Not Set)') AS mode_of_payment,
#                    IFNULL(SUM(sip.amount),0) AS amount
#             FROM ({subq}) x
#             INNER JOIN `tabSales Invoice Payment` sip ON sip.parent = x.name
#             WHERE x.is_return=0
#             GROUP BY sip.mode_of_payment
#             ORDER BY amount DESC
#             LIMIT {limit}
#             """,
#             p,
#             as_dict=True,
#         )

#     join_sql, where_sql, p = _build_joins_and_conditions(filters, params, for_customer=_need_customer_join(filters))
#     return frappe.db.sql(
#         f"""
#         SELECT IFNULL(sip.mode_of_payment,'(Not Set)') AS mode_of_payment,
#                IFNULL(SUM(sip.amount),0) AS amount
#         FROM `tabSales Invoice` si
#         {join_sql}
#         INNER JOIN `tabSales Invoice Payment` sip ON sip.parent = si.name
#         WHERE {where_sql}
#           AND IFNULL(si.is_return,0)=0
#         GROUP BY sip.mode_of_payment
#         ORDER BY amount DESC
#         LIMIT {limit}
#         """,
#         p,
#         as_dict=True,
#     )


# # -------------------------
# # NEW DIAGRAMS REQUESTED
# # -------------------------
# def _salesman_qty_amount(filters, params, limit=15):
#     """
#     Salesman wise (invoice owner): Qty + Amount
#     """
#     limit = int(limit or 15)

#     join_sql, where_sql, p = _build_joins_and_conditions(filters, params, for_customer=True, for_item=True)

#     return frappe.db.sql(
#         f"""
#         SELECT
#             si.owner AS salesman_user,
#             IFNULL(u.full_name, si.owner) AS salesman_name,
#             IFNULL(SUM(sii.qty),0) AS qty,
#             IFNULL(SUM(sii.amount),0) AS amount
#         FROM `tabSales Invoice` si
#         {join_sql}
#         LEFT JOIN `tabUser` u ON u.name = si.owner
#         WHERE {where_sql}
#           AND IFNULL(si.is_return,0)=0
#         GROUP BY si.owner
#         ORDER BY amount DESC
#         LIMIT {limit}
#         """,
#         p,
#         as_dict=True,
#     )


# def _item_qty_amount(filters, params, limit=15):
#     """
#     Item wise: Qty + Amount
#     """
#     limit = int(limit or 15)

#     join_sql, where_sql, p = _build_joins_and_conditions(filters, params, for_customer=True, for_item=True)

#     return frappe.db.sql(
#         f"""
#         SELECT
#             sii.item_code AS item_code,
#             IFNULL(it.item_name, sii.item_code) AS item_name,
#             IFNULL(SUM(sii.qty),0) AS qty,
#             IFNULL(SUM(sii.amount),0) AS amount
#         FROM `tabSales Invoice` si
#         {join_sql}
#         WHERE {where_sql}
#           AND IFNULL(si.is_return,0)=0
#         GROUP BY sii.item_code
#         ORDER BY amount DESC
#         LIMIT {limit}
#         """,
#         p,
#         as_dict=True,
#     )


# def _customer_group_qty_amount(filters, params, limit=15):
#     """
#     Customer Group wise: Qty + Amount
#     """
#     limit = int(limit or 15)

#     join_sql, where_sql, p = _build_joins_and_conditions(filters, params, for_customer=True, for_item=True)

#     return frappe.db.sql(
#         f"""
#         SELECT
#             IFNULL(cust.customer_group,'(Not Set)') AS customer_group,
#             IFNULL(SUM(sii.qty),0) AS qty,
#             IFNULL(SUM(sii.amount),0) AS amount
#         FROM `tabSales Invoice` si
#         {join_sql}
#         WHERE {where_sql}
#           AND IFNULL(si.is_return,0)=0
#         GROUP BY cust.customer_group
#         ORDER BY amount DESC
#         LIMIT {limit}
#         """,
#         p,
#         as_dict=True,
#     )


# def _customer_outstanding_cash_sales(filters, params, limit=15):
#     """
#     Customer wise:
#       - outstanding (sum of Sales Invoice outstanding_amount)
#       - cash_sales (sum of payments where mode_of_payment contains 'Cash' OR 'Cash in Hand')
#     Note: cash_sales requires `tabSales Invoice Payment` (POS). If not present, cash_sales will be 0.
#     """
#     limit = int(limit or 15)

#     # build DISTINCT invoices (safe even with item_group)
#     subq, p = _invoice_distinct_subquery(filters, params)

#     return frappe.db.sql(
#         f"""
#         SELECT
#             x.customer AS customer,
#             IFNULL(SUM(IFNULL(x.outstanding_amount,0)),0) AS outstanding,
#             IFNULL(SUM(
#                 CASE
#                     WHEN LOWER(IFNULL(sip.mode_of_payment,'')) LIKE '%%cash%%'
#                       OR LOWER(IFNULL(sip.mode_of_payment,'')) LIKE '%%cash in hand%%'
#                     THEN IFNULL(sip.amount,0)
#                     ELSE 0
#                 END
#             ),0) AS cash_sales
#         FROM ({subq}) x
#         LEFT JOIN `tabSales Invoice Payment` sip ON sip.parent = x.name
#         WHERE x.is_return=0
#         GROUP BY x.customer
#         ORDER BY outstanding DESC
#         LIMIT {limit}
#         """,
#         p,
#         as_dict=True,
#     )


# # -------------------------
# # MAIN SELLING FUNCTION
# # -------------------------
# def get_selling_data(from_date, to_date, company, filters):
#     filters = filters or {}

#     params = {
#         "from_date": from_date,
#         "to_date": to_date,
#         "company": company,
#     }

#     # KPIs
#     gross_sales = _sum_sales(filters, params, returns=False)
#     returns = _sum_sales(filters, params, returns=True)  # positive
#     invoice_count = _count_invoices(filters, params)
#     avg_invoice = flt(gross_sales) / flt(invoice_count) if invoice_count else 0

#     # Previous period
#     prev_from, prev_to = _previous_period(from_date, to_date)
#     prev_params = {"from_date": prev_from, "to_date": prev_to, "company": company}
#     prev_sales = _sum_sales(filters, prev_params, returns=False)

#     pct_change = 0
#     if flt(prev_sales) > 0:
#         pct_change = ((flt(gross_sales) - flt(prev_sales)) / flt(prev_sales)) * 100

#     # Trends
#     this_trend = _trend_sales_by_date(filters, params)
#     prev_trend = _trend_sales_by_date(filters, prev_params)
#     returns_trend = _trend_returns_by_date(filters, params)

#     # Net trend
#     net_map = {}
#     for r in this_trend:
#         key = str(r["date"])
#         net_map[key] = {"date": r["date"], "sales": flt(r["amount"]), "returns": 0, "net": flt(r["amount"])}

#     for r in returns_trend:
#         key = str(r["date"])
#         if key not in net_map:
#             net_map[key] = {"date": r["date"], "sales": 0, "returns": flt(r["amount"]), "net": 0 - flt(r["amount"])}
#         else:
#             net_map[key]["returns"] = flt(r["amount"])
#             net_map[key]["net"] = flt(net_map[key]["sales"]) - flt(r["amount"])

#     net_trend = sorted(net_map.values(), key=lambda x: x["date"])

#     # Sales by territory
#     if _need_item_join(filters):
#         subq, p = _invoice_distinct_subquery(filters, params)
#         sales_by_territory = frappe.db.sql(
#             f"""
#             SELECT x.territory AS territory,
#                    IFNULL(SUM(x.grand_total),0) AS amount
#             FROM ({subq}) x
#             WHERE x.is_return=0
#             GROUP BY x.territory
#             ORDER BY amount DESC
#             LIMIT 12
#             """,
#             p,
#             as_dict=True,
#         )
#     else:
#         join_sql, where_sql, p = _build_joins_and_conditions(filters, params, for_customer=True, for_item=False)
#         sales_by_territory = frappe.db.sql(
#             f"""
#             SELECT IFNULL(cust.territory,'(Not Set)') AS territory,
#                    IFNULL(SUM(si.grand_total),0) AS amount
#             FROM `tabSales Invoice` si
#             {join_sql}
#             WHERE {where_sql}
#               AND IFNULL(si.is_return,0)=0
#             GROUP BY cust.territory
#             ORDER BY amount DESC
#             LIMIT 12
#             """,
#             p,
#             as_dict=True,
#         )

#     # Sales by item group (existing)
#     sales_by_item_group = frappe.db.sql(
#         """
#         SELECT IFNULL(it.item_group,'(Not Set)') AS item_group,
#                IFNULL(SUM(sii.amount),0) AS amount
#         FROM `tabSales Invoice` si
#         INNER JOIN `tabSales Invoice Item` sii ON sii.parent=si.name
#         INNER JOIN `tabItem` it ON it.name=sii.item_code
#         LEFT JOIN `tabCustomer` cust ON cust.name=si.customer
#         WHERE si.docstatus=1
#           AND IFNULL(si.is_return,0)=0
#           AND si.company=%(company)s
#           AND si.posting_date BETWEEN %(from_date)s AND %(to_date)s
#           {territory_cond}
#           {salesman_cond}
#           {customer_group_cond}
#         GROUP BY it.item_group
#         ORDER BY amount DESC
#         LIMIT 12
#         """.format(
#             territory_cond=("AND cust.territory=%(territory)s" if filters.get("territory") else ""),
#             salesman_cond=("AND si.owner=%(salesman_user)s" if filters.get("salesman_user") else ""),
#             customer_group_cond=("AND cust.customer_group=%(customer_group)s" if filters.get("customer_group") else ""),
#         ),
#         {**params, **{k: v for k, v in filters.items() if k in ("territory", "salesman_user", "customer_group")}},
#         as_dict=True,
#     )

#     # Top customers
#     if _need_item_join(filters):
#         subq, p = _invoice_distinct_subquery(filters, params)
#         top_customers = frappe.db.sql(
#             f"""
#             SELECT x.customer AS customer,
#                    IFNULL(SUM(x.grand_total),0) AS amount
#             FROM ({subq}) x
#             WHERE x.is_return=0
#             GROUP BY x.customer
#             ORDER BY amount DESC
#             LIMIT 10
#             """,
#             p,
#             as_dict=True,
#         )
#     else:
#         join_sql, where_sql, p = _build_joins_and_conditions(filters, params, for_customer=True, for_item=False)
#         top_customers = frappe.db.sql(
#             f"""
#             SELECT si.customer AS customer,
#                    IFNULL(SUM(si.grand_total),0) AS amount
#             FROM `tabSales Invoice` si
#             {join_sql}
#             WHERE {where_sql}
#               AND IFNULL(si.is_return,0)=0
#             GROUP BY si.customer
#             ORDER BY amount DESC
#             LIMIT 10
#             """,
#             p,
#             as_dict=True,
#         )

#     # Top items
#     top_items = frappe.db.sql(
#         """
#         SELECT sii.item_code AS item,
#                IFNULL(SUM(sii.qty),0) AS qty,
#                IFNULL(SUM(sii.amount),0) AS amount
#         FROM `tabSales Invoice` si
#         INNER JOIN `tabSales Invoice Item` sii ON sii.parent = si.name
#         INNER JOIN `tabItem` it ON it.name = sii.item_code
#         LEFT JOIN `tabCustomer` cust ON cust.name = si.customer
#         WHERE si.docstatus=1
#           AND IFNULL(si.is_return,0)=0
#           AND si.company=%(company)s
#           AND si.posting_date BETWEEN %(from_date)s AND %(to_date)s
#           {territory_cond}
#           {salesman_cond}
#           {customer_group_cond}
#           {item_group_cond}
#         GROUP BY sii.item_code
#         ORDER BY amount DESC
#         LIMIT 10
#         """.format(
#             territory_cond=("AND cust.territory=%(territory)s" if filters.get("territory") else ""),
#             salesman_cond=("AND si.owner=%(salesman_user)s" if filters.get("salesman_user") else ""),
#             customer_group_cond=("AND cust.customer_group=%(customer_group)s" if filters.get("customer_group") else ""),
#             item_group_cond=("AND it.item_group=%(item_group)s" if filters.get("item_group") else ""),
#         ),
#         {**params, **{k: v for k, v in filters.items() if k in ("territory", "salesman_user", "customer_group", "item_group")}},
#         as_dict=True,
#     )

#     # KPI: top salesman
#     top_salesman = frappe.db.sql(
#         """
#         SELECT si.owner AS salesman,
#                IFNULL(SUM(si.grand_total),0) AS amount
#         FROM `tabSales Invoice` si
#         LEFT JOIN `tabCustomer` cust ON cust.name = si.customer
#         WHERE si.docstatus=1
#           AND IFNULL(si.is_return,0)=0
#           AND si.company=%(company)s
#           AND si.posting_date BETWEEN %(from_date)s AND %(to_date)s
#           {territory_cond}
#           {customer_group_cond}
#         GROUP BY si.owner
#         ORDER BY amount DESC
#         LIMIT 1
#         """.format(
#             territory_cond=("AND cust.territory=%(territory)s" if filters.get("territory") else ""),
#             customer_group_cond=("AND cust.customer_group=%(customer_group)s" if filters.get("customer_group") else ""),
#         ),
#         {**params, **{k: v for k, v in filters.items() if k in ("territory", "customer_group")}},
#         as_dict=True,
#     )

#     top_territory = sales_by_territory[0]["territory"] if sales_by_territory else "-"

#     top_salesman_name = "-"
#     top_salesman_amt = 0
#     if top_salesman:
#         user_id = top_salesman[0]["salesman"]
#         top_salesman_amt = top_salesman[0]["amount"]
#         top_salesman_name = frappe.db.get_value("User", user_id, "full_name") or user_id

#     # Existing new graphs
#     sales_by_month = _sales_by_month(filters, params, limit=12)
#     sales_by_weekday = _sales_by_weekday(filters, params)
#     sales_by_payment_mode = _sales_by_payment_mode(filters, params, limit=8)

#     # NEW requested diagrams
#     salesman_qty_amount = _salesman_qty_amount(filters, params, limit=15)
#     item_qty_amount = _item_qty_amount(filters, params, limit=15)
#     customer_group_qty_amount = _customer_group_qty_amount(filters, params, limit=15)
#     customer_outstanding_cash_sales = _customer_outstanding_cash_sales(filters, params, limit=15)

#     return {
#         "kpis": {
#             "gross_sales": gross_sales,
#             "returns": returns,
#             "net_sales": flt(gross_sales) - flt(returns),
#             "invoices": invoice_count,
#             "avg_invoice": avg_invoice,
#             "prev_sales": prev_sales,
#             "pct_change": pct_change,
#             "top_salesman": top_salesman_name,
#             "top_salesman_amount": top_salesman_amt,
#             "top_territory": top_territory,
#         },
#         "trend": {
#             "this": this_trend,
#             "previous": prev_trend,
#             "prev_from": str(prev_from),
#             "prev_to": str(prev_to),
#         },

#         # Existing keys (keep)
#         "sales_by_territory": sales_by_territory,
#         "sales_by_item_group": sales_by_item_group,
#         "top_customers": top_customers,
#         "top_items": top_items,

#         # Extra graphs added earlier
#         "sales_by_month": sales_by_month,
#         "sales_by_weekday": sales_by_weekday,
#         "sales_by_payment_mode": sales_by_payment_mode,
#         "returns_trend": returns_trend,
#         "net_trend": net_trend,

#         # NEW requested datasets
#         "salesman_qty_amount": salesman_qty_amount,
#         "item_qty_amount": item_qty_amount,
#         "customer_group_qty_amount": customer_group_qty_amount,
#         "customer_outstanding_cash_sales": customer_outstanding_cash_sales,

#         "filters_applied": filters,
#         "period": {"from_date": str(from_date), "to_date": str(to_date)},
#     }


# # -------------------------
# # DRILLDOWNS (unchanged)
# # -------------------------
# def drilldown_customers(from_date, to_date, company, filters, limit=50):
#     filters = filters or {}
#     limit = int(limit or 50)

#     params = {"from_date": from_date, "to_date": to_date, "company": company}

#     if _need_item_join(filters):
#         subq, p = _invoice_distinct_subquery(filters, params)
#         return frappe.db.sql(
#             f"""
#             SELECT x.customer AS customer,
#                    IFNULL(SUM(x.grand_total),0) AS amount
#             FROM ({subq}) x
#             WHERE x.is_return=0
#             GROUP BY x.customer
#             ORDER BY amount DESC
#             LIMIT {limit}
#             """,
#             p,
#             as_dict=True,
#         )

#     join_sql, where_sql, p = _build_joins_and_conditions(filters, params, for_customer=True, for_item=False)
#     return frappe.db.sql(
#         f"""
#         SELECT si.customer AS customer,
#                IFNULL(SUM(si.grand_total),0) AS amount
#         FROM `tabSales Invoice` si
#         {join_sql}
#         WHERE {where_sql}
#           AND IFNULL(si.is_return,0)=0
#         GROUP BY si.customer
#         ORDER BY amount DESC
#         LIMIT {limit}
#         """,
#         p,
#         as_dict=True,
#     )


# def drilldown_salesmen(from_date, to_date, company, filters, limit=50):
#     filters = filters or {}
#     limit = int(limit or 50)

#     params = {
#         "from_date": from_date,
#         "to_date": to_date,
#         "company": company,
#         "sales_role": "Sales User",
#     }

#     join_sql, where_sql, p = _build_joins_and_conditions(filters, params, for_customer=True, for_item=_need_item_join(filters))
#     joins_roles = "INNER JOIN `tabHas Role` hr ON hr.parent = si.owner"
#     role_cond = "hr.role = %(sales_role)s"

#     if _need_item_join(filters):
#         subq = f"""
#             SELECT DISTINCT
#                 si.name,
#                 si.owner AS salesman_user,
#                 si.grand_total,
#                 IFNULL(si.is_return,0) AS is_return
#             FROM `tabSales Invoice` si
#             {join_sql}
#             {joins_roles}
#             WHERE {where_sql}
#               AND {role_cond}
#         """
#         return frappe.db.sql(
#             f"""
#             SELECT x.salesman_user,
#                    IFNULL(u.full_name, x.salesman_user) AS salesman_name,
#                    IFNULL(SUM(x.grand_total),0) AS amount
#             FROM ({subq}) x
#             LEFT JOIN `tabUser` u ON u.name = x.salesman_user
#             WHERE x.is_return=0
#             GROUP BY x.salesman_user
#             ORDER BY amount DESC
#             LIMIT {limit}
#             """,
#             p,
#             as_dict=True,
#         )

#     return frappe.db.sql(
#         f"""
#         SELECT si.owner AS salesman_user,
#                IFNULL(u.full_name, si.owner) AS salesman_name,
#                IFNULL(SUM(si.grand_total),0) AS amount
#         FROM `tabSales Invoice` si
#         {join_sql}
#         {joins_roles}
#         LEFT JOIN `tabUser` u ON u.name = si.owner
#         WHERE {where_sql}
#           AND {role_cond}
#           AND IFNULL(si.is_return,0)=0
#         GROUP BY si.owner
#         ORDER BY amount DESC
#         LIMIT {limit}
#         """,
#         p,
#         as_dict=True,
#     )







# # /home/frappe/frappe-bench/apps/ajial_exec_report/ajial_exec_report/api/selling.py

# """
# Selling module - Advanced sales analytics with filters (User-based salesman)
# Path: apps/ajial_exec_report/ajial_exec_report/api/selling.py
# """

# import frappe
# from frappe.utils import add_days, date_diff, flt


# # -------------------------
# # INTERNAL HELPERS
# # -------------------------
# def _previous_period(from_date, to_date):
#     """Calculate previous period dates"""
#     days = max(date_diff(to_date, from_date) + 1, 1)
#     prev_to = add_days(from_date, -1)
#     prev_from = add_days(prev_to, -(days - 1))
#     return prev_from, prev_to


# def _need_customer_join(filters):
#     return bool(filters.get("territory") or filters.get("customer_group"))


# def _need_item_join(filters):
#     return bool(filters.get("item_group"))


# def _build_joins_and_conditions(filters, params, *, for_customer=False, for_item=False):
#     """
#     Build joins + conditions for Sales Invoice queries.
#     """
#     filters = filters or {}

#     where = [
#         "si.docstatus = 1",
#         "si.company = %(company)s",
#         "si.posting_date BETWEEN %(from_date)s AND %(to_date)s",
#     ]

#     joins = []
#     p = dict(params or {})

#     if for_customer:
#         joins.append("LEFT JOIN `tabCustomer` cust ON cust.name = si.customer")

#     if for_item:
#         joins.append("INNER JOIN `tabSales Invoice Item` sii ON sii.parent = si.name")
#         joins.append("INNER JOIN `tabItem` it ON it.name = sii.item_code")

#     if filters.get("territory"):
#         if not for_customer:
#             joins.append("LEFT JOIN `tabCustomer` cust ON cust.name = si.customer")
#             for_customer = True
#         where.append("cust.territory = %(territory)s")
#         p["territory"] = filters["territory"]

#     if filters.get("customer_group"):
#         if not for_customer:
#             joins.append("LEFT JOIN `tabCustomer` cust ON cust.name = si.customer")
#             for_customer = True
#         where.append("cust.customer_group = %(customer_group)s")
#         p["customer_group"] = filters["customer_group"]

#     if filters.get("salesman_user"):
#         where.append("si.owner = %(salesman_user)s")
#         p["salesman_user"] = filters["salesman_user"]

#     if filters.get("item_group"):
#         if not for_item:
#             joins.append("INNER JOIN `tabSales Invoice Item` sii ON sii.parent = si.name")
#             joins.append("INNER JOIN `tabItem` it ON it.name = sii.item_code")
#             for_item = True
#         where.append("it.item_group = %(item_group)s")
#         p["item_group"] = filters["item_group"]

#     join_sql = "\n".join(dict.fromkeys(joins))
#     where_sql = " AND ".join(where)
#     return join_sql, where_sql, p


# def _invoice_distinct_subquery(filters, params):
#     """
#     DISTINCT invoice subquery (prevents duplicates when item_group join exists).
#     Includes territory & customer_group fields for grouping.
#     """
#     join_sql, where_sql, p = _build_joins_and_conditions(
#         filters,
#         params,
#         for_customer=True,
#         for_item=_need_item_join(filters),
#     )

#     subq = f"""
#         SELECT DISTINCT
#             si.name,
#             si.customer,
#             si.owner,
#             si.posting_date,
#             si.grand_total,
#             IFNULL(si.is_return,0) AS is_return,
#             IFNULL(cust.territory,'(Not Set)') AS territory,
#             IFNULL(cust.customer_group,'(Not Set)') AS customer_group
#         FROM `tabSales Invoice` si
#         {join_sql}
#         WHERE {where_sql}
#     """
#     return subq, p


# def _sum_sales(filters, params, *, returns=False):
#     """
#     Sum invoice grand_total.
#     - Sales: is_return=0
#     - Returns: is_return=1 OR grand_total < 0, returned as POSITIVE
#     """
#     if _need_item_join(filters):
#         subq, p = _invoice_distinct_subquery(filters, params)
#         if returns:
#             row = frappe.db.sql(
#                 f"""
#                 SELECT IFNULL(SUM(ABS(x.grand_total)),0)
#                 FROM ({subq}) x
#                 WHERE (x.is_return=1 OR IFNULL(x.grand_total,0) < 0)
#                 """,
#                 p,
#             )
#         else:
#             row = frappe.db.sql(
#                 f"""
#                 SELECT IFNULL(SUM(x.grand_total),0)
#                 FROM ({subq}) x
#                 WHERE x.is_return=0
#                 """,
#                 p,
#             )
#         return row[0][0] or 0

#     join_sql, where_sql, p = _build_joins_and_conditions(
#         filters, params, for_customer=_need_customer_join(filters), for_item=False
#     )

#     if returns:
#         row = frappe.db.sql(
#             f"""
#             SELECT IFNULL(SUM(ABS(si.grand_total)),0)
#             FROM `tabSales Invoice` si
#             {join_sql}
#             WHERE {where_sql}
#               AND (IFNULL(si.is_return,0)=1 OR IFNULL(si.grand_total,0) < 0)
#             """,
#             p,
#         )
#     else:
#         row = frappe.db.sql(
#             f"""
#             SELECT IFNULL(SUM(si.grand_total),0)
#             FROM `tabSales Invoice` si
#             {join_sql}
#             WHERE {where_sql}
#               AND IFNULL(si.is_return,0)=0
#             """,
#             p,
#         )

#     return row[0][0] or 0


# def _count_invoices(filters, params):
#     """Count distinct non-return invoices."""
#     if _need_item_join(filters):
#         subq, p = _invoice_distinct_subquery(filters, params)
#         row = frappe.db.sql(
#             f"""
#             SELECT IFNULL(COUNT(*),0)
#             FROM ({subq}) x
#             WHERE x.is_return=0
#             """,
#             p,
#         )
#         return row[0][0] or 0

#     join_sql, where_sql, p = _build_joins_and_conditions(filters, params, for_customer=_need_customer_join(filters))
#     row = frappe.db.sql(
#         f"""
#         SELECT IFNULL(COUNT(DISTINCT si.name),0)
#         FROM `tabSales Invoice` si
#         {join_sql}
#         WHERE {where_sql}
#           AND IFNULL(si.is_return,0)=0
#         """,
#         p,
#     )
#     return row[0][0] or 0


# def _trend_sales_by_date(filters, params):
#     """Daily sales trend (non-return)."""
#     if _need_item_join(filters):
#         subq, p = _invoice_distinct_subquery(filters, params)
#         return frappe.db.sql(
#             f"""
#             SELECT x.posting_date AS date,
#                    IFNULL(SUM(x.grand_total),0) AS amount
#             FROM ({subq}) x
#             WHERE x.is_return=0
#             GROUP BY x.posting_date
#             ORDER BY x.posting_date
#             """,
#             p,
#             as_dict=True,
#         )

#     join_sql, where_sql, p = _build_joins_and_conditions(filters, params, for_customer=_need_customer_join(filters))
#     return frappe.db.sql(
#         f"""
#         SELECT si.posting_date AS date,
#                IFNULL(SUM(si.grand_total),0) AS amount
#         FROM `tabSales Invoice` si
#         {join_sql}
#         WHERE {where_sql}
#           AND IFNULL(si.is_return,0)=0
#         GROUP BY si.posting_date
#         ORDER BY si.posting_date
#         """,
#         p,
#         as_dict=True,
#     )


# def _trend_returns_by_date(filters, params):
#     """Daily returns trend (POSITIVE)."""
#     if _need_item_join(filters):
#         subq, p = _invoice_distinct_subquery(filters, params)
#         return frappe.db.sql(
#             f"""
#             SELECT x.posting_date AS date,
#                    IFNULL(SUM(ABS(x.grand_total)),0) AS amount
#             FROM ({subq}) x
#             WHERE (x.is_return=1 OR IFNULL(x.grand_total,0) < 0)
#             GROUP BY x.posting_date
#             ORDER BY x.posting_date
#             """,
#             p,
#             as_dict=True,
#         )

#     join_sql, where_sql, p = _build_joins_and_conditions(filters, params, for_customer=_need_customer_join(filters))
#     return frappe.db.sql(
#         f"""
#         SELECT si.posting_date AS date,
#                IFNULL(SUM(ABS(si.grand_total)),0) AS amount
#         FROM `tabSales Invoice` si
#         {join_sql}
#         WHERE {where_sql}
#           AND (IFNULL(si.is_return,0)=1 OR IFNULL(si.grand_total,0) < 0)
#         GROUP BY si.posting_date
#         ORDER BY si.posting_date
#         """,
#         p,
#         as_dict=True,
#     )


# # -------------------------
# # NEW GRAPH HELPERS (Invoice-level, DISTINCT-safe)
# # -------------------------
# def _sales_by_month(filters, params, limit=12):
#     """
#     Month bar chart:
#       [{month: '2026-02', amount: 12345}, ...]
#     """
#     limit = int(limit or 12)

#     if _need_item_join(filters):
#         subq, p = _invoice_distinct_subquery(filters, params)
#         return frappe.db.sql(
#             f"""
#             SELECT DATE_FORMAT(x.posting_date, '%%Y-%%m') AS month,
#                    IFNULL(SUM(x.grand_total),0) AS amount
#             FROM ({subq}) x
#             WHERE x.is_return=0
#             GROUP BY DATE_FORMAT(x.posting_date, '%%Y-%%m')
#             ORDER BY month
#             LIMIT {limit}
#             """,
#             p,
#             as_dict=True,
#         )

#     join_sql, where_sql, p = _build_joins_and_conditions(filters, params, for_customer=_need_customer_join(filters))
#     return frappe.db.sql(
#         f"""
#         SELECT DATE_FORMAT(si.posting_date, '%%Y-%%m') AS month,
#                IFNULL(SUM(si.grand_total),0) AS amount
#         FROM `tabSales Invoice` si
#         {join_sql}
#         WHERE {where_sql}
#           AND IFNULL(si.is_return,0)=0
#         GROUP BY DATE_FORMAT(si.posting_date, '%%Y-%%m')
#         ORDER BY month
#         LIMIT {limit}
#         """,
#         p,
#         as_dict=True,
#     )


# def _sales_by_weekday(filters, params):
#     """
#     Weekday bar chart (Sun..Sat) for KSA:
#       1=Sunday ... 7=Saturday in MariaDB DAYOFWEEK()
#     We'll return ordered labels.
#     """
#     weekday_labels = {
#         1: "Sun",
#         2: "Mon",
#         3: "Tue",
#         4: "Wed",
#         5: "Thu",
#         6: "Fri",
#         7: "Sat",
#     }

#     if _need_item_join(filters):
#         subq, p = _invoice_distinct_subquery(filters, params)
#         rows = frappe.db.sql(
#             f"""
#             SELECT DAYOFWEEK(x.posting_date) AS dow,
#                    IFNULL(SUM(x.grand_total),0) AS amount
#             FROM ({subq}) x
#             WHERE x.is_return=0
#             GROUP BY DAYOFWEEK(x.posting_date)
#             ORDER BY DAYOFWEEK(x.posting_date)
#             """,
#             p,
#             as_dict=True,
#         )
#     else:
#         join_sql, where_sql, p = _build_joins_and_conditions(filters, params, for_customer=_need_customer_join(filters))
#         rows = frappe.db.sql(
#             f"""
#             SELECT DAYOFWEEK(si.posting_date) AS dow,
#                    IFNULL(SUM(si.grand_total),0) AS amount
#             FROM `tabSales Invoice` si
#             {join_sql}
#             WHERE {where_sql}
#               AND IFNULL(si.is_return,0)=0
#             GROUP BY DAYOFWEEK(si.posting_date)
#             ORDER BY DAYOFWEEK(si.posting_date)
#             """,
#             p,
#             as_dict=True,
#         )

#     out = []
#     for r in rows:
#         d = int(r.get("dow") or 0)
#         out.append({"day": weekday_labels.get(d, str(d)), "dow": d, "amount": r.get("amount") or 0})
#     return out


# def _sales_by_payment_mode(filters, params, limit=8):
#     """
#     Payment mode chart (works if you use POS payments table `tabSales Invoice Payment`).
#     If no POS payments exist, returns [].
#     """
#     limit = int(limit or 8)

#     # We MUST avoid invoice duplication when item_group is active.
#     # Strategy: build a DISTINCT invoice set first, then join payments by invoice name.
#     if _need_item_join(filters):
#         subq, p = _invoice_distinct_subquery(filters, params)
#         return frappe.db.sql(
#             f"""
#             SELECT IFNULL(sip.mode_of_payment,'(Not Set)') AS mode_of_payment,
#                    IFNULL(SUM(sip.amount),0) AS amount
#             FROM ({subq}) x
#             INNER JOIN `tabSales Invoice Payment` sip ON sip.parent = x.name
#             WHERE x.is_return=0
#             GROUP BY sip.mode_of_payment
#             ORDER BY amount DESC
#             LIMIT {limit}
#             """,
#             p,
#             as_dict=True,
#         )

#     # no item join
#     join_sql, where_sql, p = _build_joins_and_conditions(filters, params, for_customer=_need_customer_join(filters))
#     return frappe.db.sql(
#         f"""
#         SELECT IFNULL(sip.mode_of_payment,'(Not Set)') AS mode_of_payment,
#                IFNULL(SUM(sip.amount),0) AS amount
#         FROM `tabSales Invoice` si
#         {join_sql}
#         INNER JOIN `tabSales Invoice Payment` sip ON sip.parent = si.name
#         WHERE {where_sql}
#           AND IFNULL(si.is_return,0)=0
#         GROUP BY sip.mode_of_payment
#         ORDER BY amount DESC
#         LIMIT {limit}
#         """,
#         p,
#         as_dict=True,
#     )


# # -------------------------
# # MAIN SELLING FUNCTION
# # -------------------------
# def get_selling_data(from_date, to_date, company, filters):
#     """
#     Get all selling analytics data (advanced)

#     filters keys:
#       - territory
#       - customer_group
#       - item_group
#       - salesman_user  (User ID with role Sales User)
#     """
#     filters = filters or {}

#     params = {
#         "from_date": from_date,
#         "to_date": to_date,
#         "company": company,
#     }

#     # KPIs
#     gross_sales = _sum_sales(filters, params, returns=False)
#     returns = _sum_sales(filters, params, returns=True)  # positive
#     invoice_count = _count_invoices(filters, params)
#     avg_invoice = flt(gross_sales) / flt(invoice_count) if invoice_count else 0

#     # Previous period
#     prev_from, prev_to = _previous_period(from_date, to_date)
#     prev_params = {"from_date": prev_from, "to_date": prev_to, "company": company}
#     prev_sales = _sum_sales(filters, prev_params, returns=False)

#     pct_change = 0
#     if flt(prev_sales) > 0:
#         pct_change = ((flt(gross_sales) - flt(prev_sales)) / flt(prev_sales)) * 100

#     # Trends
#     this_trend = _trend_sales_by_date(filters, params)
#     prev_trend = _trend_sales_by_date(filters, prev_params)
#     returns_trend = _trend_returns_by_date(filters, params)

#     # Net trend (merge by date)
#     net_map = {}
#     for r in this_trend:
#         key = str(r["date"])
#         net_map[key] = {"date": r["date"], "sales": flt(r["amount"]), "returns": 0, "net": flt(r["amount"])}

#     for r in returns_trend:
#         key = str(r["date"])
#         if key not in net_map:
#             net_map[key] = {"date": r["date"], "sales": 0, "returns": flt(r["amount"]), "net": 0 - flt(r["amount"])}
#         else:
#             net_map[key]["returns"] = flt(r["amount"])
#             net_map[key]["net"] = flt(net_map[key]["sales"]) - flt(r["amount"])

#     net_trend = sorted(net_map.values(), key=lambda x: x["date"])

#     # Sales by territory (invoice-level, DISTINCT-safe when item_group active)
#     if _need_item_join(filters):
#         subq, p = _invoice_distinct_subquery(filters, params)
#         sales_by_territory = frappe.db.sql(
#             f"""
#             SELECT x.territory AS territory,
#                    IFNULL(SUM(x.grand_total),0) AS amount
#             FROM ({subq}) x
#             WHERE x.is_return=0
#             GROUP BY x.territory
#             ORDER BY amount DESC
#             LIMIT 12
#             """,
#             p,
#             as_dict=True,
#         )
#     else:
#         join_sql, where_sql, p = _build_joins_and_conditions(filters, params, for_customer=True, for_item=False)
#         sales_by_territory = frappe.db.sql(
#             f"""
#             SELECT IFNULL(cust.territory,'(Not Set)') AS territory,
#                    IFNULL(SUM(si.grand_total),0) AS amount
#             FROM `tabSales Invoice` si
#             {join_sql}
#             WHERE {where_sql}
#               AND IFNULL(si.is_return,0)=0
#             GROUP BY cust.territory
#             ORDER BY amount DESC
#             LIMIT 12
#             """,
#             p,
#             as_dict=True,
#         )

#     # Sales by item group (item-level amounts)
#     sales_by_item_group = frappe.db.sql(
#         """
#         SELECT IFNULL(it.item_group,'(Not Set)') AS item_group,
#                IFNULL(SUM(sii.amount),0) AS amount
#         FROM `tabSales Invoice` si
#         INNER JOIN `tabSales Invoice Item` sii ON sii.parent=si.name
#         INNER JOIN `tabItem` it ON it.name=sii.item_code
#         LEFT JOIN `tabCustomer` cust ON cust.name=si.customer
#         WHERE si.docstatus=1
#           AND IFNULL(si.is_return,0)=0
#           AND si.company=%(company)s
#           AND si.posting_date BETWEEN %(from_date)s AND %(to_date)s
#           {territory_cond}
#           {salesman_cond}
#           {customer_group_cond}
#         GROUP BY it.item_group
#         ORDER BY amount DESC
#         LIMIT 12
#         """.format(
#             territory_cond=("AND cust.territory=%(territory)s" if filters.get("territory") else ""),
#             salesman_cond=("AND si.owner=%(salesman_user)s" if filters.get("salesman_user") else ""),
#             customer_group_cond=("AND cust.customer_group=%(customer_group)s" if filters.get("customer_group") else ""),
#         ),
#         {**params, **{k: v for k, v in filters.items() if k in ("territory", "salesman_user", "customer_group")}},
#         as_dict=True,
#     )

#     # Top customers (invoice-level, DISTINCT-safe when item_group active)
#     if _need_item_join(filters):
#         subq, p = _invoice_distinct_subquery(filters, params)
#         top_customers = frappe.db.sql(
#             f"""
#             SELECT x.customer AS customer,
#                    IFNULL(SUM(x.grand_total),0) AS amount
#             FROM ({subq}) x
#             WHERE x.is_return=0
#             GROUP BY x.customer
#             ORDER BY amount DESC
#             LIMIT 10
#             """,
#             p,
#             as_dict=True,
#         )
#     else:
#         join_sql, where_sql, p = _build_joins_and_conditions(filters, params, for_customer=True, for_item=False)
#         top_customers = frappe.db.sql(
#             f"""
#             SELECT si.customer AS customer,
#                    IFNULL(SUM(si.grand_total),0) AS amount
#             FROM `tabSales Invoice` si
#             {join_sql}
#             WHERE {where_sql}
#               AND IFNULL(si.is_return,0)=0
#             GROUP BY si.customer
#             ORDER BY amount DESC
#             LIMIT 10
#             """,
#             p,
#             as_dict=True,
#         )

#     # Top items (item-level)
#     top_items = frappe.db.sql(
#         """
#         SELECT sii.item_code AS item,
#                IFNULL(SUM(sii.qty),0) AS qty,
#                IFNULL(SUM(sii.amount),0) AS amount
#         FROM `tabSales Invoice` si
#         INNER JOIN `tabSales Invoice Item` sii ON sii.parent = si.name
#         INNER JOIN `tabItem` it ON it.name = sii.item_code
#         LEFT JOIN `tabCustomer` cust ON cust.name = si.customer
#         WHERE si.docstatus=1
#           AND IFNULL(si.is_return,0)=0
#           AND si.company=%(company)s
#           AND si.posting_date BETWEEN %(from_date)s AND %(to_date)s
#           {territory_cond}
#           {salesman_cond}
#           {customer_group_cond}
#           {item_group_cond}
#         GROUP BY sii.item_code
#         ORDER BY amount DESC
#         LIMIT 10
#         """.format(
#             territory_cond=("AND cust.territory=%(territory)s" if filters.get("territory") else ""),
#             salesman_cond=("AND si.owner=%(salesman_user)s" if filters.get("salesman_user") else ""),
#             customer_group_cond=("AND cust.customer_group=%(customer_group)s" if filters.get("customer_group") else ""),
#             item_group_cond=("AND it.item_group=%(item_group)s" if filters.get("item_group") else ""),
#         ),
#         {**params, **{k: v for k, v in filters.items() if k in ("territory", "salesman_user", "customer_group", "item_group")}},
#         as_dict=True,
#     )

#     # Top salesman (invoice-level) - reuse sales_by_territory only for KPI
#     # NOTE: existing UI may already use top_salesman from KPI; keep it stable
#     top_salesman = frappe.db.sql(
#         """
#         SELECT si.owner AS salesman,
#                IFNULL(SUM(si.grand_total),0) AS amount
#         FROM `tabSales Invoice` si
#         LEFT JOIN `tabCustomer` cust ON cust.name = si.customer
#         WHERE si.docstatus=1
#           AND IFNULL(si.is_return,0)=0
#           AND si.company=%(company)s
#           AND si.posting_date BETWEEN %(from_date)s AND %(to_date)s
#           {territory_cond}
#           {customer_group_cond}
#         GROUP BY si.owner
#         ORDER BY amount DESC
#         LIMIT 1
#         """.format(
#             territory_cond=("AND cust.territory=%(territory)s" if filters.get("territory") else ""),
#             customer_group_cond=("AND cust.customer_group=%(customer_group)s" if filters.get("customer_group") else ""),
#         ),
#         {**params, **{k: v for k, v in filters.items() if k in ("territory", "customer_group")}},
#         as_dict=True,
#     )

#     top_territory = sales_by_territory[0]["territory"] if sales_by_territory else "-"

#     top_salesman_name = "-"
#     top_salesman_amt = 0
#     if top_salesman:
#         user_id = top_salesman[0]["salesman"]
#         top_salesman_amt = top_salesman[0]["amount"]
#         top_salesman_name = frappe.db.get_value("User", user_id, "full_name") or user_id

#     # -------------------------
#     # NEW GRAPHS (ADDED, no breaking changes)
#     # -------------------------
#     sales_by_month = _sales_by_month(filters, params, limit=12)
#     sales_by_weekday = _sales_by_weekday(filters, params)
#     sales_by_payment_mode = _sales_by_payment_mode(filters, params, limit=8)

#     return {
#         "kpis": {
#             "gross_sales": gross_sales,
#             "returns": returns,
#             "net_sales": flt(gross_sales) - flt(returns),
#             "invoices": invoice_count,
#             "avg_invoice": avg_invoice,
#             "prev_sales": prev_sales,
#             "pct_change": pct_change,
#             "top_salesman": top_salesman_name,
#             "top_salesman_amount": top_salesman_amt,
#             "top_territory": top_territory,
#         },
#         "trend": {
#             "this": this_trend,
#             "previous": prev_trend,
#             "prev_from": str(prev_from),
#             "prev_to": str(prev_to),
#         },

#         # existing keys (keep)
#         "sales_by_territory": sales_by_territory,
#         "sales_by_item_group": sales_by_item_group,
#         "top_customers": top_customers,
#         "top_items": top_items,

#         # NEW GRAPH DATASETS (UI must render them)
#         "sales_by_month": sales_by_month,
#         "sales_by_weekday": sales_by_weekday,
#         "sales_by_payment_mode": sales_by_payment_mode,

#         "returns_trend": returns_trend,
#         "net_trend": net_trend,

#         "filters_applied": filters,
#         "period": {"from_date": str(from_date), "to_date": str(to_date)},
#     }


# # -------------------------
# # DRILLDOWNS
# # -------------------------
# def drilldown_customers(from_date, to_date, company, filters, limit=50):
#     filters = filters or {}
#     limit = int(limit or 50)

#     params = {"from_date": from_date, "to_date": to_date, "company": company}

#     if _need_item_join(filters):
#         subq, p = _invoice_distinct_subquery(filters, params)
#         return frappe.db.sql(
#             f"""
#             SELECT x.customer AS customer,
#                    IFNULL(SUM(x.grand_total),0) AS amount
#             FROM ({subq}) x
#             WHERE x.is_return=0
#             GROUP BY x.customer
#             ORDER BY amount DESC
#             LIMIT {limit}
#             """,
#             p,
#             as_dict=True,
#         )

#     join_sql, where_sql, p = _build_joins_and_conditions(filters, params, for_customer=True, for_item=False)
#     return frappe.db.sql(
#         f"""
#         SELECT si.customer AS customer,
#                IFNULL(SUM(si.grand_total),0) AS amount
#         FROM `tabSales Invoice` si
#         {join_sql}
#         WHERE {where_sql}
#           AND IFNULL(si.is_return,0)=0
#         GROUP BY si.customer
#         ORDER BY amount DESC
#         LIMIT {limit}
#         """,
#         p,
#         as_dict=True,
#     )


# def drilldown_salesmen(from_date, to_date, company, filters, limit=50):
#     filters = filters or {}
#     limit = int(limit or 50)

#     params = {
#         "from_date": from_date,
#         "to_date": to_date,
#         "company": company,
#         "sales_role": "Sales User",
#     }

#     join_sql, where_sql, p = _build_joins_and_conditions(filters, params, for_customer=True, for_item=_need_item_join(filters))
#     joins_roles = "INNER JOIN `tabHas Role` hr ON hr.parent = si.owner"
#     role_cond = "hr.role = %(sales_role)s"

#     if _need_item_join(filters):
#         subq = f"""
#             SELECT DISTINCT
#                 si.name,
#                 si.owner AS salesman_user,
#                 si.grand_total,
#                 IFNULL(si.is_return,0) AS is_return
#             FROM `tabSales Invoice` si
#             {join_sql}
#             {joins_roles}
#             WHERE {where_sql}
#               AND {role_cond}
#         """
#         return frappe.db.sql(
#             f"""
#             SELECT x.salesman_user,
#                    IFNULL(u.full_name, x.salesman_user) AS salesman_name,
#                    IFNULL(SUM(x.grand_total),0) AS amount
#             FROM ({subq}) x
#             LEFT JOIN `tabUser` u ON u.name = x.salesman_user
#             WHERE x.is_return=0
#             GROUP BY x.salesman_user
#             ORDER BY amount DESC
#             LIMIT {limit}
#             """,
#             p,
#             as_dict=True,
#         )

#     return frappe.db.sql(
#         f"""
#         SELECT si.owner AS salesman_user,
#                IFNULL(u.full_name, si.owner) AS salesman_name,
#                IFNULL(SUM(si.grand_total),0) AS amount
#         FROM `tabSales Invoice` si
#         {join_sql}
#         {joins_roles}
#         LEFT JOIN `tabUser` u ON u.name = si.owner
#         WHERE {where_sql}
#           AND {role_cond}
#           AND IFNULL(si.is_return,0)=0
#         GROUP BY si.owner
#         ORDER BY amount DESC
#         LIMIT {limit}
#         """,
#         p,
#         as_dict=True,
#     )







# # """
# # Selling module - Advanced sales analytics with filters (User-based salesman)
# # Path: apps/ajial_exec_report/ajial_exec_report/api/selling.py
# # """

# # import frappe
# # from frappe.utils import add_days, date_diff, flt


# # # -------------------------
# # # INTERNAL HELPERS
# # # -------------------------
# # def _previous_period(from_date, to_date):
# #     """Calculate previous period dates (same length as current period)."""
# #     days = max(date_diff(to_date, from_date) + 1, 1)
# #     prev_to = add_days(from_date, -1)
# #     prev_from = add_days(prev_to, -(days - 1))
# #     return prev_from, prev_to


# # def _need_customer_join(filters):
# #     return bool(filters.get("territory") or filters.get("customer_group"))


# # def _need_item_join(filters):
# #     return bool(filters.get("item_group"))


# # def _build_joins_and_conditions(filters, params, *, for_item=False, for_customer=False):
# #     """
# #     Build joins + conditions for base invoice queries.

# #     for_customer=True  -> join Customer as cust
# #     for_item=True      -> join Sales Invoice Item + Item (for item_group filtering)

# #     Returns: (join_sql, where_sql, p)
# #     """
# #     filters = filters or {}

# #     where = [
# #         "si.docstatus = 1",
# #         "si.company = %(company)s",
# #         "si.posting_date BETWEEN %(from_date)s AND %(to_date)s",
# #     ]

# #     joins = []
# #     p = dict(params or {})

# #     if for_customer:
# #         joins.append("LEFT JOIN `tabCustomer` cust ON cust.name = si.customer")

# #     if for_item:
# #         joins.append("INNER JOIN `tabSales Invoice Item` sii ON sii.parent = si.name")
# #         joins.append("INNER JOIN `tabItem` it ON it.name = sii.item_code")

# #     # Territory filter
# #     if filters.get("territory"):
# #         # requires cust join
# #         if not for_customer:
# #             joins.append("LEFT JOIN `tabCustomer` cust ON cust.name = si.customer")
# #             for_customer = True
# #         where.append("cust.territory = %(territory)s")
# #         p["territory"] = filters["territory"]

# #     # Customer group filter
# #     if filters.get("customer_group"):
# #         if not for_customer:
# #             joins.append("LEFT JOIN `tabCustomer` cust ON cust.name = si.customer")
# #             for_customer = True
# #         where.append("cust.customer_group = %(customer_group)s")
# #         p["customer_group"] = filters["customer_group"]

# #     # Salesman filter (invoice owner)
# #     if filters.get("salesman_user"):
# #         where.append("si.owner = %(salesman_user)s")
# #         p["salesman_user"] = filters["salesman_user"]

# #     # Item group filter
# #     if filters.get("item_group"):
# #         if not for_item:
# #             joins.append("INNER JOIN `tabSales Invoice Item` sii ON sii.parent = si.name")
# #             joins.append("INNER JOIN `tabItem` it ON it.name = sii.item_code")
# #             for_item = True
# #         where.append("it.item_group = %(item_group)s")
# #         p["item_group"] = filters["item_group"]

# #     # de-duplicate joins (preserve order)
# #     join_sql = "\n".join(dict.fromkeys(joins))
# #     where_sql = " AND ".join(where)

# #     return join_sql, where_sql, p


# # def _invoice_distinct_subquery(filters, params):
# #     """
# #     DISTINCT invoice subquery to prevent duplication when item joins exist.
# #     Always safe to use (even without item filter), but we only use it when needed.

# #     Returns SQL snippet + params:
# #       (subquery_sql, p)
# #     """
# #     for_customer = True  # we often need customer/territory grouping
# #     for_item = _need_item_join(filters)

# #     join_sql, where_sql, p = _build_joins_and_conditions(
# #         filters, params, for_item=for_item, for_customer=for_customer
# #     )

# #     subq = f"""
# #         SELECT DISTINCT
# #             si.name,
# #             si.customer,
# #             si.owner,
# #             si.posting_date,
# #             si.grand_total,
# #             IFNULL(si.is_return,0) AS is_return,
# #             IFNULL(cust.territory,'(Not Set)') AS territory,
# #             IFNULL(cust.customer_group,'(Not Set)') AS customer_group
# #         FROM `tabSales Invoice` si
# #         {join_sql}
# #         WHERE {where_sql}
# #     """
# #     return subq, p


# # def _sum_sales(filters, params, *, returns=False):
# #     """
# #     Sum grand_total for sales/returns using DISTINCT invoice subquery when item_group is active.
# #     - Sales: is_return = 0
# #     - Returns: is_return=1 OR grand_total < 0
# #       Returned as POSITIVE amount.
# #     """
# #     need_distinct = _need_item_join(filters)

# #     if need_distinct:
# #         subq, p = _invoice_distinct_subquery(filters, params)

# #         if returns:
# #             row = frappe.db.sql(
# #                 f"""
# #                 SELECT IFNULL(SUM(ABS(x.grand_total)),0)
# #                 FROM ({subq}) x
# #                 WHERE (x.is_return=1 OR IFNULL(x.grand_total,0) < 0)
# #                 """,
# #                 p,
# #             )
# #         else:
# #             row = frappe.db.sql(
# #                 f"""
# #                 SELECT IFNULL(SUM(x.grand_total),0)
# #                 FROM ({subq}) x
# #                 WHERE x.is_return=0
# #                 """,
# #                 p,
# #             )
# #         return row[0][0] or 0

# #     # no item join -> safe direct sum
# #     join_sql, where_sql, p = _build_joins_and_conditions(
# #         filters, params, for_item=False, for_customer=_need_customer_join(filters)
# #     )

# #     if returns:
# #         row = frappe.db.sql(
# #             f"""
# #             SELECT IFNULL(SUM(ABS(si.grand_total)),0)
# #             FROM `tabSales Invoice` si
# #             {join_sql}
# #             WHERE {where_sql}
# #               AND (IFNULL(si.is_return,0)=1 OR IFNULL(si.grand_total,0) < 0)
# #             """,
# #             p,
# #         )
# #     else:
# #         row = frappe.db.sql(
# #             f"""
# #             SELECT IFNULL(SUM(si.grand_total),0)
# #             FROM `tabSales Invoice` si
# #             {join_sql}
# #             WHERE {where_sql}
# #               AND IFNULL(si.is_return,0)=0
# #             """,
# #             p,
# #         )
# #     return row[0][0] or 0


# # def _count_invoices(filters, params):
# #     """Count distinct non-return invoices. Uses DISTINCT invoice subquery when item_group is active."""
# #     need_distinct = _need_item_join(filters)

# #     if need_distinct:
# #         subq, p = _invoice_distinct_subquery(filters, params)
# #         row = frappe.db.sql(
# #             f"""
# #             SELECT IFNULL(COUNT(*),0)
# #             FROM ({subq}) x
# #             WHERE x.is_return=0
# #             """,
# #             p,
# #         )
# #         return row[0][0] or 0

# #     join_sql, where_sql, p = _build_joins_and_conditions(
# #         filters, params, for_item=False, for_customer=_need_customer_join(filters)
# #     )
# #     row = frappe.db.sql(
# #         f"""
# #         SELECT IFNULL(COUNT(DISTINCT si.name),0)
# #         FROM `tabSales Invoice` si
# #         {join_sql}
# #         WHERE {where_sql}
# #           AND IFNULL(si.is_return,0)=0
# #         """,
# #         p,
# #     )
# #     return row[0][0] or 0


# # def _trend_by_date(filters, params):
# #     """Daily trend for non-return invoices, safe with item_group using DISTINCT invoice subquery."""
# #     need_distinct = _need_item_join(filters)

# #     if need_distinct:
# #         subq, p = _invoice_distinct_subquery(filters, params)
# #         return frappe.db.sql(
# #             f"""
# #             SELECT x.posting_date AS date,
# #                    IFNULL(SUM(x.grand_total),0) AS amount
# #             FROM ({subq}) x
# #             WHERE x.is_return=0
# #             GROUP BY x.posting_date
# #             ORDER BY x.posting_date
# #             """,
# #             p,
# #             as_dict=True,
# #         )

# #     join_sql, where_sql, p = _build_joins_and_conditions(
# #         filters, params, for_item=False, for_customer=_need_customer_join(filters)
# #     )
# #     return frappe.db.sql(
# #         f"""
# #         SELECT si.posting_date AS date,
# #                IFNULL(SUM(si.grand_total),0) AS amount
# #         FROM `tabSales Invoice` si
# #         {join_sql}
# #         WHERE {where_sql}
# #           AND IFNULL(si.is_return,0)=0
# #         GROUP BY si.posting_date
# #         ORDER BY si.posting_date
# #         """,
# #         p,
# #         as_dict=True,
# #     )


# # def _sales_by_territory(filters, params, limit=12):
# #     """Sales by territory (non-return), respects item_group via DISTINCT invoices."""
# #     limit = int(limit or 12)

# #     need_distinct = _need_item_join(filters)
# #     if need_distinct:
# #         subq, p = _invoice_distinct_subquery(filters, params)
# #         return frappe.db.sql(
# #             f"""
# #             SELECT x.territory AS territory,
# #                    IFNULL(SUM(x.grand_total),0) AS amount
# #             FROM ({subq}) x
# #             WHERE x.is_return=0
# #             GROUP BY x.territory
# #             ORDER BY amount DESC
# #             LIMIT {limit}
# #             """,
# #             p,
# #             as_dict=True,
# #         )

# #     # no item group -> direct join customer
# #     join_sql, where_sql, p = _build_joins_and_conditions(filters, params, for_item=False, for_customer=True)
# #     return frappe.db.sql(
# #         f"""
# #         SELECT IFNULL(cust.territory,'(Not Set)') AS territory,
# #                IFNULL(SUM(si.grand_total),0) AS amount
# #         FROM `tabSales Invoice` si
# #         {join_sql}
# #         WHERE {where_sql}
# #           AND IFNULL(si.is_return,0)=0
# #         GROUP BY cust.territory
# #         ORDER BY amount DESC
# #         LIMIT {limit}
# #         """,
# #         p,
# #         as_dict=True,
# #     )


# # # -------------------------
# # # MAIN SELLING FUNCTION
# # # -------------------------
# # def get_selling_data(from_date, to_date, company, filters):
# #     """
# #     Get all selling analytics data (advanced)

# #     filters keys:
# #       - territory
# #       - customer_group
# #       - item_group
# #       - salesman_user  (User ID with role Sales User)
# #     """
# #     filters = filters or {}

# #     params = {
# #         "from_date": from_date,
# #         "to_date": to_date,
# #         "company": company,
# #     }

# #     # 1) Gross Sales (non-return)
# #     gross_sales = _sum_sales(filters, params, returns=False)

# #     # 2) Returns (POSITIVE)
# #     returns = _sum_sales(filters, params, returns=True)

# #     # 3) Invoice count
# #     invoice_count = _count_invoices(filters, params)

# #     # 4) Average invoice
# #     avg_invoice = flt(gross_sales) / flt(invoice_count) if invoice_count else 0

# #     # 5) Previous period
# #     prev_from, prev_to = _previous_period(from_date, to_date)
# #     prev_params = {
# #         "from_date": prev_from,
# #         "to_date": prev_to,
# #         "company": company,
# #     }

# #     prev_sales = _sum_sales(filters, prev_params, returns=False)

# #     # 6) % change
# #     pct_change = 0
# #     if flt(prev_sales) > 0:
# #         pct_change = ((flt(gross_sales) - flt(prev_sales)) / flt(prev_sales)) * 100

# #     # 7) Sales trend (this vs prev)
# #     this_trend = _trend_by_date(filters, params)
# #     prev_trend = _trend_by_date(filters, prev_params)

# #     # 8) Sales by territory
# #     sales_by_territory = _sales_by_territory(filters, params, limit=12)

# #     # 9) Sales by item group (always from items amount)
# #     # NOTE: This chart is item-based, so duplicates are expected/desired at item level (sii.amount),
# #     # but invoice-level filters must still apply.
# #     sales_by_item_group = frappe.db.sql(
# #         """
# #         SELECT IFNULL(it.item_group,'(Not Set)') AS item_group,
# #                IFNULL(SUM(sii.amount),0) AS amount
# #         FROM `tabSales Invoice` si
# #         INNER JOIN `tabSales Invoice Item` sii ON sii.parent=si.name
# #         INNER JOIN `tabItem` it ON it.name=sii.item_code
# #         LEFT JOIN `tabCustomer` cust ON cust.name=si.customer
# #         WHERE si.docstatus=1
# #           AND IFNULL(si.is_return,0)=0
# #           AND si.company=%(company)s
# #           AND si.posting_date BETWEEN %(from_date)s AND %(to_date)s
# #           {territory_cond}
# #           {salesman_cond}
# #           {customer_group_cond}
# #         GROUP BY it.item_group
# #         ORDER BY amount DESC
# #         LIMIT 12
# #         """.format(
# #             territory_cond=("AND cust.territory=%(territory)s" if filters.get("territory") else ""),
# #             salesman_cond=("AND si.owner=%(salesman_user)s" if filters.get("salesman_user") else ""),
# #             customer_group_cond=("AND cust.customer_group=%(customer_group)s" if filters.get("customer_group") else ""),
# #         ),
# #         {**params, **{k: v for k, v in filters.items() if k in ("territory", "salesman_user", "customer_group")}},
# #         as_dict=True,
# #     )

# #     # 10) Top customers (invoice-level) -> must be DISTINCT-safe when item_group filter is active
# #     if _need_item_join(filters):
# #         subq, p = _invoice_distinct_subquery(filters, params)
# #         top_customers = frappe.db.sql(
# #             """
# #             SELECT x.customer AS customer,
# #                    IFNULL(SUM(x.grand_total),0) AS amount
# #             FROM ({subq}) x
# #             WHERE x.is_return=0
# #             GROUP BY x.customer
# #             ORDER BY amount DESC
# #             LIMIT 10
# #             """.format(subq=subq),
# #             p,
# #             as_dict=True,
# #         )
# #     else:
# #         join_sql, where_sql, p = _build_joins_and_conditions(filters, params, for_item=False, for_customer=True)
# #         top_customers = frappe.db.sql(
# #             f"""
# #             SELECT si.customer AS customer,
# #                    IFNULL(SUM(si.grand_total),0) AS amount
# #             FROM `tabSales Invoice` si
# #             {join_sql}
# #             WHERE {where_sql}
# #               AND IFNULL(si.is_return,0)=0
# #             GROUP BY si.customer
# #             ORDER BY amount DESC
# #             LIMIT 10
# #             """,
# #             p,
# #             as_dict=True,
# #         )

# #     # 11) Top items (item-level) -> respects all filters including item_group if provided
# #     top_items = frappe.db.sql(
# #         """
# #         SELECT sii.item_code AS item,
# #                IFNULL(SUM(sii.qty),0) AS qty,
# #                IFNULL(SUM(sii.amount),0) AS amount
# #         FROM `tabSales Invoice` si
# #         INNER JOIN `tabSales Invoice Item` sii ON sii.parent = si.name
# #         INNER JOIN `tabItem` it ON it.name = sii.item_code
# #         LEFT JOIN `tabCustomer` cust ON cust.name = si.customer
# #         WHERE si.docstatus=1
# #           AND IFNULL(si.is_return,0)=0
# #           AND si.company=%(company)s
# #           AND si.posting_date BETWEEN %(from_date)s AND %(to_date)s
# #           {territory_cond}
# #           {salesman_cond}
# #           {customer_group_cond}
# #           {item_group_cond}
# #         GROUP BY sii.item_code
# #         ORDER BY amount DESC
# #         LIMIT 10
# #         """.format(
# #             territory_cond=("AND cust.territory=%(territory)s" if filters.get("territory") else ""),
# #             salesman_cond=("AND si.owner=%(salesman_user)s" if filters.get("salesman_user") else ""),
# #             customer_group_cond=("AND cust.customer_group=%(customer_group)s" if filters.get("customer_group") else ""),
# #             item_group_cond=("AND it.item_group=%(item_group)s" if filters.get("item_group") else ""),
# #         ),
# #         {**params, **{k: v for k, v in filters.items() if k in ("territory", "salesman_user", "customer_group", "item_group")}},
# #         as_dict=True,
# #     )

# #     # 12) Top salesman (invoice-level) -> DISTINCT-safe when item_group active
# #     if _need_item_join(filters):
# #         subq, p = _invoice_distinct_subquery(filters, params)
# #         top_salesman = frappe.db.sql(
# #             """
# #             SELECT x.owner AS salesman,
# #                    IFNULL(SUM(x.grand_total),0) AS amount
# #             FROM ({subq}) x
# #             WHERE x.is_return=0
# #             GROUP BY x.owner
# #             ORDER BY amount DESC
# #             LIMIT 1
# #             """.format(subq=subq),
# #             p,
# #             as_dict=True,
# #         )
# #     else:
# #         join_sql, where_sql, p = _build_joins_and_conditions(filters, params, for_item=False, for_customer=True)
# #         top_salesman = frappe.db.sql(
# #             f"""
# #             SELECT si.owner AS salesman,
# #                    IFNULL(SUM(si.grand_total),0) AS amount
# #             FROM `tabSales Invoice` si
# #             {join_sql}
# #             WHERE {where_sql}
# #               AND IFNULL(si.is_return,0)=0
# #             GROUP BY si.owner
# #             ORDER BY amount DESC
# #             LIMIT 1
# #             """,
# #             p,
# #             as_dict=True,
# #         )

# #     # 13) Top territory (invoice-level) -> DISTINCT-safe when item_group active
# #     if _need_item_join(filters):
# #         subq, p = _invoice_distinct_subquery(filters, params)
# #         top_territory = frappe.db.sql(
# #             """
# #             SELECT x.territory AS territory,
# #                    IFNULL(SUM(x.grand_total),0) AS amount
# #             FROM ({subq}) x
# #             WHERE x.is_return=0
# #             GROUP BY x.territory
# #             ORDER BY amount DESC
# #             LIMIT 1
# #             """.format(subq=subq),
# #             p,
# #             as_dict=True,
# #         )
# #     else:
# #         join_sql, where_sql, p = _build_joins_and_conditions(filters, params, for_item=False, for_customer=True)
# #         top_territory = frappe.db.sql(
# #             f"""
# #             SELECT IFNULL(cust.territory,'(Not Set)') AS territory,
# #                    IFNULL(SUM(si.grand_total),0) AS amount
# #             FROM `tabSales Invoice` si
# #             {join_sql}
# #             WHERE {where_sql}
# #               AND IFNULL(si.is_return,0)=0
# #             GROUP BY cust.territory
# #             ORDER BY amount DESC
# #             LIMIT 1
# #             """,
# #             p,
# #             as_dict=True,
# #         )

# #     # Resolve top salesman full name
# #     top_salesman_name = "-"
# #     top_salesman_amt = 0
# #     if top_salesman:
# #         user_id = top_salesman[0].get("salesman")
# #         top_salesman_amt = top_salesman[0].get("amount") or 0
# #         top_salesman_name = frappe.db.get_value("User", user_id, "full_name") or user_id

# #     top_territory_name = top_territory[0]["territory"] if top_territory else "-"

# #     return {
# #         "kpis": {
# #             "gross_sales": gross_sales,
# #             "returns": returns,
# #             "net_sales": flt(gross_sales) - flt(returns),
# #             "invoices": invoice_count,
# #             "avg_invoice": avg_invoice,
# #             "prev_sales": prev_sales,
# #             "pct_change": pct_change,
# #             "top_salesman": top_salesman_name,
# #             "top_salesman_amount": top_salesman_amt,
# #             "top_territory": top_territory_name,
# #         },
# #         "trend": {
# #             "this": this_trend,
# #             "previous": prev_trend,
# #             "prev_from": str(prev_from),
# #             "prev_to": str(prev_to),
# #         },
# #         "sales_by_territory": sales_by_territory,
# #         "sales_by_item_group": sales_by_item_group,
# #         "top_customers": top_customers,
# #         "top_items": top_items,
# #         "filters_applied": filters,
# #         "period": {"from_date": str(from_date), "to_date": str(to_date)},
# #     }


# # # -------------------------
# # # DRILLDOWNS
# # # -------------------------
# # def drilldown_customers(from_date, to_date, company, filters, limit=50):
# #     """
# #     Territory -> Customers drilldown
# #     Returns top customers within the clicked territory (and other active filters).
# #     DISTINCT-safe when item_group is active.
# #     """
# #     filters = filters or {}
# #     limit = int(limit or 50)

# #     params = {"from_date": from_date, "to_date": to_date, "company": company}

# #     if _need_item_join(filters):
# #         subq, p = _invoice_distinct_subquery(filters, params)
# #         return frappe.db.sql(
# #             f"""
# #             SELECT x.customer AS customer,
# #                    IFNULL(SUM(x.grand_total),0) AS amount
# #             FROM ({subq}) x
# #             WHERE x.is_return=0
# #             GROUP BY x.customer
# #             ORDER BY amount DESC
# #             LIMIT {limit}
# #             """,
# #             p,
# #             as_dict=True,
# #         )

# #     join_sql, where_sql, p = _build_joins_and_conditions(filters, params, for_item=False, for_customer=True)
# #     return frappe.db.sql(
# #         f"""
# #         SELECT si.customer AS customer,
# #                IFNULL(SUM(si.grand_total),0) AS amount
# #         FROM `tabSales Invoice` si
# #         {join_sql}
# #         WHERE {where_sql}
# #           AND IFNULL(si.is_return,0)=0
# #         GROUP BY si.customer
# #         ORDER BY amount DESC
# #         LIMIT {limit}
# #         """,
# #         p,
# #         as_dict=True,
# #     )


# # def drilldown_salesmen(from_date, to_date, company, filters, limit=50):
# #     """
# #     Territory -> Salesmen drilldown
# #     Uses invoice owner (ERPNext User) and returns only 'Sales User' role people.
# #     DISTINCT-safe when item_group is active.
# #     """
# #     filters = filters or {}
# #     limit = int(limit or 50)

# #     params = {
# #         "from_date": from_date,
# #         "to_date": to_date,
# #         "company": company,
# #         "sales_role": "Sales User",
# #     }

# #     # We need customer join for territory/customer_group filters
# #     for_customer = True
# #     for_item = _need_item_join(filters)

# #     join_sql, where_sql, p = _build_joins_and_conditions(filters, params, for_item=for_item, for_customer=for_customer)

# #     # enforce Sales User role
# #     join_roles = "INNER JOIN `tabHas Role` hr ON hr.parent = si.owner"
# #     role_cond = "hr.role = %(sales_role)s"

# #     if for_item:
# #         # use DISTINCT invoices to avoid duplication when item join exists
# #         subq = f"""
# #             SELECT DISTINCT
# #                 si.name,
# #                 si.owner AS salesman_user,
# #                 si.grand_total,
# #                 IFNULL(si.is_return,0) AS is_return
# #             FROM `tabSales Invoice` si
# #             {join_sql}
# #             {join_roles}
# #             WHERE {where_sql}
# #               AND {role_cond}
# #         """
# #         return frappe.db.sql(
# #             f"""
# #             SELECT x.salesman_user,
# #                    IFNULL(u.full_name, x.salesman_user) AS salesman_name,
# #                    IFNULL(SUM(x.grand_total),0) AS amount
# #             FROM ({subq}) x
# #             LEFT JOIN `tabUser` u ON u.name = x.salesman_user
# #             WHERE x.is_return=0
# #             GROUP BY x.salesman_user
# #             ORDER BY amount DESC
# #             LIMIT {limit}
# #             """,
# #             p,
# #             as_dict=True,
# #         )

# #     # no item join -> direct sum
# #     return frappe.db.sql(
# #         f"""
# #         SELECT si.owner AS salesman_user,
# #                IFNULL(u.full_name, si.owner) AS salesman_name,
# #                IFNULL(SUM(si.grand_total),0) AS amount
# #         FROM `tabSales Invoice` si
# #         {join_sql}
# #         {join_roles}
# #         LEFT JOIN `tabUser` u ON u.name = si.owner
# #         WHERE {where_sql}
# #           AND {role_cond}
# #           AND IFNULL(si.is_return,0)=0
# #         GROUP BY si.owner
# #         ORDER BY amount DESC
# #         LIMIT {limit}
# #         """,
# #         p,
# #         as_dict=True,
# #     )





# # """
# # Selling module - Advanced sales analytics with filters (User-based salesman)
# # Path: apps/ajial_exec_report/ajial_exec_report/api/selling.py
# # """

# # import frappe
# # from frappe.utils import add_days, date_diff, flt


# # # -------------------------
# # # INTERNAL HELPERS
# # # -------------------------
# # def _previous_period(from_date, to_date):
# #     """Calculate previous period dates"""
# #     days = max(date_diff(to_date, from_date) + 1, 1)
# #     prev_to = add_days(from_date, -1)
# #     prev_from = add_days(prev_to, -(days - 1))
# #     return prev_from, prev_to


# # def _build_selling_query(filters, params, *, include_item=False):
# #     """
# #     Build SQL parts for Selling filters.
# #     IMPORTANT:
# #     - When item_group filter is applied, we join Sales Invoice Item + Item.
# #     - But for SUM(si.grand_total) we must avoid duplicates (because joining items duplicates invoice rows).
# #       Therefore, we use a subquery strategy for invoice totals when item join is enabled.
# #     """
# #     where = [
# #         "si.docstatus = 1",
# #         "si.company = %(company)s",
# #         "si.posting_date BETWEEN %(from_date)s AND %(to_date)s",
# #     ]

# #     joins = []
# #     p = params.copy()

# #     need_customer = bool(filters.get("territory") or filters.get("customer_group"))
# #     need_item = bool(filters.get("item_group")) or include_item

# #     if need_customer:
# #         joins.append("LEFT JOIN `tabCustomer` cust ON cust.name = si.customer")

# #     if need_item:
# #         joins.append("INNER JOIN `tabSales Invoice Item` sii ON sii.parent = si.name")
# #         joins.append("INNER JOIN `tabItem` it ON it.name = sii.item_code")

# #     # Territory filter
# #     if filters.get("territory"):
# #         where.append("cust.territory = %(territory)s")
# #         p["territory"] = filters["territory"]

# #     # Customer group filter
# #     if filters.get("customer_group"):
# #         where.append("cust.customer_group = %(customer_group)s")
# #         p["customer_group"] = filters["customer_group"]

# #     # Salesman filter (User with role Sales User) -> invoice owner
# #     if filters.get("salesman_user"):
# #         where.append("si.owner = %(salesman_user)s")
# #         p["salesman_user"] = filters["salesman_user"]

# #     # Item group filter
# #     if filters.get("item_group"):
# #         where.append("it.item_group = %(item_group)s")
# #         p["item_group"] = filters["item_group"]

# #     join_sql = "\n".join(dict.fromkeys(joins))  # de-duplicate joins (preserve order)
# #     where_sql = " AND ".join(where)

# #     return join_sql, where_sql, p, need_item


# # def _sum_invoice_grand_total(join_sql, where_sql, params, *, returns=False, need_item=False):
# #     """
# #     SUM on invoice grand_total.
# #     If item joins exist -> avoid duplicate invoice rows using subquery (distinct invoice).
# #     """
# #     # returns logic
# #     if returns:
# #         returns_cond = "(IFNULL(si.is_return,0)=1 OR IFNULL(si.grand_total,0) < 0)"
# #         # remove is_return=0 if exists, then add returns
# #         where_sql = where_sql.replace("IFNULL(si.is_return,0)=0", "1=1")
# #         where_sql = f"{where_sql} AND {returns_cond}"
# #     else:
# #         where_sql = f"{where_sql} AND IFNULL(si.is_return,0)=0"

# #     if need_item:
# #         # distinct invoices to prevent duplication
# #         row = frappe.db.sql(
# #             f"""
# #             SELECT IFNULL(SUM(x.grand_total),0)
# #             FROM (
# #                 SELECT DISTINCT si.name, si.grand_total
# #                 FROM `tabSales Invoice` si
# #                 {join_sql}
# #                 WHERE {where_sql}
# #             ) x
# #             """,
# #             params,
# #         )
# #         return row[0][0] or 0

# #     row = frappe.db.sql(
# #         f"""
# #         SELECT IFNULL(SUM(si.grand_total),0)
# #         FROM `tabSales Invoice` si
# #         {join_sql}
# #         WHERE {where_sql}
# #         """,
# #         params,
# #     )
# #     return row[0][0] or 0


# # def _count_invoices(join_sql, where_sql, params, *, need_item=False):
# #     if need_item:
# #         row = frappe.db.sql(
# #             f"""
# #             SELECT IFNULL(COUNT(*),0)
# #             FROM (
# #                 SELECT DISTINCT si.name
# #                 FROM `tabSales Invoice` si
# #                 {join_sql}
# #                 WHERE {where_sql} AND IFNULL(si.is_return,0)=0
# #             ) x
# #             """,
# #             params,
# #         )
# #         return row[0][0] or 0

# #     row = frappe.db.sql(
# #         f"""
# #         SELECT IFNULL(COUNT(DISTINCT si.name),0)
# #         FROM `tabSales Invoice` si
# #         {join_sql}
# #         WHERE {where_sql} AND IFNULL(si.is_return,0)=0
# #         """,
# #         params,
# #     )
# #     return row[0][0] or 0


# # # -------------------------
# # # MAIN SELLING FUNCTION
# # # -------------------------
# # def get_selling_data(from_date, to_date, company, filters):
# #     """
# #     Get all selling analytics data (advanced)

# #     filters keys:
# #       - territory
# #       - customer_group
# #       - item_group
# #       - salesman_user  (User ID with role Sales User)
# #     """
# #     filters = filters or {}

# #     params = {
# #         "from_date": from_date,
# #         "to_date": to_date,
# #         "company": company,
# #     }

# #     join_sql, where_sql, p, need_item = _build_selling_query(filters, params)

# #     # 1) Gross Sales (non-return)
# #     gross_sales = _sum_invoice_grand_total(join_sql, where_sql, p, returns=False, need_item=need_item)

# #     # 2) Returns
# #     returns = _sum_invoice_grand_total(join_sql, where_sql, p, returns=True, need_item=need_item)

# #     # 3) Invoice count
# #     invoice_count = _count_invoices(join_sql, where_sql, p, need_item=need_item)

# #     # 4) Average invoice
# #     avg_invoice = flt(gross_sales) / flt(invoice_count) if invoice_count else 0

# #     # 5) Previous period
# #     prev_from, prev_to = _previous_period(from_date, to_date)
# #     prev_params = p.copy()
# #     prev_params.update({"from_date": prev_from, "to_date": prev_to})

# #     prev_join_sql, prev_where_sql, prev_p, prev_need_item = _build_selling_query(
# #         filters, {**params, "from_date": prev_from, "to_date": prev_to}
# #     )

# #     prev_sales = _sum_invoice_grand_total(prev_join_sql, prev_where_sql, prev_p, returns=False, need_item=prev_need_item)

# #     # 6) % change
# #     pct_change = 0
# #     if flt(prev_sales) > 0:
# #         pct_change = ((flt(gross_sales) - flt(prev_sales)) / flt(prev_sales)) * 100

# #     # 7) Sales trend (this vs prev)
# #     this_trend = frappe.db.sql(
# #         f"""
# #         SELECT si.posting_date AS date,
# #                IFNULL(SUM(si.grand_total),0) AS amount
# #         FROM `tabSales Invoice` si
# #         {join_sql}
# #         WHERE {where_sql}
# #           AND IFNULL(si.is_return,0)=0
# #         GROUP BY si.posting_date
# #         ORDER BY si.posting_date
# #         """,
# #         p,
# #         as_dict=True,
# #     )

# #     prev_trend = frappe.db.sql(
# #         f"""
# #         SELECT si.posting_date AS date,
# #                IFNULL(SUM(si.grand_total),0) AS amount
# #         FROM `tabSales Invoice` si
# #         {prev_join_sql}
# #         WHERE {prev_where_sql}
# #           AND IFNULL(si.is_return,0)=0
# #         GROUP BY si.posting_date
# #         ORDER BY si.posting_date
# #         """,
# #         prev_p,
# #         as_dict=True,
# #     )

# #     # 8) Sales by territory
# #     sales_by_territory = frappe.db.sql(
# #         """
# #         SELECT IFNULL(cust.territory,'(Not Set)') AS territory,
# #                IFNULL(SUM(si.grand_total),0) AS amount
# #         FROM `tabSales Invoice` si
# #         LEFT JOIN `tabCustomer` cust ON cust.name = si.customer
# #         WHERE si.docstatus=1
# #           AND IFNULL(si.is_return,0)=0
# #           AND si.company=%(company)s
# #           AND si.posting_date BETWEEN %(from_date)s AND %(to_date)s
# #           {salesman_cond}
# #           {customer_group_cond}
# #         GROUP BY cust.territory
# #         ORDER BY amount DESC
# #         LIMIT 12
# #         """.format(
# #             salesman_cond=("AND si.owner=%(salesman_user)s" if filters.get("salesman_user") else ""),
# #             customer_group_cond=("AND cust.customer_group=%(customer_group)s" if filters.get("customer_group") else ""),
# #         ),
# #         p,
# #         as_dict=True,
# #     )

# #     # 9) Sales by item group
# #     sales_by_item_group = frappe.db.sql(
# #         """
# #         SELECT IFNULL(it.item_group,'(Not Set)') AS item_group,
# #                IFNULL(SUM(sii.amount),0) AS amount
# #         FROM `tabSales Invoice` si
# #         INNER JOIN `tabSales Invoice Item` sii ON sii.parent=si.name
# #         INNER JOIN `tabItem` it ON it.name=sii.item_code
# #         LEFT JOIN `tabCustomer` cust ON cust.name=si.customer
# #         WHERE si.docstatus=1
# #           AND IFNULL(si.is_return,0)=0
# #           AND si.company=%(company)s
# #           AND si.posting_date BETWEEN %(from_date)s AND %(to_date)s
# #           {territory_cond}
# #           {salesman_cond}
# #           {customer_group_cond}
# #         GROUP BY it.item_group
# #         ORDER BY amount DESC
# #         LIMIT 12
# #         """.format(
# #             territory_cond=("AND cust.territory=%(territory)s" if filters.get("territory") else ""),
# #             salesman_cond=("AND si.owner=%(salesman_user)s" if filters.get("salesman_user") else ""),
# #             customer_group_cond=("AND cust.customer_group=%(customer_group)s" if filters.get("customer_group") else ""),
# #         ),
# #         p,
# #         as_dict=True,
# #     )

# #     # 10) Top customers
# #     top_customers = frappe.db.sql(
# #         """
# #         SELECT si.customer AS customer,
# #                IFNULL(SUM(si.grand_total),0) AS amount
# #         FROM `tabSales Invoice` si
# #         LEFT JOIN `tabCustomer` cust ON cust.name = si.customer
# #         WHERE si.docstatus=1
# #           AND IFNULL(si.is_return,0)=0
# #           AND si.company=%(company)s
# #           AND si.posting_date BETWEEN %(from_date)s AND %(to_date)s
# #           {territory_cond}
# #           {salesman_cond}
# #           {customer_group_cond}
# #         GROUP BY si.customer
# #         ORDER BY amount DESC
# #         LIMIT 10
# #         """.format(
# #             territory_cond=("AND cust.territory=%(territory)s" if filters.get("territory") else ""),
# #             salesman_cond=("AND si.owner=%(salesman_user)s" if filters.get("salesman_user") else ""),
# #             customer_group_cond=("AND cust.customer_group=%(customer_group)s" if filters.get("customer_group") else ""),
# #         ),
# #         p,
# #         as_dict=True,
# #     )

# #     # 11) Top items
# #     top_items = frappe.db.sql(
# #         """
# #         SELECT sii.item_code AS item,
# #                IFNULL(SUM(sii.qty),0) AS qty,
# #                IFNULL(SUM(sii.amount),0) AS amount
# #         FROM `tabSales Invoice` si
# #         INNER JOIN `tabSales Invoice Item` sii ON sii.parent = si.name
# #         INNER JOIN `tabItem` it ON it.name = sii.item_code
# #         LEFT JOIN `tabCustomer` cust ON cust.name = si.customer
# #         WHERE si.docstatus=1
# #           AND IFNULL(si.is_return,0)=0
# #           AND si.company=%(company)s
# #           AND si.posting_date BETWEEN %(from_date)s AND %(to_date)s
# #           {territory_cond}
# #           {salesman_cond}
# #           {customer_group_cond}
# #           {item_group_cond}
# #         GROUP BY sii.item_code
# #         ORDER BY amount DESC
# #         LIMIT 10
# #         """.format(
# #             territory_cond=("AND cust.territory=%(territory)s" if filters.get("territory") else ""),
# #             salesman_cond=("AND si.owner=%(salesman_user)s" if filters.get("salesman_user") else ""),
# #             customer_group_cond=("AND cust.customer_group=%(customer_group)s" if filters.get("customer_group") else ""),
# #             item_group_cond=("AND it.item_group=%(item_group)s" if filters.get("item_group") else ""),
# #         ),
# #         p,
# #         as_dict=True,
# #     )

# #     # 12) Top salesman (based on invoice owner)
# #     top_salesman = frappe.db.sql(
# #         """
# #         SELECT si.owner AS salesman,
# #                IFNULL(SUM(si.grand_total),0) AS amount
# #         FROM `tabSales Invoice` si
# #         LEFT JOIN `tabCustomer` cust ON cust.name = si.customer
# #         WHERE si.docstatus=1
# #           AND IFNULL(si.is_return,0)=0
# #           AND si.company=%(company)s
# #           AND si.posting_date BETWEEN %(from_date)s AND %(to_date)s
# #           {territory_cond}
# #           {customer_group_cond}
# #         GROUP BY si.owner
# #         ORDER BY amount DESC
# #         LIMIT 1
# #         """.format(
# #             territory_cond=("AND cust.territory=%(territory)s" if filters.get("territory") else ""),
# #             customer_group_cond=("AND cust.customer_group=%(customer_group)s" if filters.get("customer_group") else ""),
# #         ),
# #         p,
# #         as_dict=True,
# #     )

# #     # 13) Top territory
# #     top_territory = frappe.db.sql(
# #         """
# #         SELECT IFNULL(cust.territory,'(Not Set)') AS territory,
# #                IFNULL(SUM(si.grand_total),0) AS amount
# #         FROM `tabSales Invoice` si
# #         LEFT JOIN `tabCustomer` cust ON cust.name = si.customer
# #         WHERE si.docstatus=1
# #           AND IFNULL(si.is_return,0)=0
# #           AND si.company=%(company)s
# #           AND si.posting_date BETWEEN %(from_date)s AND %(to_date)s
# #           {salesman_cond}
# #           {customer_group_cond}
# #         GROUP BY cust.territory
# #         ORDER BY amount DESC
# #         LIMIT 1
# #         """.format(
# #             salesman_cond=("AND si.owner=%(salesman_user)s" if filters.get("salesman_user") else ""),
# #             customer_group_cond=("AND cust.customer_group=%(customer_group)s" if filters.get("customer_group") else ""),
# #         ),
# #         p,
# #         as_dict=True,
# #     )

# #     # Resolve top salesman full name
# #     top_salesman_name = "-"
# #     top_salesman_amt = 0
# #     if top_salesman:
# #         user_id = top_salesman[0]["salesman"]
# #         top_salesman_amt = top_salesman[0]["amount"]
# #         top_salesman_name = frappe.db.get_value("User", user_id, "full_name") or user_id

# #     top_territory_name = top_territory[0]["territory"] if top_territory else "-"

# #     return {
# #         "kpis": {
# #             "gross_sales": gross_sales,
# #             "returns": returns,
# #             "net_sales": flt(gross_sales) - flt(returns),
# #             "invoices": invoice_count,
# #             "avg_invoice": avg_invoice,
# #             "prev_sales": prev_sales,
# #             "pct_change": pct_change,
# #             "top_salesman": top_salesman_name,
# #             "top_salesman_amount": top_salesman_amt,
# #             "top_territory": top_territory_name,
# #         },
# #         "trend": {
# #             "this": this_trend,
# #             "previous": prev_trend,
# #             "prev_from": str(prev_from),
# #             "prev_to": str(prev_to),
# #         },
# #         "sales_by_territory": sales_by_territory,
# #         "sales_by_item_group": sales_by_item_group,
# #         "top_customers": top_customers,
# #         "top_items": top_items,
# #         "filters_applied": filters,
# #         "period": {"from_date": str(from_date), "to_date": str(to_date)},
# #     }
# # def drilldown_customers(from_date, to_date, company, filters, limit=50):
# #     """
# #     Territory -> Customers drilldown
# #     Returns top customers within the clicked territory (and other active filters)
# #     """
# #     filters = filters or {}
# #     limit = int(limit or 50)

# #     params = {
# #         "from_date": from_date,
# #         "to_date": to_date,
# #         "company": company,
# #     }

# #     # Base conditions (same business logic)
# #     cond = [
# #         "si.docstatus=1",
# #         "IFNULL(si.is_return,0)=0",
# #         "si.company=%(company)s",
# #         "si.posting_date BETWEEN %(from_date)s AND %(to_date)s",
# #     ]

# #     # joins
# #     joins = ["LEFT JOIN `tabCustomer` cust ON cust.name = si.customer"]

# #     if filters.get("territory"):
# #         cond.append("cust.territory=%(territory)s")
# #         params["territory"] = filters["territory"]

# #     if filters.get("customer_group"):
# #         cond.append("cust.customer_group=%(customer_group)s")
# #         params["customer_group"] = filters["customer_group"]

# #     if filters.get("salesman_user"):
# #         cond.append("si.owner=%(salesman_user)s")
# #         params["salesman_user"] = filters["salesman_user"]

# #     # item group filter (requires join)
# #     if filters.get("item_group"):
# #         joins += [
# #             "INNER JOIN `tabSales Invoice Item` sii ON sii.parent = si.name",
# #             "INNER JOIN `tabItem` it ON it.name = sii.item_code",
# #         ]
# #         cond.append("it.item_group=%(item_group)s")
# #         params["item_group"] = filters["item_group"]

# #         # avoid duplicates: group by customer with DISTINCT invoice totals not needed here
# #         # because we're summing grand_total with item join -> duplicates risk
# #         # fix by distinct invoice in subquery
# #         rows = frappe.db.sql(
# #             f"""
# #             SELECT x.customer,
# #                    SUM(x.grand_total) AS amount
# #             FROM (
# #                 SELECT DISTINCT si.name, si.customer, si.grand_total
# #                 FROM `tabSales Invoice` si
# #                 {' '.join(joins)}
# #                 WHERE {' AND '.join(cond)}
# #             ) x
# #             GROUP BY x.customer
# #             ORDER BY amount DESC
# #             LIMIT {limit}
# #             """,
# #             params,
# #             as_dict=True,
# #         )
# #         return rows

# #     rows = frappe.db.sql(
# #         f"""
# #         SELECT si.customer as customer,
# #                IFNULL(SUM(si.grand_total),0) AS amount
# #         FROM `tabSales Invoice` si
# #         {' '.join(joins)}
# #         WHERE {' AND '.join(cond)}
# #         GROUP BY si.customer
# #         ORDER BY amount DESC
# #         LIMIT {limit}
# #         """,
# #         params,
# #         as_dict=True,
# #     )
# #     return rows


# # def drilldown_salesmen(from_date, to_date, company, filters, limit=50):
# #     """
# #     Territory -> Salesmen drilldown
# #     Uses invoice owner (ERPNext User) and returns only Sales User role people
# #     """
# #     filters = filters or {}
# #     limit = int(limit or 50)

# #     params = {
# #         "from_date": from_date,
# #         "to_date": to_date,
# #         "company": company,
# #         "sales_role": "Sales User",
# #     }

# #     cond = [
# #         "si.docstatus=1",
# #         "IFNULL(si.is_return,0)=0",
# #         "si.company=%(company)s",
# #         "si.posting_date BETWEEN %(from_date)s AND %(to_date)s",
# #     ]

# #     joins = [
# #         "LEFT JOIN `tabCustomer` cust ON cust.name = si.customer",
# #         "INNER JOIN `tabHas Role` hr ON hr.parent = si.owner",
# #     ]

# #     cond.append("hr.role=%(sales_role)s")

# #     if filters.get("territory"):
# #         cond.append("cust.territory=%(territory)s")
# #         params["territory"] = filters["territory"]

# #     if filters.get("customer_group"):
# #         cond.append("cust.customer_group=%(customer_group)s")
# #         params["customer_group"] = filters["customer_group"]

# #     # if user selected a salesman, keep it
# #     if filters.get("salesman_user"):
# #         cond.append("si.owner=%(salesman_user)s")
# #         params["salesman_user"] = filters["salesman_user"]

# #     if filters.get("item_group"):
# #         joins += [
# #             "INNER JOIN `tabSales Invoice Item` sii ON sii.parent = si.name",
# #             "INNER JOIN `tabItem` it ON it.name = sii.item_code",
# #         ]
# #         cond.append("it.item_group=%(item_group)s")
# #         params["item_group"] = filters["item_group"]

# #         rows = frappe.db.sql(
# #             f"""
# #             SELECT x.salesman_user,
# #                    IFNULL(u.full_name, x.salesman_user) AS salesman_name,
# #                    SUM(x.grand_total) AS amount
# #             FROM (
# #                 SELECT DISTINCT si.name, si.owner AS salesman_user, si.grand_total
# #                 FROM `tabSales Invoice` si
# #                 {' '.join(joins)}
# #                 WHERE {' AND '.join(cond)}
# #             ) x
# #             LEFT JOIN `tabUser` u ON u.name = x.salesman_user
# #             GROUP BY x.salesman_user
# #             ORDER BY amount DESC
# #             LIMIT {limit}
# #             """,
# #             params,
# #             as_dict=True,
# #         )
# #         return rows

# #     rows = frappe.db.sql(
# #         f"""
# #         SELECT si.owner AS salesman_user,
# #                IFNULL(u.full_name, si.owner) AS salesman_name,
# #                IFNULL(SUM(si.grand_total),0) AS amount
# #         FROM `tabSales Invoice` si
# #         {' '.join(joins)}
# #         LEFT JOIN `tabUser` u ON u.name = si.owner
# #         WHERE {' AND '.join(cond)}
# #         GROUP BY si.owner
# #         ORDER BY amount DESC
# #         LIMIT {limit}
# #         """,
# #         params,
# #         as_dict=True,
# #     )
# #     return rows
