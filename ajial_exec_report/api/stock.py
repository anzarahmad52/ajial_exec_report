"""
Stock module - Inventory health and warehouse analytics
"""
import frappe
from frappe.utils import flt, today, add_days

def _stock_filter_sql(filters, params):
    """Build SQL conditions for stock filters"""
    where_conditions = ["w.company = %(company)s", "w.disabled = 0"]
    params = params.copy()
    
    # Filter by warehouse if specified
    if filters.get("warehouse"):
        where_conditions.append("b.warehouse = %(warehouse)s")
        params["warehouse"] = filters["warehouse"]
    
    # Filter by item group if specified
    if filters.get("item_group"):
        where_conditions.append("it.item_group = %(item_group)s")
        params["item_group"] = filters["item_group"]
        return where_conditions, "INNER JOIN `tabItem` it ON it.name = b.item_code", params
    
    return where_conditions, "", params

def get_stock_data(company, filters):
    """Get all stock/inventory analytics data"""
    
    params = {
        "company": company,
        "today": today()
    }
    
    where_conditions, join_clauses, filter_params = _stock_filter_sql(filters, params)
    where_sql = " AND ".join(where_conditions)
    
    # 1. STOCK VALUE (from Bin)
    stock_value_query = f"""
        SELECT IFNULL(SUM(IFNULL(b.stock_value,0)),0)
        FROM `tabBin` b
        INNER JOIN `tabWarehouse` w ON w.name = b.warehouse
        {join_clauses}
        WHERE {where_sql}
    """
    stock_value = frappe.db.sql(stock_value_query, filter_params)[0][0] or 0
    
    # 2. TOTAL QUANTITY
    total_qty_query = f"""
        SELECT IFNULL(SUM(IFNULL(b.actual_qty,0)),0)
        FROM `tabBin` b
        INNER JOIN `tabWarehouse` w ON w.name = b.warehouse
        {join_clauses}
        WHERE {where_sql}
    """
    total_qty = frappe.db.sql(total_qty_query, filter_params)[0][0] or 0
    
    # 3. OUT OF STOCK ITEMS
    out_of_stock_query = f"""
        SELECT IFNULL(COUNT(DISTINCT b.item_code),0)
        FROM `tabBin` b
        INNER JOIN `tabWarehouse` w ON w.name = b.warehouse
        {join_clauses}
        WHERE {where_sql} 
          AND IFNULL(b.actual_qty,0) <= 0
    """
    out_of_stock = frappe.db.sql(out_of_stock_query, filter_params)[0][0] or 0
    
    # 4. NEGATIVE STOCK ITEMS
    negative_stock_query = f"""
        SELECT IFNULL(COUNT(DISTINCT b.item_code),0)
        FROM `tabBin` b
        INNER JOIN `tabWarehouse` w ON w.name = b.warehouse
        {join_clauses}
        WHERE {where_sql} 
          AND IFNULL(b.actual_qty,0) < 0
    """
    negative_stock = frappe.db.sql(negative_stock_query, filter_params)[0][0] or 0
    
    # 5. LOW STOCK ITEMS (using Item Reorder)
    low_stock = 0
    try:
        low_stock_query = f"""
            SELECT IFNULL(COUNT(DISTINCT b.item_code),0)
            FROM `tabBin` b
            INNER JOIN `tabWarehouse` w ON w.name = b.warehouse
            INNER JOIN `tabItem Reorder` r ON r.parent = b.item_code AND r.warehouse = b.warehouse
            {join_clauses if 'it' not in join_clauses else ""}
            WHERE {where_sql}
              AND IFNULL(r.warehouse_reorder_level,0) > 0
              AND IFNULL(b.actual_qty,0) <= IFNULL(r.warehouse_reorder_level,0)
        """
        if "it" in join_clauses:
            # Remove item join since we're already joining in the filter
            low_stock_query = low_stock_query.replace("INNER JOIN `tabItem` it ON it.name = b.item_code", "")
        
        low_stock = frappe.db.sql(low_stock_query, filter_params)[0][0] or 0
    except Exception:
        # If Item Reorder table doesn't exist or has issues
        low_stock = 0
    
    # 6. ITEMS NOT MOVED (90 days)
    ninety_days_ago = add_days(today(), -90)
    not_moved_query = f"""
        SELECT IFNULL(COUNT(DISTINCT item_code),0) 
        FROM (
            SELECT sle.item_code, MAX(sle.posting_date) AS last_date
            FROM `tabStock Ledger Entry` sle
            INNER JOIN `tabWarehouse` w ON w.name = sle.warehouse
            {join_clauses.replace('b.item_code', 'sle.item_code').replace('b.warehouse', 'sle.warehouse') if join_clauses else ""}
            WHERE sle.docstatus = 1 
              AND {where_sql.replace('b.', 'sle.').replace('w.company', 'w.company')}
            GROUP BY sle.item_code
            HAVING last_date < %(ninety_days_ago)s
        ) x
    """
    not_moved_params = {**filter_params, "ninety_days_ago": ninety_days_ago}
    not_moved = frappe.db.sql(not_moved_query, not_moved_params)[0][0] or 0
    
    # 7. TOP ITEMS BY STOCK VALUE
    top_items_value_query = f"""
        SELECT b.item_code,
               IFNULL(SUM(IFNULL(b.stock_value,0)),0) AS stock_value,
               IFNULL(SUM(IFNULL(b.actual_qty,0)),0) AS actual_qty
        FROM `tabBin` b
        INNER JOIN `tabWarehouse` w ON w.name = b.warehouse
        {join_clauses}
        WHERE {where_sql}
        GROUP BY b.item_code
        ORDER BY stock_value DESC
        LIMIT 10
    """
    top_items_value = frappe.db.sql(top_items_value_query, filter_params, as_dict=True)
    
    # 8. FAST MOVING ITEMS (Last 30 days)
    thirty_days_ago = add_days(today(), -30)
    fast_moving_query = f"""
        SELECT sle.item_code,
               IFNULL(SUM(ABS(sle.actual_qty)),0) AS qty
        FROM `tabStock Ledger Entry` sle
        INNER JOIN `tabWarehouse` w ON w.name = sle.warehouse
        {join_clauses.replace('b.item_code', 'sle.item_code').replace('b.warehouse', 'sle.warehouse') if join_clauses else ""}
        WHERE sle.docstatus = 1
          AND {where_sql.replace('b.', 'sle.').replace('w.company', 'w.company')}
          AND sle.posting_date >= %(thirty_days_ago)s
          AND sle.actual_qty < 0  # Outgoing stock
        GROUP BY sle.item_code
        ORDER BY qty DESC
        LIMIT 10
    """
    fast_moving_params = {**filter_params, "thirty_days_ago": thirty_days_ago}
    fast_moving = frappe.db.sql(fast_moving_query, fast_moving_params, as_dict=True)
    
    # 9. STOCK BY WAREHOUSE (if no warehouse filter)
    stock_by_warehouse = []
    if not filters.get("warehouse"):
        stock_by_warehouse_query = f"""
            SELECT w.name AS warehouse,
                   w.warehouse_name,
                   IFNULL(SUM(IFNULL(b.stock_value,0)),0) AS stock_value,
                   IFNULL(SUM(IFNULL(b.actual_qty,0)),0) AS actual_qty
            FROM `tabBin` b
            INNER JOIN `tabWarehouse` w ON w.name = b.warehouse
            {join_clauses}
            WHERE w.company = %(company)s AND w.disabled = 0
            GROUP BY w.name, w.warehouse_name
            ORDER BY stock_value DESC
            LIMIT 10
        """
        stock_by_warehouse = frappe.db.sql(stock_by_warehouse_query, {"company": company}, as_dict=True)
    
    # 10. STOCK BY ITEM GROUP
    stock_by_item_group = []
    if not filters.get("item_group"):
        stock_by_item_group_query = """
            SELECT it.item_group,
                   IFNULL(SUM(IFNULL(b.stock_value,0)),0) AS stock_value,
                   IFNULL(SUM(IFNULL(b.actual_qty,0)),0) AS actual_qty
            FROM `tabBin` b
            INNER JOIN `tabWarehouse` w ON w.name = b.warehouse
            INNER JOIN `tabItem` it ON it.name = b.item_code
            WHERE w.company = %(company)s AND w.disabled = 0
            GROUP BY it.item_group
            ORDER BY stock_value DESC
            LIMIT 10
        """
        stock_by_item_group = frappe.db.sql(stock_by_item_group_query, {"company": company}, as_dict=True)
    
    # 11. AVERAGE STOCK VALUE PER ITEM
    item_count_query = f"""
        SELECT IFNULL(COUNT(DISTINCT b.item_code),0)
        FROM `tabBin` b
        INNER JOIN `tabWarehouse` w ON w.name = b.warehouse
        {join_clauses}
        WHERE {where_sql}
    """
    item_count = frappe.db.sql(item_count_query, filter_params)[0][0] or 0
    
    avg_stock_per_item = 0
    if item_count:
        avg_stock_per_item = flt(stock_value) / flt(item_count)
    
    return {
        "kpis": {
            "stock_value": stock_value,
            "total_qty": total_qty,
            "low_stock": low_stock,
            "out_of_stock": out_of_stock,
            "not_moved": not_moved,
            "negative_stock": negative_stock,
            "item_count": item_count,
            "avg_stock_per_item": avg_stock_per_item,
        },
        "top_items_value": top_items_value,
        "fast_moving": fast_moving,
        "stock_by_warehouse": stock_by_warehouse,
        "stock_by_item_group": stock_by_item_group,
        "filters_applied": filters,
        "company": company,
    }