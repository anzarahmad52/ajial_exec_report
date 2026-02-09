"""
HR module - Employee analytics, attendance, and payroll
"""
import frappe
from frappe.utils import flt, today, getdate, add_days
from datetime import datetime

def _hr_filter_sql(filters, params):
    """Build SQL conditions for HR filters"""
    where_conditions = ["e.status = 'Active'"]
    
    if filters.get("department"):
        where_conditions.append("e.department = %(department)s")
        params["department"] = filters["department"]
    
    if filters.get("designation"):
        where_conditions.append("e.designation = %(designation)s")
        params["designation"] = filters["designation"]
    
    if filters.get("branch"):
        where_conditions.append("e.branch = %(branch)s")
        params["branch"] = filters["branch"]
    
    return where_conditions, params

def get_hr_data(from_date, to_date, company, filters):
    """Get all HR analytics data"""
    
    params = {
        "company": company,
        "from_date": from_date,
        "to_date": to_date,
        "today": today()
    }
    
    where_conditions, filter_params = _hr_filter_sql(filters, params)
    where_sql = " AND ".join(where_conditions) if where_conditions else "1=1"
    
    # 1. TOTAL EMPLOYEES
    total_employees = frappe.db.sql(f"""
        SELECT COUNT(*) as count,
               COUNT(CASE WHEN e.gender = 'Male' THEN 1 END) as male_count,
               COUNT(CASE WHEN e.gender = 'Female' THEN 1 END) as female_count
        FROM `tabEmployee` e
        WHERE e.company = %(company)s
          AND {where_sql}
    """, filter_params, as_dict=True)[0]
    
    # 2. EMPLOYEE TURNOVER (Resignations/terminations in period)
    turnover = frappe.db.sql("""
        SELECT 
            COUNT(*) as count,
            SUM(CASE WHEN e.relieving_date IS NOT NULL THEN 1 ELSE 0 END) as resigned_count
        FROM `tabEmployee` e
        WHERE e.company = %s
          AND e.date_of_joining BETWEEN %s AND %s
          AND e.status != 'Active'
    """, (company, from_date, to_date), as_dict=True)[0]
    
    # 3. ATTENDANCE SUMMARY (for the period)
    attendance_summary = frappe.db.sql("""
        SELECT 
            COUNT(*) as total_days,
            SUM(CASE WHEN a.status = 'Present' THEN 1 ELSE 0 END) as present_days,
            SUM(CASE WHEN a.status = 'Absent' THEN 1 ELSE 0 END) as absent_days,
            SUM(CASE WHEN a.status = 'Half Day' THEN 1 ELSE 0 END) as half_days,
            SUM(CASE WHEN a.status = 'On Leave' THEN 1 ELSE 0 END) as leave_days
        FROM `tabAttendance` a
        INNER JOIN `tabEmployee` e ON e.name = a.employee
        WHERE e.company = %s
          AND a.attendance_date BETWEEN %s AND %s
          AND e.status = 'Active'
    """, (company, from_date, to_date), as_dict=True)[0]
    
    # Calculate attendance percentage
    attendance_percentage = 0
    if attendance_summary and attendance_summary.get("total_days") and attendance_summary.get("total_days") > 0:
        total_expected = total_employees["count"] * ((getdate(to_date) - getdate(from_date)).days + 1)
        if total_expected > 0:
            attended_days = (attendance_summary.get("present_days") or 0) + ((attendance_summary.get("half_days") or 0) * 0.5)
            attendance_percentage = (attended_days / total_expected) * 100
    
    # 4. LEAVE APPLICATIONS (for the period)
    leave_applications = frappe.db.sql("""
        SELECT 
            la.leave_type,
            COUNT(*) as count,
            SUM(la.total_leave_days) as total_days
        FROM `tabLeave Application` la
        INNER JOIN `tabEmployee` e ON e.name = la.employee
        WHERE e.company = %s
          AND la.from_date BETWEEN %s AND %s
          AND la.docstatus = 1
          AND e.status = 'Active'
        GROUP BY la.leave_type
        ORDER BY total_days DESC
        LIMIT 10
    """, (company, from_date, to_date), as_dict=True)
    
    # 5. SALARY STRUCTURE SUMMARY
    salary_summary = frappe.db.sql("""
        SELECT 
            COUNT(DISTINCT ss.name) as salary_structures,
            AVG(ss.base) as avg_base_salary,
            MIN(ss.base) as min_base_salary,
            MAX(ss.base) as max_base_salary,
            SUM(ss.base) as total_monthly_cost
        FROM `tabSalary Structure` ss
        INNER JOIN `tabSalary Structure Assignment` ssa ON ssa.salary_structure = ss.name
        INNER JOIN `tabEmployee` e ON e.name = ssa.employee
        WHERE e.company = %s
          AND e.status = 'Active'
          AND ss.docstatus = 1
          AND ssa.docstatus = 1
          AND %s BETWEEN ssa.from_date AND IFNULL(ssa.to_date, '2099-12-31')
    """, (company, today()), as_dict=True)[0]
    
    # 6. DEPARTMENT WISE DISTRIBUTION
    department_distribution = frappe.db.sql("""
        SELECT 
            e.department,
            COUNT(*) as employee_count,
            AVG(ss.base) as avg_salary
        FROM `tabEmployee` e
        LEFT JOIN `tabSalary Structure Assignment` ssa ON ssa.employee = e.name
        LEFT JOIN `tabSalary Structure` ss ON ss.name = ssa.salary_structure
        WHERE e.company = %s
          AND e.status = 'Active'
          AND e.department IS NOT NULL
          AND ss.docstatus = 1
          AND ssa.docstatus = 1
          AND %s BETWEEN ssa.from_date AND IFNULL(ssa.to_date, '2099-12-31')
        GROUP BY e.department
        ORDER BY employee_count DESC
        LIMIT 10
    """, (company, today()), as_dict=True)
    
    # 7. DESIGNATION WISE DISTRIBUTION
    designation_distribution = frappe.db.sql("""
        SELECT 
            e.designation,
            COUNT(*) as employee_count,
            AVG(ss.base) as avg_salary
        FROM `tabEmployee` e
        LEFT JOIN `tabSalary Structure Assignment` ssa ON ssa.employee = e.name
        LEFT JOIN `tabSalary Structure` ss ON ss.name = ssa.salary_structure
        WHERE e.company = %s
          AND e.status = 'Active'
          AND e.designation IS NOT NULL
          AND ss.docstatus = 1
          AND ssa.docstatus = 1
          AND %s BETWEEN ssa.from_date AND IFNULL(ssa.to_date, '2099-12-31')
        GROUP BY e.designation
        ORDER BY employee_count DESC
        LIMIT 10
    """, (company, today()), as_dict=True)
    
    # 8. EMPLOYEE GROWTH TREND (Monthly hiring)
    hiring_trend = frappe.db.sql("""
        SELECT 
            DATE_FORMAT(e.date_of_joining, '%%Y-%%m') as month,
            COUNT(*) as new_hires
        FROM `tabEmployee` e
        WHERE e.company = %s
          AND e.date_of_joining BETWEEN DATE_SUB(%s, INTERVAL 12 MONTH) AND %s
        GROUP BY DATE_FORMAT(e.date_of_joining, '%%Y-%%m')
        ORDER BY month
    """, (company, today(), today()), as_dict=True)
    
    # 9. VACANT POSITIONS (if Job Opening doctype exists)
    vacant_positions = 0
    try:
        vacant_positions = frappe.db.count("Job Opening", {
            "company": company,
            "status": "Open"
        })
    except Exception:
        vacant_positions = 0
    
    # 10. AVERAGE TENURE
    avg_tenure = frappe.db.sql("""
        SELECT 
            AVG(DATEDIFF(IFNULL(e.relieving_date, %s), e.date_of_joining) / 365) as avg_tenure_years
        FROM `tabEmployee` e
        WHERE e.company = %s
          AND e.status = 'Active'
    """, (today(), company), as_dict=True)[0]
    
    # 11. UPCOMING BIRTHDAYS (next 30 days)
    upcoming_birthdays = frappe.db.sql("""
        SELECT 
            e.name,
            e.employee_name,
            e.department,
            e.designation,
            DAY(e.date_of_birth) as day,
            MONTH(e.date_of_birth) as month
        FROM `tabEmployee` e
        WHERE e.company = %s
          AND e.status = 'Active'
          AND e.date_of_birth IS NOT NULL
          AND (
            (MONTH(e.date_of_birth) = MONTH(%s) AND DAY(e.date_of_birth) >= DAY(%s))
            OR (MONTH(e.date_of_birth) = MONTH(DATE_ADD(%s, INTERVAL 1 MONTH)) AND DAY(e.date_of_birth) <= DAY(%s))
          )
        ORDER BY MONTH(e.date_of_birth), DAY(e.date_of_birth)
        LIMIT 10
    """, (company, today(), today(), today(), today()), as_dict=True)
    
    # 12. EMPLOYEE COST PER HEAD (monthly)
    cost_per_head = 0
    if total_employees["count"] > 0 and salary_summary.get("total_monthly_cost"):
        cost_per_head = flt(salary_summary["total_monthly_cost"]) / flt(total_employees["count"])
    
    return {
        "kpis": {
            "total_employees": total_employees["count"] or 0,
            "male_count": total_employees["male_count"] or 0,
            "female_count": total_employees["female_count"] or 0,
            "turnover": turnover["count"] or 0,
            "attendance_percentage": round(attendance_percentage, 1),
            "vacant_positions": vacant_positions,
            "avg_tenure_years": round(flt(avg_tenure.get("avg_tenure_years") or 0), 1),
            "cost_per_head": round(cost_per_head, 2),
            "total_monthly_cost": salary_summary.get("total_monthly_cost") or 0,
            "avg_base_salary": salary_summary.get("avg_base_salary") or 0,
        },
        "attendance": {
            "summary": attendance_summary,
            "percentage": round(attendance_percentage, 1),
        },
        "leave": {
            "applications": leave_applications,
            "total_applications": len(leave_applications),
        },
        "distribution": {
            "by_department": department_distribution,
            "by_designation": designation_distribution,
        },
        "trends": {
            "hiring_trend": hiring_trend,
        },
        "upcoming": {
            "birthdays": upcoming_birthdays,
        },
        "filters_applied": filters,
        "period": {
            "from_date": str(from_date),
            "to_date": str(to_date),
        }
    }