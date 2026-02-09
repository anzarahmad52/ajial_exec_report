// CEO Dashboard - Production Working Version (Filters + Real Data Render)
console.log("CEO Dashboard JavaScript loaded!");

// Global variables
let activeModule = 'selling';

// ---------- Utils ----------
function fmt(n) {
  if (n === undefined || n === null || n === '') return '0';
  const num = Number(n) || 0;
  return new Intl.NumberFormat('en-US', { minimumFractionDigits: 0, maximumFractionDigits: 2 }).format(num);
}

function todayISO() {
  return new Date().toISOString().split('T')[0];
}
function monthStartISO() {
  const d = new Date();
  const first = new Date(d.getFullYear(), d.getMonth(), 1);
  return first.toISOString().split('T')[0];
}

// ---------- DOM helpers ----------
function el(id) { return document.getElementById(id); }

function showLoading() {
  const kpiRow = el('kpi_row');
  if (!kpiRow) return;
  kpiRow.innerHTML = `
    <div class="col-12">
      <div class="card p-4 text-center">
        <div class="spinner-border text-primary" role="status">
          <span class="visually-hidden">Loading...</span>
        </div>
        <div class="mt-2">Loading dashboard data...</div>
      </div>
    </div>
  `;
}

function showError(message) {
  const kpiRow = el('kpi_row');
  if (!kpiRow) return;
  kpiRow.innerHTML = `
    <div class="col-12">
      <div class="alert alert-danger">
        <h5>Error Loading Dashboard</h5>
        <p>${message}</p>
        <button class="btn btn-primary mt-2" onclick="loadDashboard()">Try Again</button>
      </div>
    </div>
  `;
}

// ---------- Date Range ----------
function getDateRangeFromUI() {
  const range = el('range') ? el('range').value : 'month';
  const today = todayISO();

  if (range === 'today') {
    return { from_date: today, to_date: today };
  }
  if (range === 'month') {
    return { from_date: monthStartISO(), to_date: today };
  }
  if (range === 'custom') {
    const from = el('from_date')?.value || monthStartISO();
    const to = el('to_date')?.value || today;
    return { from_date: from, to_date: to };
  }

  // fallback
  return { from_date: monthStartISO(), to_date: today };
}

// ---------- Filters ----------
function getFiltersFromUI() {
  // NOTE: If your HTML IDs differ, tell me and I’ll adjust.
  return {
    territory: el('filter_territory')?.value || null,
    customer_group: el('filter_customer_group')?.value || null,
    salesman_user: el('filter_salesman_user')?.value || null,

    // optional future filters:
    // item_group: el('filter_item_group')?.value || null,
    // company: el('filter_company')?.value || null,
  };
}

function populateSelect(selectEl, options, placeholder) {
  if (!selectEl) return;
  const current = selectEl.value;

  selectEl.innerHTML = '';
  const opt0 = document.createElement('option');
  opt0.value = '';
  opt0.textContent = placeholder || 'All';
  selectEl.appendChild(opt0);

  (options || []).forEach(o => {
    const opt = document.createElement('option');
    opt.value = o.value;
    opt.textContent = o.label;
    selectEl.appendChild(opt);
  });

  // restore selection if exists
  if (current) selectEl.value = current;
}

function loadFilterOptions() {
  // backend provides filter options
  frappe.call({
    method: 'ajial_exec_report.api.ceo_dashboard.get_filter_options',
    args: { module: activeModule },
    callback: function (r) {
      const msg = r.message || {};
      // expected shape (recommended):
      // { territories:[{label,value}], customer_groups:[...], salesman_users:[...] }

      populateSelect(el('filter_territory'), msg.territories, 'All Territories');
      populateSelect(el('filter_customer_group'), msg.customer_groups, 'All Customer Groups');
      populateSelect(el('filter_salesman_user'), msg.salesman_users, 'All Salesmen');
    }
  });
}

// ---------- Renderers ----------
function renderKPIs(data) {
  const kpiRow = el('kpi_row');
  if (!kpiRow) return;

  const kpis = (data && data.kpis) ? data.kpis : {};

  // KPI cards (same as your current, but without the big success alert)
  kpiRow.innerHTML = `
    <div class="col-6 col-md-3">
      <div class="card p-3">
        <div class="text-muted small">Gross Sales</div>
        <div class="h4">SAR ${fmt(kpis.gross_sales)}</div>
      </div>
    </div>

    <div class="col-6 col-md-3">
      <div class="card p-3">
        <div class="text-muted small">Net Sales</div>
        <div class="h4">SAR ${fmt(kpis.net_sales)}</div>
      </div>
    </div>

    <div class="col-6 col-md-3">
      <div class="card p-3">
        <div class="text-muted small">Invoices</div>
        <div class="h4">${kpis.invoices || 0}</div>
      </div>
    </div>

    <div class="col-6 col-md-3">
      <div class="card p-3">
        <div class="text-muted small">Avg Invoice</div>
        <div class="h4">SAR ${fmt(kpis.avg_invoice)}</div>
      </div>
    </div>
  `;
}

function renderTable(title, rows, columns) {
  // columns: [{key:'customer', label:'Customer'}, ...]
  if (!rows || !rows.length) {
    return `
      <div class="card p-3">
        <h6 class="mb-2">${title}</h6>
        <div class="text-muted">No data</div>
      </div>
    `;
  }

  const thead = columns.map(c => `<th class="small text-muted">${c.label}</th>`).join('');
  const tbody = rows.map(r => {
    const tds = columns.map(c => `<td>${(r[c.key] ?? '')}</td>`).join('');
    return `<tr>${tds}</tr>`;
  }).join('');

  return `
    <div class="card p-3">
      <h6 class="mb-2">${title}</h6>
      <div class="table-responsive">
        <table class="table table-sm table-hover mb-0">
          <thead><tr>${thead}</tr></thead>
          <tbody>${tbody}</tbody>
        </table>
      </div>
    </div>
  `;
}

function renderModuleContent(data) {
  const content = el('module_content');
  if (!content) return;

  // Start with tables for Selling. Other modules can render their own blocks.
  if (activeModule === 'selling') {
    const topCustomers = (data && data.top_customers) ? data.top_customers : [];
    const topItems = (data && data.top_items) ? data.top_items : [];

    const html = `
      <div class="col-12 col-lg-6">
        ${renderTable('Top Customers', topCustomers, [
          { key: 'customer', label: 'Customer' },
          { key: 'amount', label: 'Amount' }
        ])}
      </div>

      <div class="col-12 col-lg-6">
        ${renderTable('Top Items', topItems, [
          { key: 'item', label: 'Item' },
          { key: 'qty', label: 'Qty' },
          { key: 'amount', label: 'Amount' }
        ])}
      </div>
    `;
    content.innerHTML = html;
    return;
  }

  // Simple placeholder for other modules until their JS renderers are added
  content.innerHTML = `
    <div class="col-12">
      <div class="card p-3">
        <h6 class="mb-1">Module: ${activeModule}</h6>
        <div class="text-muted small">Backend returned data. UI renderer will be added next.</div>
        <pre class="mt-2 mb-0" style="max-height:260px; overflow:auto; font-size:12px;">${escapeHtml(JSON.stringify(data || {}, null, 2))}</pre>
      </div>
    </div>
  `;
}

function escapeHtml(str) {
  return (str || '').replace(/[&<>"']/g, function (m) {
    return ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#039;' })[m];
  });
}

// ---------- Main load ----------
function loadDashboard() {
  console.log("Loading dashboard...", activeModule);
  showLoading();

  const dr = getDateRangeFromUI();
  const filters = getFiltersFromUI();

  frappe.call({
    method: 'ajial_exec_report.api.ceo_dashboard.get_dashboard',
    args: {
      module: activeModule,
      from_date: dr.from_date,
      to_date: dr.to_date,
      filters: filters
    },
    callback: function (response) {
      console.log("Dashboard API response:", response);
      if (response.message) {
        renderKPIs(response.message);
        renderModuleContent(response.message);
      } else {
        showError("No data returned from server");
      }
    },
    error: function (error) {
      console.error("Dashboard API error:", error);
      showError("API Error: " + (error.message || "Unknown error"));
    }
  });
}

// ---------- Init ----------
document.addEventListener('DOMContentLoaded', function () {
  console.log("DOM ready, initializing dashboard...");

  // Set module title
  const titleMap = {
    selling: "Selling (Sales Performance)",
    buying: "Buying (Purchases)",
    stock: "Stock (Inventory)",
    finance: "Finance (AR/AP)",
    hr: "HR (Employees)"
  };

  const titleEl = el('module_title');
  if (titleEl) titleEl.textContent = titleMap[activeModule] || "CEO Dashboard";

  // Tab clicks
  document.querySelectorAll('#ceoTabs .nav-link').forEach(tab => {
    tab.addEventListener('click', function (e) {
      e.preventDefault();

      document.querySelectorAll('#ceoTabs .nav-link').forEach(t => t.classList.remove('active'));
      this.classList.add('active');

      activeModule = this.getAttribute('data-module') || 'selling';
      if (titleEl) titleEl.textContent = titleMap[activeModule] || "CEO Dashboard";

      loadFilterOptions();
      loadDashboard();
    });
  });

  // Refresh button
  const refreshBtn = el('btn_refresh');
  if (refreshBtn) refreshBtn.addEventListener('click', loadDashboard);

  // Range selector
  const rangeSelect = el('range');
  if (rangeSelect) {
    rangeSelect.addEventListener('change', function () {
      const customRange = el('customDateRange');
      if (customRange) {
        customRange.style.display = (this.value === 'custom') ? 'flex' : 'none';
      }
      loadDashboard();
    });
  }

  // custom dates change
  el('from_date')?.addEventListener('change', loadDashboard);
  el('to_date')?.addEventListener('change', loadDashboard);

  // filter changes
  el('filter_territory')?.addEventListener('change', loadDashboard);
  el('filter_customer_group')?.addEventListener('change', loadDashboard);
  el('filter_salesman_user')?.addEventListener('change', loadDashboard);

  // Load dropdown options once
  loadFilterOptions();

  // Load initial data
  loadDashboard();
  console.log("Dashboard initialized successfully!");
});

// Make globally available
window.loadDashboard = loadDashboard;
