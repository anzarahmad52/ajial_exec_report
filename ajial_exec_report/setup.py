"""
Setup script for CEO Executive Dashboard
"""
import frappe
from frappe import _

def after_install():
    """Run after app installation"""
    print("Setting up CEO Executive Dashboard...")
    
    # Create required roles
    create_roles()
    
    # Add dashboard to desk
    add_desk_link()
    
    # Create custom fields if needed
    create_custom_fields()
    
    # Add sample data for testing
    if frappe.conf.get("developer_mode"):
        create_sample_data()
    
    print("CEO Executive Dashboard setup complete!")

def create_roles():
    """Create roles required for dashboard access"""
    roles = ["CEO", "CFO", "Executive"]
    
    for role_name in roles:
        if not frappe.db.exists("Role", role_name):
            role = frappe.new_doc("Role")
            role.role_name = role_name
            role.desk_access = 1
            role.insert()
            print(f"Created role: {role_name}")

def add_desk_link():
    """Add dashboard link to desk"""
    if not frappe.db.exists("Workspace", "Executive Dashboard"):
        workspace = frappe.new_doc("Workspace")
        workspace.title = "Executive Dashboard"
        workspace.category = "Modules"
        workspace.public = 1
        workspace.is_hidden = 0
        
        # Add cards
        workspace.append("links", {
            "label": "CEO Dashboard",
            "type": "Link",
            "link_type": "DocType",
            "link_to": "",
            "dependencies": "",
            "onboard": 0,
            "is_query_report": 0,
            "description": "Executive dashboard for business intelligence"
        })
        
        workspace.save()
        print("Added Executive Dashboard workspace")

def create_custom_fields():
    """Create custom fields if needed"""
    custom_fields = {
        "User": [
            {
                "fieldname": "is_executive_user",
                "label": "Is Executive User",
                "fieldtype": "Check",
                "insert_after": "enabled"
            }
        ]
    }
    
    for doctype, fields in custom_fields.items():
        for field in fields:
            if not frappe.db.exists("Custom Field", {"dt": doctype, "fieldname": field["fieldname"]}):
                custom_field = frappe.new_doc("Custom Field")
                custom_field.dt = doctype
                custom_field.module = "Ajial Exec Report"
                custom_field.update(field)
                custom_field.insert()
    
    print("Created custom fields")

def create_sample_data():
    """Create sample data for testing (development only)"""
    if not frappe.db.exists("Company", "Ajial Water"):
        company = frappe.new_doc("Company")
        company.company_name = "Ajial Water"
        company.abbr = "AJW"
        company.default_currency = "SAR"
        company.country = "Saudi Arabia"
        company.insert()
    
    print("Created sample company data")

def add_indexes():
    """Add database indexes for performance"""
    indexes = [
        ("Sales Invoice", ["posting_date", "company", "docstatus"]),
        ("Purchase Invoice", ["posting_date", "company", "docstatus"]),
        ("Stock Ledger Entry", ["posting_date", "company", "docstatus"]),
        ("Payment Entry", ["posting_date", "company", "docstatus", "payment_type"]),
        ("Attendance", ["attendance_date", "company", "docstatus"]),
        ("Leave Application", ["from_date", "to_date", "company", "docstatus"])
    ]
    
    for doctype, fields in indexes:
        index_name = f"idx_{doctype.lower().replace(' ', '_')}_{'_'.join(fields)}"
        
        # Check if index exists
        check_sql = f"""
            SHOW INDEX FROM `tab{doctype}`
            WHERE Key_name = '{index_name}'
        """
        
        if not frappe.db.sql(check_sql):
            fields_sql = ", ".join([f"`{field}`" for field in fields])
            frappe.db.sql(f"""
                CREATE INDEX `{index_name}` 
                ON `tab{doctype}` ({fields_sql})
            """)
            print(f"Created index: {index_name}")

def before_uninstall():
    """Cleanup before app uninstallation"""
    print("Cleaning up CEO Executive Dashboard...")
    
    # Remove custom fields
    remove_custom_fields()
    
    # Remove indexes (optional)
    # remove_indexes()
    
    print("Cleanup complete!")

def remove_custom_fields():
    """Remove custom fields created by this app"""
    custom_fields = frappe.get_all("Custom Field", 
        filters={"module": "Ajial Exec Report"},
        fields=["name"]
    )
    
    for field in custom_fields:
        frappe.delete_doc("Custom Field", field.name)
    
    print("Removed custom fields")