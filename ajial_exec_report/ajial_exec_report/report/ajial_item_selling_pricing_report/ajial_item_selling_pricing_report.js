frappe.query_reports["Ajial Item Selling Pricing Report"] = {
  filters: [
    {
      fieldname: "company",
      label: __("Company"),
      fieldtype: "Link",
      options: "Company",
      default: frappe.defaults.get_user_default("Company"),
      reqd: 0
    },
    {
      fieldname: "as_of_date",
      label: __("As of Date"),
      fieldtype: "Date",
      default: frappe.datetime.get_today(),
      reqd: 0
    },
    {
      fieldname: "price_list",
      label: __("Price List"),
      fieldtype: "Link",
      options: "Price List",
      reqd: 0
    },

    // ✅ Multi Customer Groups (default empty => report shows ALL)
    {
      fieldname: "customer_groups",
      label: __("Customer Groups"),
      fieldtype: "MultiSelectList",
      reqd: 0,
      get_data: function (txt) {
        return frappe.db.get_link_options("Customer Group", txt);
      }
    },
    {
      fieldname: "include_child_customer_groups",
      label: __("Include Child Customer Groups"),
      fieldtype: "Check",
      default: 0
    },

    // Item filtering (no hardcode default)
    {
      fieldname: "item_group",
      label: __("Item Group"),
      fieldtype: "Link",
      options: "Item Group",
      reqd: 0
    },
    {
      fieldname: "include_child_item_groups",
      label: __("Include Child Item Groups"),
      fieldtype: "Check",
      default: 0
    },
    {
      fieldname: "item",
      label: __("Item"),
      fieldtype: "Link",
      options: "Item",
      reqd: 0
    },

    // Promo applied
    {
      fieldname: "promo_applied",
      label: __("Promo Applied"),
      fieldtype: "Select",
      options: ["All", "Yes", "No"],
      default: "All",
      reqd: 0
    },

    // qty affects pricing rules
    {
      fieldname: "qty",
      label: __("Qty (for Pricing Rule)"),
      fieldtype: "Float",
      default: 1,
      reqd: 0
    },

    // // VAT %
    // {
    //   fieldname: "vat_rate",
    //   label: __("VAT %"),
    //   fieldtype: "Float",
    //   default: 15,
    //   reqd: 0
    // },

    // Performance controls
    {
      fieldname: "max_rows",
      label: __("Max Items"),
      fieldtype: "Int",
      default: 200,
      reqd: 0
    },
    {
      fieldname: "max_customer_groups",
      label: __("Max Customer Groups"),
      fieldtype: "Int",
      default: 50,
      reqd: 0
    },
    {
      fieldname: "hard_cap_rows",
      label: __("Hard Cap Rows"),
      fieldtype: "Int",
      default: 5000,
      reqd: 0
    },

    // Optional audit (OFF by default to avoid freeze)
    {
      fieldname: "show_matching_rules",
      label: __("Show Matching Rules (Audit)"),
      fieldtype: "Check",
      default: 0
    }
  ]
};






// frappe.query_reports['Ajial Item Selling Pricing Report'] = {
//   filters: [
//     {
//       fieldname: 'company',
//       label: 'Company',
//       fieldtype: 'Link',
//       options: 'Company',
//       default: frappe.defaults.get_user_default('Company'),
//       reqd: 1,
//     },
//     {
//       fieldname: 'as_of_date',
//       label: 'As Of Date',
//       fieldtype: 'Date',
//       default: frappe.datetime.get_today(),
//       reqd: 1,
//     },
//     {
//       fieldname: 'price_list',
//       label: 'Price List',
//       fieldtype: 'Link',
//       options: 'Price List',
//       default: 'Standard Selling',
//     },

//     // ✅ Multiple customer groups (default: none => report shows ALL leaf groups)
//     {
//       fieldname: 'customer_groups',
//       label: 'Customer Groups',
//       fieldtype: 'MultiSelectList',
//       get_data: function (txt) {
//         return frappe.db.get_link_options('Customer Group', txt);
//       },
//     },
//     {
//       fieldname: 'include_child_customer_groups',
//       label: 'Include Child Customer Groups',
//       fieldtype: 'Check',
//       default: 0,
//     },

//     {
//       fieldname: 'promo_applied',
//       label: 'Promo Applied',
//       fieldtype: 'Select',
//       options: ['All', 'Yes', 'No'],
//       default: 'All',
//     },

//     {
//       fieldname: 'item_group',
//       label: 'Item Group',
//       fieldtype: 'Link',
//       options: 'Item Group',
//       default: '02-Products',
//     },
//     {
//       fieldname: 'include_child_item_groups',
//       label: 'Include Child Item Groups',
//       fieldtype: 'Check',
//       default: 0,
//     },

//     {
//       fieldname: 'item',
//       label: 'Item',
//       fieldtype: 'Link',
//       options: 'Item',
//     },

//     {
//       fieldname: 'max_rows',
//       label: 'Max Items',
//       fieldtype: 'Int',
//       default: 200,
//       description: 'How many items to fetch (rows = items × customer groups).',
//     },
//   ],
// };




// frappe.query_reports["Ajial Item Selling Pricing Report"] = {
//   filters: [
//     {
//       fieldname: 'company',
//       label: __('Company'),
//       fieldtype: 'Link',
//       options: 'Company',
//       default: frappe.defaults.get_user_default('Company'),
//       reqd: 1
//     },
//     {
//       fieldname: 'as_of_date',
//       label: __('As Of Date'),
//       fieldtype: 'Date',
//       default: frappe.datetime.get_today(),
//       reqd: 1
//     },
//     {
//       fieldname: 'price_list',
//       label: __('Price List'),
//       fieldtype: 'Link',
//       options: 'Price List',
//       default: 'Standard Selling',
//       reqd: 1
//     },

//     // ✅ Multi-select Customer Groups
//     {
//       fieldname: 'customer_groups',
//       label: __('Customer Groups'),
//       fieldtype: 'MultiSelectList',
//       options: 'Customer Group',
//       get_data: function (txt) {
//         return frappe.db.get_link_options('Customer Group', txt);
//       }
//     },
//     {
//       fieldname: 'include_child_customer_groups',
//       label: __('Include Child Customer Groups'),
//       fieldtype: 'Check',
//       default: 0,
//       depends_on: 'eval:doc.customer_groups && doc.customer_groups.length'
//     },

//     {
//       fieldname: 'item_group',
//       label: __('Item Group'),
//       fieldtype: 'Link',
//       options: 'Item Group',
//       default: '02-Products'
//     },
//     {
//       fieldname: 'include_child_item_groups',
//       label: __('Include Child Item Groups'),
//       fieldtype: 'Check',
//       default: 1
//     },

//     {
//       fieldname: 'item',
//       label: __('Item'),
//       fieldtype: 'Link',
//       options: 'Item'
//     },

//     {
//       fieldname: 'promo_applied',
//       label: __('Promo Applied'),
//       fieldtype: 'Select',
//       options: ['All', 'Yes', 'No'],
//       default: 'All'
//     },

//     {
//       fieldname: 'max_rows',
//       label: __('Max Rows'),
//       fieldtype: 'Int',
//       default: 500
//     }
//   ]
// };





// frappe.query_reports['Ajial Item Selling Pricing Report'] = {
//   filters: [
//     {
//       fieldname: 'company',
//       label: 'Company',
//       fieldtype: 'Link',
//       options: 'Company',
//       reqd: 1
//     },
//     {
//       fieldname: 'as_of_date',
//       label: 'As Of Date',
//       fieldtype: 'Date',
//       reqd: 1,
//       default: frappe.datetime.get_today()
//     },
//     {
//       fieldname: 'price_list',
//       label: 'Price List',
//       fieldtype: 'Link',
//       options: 'Price List',
//       reqd: 1,
//       default: 'Standard Selling'
//     },
//     {
//       fieldname: 'customer_group',
//       label: 'Customer Group',
//       fieldtype: 'Link',
//       options: 'Customer Group'
//     },
//     {
//       fieldname: 'include_child_customer_groups',
//       label: 'Include Child Customer Groups',
//       fieldtype: 'Check',
//       default: 1
//     },
//     {
//       fieldname: 'item_group',
//       label: 'Item Group',
//       fieldtype: 'Link',
//       options: 'Item Group',
//       default: '02-Products'
//     },
//     {
//       fieldname: 'include_child_item_groups',
//       label: 'Include Child Item Groups',
//       fieldtype: 'Check',
//       default: 1
//     },
//     {
//       fieldname: 'item',
//       label: 'Item',
//       fieldtype: 'Link',
//       options: 'Item'
//     },
//     {
//       fieldname: 'promo_applied',
//       label: 'Promo Applied',
//       fieldtype: 'Select',
//       options: ['All', 'Yes', 'No'],
//       default: 'All'
//     },
//     {
//       fieldname: 'max_rows',
//       label: 'Max Rows',
//       fieldtype: 'Int',
//       default: 200
//     }
//   ]
// };
