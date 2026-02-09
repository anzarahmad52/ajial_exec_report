(() => {
  const API = {
    dashboard: 'ajial_exec_report.api.ceo_dashboard.get_dashboard',
    filters: 'ajial_exec_report.api.ceo_dashboard.get_filter_options'
  };

  const DEFAULT_ITEM_GROUP = '';

  let state = {
    module: 'selling',
    from_date: null,
    to_date: null,
    filters: {
      territory: '',
      salesman_user: '',
      customer_group: '',
      item_group: DEFAULT_ITEM_GROUP
    },
    charts: {}
  };

  const $ = (id) => document.getElementById(id);

  function showLoading(on) {
    const el = $('loadingOverlay');
    if (el) el.style.display = on ? 'flex' : 'none';
  }

  function fmtSAR(v) {
    const n = Number(v || 0);
    return `SAR ${n.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  }

  function safeArray(x) {
    return Array.isArray(x) ? x : [];
  }

  function escapeHtml(s) {
    return String(s ?? '')
      .replaceAll('&', '&amp;')
      .replaceAll('<', '&lt;')
      .replaceAll('>', '&gt;')
      .replaceAll('"', '&quot;')
      .replaceAll("'", '&#039;');
  }

  function destroyChart(key) {
    if (state.charts[key]) {
      state.charts[key].destroy();
      state.charts[key] = null;
    }
  }

  function setLastUpdated() {
    const el = $('last_updated');
    if (!el) return;
    el.textContent = `Last updated: ${new Date().toLocaleString()}`;
  }

  function getCtx(id) {
    const el = $(id);
    if (!el) return null;
    return el.getContext('2d');
  }

  // ----------------------------
  // VALUE LABEL PLUGIN (NO EXTRA LIB)
  // ----------------------------
  const ValueLabelPlugin = {
    id: 'valueLabels',
    afterDatasetsDraw(chart, args, pluginOptions) {
      const { ctx } = chart;
      const opt = pluginOptions || {};
      const show = opt.show !== false;
      if (!show) return;

      const fmt = opt.formatter || ((v) => `${v}`);
      const isDoughnut = chart.config.type === 'doughnut' || chart.config.type === 'pie';

      ctx.save();
      ctx.font = opt.font || '11px Arial';
      ctx.fillStyle = opt.color || '#111';
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';

      chart.data.datasets.forEach((dataset, di) => {
        const meta = chart.getDatasetMeta(di);
        if (!meta || meta.hidden) return;

        meta.data.forEach((el, i) => {
          const v = dataset.data[i];
          if (v === null || v === undefined) return;
          const num = Number(v || 0);
          if (num === 0 && opt.hideZero) return;

          if (isDoughnut) {
            // draw label near arc center
            const p = el.getCenterPoint ? el.getCenterPoint() : el.tooltipPosition();
            const label = fmt(num, chart, dataset, i);
            ctx.fillText(label, p.x, p.y);
          } else {
            const p = el.tooltipPosition();
            const label = fmt(num, chart, dataset, i);
            // slightly above point/bar
            ctx.fillText(label, p.x, p.y - 12);
          }
        });
      });

      ctx.restore();
    }
  };

  // ----------------------------
  // Normalize Response
  // ----------------------------
  function normalizeDashboardResponse(res) {
    const data = res?.message || res || {};

    const thisTrend = safeArray(data?.trend?.this);
    const prevTrend = safeArray(data?.trend?.previous);

    const labels = thisTrend.map(r => String(r.date || ''));
    const current = thisTrend.map(r => Number(r.amount || 0));
    const previous = prevTrend.map(r => Number(r.amount || 0));

    const byTerr = safeArray(data.sales_by_territory);
    const terrLabels = byTerr.map(r => r.territory || '(Not Set)');
    const terrValues = byTerr.map(r => Number(r.amount || 0));

    const byPay = safeArray(data.sales_by_payment_mode);
    const payLabels = byPay.map(r => String(r.mode_of_payment || '(Not Set)'));
    const payValues = byPay.map(r => Number(r.amount || 0));

    const netTrend = safeArray(data.net_trend);
    const netLabels = netTrend.map(r => String(r.date || ''));
    const netSales = netTrend.map(r => Number(r.sales || 0));
    const netReturns = netTrend.map(r => Number(r.returns || 0));
    const netNet = netTrend.map(r => Number(r.net || 0));

    return {
      kpis: data.kpis || {},
      trend: { labels, current, previous },
      sales_by_territory: { labels: terrLabels, values: terrValues },
      sales_by_payment_mode: { labels: payLabels, values: payValues },
      net_trend: { labels: netLabels, sales: netSales, returns: netReturns, net: netNet },

      // ✅ Top customers now include customer_name
      top_customers: safeArray(data.top_customers),
      top_items: safeArray(data.top_items),

      salesman_qty_amount: safeArray(data.salesman_qty_amount),
      item_qty_amount: safeArray(data.item_qty_amount),
      customer_group_qty_amount: safeArray(data.customer_group_qty_amount),
      customer_outstanding_cash_sales: safeArray(data.customer_outstanding_cash_sales),

      // ✅ NEW report
      temp_credit_report: safeArray(data.temp_credit_report),

      note: data.note || ''
    };
  }

  // ----------------------------
  // Dates
  // ----------------------------
  function setDefaultDates() {
    const today = new Date();
    const yyyy = today.getFullYear();
    const mm = String(today.getMonth() + 1).padStart(2, '0');
    const dd = String(today.getDate()).padStart(2, '0');

    const first = new Date(yyyy, today.getMonth(), 1);
    const fmm = String(first.getMonth() + 1).padStart(2, '0');
    const fdd = String(first.getDate()).padStart(2, '0');

    $('from_date').value = `${first.getFullYear()}-${fmm}-${fdd}`;
    $('to_date').value = `${yyyy}-${mm}-${dd}`;

    state.from_date = $('from_date').value;
    state.to_date = $('to_date').value;
  }

  function applyRangePreset(range) {
    const now = new Date();
    let from = new Date(now);
    let to = new Date(now);

    if (range === 'today') {
    } else if (range === 'this_week') {
      const day = now.getDay();
      const diff = (day === 0 ? 6 : day - 1);
      from.setDate(now.getDate() - diff);
    } else if (range === 'this_month') {
      from = new Date(now.getFullYear(), now.getMonth(), 1);
    } else if (range === 'this_year') {
      from = new Date(now.getFullYear(), 0, 1);
    } else {
      return;
    }

    const toISO = (d) => d.toISOString().slice(0, 10);
    $('from_date').value = toISO(from);
    $('to_date').value = toISO(to);

    state.from_date = $('from_date').value;
    state.to_date = $('to_date').value;
  }

  // ----------------------------
  // Filters
  // ----------------------------
  async function loadFilterOptions() {
    return new Promise((resolve) => {
      frappe.call({
        method: API.filters,
        args: { module: state.module },
        callback: (r) => resolve(r?.message || {})
      });
    });
  }

  function renderFiltersCard(options) {
    const card = $('filters_card');
    if (!card) return;

    const territories = safeArray(options.territories);
    const salesman_users = safeArray(options.salesman_users);
    const customer_groups = safeArray(options.customer_groups);

    card.innerHTML = `
      <div class="ceo-filters-grid">
        <div class="ceo-field">
          <label>Territory</label>
          <select id="flt_territory" class="ceo-select">
            <option value="">All Territories</option>
            ${territories.map(x => `<option value="${escapeHtml(x.value)}">${escapeHtml(x.label)}</option>`).join('')}
          </select>
        </div>

        <div class="ceo-field">
          <label>Salesman</label>
          <select id="flt_salesman_user" class="ceo-select">
            <option value="">All Salesmen</option>
            ${salesman_users.map(x => `<option value="${escapeHtml(x.value)}">${escapeHtml(x.label)}</option>`).join('')}
          </select>
        </div>

        <div class="ceo-field">
          <label>Customer Group</label>
          <select id="flt_customer_group" class="ceo-select">
            <option value="">All Customer Groups</option>
            ${customer_groups.map(x => `<option value="${escapeHtml(x.value)}">${escapeHtml(x.label)}</option>`).join('')}
          </select>
        </div>

        <div class="ceo-actions">
          <button id="btn_apply_filters" class="ceo-btn ceo-btn-primary">
            <i class="fa-solid fa-filter"></i> Apply
          </button>
          <button id="btn_reset_filters" class="ceo-btn">
            <i class="fa-solid fa-xmark"></i> Reset
          </button>
        </div>
      </div>
    `;

    $('flt_territory').value = state.filters.territory || '';
    $('flt_salesman_user').value = state.filters.salesman_user || '';
    $('flt_customer_group').value = state.filters.customer_group || '';

    $('btn_apply_filters').onclick = async () => {
      state.filters.territory = $('flt_territory').value || '';
      state.filters.salesman_user = $('flt_salesman_user').value || '';
      state.filters.customer_group = $('flt_customer_group').value || '';
      state.filters.item_group = DEFAULT_ITEM_GROUP || '';
      await refresh();
    };

    $('btn_reset_filters').onclick = async () => {
      state.filters = { territory: '', salesman_user: '', customer_group: '', item_group: DEFAULT_ITEM_GROUP || '' };
      renderFiltersCard(options);
      await refresh();
    };
  }

  // ----------------------------
  // KPI
  // ----------------------------
  function badgePct(pct) {
    const n = Number(pct || 0);
    const cls = n >= 0 ? 'good' : 'bad';
    return `<span class="badge ${cls}">${n >= 0 ? '+' : ''}${n.toFixed(1)}%</span>`;
  }

  function kpiCard(label, value, sub, badgeHtml) {
    return `
      <div class="card ceo-kpi">
        <div class="label">${label}</div>
        <div class="value">${value}</div>
        <div class="sub">
          <span>${sub || ''}</span>
          ${badgeHtml || ''}
        </div>
      </div>
    `;
  }

  function renderKPIs(kpis) {
    const row = $('kpi_row');
    if (!row) return;

    row.innerHTML = `
      ${kpiCard('Gross Sales', fmtSAR(kpis.gross_sales || 0), `Returns: ${fmtSAR(kpis.returns || 0)}`, badgePct(kpis.pct_change))}
      ${kpiCard('Net Sales', fmtSAR(kpis.net_sales || 0), `Prev: ${fmtSAR(kpis.prev_sales || 0)}`, '')}
      ${kpiCard('Invoices', `${kpis.invoices || 0}`, `Avg: ${fmtSAR(kpis.avg_invoice || 0)}`, '')}
      ${kpiCard('Top Salesman', `${escapeHtml(kpis.top_salesman || '-')}`, `${fmtSAR(kpis.top_salesman_amount || 0)}`, '')}
      ${kpiCard('Top Territory', `${escapeHtml(kpis.top_territory || '-')}`, ``, '')}
    `;
  }

  // ----------------------------
  // Selling Content
  // ----------------------------
  function renderSellingContent(data) {
    const wrap = $('module_content');
    if (!wrap) return;

    wrap.innerHTML = `
      <div class="card ceo-panel">
        <h3>Sales Trend (This vs Previous)</h3>
        <canvas id="chart_trend" height="140"></canvas>
        <div id="trend_empty" class="ceo-empty" style="display:none;">No trend data.</div>
      </div>

      <div class="card ceo-panel">
        <h3>Sales by Territory</h3>
        <canvas id="chart_territory" height="140"></canvas>
        <div id="territory_empty" class="ceo-empty" style="display:none;">No data.</div>
      </div>

      <div class="card ceo-panel">
        <h3>Sales by Payment Mode</h3>
        <div style="height:220px; max-height:220px;">
          <canvas id="chart_paymode"></canvas>
        </div>
        <div id="paymode_empty" class="ceo-empty" style="display:none;">No POS payment data.</div>
      </div>

      <div class="card ceo-panel">
        <h3>Returns & Net Trend</h3>
        <canvas id="chart_net" height="140"></canvas>
        <div id="net_empty" class="ceo-empty" style="display:none;">No data.</div>
      </div>

      <div class="card ceo-panel">
        <h3>Salesman Wise (Qty & Amount)</h3>
        <canvas id="chart_salesman" height="160"></canvas>
        <div id="salesman_empty" class="ceo-empty" style="display:none;">No data.</div>
      </div>

      <div class="card ceo-panel">
        <h3>Item Wise (Qty & Amount)</h3>
        <canvas id="chart_items" height="160"></canvas>
        <div id="items_empty" class="ceo-empty" style="display:none;">No data.</div>
      </div>

      <div class="card ceo-panel">
        <h3>Customer Group (Qty & Amount)</h3>
        <canvas id="chart_cg" height="160"></canvas>
        <div id="cg_empty" class="ceo-empty" style="display:none;">No data.</div>
      </div>

      <div class="card ceo-panel">
        <h3>Customer Wise (Outstanding vs Cash Sales)</h3>
        <canvas id="chart_cust" height="160"></canvas>
        <div id="cust_empty" class="ceo-empty" style="display:none;">No data.</div>
      </div>

      <div class="card ceo-panel" style="grid-column: 1 / span 2;">
        <h3>Temp Credit Report (Outstanding + Duration)</h3>
        <div id="tbl_temp_credit"></div>
      </div>

      <div class="card ceo-panel" style="grid-column: 1 / span 1;">
        <h3>Top 10 Customers (Name)</h3>
        <div id="tbl_customers"></div>
      </div>

      <div class="card ceo-panel" style="grid-column: 2 / span 1;">
        <h3>Top 10 Items</h3>
        <div id="tbl_items"></div>
      </div>
    `;

    renderTrendChart(data.trend);
    renderTerritoryChart(data.sales_by_territory);
    renderPayModeChart(data.sales_by_payment_mode);
    renderNetChart(data.net_trend);

    renderSalesmanChart(data.salesman_qty_amount);
    renderItemsChart(data.item_qty_amount);
    renderCustomerGroupChart(data.customer_group_qty_amount);
    renderCustomerOutCashChart(data.customer_outstanding_cash_sales);

    renderTempCreditTable(data.temp_credit_report);

    // ✅ customers table shows name
    renderTable('tbl_customers', data.top_customers, ['customer_name', 'amount'], ['Customer Name', 'Amount (SAR)'], { amount: true });
    renderTable('tbl_items', data.top_items, ['item', 'qty', 'amount'], ['Item', 'Qty', 'Amount (SAR)'], { amount: true });
  }

  // ----------------------------
  // Charts
  // ----------------------------
  function renderTrendChart(trend) {
    const labels = safeArray(trend.labels);
    const current = safeArray(trend.current);
    const previous = safeArray(trend.previous);

    $('trend_empty').style.display = labels.length ? 'none' : 'block';

    destroyChart('trend');
    if (!labels.length) return;

    const ctx = getCtx('chart_trend');
    if (!ctx) return;

    state.charts.trend = new Chart(ctx, {
      type: 'line',
      plugins: [ValueLabelPlugin],
      data: {
        labels,
        datasets: [
          { label: 'Current', data: current, tension: 0.35 },
          { label: 'Previous', data: previous, tension: 0.35, borderDash: [6, 6] }
        ]
      },
      options: {
        responsive: true,
        plugins: { legend: { position: 'top' }, valueLabels: { formatter: (v) => fmtSAR(v), hideZero: true } },
        scales: { y: { beginAtZero: true } }
      }
    });
  }

  function renderTerritoryChart(obj) {
    const labels = safeArray(obj.labels);
    const values = safeArray(obj.values);
    $('territory_empty').style.display = labels.length ? 'none' : 'block';

    destroyChart('territory');
    if (!labels.length) return;

    const ctx = getCtx('chart_territory');
    if (!ctx) return;

    state.charts.territory = new Chart(ctx, {
      type: 'bar',
      plugins: [ValueLabelPlugin],
      data: { labels, datasets: [{ label: 'Sales', data: values }] },
      options: {
        responsive: true,
        plugins: { legend: { display: false }, valueLabels: { formatter: (v) => fmtSAR(v), hideZero: true } },
        scales: { y: { beginAtZero: true } }
      }
    });
  }

  function renderPayModeChart(obj) {
    const labels = safeArray(obj.labels);
    const values = safeArray(obj.values);
    $('paymode_empty').style.display = labels.length ? 'none' : 'block';

    destroyChart('paymode');
    if (!labels.length) return;

    const ctx = getCtx('chart_paymode');
    if (!ctx) return;

    state.charts.paymode = new Chart(ctx, {
      type: 'doughnut',
      plugins: [ValueLabelPlugin],
      data: { labels, datasets: [{ data: values, radius: '80%' }] },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        cutout: '60%',
        plugins: {
          legend: { position: 'top', labels: { boxWidth: 12, boxHeight: 12 } },
          valueLabels: { formatter: (v) => fmtSAR(v), hideZero: true }
        }
      }
    });
  }

  function renderNetChart(netTrend) {
    const labels = safeArray(netTrend.labels);
    const sales = safeArray(netTrend.sales);
    const returns = safeArray(netTrend.returns);
    const net = safeArray(netTrend.net);

    $('net_empty').style.display = labels.length ? 'none' : 'block';

    destroyChart('net');
    if (!labels.length) return;

    const ctx = getCtx('chart_net');
    if (!ctx) return;

    state.charts.net = new Chart(ctx, {
      type: 'line',
      plugins: [ValueLabelPlugin],
      data: {
        labels,
        datasets: [
          { label: 'Sales', data: sales, tension: 0.35 },
          { label: 'Returns', data: returns, tension: 0.35, borderDash: [6, 6] },
          { label: 'Net', data: net, tension: 0.35 }
        ]
      },
      options: {
        responsive: true,
        plugins: { legend: { position: 'top' }, valueLabels: { formatter: (v) => fmtSAR(v), hideZero: true } },
        scales: { y: { beginAtZero: true } }
      }
    });
  }

  function renderSalesmanChart(rows) {
    rows = safeArray(rows);
    $('salesman_empty').style.display = rows.length ? 'none' : 'block';

    destroyChart('salesman');
    if (!rows.length) return;

    const labels = rows.map(r => r.salesman_name || r.salesman_user || '-');
    const qty = rows.map(r => Number(r.qty || 0));
    const amt = rows.map(r => Number(r.amount || 0));

    const ctx = getCtx('chart_salesman');
    if (!ctx) return;

    state.charts.salesman = new Chart(ctx, {
      type: 'bar',
      plugins: [ValueLabelPlugin],
      data: { labels, datasets: [{ label: 'Qty', data: qty }, { label: 'Amount', data: amt }] },
      options: {
        responsive: true,
        plugins: {
          legend: { position: 'top' },
          valueLabels: { formatter: (v, chart, ds) => (ds.label === 'Amount' ? fmtSAR(v) : `${v}`), hideZero: true }
        },
        scales: { y: { beginAtZero: true } }
      }
    });
  }

  function renderItemsChart(rows) {
    rows = safeArray(rows);
    $('items_empty').style.display = rows.length ? 'none' : 'block';

    destroyChart('items');
    if (!rows.length) return;

    const labels = rows.map(r => r.item_name || r.item_code || '-');
    const qty = rows.map(r => Number(r.qty || 0));
    const amt = rows.map(r => Number(r.amount || 0));

    const ctx = getCtx('chart_items');
    if (!ctx) return;

    state.charts.items = new Chart(ctx, {
      type: 'bar',
      plugins: [ValueLabelPlugin],
      data: { labels, datasets: [{ label: 'Qty', data: qty }, { label: 'Amount', data: amt }] },
      options: {
        responsive: true,
        plugins: {
          legend: { position: 'top' },
          valueLabels: { formatter: (v, chart, ds) => (ds.label === 'Amount' ? fmtSAR(v) : `${v}`), hideZero: true }
        },
        scales: { y: { beginAtZero: true } }
      }
    });
  }

  function renderCustomerGroupChart(rows) {
    rows = safeArray(rows);
    $('cg_empty').style.display = rows.length ? 'none' : 'block';

    destroyChart('cg');
    if (!rows.length) return;

    const labels = rows.map(r => r.customer_group || '(Not Set)');
    const qty = rows.map(r => Number(r.qty || 0));
    const amt = rows.map(r => Number(r.amount || 0));

    const ctx = getCtx('chart_cg');
    if (!ctx) return;

    state.charts.cg = new Chart(ctx, {
      type: 'bar',
      plugins: [ValueLabelPlugin],
      data: { labels, datasets: [{ label: 'Qty', data: qty }, { label: 'Amount', data: amt }] },
      options: {
        responsive: true,
        plugins: {
          legend: { position: 'top' },
          valueLabels: { formatter: (v, chart, ds) => (ds.label === 'Amount' ? fmtSAR(v) : `${v}`), hideZero: true }
        },
        scales: { y: { beginAtZero: true } }
      }
    });
  }

  function renderCustomerOutCashChart(rows) {
    rows = safeArray(rows);
    $('cust_empty').style.display = rows.length ? 'none' : 'block';

    destroyChart('cust');
    if (!rows.length) return;

    const labels = rows.map(r => r.customer_name || r.customer || '-');
    const out = rows.map(r => Number(r.outstanding || 0));
    const cash = rows.map(r => Number(r.cash_sales || 0));

    const ctx = getCtx('chart_cust');
    if (!ctx) return;

    state.charts.cust = new Chart(ctx, {
      type: 'bar',
      plugins: [ValueLabelPlugin],
      data: { labels, datasets: [{ label: 'Outstanding', data: out }, { label: 'Cash Sales', data: cash }] },
      options: {
        responsive: true,
        plugins: { legend: { position: 'top' }, valueLabels: { formatter: (v) => fmtSAR(v), hideZero: true } },
        scales: { y: { beginAtZero: true } }
      }
    });
  }

  // ----------------------------
  // Tables
  // ----------------------------
  function renderTable(containerId, rows, keys, headers, opts) {
    const el = $(containerId);
    if (!el) return;

    rows = safeArray(rows);
    if (!rows.length) {
      el.innerHTML = `<div class="ceo-empty">No data</div>`;
      return;
    }

    const thead = headers.map(h => `<th>${h}</th>`).join('');
    const tbody = rows.map(r => {
      return `<tr>${keys.map(k => {
        const v = r[k];
        if ((opts?.amount && k === 'amount') || k === 'total_outstanding' || k === 'outstanding' || k === 'cash_sales') {
          return `<td>${fmtSAR(v)}</td>`;
        }
        return `<td>${escapeHtml(v ?? '')}</td>`;
      }).join('')}</tr>`;
    }).join('');

    el.innerHTML = `
     <table class="${escapeHtml(opts?.tableClass || 'ceo-table')}">
        <thead><tr>${thead}</tr></thead>
        <tbody>${tbody}</tbody>
      </table>
    `;
  }

  function renderTempCreditTable(rows) {
  rows = safeArray(rows);

  const el = document.getElementById('tbl_temp_credit');
  if (!el) return;

  // ✅ Keep dashboard fast & not huge
  const MAX_ROWS = 25;
  const shown = rows.slice(0, MAX_ROWS);

  // ✅ bucket summary chips
  const buckets = { '0-30': 0, '31-60': 0, '61-90': 0, '90+': 0 };
  shown.forEach(r => {
    const b = (r && r.bucket) ? String(r.bucket) : '';
    if (buckets[b] !== undefined) buckets[b] += 1;
  });

  // ✅ collapsed state (persist)
  const key = 'ceo_temp_credit_open';
  const open = (localStorage.getItem(key) || '0') === '1';

  // Build header + chips + body container
  el.innerHTML = `
    <div class="ceo-collapse" id="temp_credit_toggle">
      // <h3>Temp Credit Report (Outstanding + Duration)</h3>
      <div class="meta">
        <span>Showing: <b>${shown.length}</b> / ${rows.length}</span>
        <span class="icon"><i class="fa-solid ${open ? 'fa-chevron-up' : 'fa-chevron-down'}"></i></span>
      </div>
    </div>

    <div class="ceo-chips">
      <span class="ceo-chip-pill">0-30: <b>${buckets['0-30']}</b></span>
      <span class="ceo-chip-pill">31-60: <b>${buckets['31-60']}</b></span>
      <span class="ceo-chip-pill">61-90: <b>${buckets['61-90']}</b></span>
      <span class="ceo-chip-pill">90+: <b>${buckets['90+']}</b></span>
    </div>

    <div id="temp_credit_body" style="display:${open ? 'block' : 'none'};">
      <div class="ceo-table-wrap" id="temp_credit_table_wrap"></div>
      <div class="ceo-empty" style="padding-top:10px;">
        Tip: Limited to Top ${MAX_ROWS} customers by outstanding to keep dashboard clean.
      </div>
    </div>
  `;

  // ✅ render your existing table into the wrapper
  renderTable(
    'temp_credit_table_wrap',
    shown,
    ['customer_name', 'territory', 'customer_group', 'total_outstanding', 'oldest_unpaid_date', 'max_age_days', 'bucket', 'unpaid_invoices'],
    ['Customer', 'Territory', 'Customer Group', 'Total Outstanding', 'Oldest Unpaid Date', 'Age (Days)', 'Bucket', 'Unpaid Invoices'],
    {
      tableClass: 'ceo-table ceo-table-compact' // ✅ compact table style (your CSS supports it)
    }
  );

  // ✅ toggle open/close
  const toggle = document.getElementById('temp_credit_toggle');
  const body = document.getElementById('temp_credit_body');
  if (toggle && body) {
    toggle.onclick = () => {
      const nowOpen = body.style.display !== 'none';
      body.style.display = nowOpen ? 'none' : 'block';
      localStorage.setItem(key, nowOpen ? '0' : '1');

      const icon = toggle.querySelector('.icon i');
      if (icon) icon.className = `fa-solid ${nowOpen ? 'fa-chevron-down' : 'fa-chevron-up'}`;
    };
  }
}


  // ----------------------------
  // Refresh
  // ----------------------------
  async function refresh() {
    showLoading(true);
    try {
      state.from_date = $('from_date').value;
      state.to_date = $('to_date').value;

      $('module_title').textContent = 'Selling (Sales Performance)';

      const res = await new Promise((resolve, reject) => {
        frappe.call({
          method: API.dashboard,
          args: {
            module: state.module,
            from_date: state.from_date,
            to_date: state.to_date,
            filters: state.filters
          },
          callback: (r) => resolve(r),
          error: (e) => reject(e)
        });
      });

      const data = normalizeDashboardResponse(res);
      renderKPIs(data.kpis || {});
      renderSellingContent(data);
      setLastUpdated();
    } catch (err) {
      $('module_content').innerHTML = `
        <div class="card ceo-panel" style="border-color: rgba(239, 68, 68, .5);">
          <h3 style="color: var(--bad);">Error</h3>
          <div class="ceo-empty">${escapeHtml(err?.message || err?.exc || String(err))}</div>
        </div>
      `;
    } finally {
      showLoading(false);
    }
  }

  // ----------------------------
  // Theme
  // ----------------------------
  function initTheme() {
    const root = $('ceoRoot');
    const saved = localStorage.getItem('ceo_theme') || 'light';
    root.setAttribute('data-theme', saved);

    const btn = $('btn_theme');
    const setIcon = () => {
      const dark = root.getAttribute('data-theme') === 'dark';
      btn.innerHTML = dark ? `<i class="fa-solid fa-sun"></i>` : `<i class="fa-solid fa-moon"></i>`;
    };
    setIcon();

    btn.onclick = () => {
      const current = root.getAttribute('data-theme');
      const next = current === 'dark' ? 'light' : 'dark';
      root.setAttribute('data-theme', next);
      localStorage.setItem('ceo_theme', next);
      setIcon();
    };
  }

  // ----------------------------
  // Init
  // ----------------------------
  async function init() {
    initTheme();
    setDefaultDates();

    $('range').addEventListener('change', async (e) => {
      const v = e.target.value;
      if (v !== 'custom') applyRangePreset(v);
      await refresh();
    });

    $('btn_refresh').addEventListener('click', refresh);

    // initial filter options
    const opts = await loadFilterOptions();
    renderFiltersCard(opts);

    await refresh();
  }

  frappe.ready(init);
})();








// (() => {
//   const API = {
//     dashboard: 'ajial_exec_report.api.ceo_dashboard.get_dashboard',
//     filters: 'ajial_exec_report.api.ceo_dashboard.get_filter_options'
//   };

//   const DEFAULT_ITEM_GROUP = '';

//   let state = {
//     module: 'selling',
//     from_date: null,
//     to_date: null,
//     filters: {
//       territory: '',
//       salesman_user: '',
//       customer_group: '',
//       item_group: DEFAULT_ITEM_GROUP
//     },
//     charts: {}
//   };

//   const $ = (id) => document.getElementById(id);

//   function showLoading(on) {
//     const el = $('loadingOverlay');
//     if (el) el.style.display = on ? 'flex' : 'none';
//   }

//   function fmtSAR(v) {
//     const n = Number(v || 0);
//     return `SAR ${n.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
//   }

//   function safeArray(x) {
//     return Array.isArray(x) ? x : [];
//   }

//   function escapeHtml(s) {
//     return String(s ?? '')
//       .replaceAll('&', '&amp;')
//       .replaceAll('<', '&lt;')
//       .replaceAll('>', '&gt;')
//       .replaceAll('"', '&quot;')
//       .replaceAll("'", '&#039;');
//   }

//   function destroyChart(key) {
//     if (state.charts[key]) {
//       state.charts[key].destroy();
//       state.charts[key] = null;
//     }
//   }

//   function setLastUpdated() {
//     const el = $('last_updated');
//     if (!el) return;
//     el.textContent = `Last updated: ${new Date().toLocaleString()}`;
//   }

//   function getCtx(id) {
//     const el = $(id);
//     if (!el) return null;
//     return el.getContext('2d');
//   }

//   // ----------------------------
//   // Normalize Response
//   // ----------------------------
//   function normalizeDashboardResponse(res) {
//     const data = res?.message || res || {};

//     const thisTrend = safeArray(data?.trend?.this);
//     const prevTrend = safeArray(data?.trend?.previous);

//     const labels = thisTrend.map(r => String(r.date || ''));
//     const current = thisTrend.map(r => Number(r.amount || 0));
//     const previous = prevTrend.map(r => Number(r.amount || 0));

//     const byTerr = safeArray(data.sales_by_territory);
//     const terrLabels = byTerr.map(r => r.territory || '(Not Set)');
//     const terrValues = byTerr.map(r => Number(r.amount || 0));

//     const byMonth = safeArray(data.sales_by_month);
//     const monthLabels = byMonth.map(r => String(r.month || ''));
//     const monthValues = byMonth.map(r => Number(r.amount || 0));

//     const byWeekday = safeArray(data.sales_by_weekday);
//     const weekdayLabels = byWeekday.map(r => String(r.day || r.dow || ''));
//     const weekdayValues = byWeekday.map(r => Number(r.amount || 0));

//     const byPay = safeArray(data.sales_by_payment_mode);
//     const payLabels = byPay.map(r => String(r.mode_of_payment || '(Not Set)'));
//     const payValues = byPay.map(r => Number(r.amount || 0));

//     const returnsTrend = safeArray(data.returns_trend);
//     const returnsLabels = returnsTrend.map(r => String(r.date || ''));
//     const returnsValues = returnsTrend.map(r => Number(r.amount || 0));

//     const netTrend = safeArray(data.net_trend);
//     const netLabels = netTrend.map(r => String(r.date || ''));
//     const netSales = netTrend.map(r => Number(r.sales || 0));
//     const netReturns = netTrend.map(r => Number(r.returns || 0));
//     const netNet = netTrend.map(r => Number(r.net || 0));

//     // NEW datasets
//     const salesmanRows = safeArray(data.salesman_qty_amount);
//     const itemRows = safeArray(data.item_qty_amount);
//     const cgRows = safeArray(data.customer_group_qty_amount);
//     const custOC = safeArray(data.customer_outstanding_cash_sales);

//     return {
//       kpis: data.kpis || {},
//       trend: { labels, current, previous },
//       sales_by_territory: { labels: terrLabels, values: terrValues },

//       top_customers: safeArray(data.top_customers),
//       top_items: safeArray(data.top_items),

//       sales_by_month: { labels: monthLabels, values: monthValues },
//       sales_by_weekday: { labels: weekdayLabels, values: weekdayValues },
//       sales_by_payment_mode: { labels: payLabels, values: payValues },

//       returns_trend: { labels: returnsLabels, values: returnsValues },
//       net_trend: { labels: netLabels, sales: netSales, returns: netReturns, net: netNet },

//       // NEW
//       salesman_qty_amount: salesmanRows,
//       item_qty_amount: itemRows,
//       customer_group_qty_amount: cgRows,
//       customer_outstanding_cash_sales: custOC,

//       note: data.note || ''
//     };
//   }

//   // ----------------------------
//   // Date defaults
//   // ----------------------------
//   function setDefaultDates() {
//     const today = new Date();
//     const yyyy = today.getFullYear();
//     const mm = String(today.getMonth() + 1).padStart(2, '0');
//     const dd = String(today.getDate()).padStart(2, '0');

//     const first = new Date(yyyy, today.getMonth(), 1);
//     const fmm = String(first.getMonth() + 1).padStart(2, '0');
//     const fdd = String(first.getDate()).padStart(2, '0');

//     $('from_date').value = `${first.getFullYear()}-${fmm}-${fdd}`;
//     $('to_date').value = `${yyyy}-${mm}-${dd}`;

//     state.from_date = $('from_date').value;
//     state.to_date = $('to_date').value;
//   }

//   function applyRangePreset(range) {
//     const now = new Date();
//     let from = new Date(now);
//     let to = new Date(now);

//     if (range === 'today') {
//     } else if (range === 'this_week') {
//       const day = now.getDay();
//       const diff = (day === 0 ? 6 : day - 1);
//       from.setDate(now.getDate() - diff);
//     } else if (range === 'this_month') {
//       from = new Date(now.getFullYear(), now.getMonth(), 1);
//     } else if (range === 'this_year') {
//       from = new Date(now.getFullYear(), 0, 1);
//     } else {
//       return;
//     }

//     const toISO = (d) => d.toISOString().slice(0, 10);
//     $('from_date').value = toISO(from);
//     $('to_date').value = toISO(to);

//     state.from_date = $('from_date').value;
//     state.to_date = $('to_date').value;
//   }

//   // ----------------------------
//   // Filters
//   // ----------------------------
//   async function loadFilterOptions() {
//     return new Promise((resolve) => {
//       frappe.call({
//         method: API.filters,
//         args: { module: state.module },
//         callback: (r) => resolve(r?.message || {})
//       });
//     });
//   }

//   function renderFiltersCard(options) {
//     const card = $('filters_card');
//     if (!card) return;

//     const territories = safeArray(options.territories);
//     const salesman_users = safeArray(options.salesman_users);
//     const customer_groups = safeArray(options.customer_groups);

//     card.innerHTML = `
//       <div class="ceo-filters-grid">
//         <div class="ceo-field">
//           <label>Territory</label>
//           <select id="flt_territory" class="ceo-select">
//             <option value="">All Territories</option>
//             ${territories.map(x => `<option value="${escapeHtml(x.value)}">${escapeHtml(x.label)}</option>`).join('')}
//           </select>
//         </div>

//         <div class="ceo-field">
//           <label>Salesman</label>
//           <select id="flt_salesman_user" class="ceo-select">
//             <option value="">All Salesmen</option>
//             ${salesman_users.map(x => `<option value="${escapeHtml(x.value)}">${escapeHtml(x.label)}</option>`).join('')}
//           </select>
//         </div>

//         <div class="ceo-field">
//           <label>Customer Group</label>
//           <select id="flt_customer_group" class="ceo-select">
//             <option value="">All Customer Groups</option>
//             ${customer_groups.map(x => `<option value="${escapeHtml(x.value)}">${escapeHtml(x.label)}</option>`).join('')}
//           </select>
//         </div>

//         <div class="ceo-actions">
//           ${DEFAULT_ITEM_GROUP ? `<div class="ceo-chip">Item Group fixed: <b style="margin-left:6px;">${escapeHtml(DEFAULT_ITEM_GROUP)}</b></div>` : ``}
//           <button id="btn_apply_filters" class="ceo-btn ceo-btn-primary">
//             <i class="fa-solid fa-filter"></i> Apply
//           </button>
//           <button id="btn_reset_filters" class="ceo-btn">
//             <i class="fa-solid fa-xmark"></i> Reset
//           </button>
//         </div>
//       </div>
//     `;

//     $('flt_territory').value = state.filters.territory || '';
//     $('flt_salesman_user').value = state.filters.salesman_user || '';
//     $('flt_customer_group').value = state.filters.customer_group || '';

//     $('btn_apply_filters').onclick = async () => {
//       state.filters.territory = $('flt_territory').value || '';
//       state.filters.salesman_user = $('flt_salesman_user').value || '';
//       state.filters.customer_group = $('flt_customer_group').value || '';
//       state.filters.item_group = DEFAULT_ITEM_GROUP || '';
//       await refresh();
//     };

//     $('btn_reset_filters').onclick = async () => {
//       state.filters = { territory: '', salesman_user: '', customer_group: '', item_group: DEFAULT_ITEM_GROUP || '' };
//       renderFiltersCard(options);
//       await refresh();
//     };
//   }

//   // ----------------------------
//   // KPI
//   // ----------------------------
//   function badgePct(pct) {
//     if (pct === null || pct === undefined || pct === '') return '';
//     const n = Number(pct || 0);
//     const cls = n >= 0 ? 'good' : 'bad';
//     return `<span class="badge ${cls}">${n >= 0 ? '+' : ''}${n.toFixed(1)}%</span>`;
//   }

//   function kpiCard(label, value, sub, badgeHtml) {
//     return `
//       <div class="card ceo-kpi">
//         <div class="label">${label}</div>
//         <div class="value">${value}</div>
//         <div class="sub">
//           <span>${sub || ''}</span>
//           ${badgeHtml || ''}
//         </div>
//       </div>
//     `;
//   }

//   function renderKPIs(kpis) {
//     const row = $('kpi_row');
//     if (!row) return;

//     row.innerHTML = `
//       ${kpiCard('Gross Sales', fmtSAR(kpis.gross_sales || 0), `Returns: ${fmtSAR(kpis.returns || 0)}`, badgePct(kpis.pct_change))}
//       ${kpiCard('Net Sales', fmtSAR(kpis.net_sales || 0), `Prev: ${fmtSAR(kpis.prev_sales || 0)}`, '')}
//       ${kpiCard('Invoices', `${kpis.invoices || 0}`, `Avg: ${fmtSAR(kpis.avg_invoice || 0)}`, '')}
//       ${kpiCard('Top Salesman', `${escapeHtml(kpis.top_salesman || '-')}`, `${fmtSAR(kpis.top_salesman_amount || 0)}`, '')}
//       ${kpiCard('Top Territory', `${escapeHtml(kpis.top_territory || '-')}`, ``, '')}
//     `;
//   }

//   // ----------------------------
//   // Selling Content (adds new diagrams)
//   // ----------------------------
//   function renderSellingContent(data) {
//     const wrap = $('module_content');
//     if (!wrap) return;

//     wrap.innerHTML = `
//       <div class="card ceo-panel">
//         <h3>Sales Trend (This vs Previous)</h3>
//         <canvas id="chart_trend" height="140"></canvas>
//         <div id="trend_empty" class="ceo-empty" style="display:none;">No trend data for selected period.</div>
//       </div>

//       <div class="card ceo-panel">
//         <h3>Sales by Territory</h3>
//         <canvas id="chart_territory" height="140"></canvas>
//         <div id="territory_empty" class="ceo-empty" style="display:none;">No territory data.</div>
//       </div>

//       <div class="card ceo-panel">
//         <h3>Sales by Month</h3>
//         <canvas id="chart_month" height="140"></canvas>
//         <div id="month_empty" class="ceo-empty" style="display:none;">No monthly data.</div>
//       </div>

//       <div class="card ceo-panel">
//         <h3>Sales by Weekday</h3>
//         <canvas id="chart_weekday" height="140"></canvas>
//         <div id="weekday_empty" class="ceo-empty" style="display:none;">No weekday data.</div>
//       </div>

//       <div class="card ceo-panel">
//         <h3>Sales by Payment Mode (Smaller)</h3>
//         <div style="height:220px; max-height:220px;">
//           <canvas id="chart_paymode"></canvas>
//         </div>
//         <div id="paymode_empty" class="ceo-empty" style="display:none;">
//           No payment-mode data (POS payments required).
//         </div>
//       </div>

//       <div class="card ceo-panel">
//         <h3>Returns & Net Trend</h3>
//         <canvas id="chart_net" height="140"></canvas>
//         <div id="net_empty" class="ceo-empty" style="display:none;">No net/returns trend.</div>
//       </div>

//       <div class="card ceo-panel">
//         <h3>Salesman Wise (Qty & Amount)</h3>
//         <canvas id="chart_salesman_qty_amt" height="160"></canvas>
//         <div id="salesman_qty_amt_empty" class="ceo-empty" style="display:none;">No data.</div>
//       </div>

//       <div class="card ceo-panel">
//         <h3>Item Wise (Qty & Amount)</h3>
//         <canvas id="chart_item_qty_amt" height="160"></canvas>
//         <div id="item_qty_amt_empty" class="ceo-empty" style="display:none;">No data.</div>
//       </div>

//       <div class="card ceo-panel">
//         <h3>Customer Group (Qty & Amount)</h3>
//         <canvas id="chart_cg_qty_amt" height="160"></canvas>
//         <div id="cg_qty_amt_empty" class="ceo-empty" style="display:none;">No data.</div>
//       </div>

//       <div class="card ceo-panel">
//         <h3>Customer Wise (Outstanding vs Cash Sales)</h3>
//         <canvas id="chart_customer_out_cash" height="160"></canvas>
//         <div id="cust_out_cash_empty" class="ceo-empty" style="display:none;">No data.</div>
//       </div>

//       <div class="card ceo-panel" style="grid-column: 1 / span 1;">
//         <h3>Top 10 Customers</h3>
//         <div id="tbl_customers"></div>
//       </div>

//       <div class="card ceo-panel" style="grid-column: 2 / span 1;">
//         <h3>Top 10 Items</h3>
//         <div id="tbl_items"></div>
//       </div>
//     `;

//     renderTrendChart(data.trend);
//     renderTerritoryChart(data.sales_by_territory);
//     renderMonthChart(data.sales_by_month);
//     renderWeekdayChart(data.sales_by_weekday);
//     renderPayModeChart(data.sales_by_payment_mode);
//     renderNetChart(data.net_trend, data.returns_trend);

//     renderSalesmanQtyAmtChart(data.salesman_qty_amount);
//     renderItemQtyAmtChart(data.item_qty_amount);
//     renderCustomerGroupQtyAmtChart(data.customer_group_qty_amount);
//     renderCustomerOutCashChart(data.customer_outstanding_cash_sales);

//     renderTable('tbl_customers', data.top_customers, ['customer', 'amount'], ['Customer', 'Amount (SAR)']);
//     renderTable('tbl_items', data.top_items, ['item', 'qty', 'amount'], ['Item', 'Qty', 'Amount (SAR)']);
//   }

//   // ----------------------------
//   // Charts
//   // ----------------------------
//   function renderTrendChart(trend) {
//     const labels = safeArray(trend.labels);
//     const current = safeArray(trend.current);
//     const previous = safeArray(trend.previous);

//     $('trend_empty').style.display = labels.length ? 'none' : 'block';

//     destroyChart('trend');
//     if (!labels.length) return;

//     const ctx = getCtx('chart_trend');
//     if (!ctx) return;

//     state.charts.trend = new Chart(ctx, {
//       type: 'line',
//       data: {
//         labels,
//         datasets: [
//           { label: 'Current', data: current, tension: 0.35 },
//           { label: 'Previous', data: previous, tension: 0.35, borderDash: [6, 6] }
//         ]
//       },
//       options: { responsive: true, plugins: { legend: { position: 'top' } }, scales: { y: { beginAtZero: true } } }
//     });
//   }

//   function renderTerritoryChart(obj) {
//     const labels = safeArray(obj.labels);
//     const values = safeArray(obj.values);

//     $('territory_empty').style.display = labels.length ? 'none' : 'block';

//     destroyChart('territory');
//     if (!labels.length) return;

//     const ctx = getCtx('chart_territory');
//     if (!ctx) return;

//     state.charts.territory = new Chart(ctx, {
//       type: 'bar',
//       data: { labels, datasets: [{ label: 'Sales', data: values }] },
//       options: { responsive: true, plugins: { legend: { display: false } }, scales: { y: { beginAtZero: true } } }
//     });
//   }

//   function renderMonthChart(obj) {
//     const labels = safeArray(obj.labels);
//     const values = safeArray(obj.values);

//     $('month_empty').style.display = labels.length ? 'none' : 'block';

//     destroyChart('month');
//     if (!labels.length) return;

//     const ctx = getCtx('chart_month');
//     if (!ctx) return;

//     state.charts.month = new Chart(ctx, {
//       type: 'bar',
//       data: { labels, datasets: [{ label: 'Sales', data: values }] },
//       options: { responsive: true, plugins: { legend: { display: false } }, scales: { y: { beginAtZero: true } } }
//     });
//   }

//   function renderWeekdayChart(obj) {
//     const labels = safeArray(obj.labels);
//     const values = safeArray(obj.values);

//     $('weekday_empty').style.display = labels.length ? 'none' : 'block';

//     destroyChart('weekday');
//     if (!labels.length) return;

//     const ctx = getCtx('chart_weekday');
//     if (!ctx) return;

//     state.charts.weekday = new Chart(ctx, {
//       type: 'bar',
//       data: { labels, datasets: [{ label: 'Sales', data: values }] },
//       options: { responsive: true, plugins: { legend: { display: false } }, scales: { y: { beginAtZero: true } } }
//     });
//   }

//   // ✅ FIX BIG PIE: doughnut + fixed height + smaller radius + better legend
//   function renderPayModeChart(obj) {
//     const labels = safeArray(obj.labels);
//     const values = safeArray(obj.values);

//     $('paymode_empty').style.display = labels.length ? 'none' : 'block';

//     destroyChart('paymode');
//     if (!labels.length) return;

//     const ctx = getCtx('chart_paymode');
//     if (!ctx) return;

//     state.charts.paymode = new Chart(ctx, {
//       type: 'doughnut',
//       data: { labels, datasets: [{ data: values, radius: '80%' }] },
//       options: {
//         responsive: true,
//         maintainAspectRatio: false,
//         cutout: '60%',
//         plugins: {
//           legend: {
//             position: 'top',
//             labels: { boxWidth: 12, boxHeight: 12 }
//           }
//         }
//       }
//     });
//   }

//   function renderNetChart(netTrend, returnsTrend) {
//     const labels = safeArray(netTrend.labels);
//     const sales = safeArray(netTrend.sales);
//     const returns = safeArray(netTrend.returns);
//     const net = safeArray(netTrend.net);

//     const empty = labels.length === 0;
//     $('net_empty').style.display = empty ? 'block' : 'none';

//     destroyChart('net');
//     if (empty) return;

//     const ctx = getCtx('chart_net');
//     if (!ctx) return;

//     state.charts.net = new Chart(ctx, {
//       type: 'line',
//       data: {
//         labels,
//         datasets: [
//           { label: 'Sales', data: sales, tension: 0.35 },
//           { label: 'Returns', data: returns, tension: 0.35, borderDash: [6, 6] },
//           { label: 'Net', data: net, tension: 0.35 }
//         ]
//       },
//       options: { responsive: true, plugins: { legend: { position: 'top' } }, scales: { y: { beginAtZero: true } } }
//     });
//   }

//   // NEW: Salesman Qty/Amount (dual bar)
//   function renderSalesmanQtyAmtChart(rows) {
//     rows = safeArray(rows);
//     $('salesman_qty_amt_empty').style.display = rows.length ? 'none' : 'block';

//     destroyChart('salesman_qty_amt');
//     if (!rows.length) return;

//     const labels = rows.map(r => r.salesman_name || r.salesman_user || '-');
//     const qty = rows.map(r => Number(r.qty || 0));
//     const amt = rows.map(r => Number(r.amount || 0));

//     const ctx = getCtx('chart_salesman_qty_amt');
//     if (!ctx) return;

//     state.charts.salesman_qty_amt = new Chart(ctx, {
//       type: 'bar',
//       data: {
//         labels,
//         datasets: [
//           { label: 'Qty', data: qty },
//           { label: 'Amount', data: amt }
//         ]
//       },
//       options: { responsive: true, plugins: { legend: { position: 'top' } }, scales: { y: { beginAtZero: true } } }
//     });
//   }

//   // NEW: Item Qty/Amount (dual bar)
//   function renderItemQtyAmtChart(rows) {
//     rows = safeArray(rows);
//     $('item_qty_amt_empty').style.display = rows.length ? 'none' : 'block';

//     destroyChart('item_qty_amt');
//     if (!rows.length) return;

//     const labels = rows.map(r => r.item_name || r.item_code || '-');
//     const qty = rows.map(r => Number(r.qty || 0));
//     const amt = rows.map(r => Number(r.amount || 0));

//     const ctx = getCtx('chart_item_qty_amt');
//     if (!ctx) return;

//     state.charts.item_qty_amt = new Chart(ctx, {
//       type: 'bar',
//       data: { labels, datasets: [{ label: 'Qty', data: qty }, { label: 'Amount', data: amt }] },
//       options: { responsive: true, plugins: { legend: { position: 'top' } }, scales: { y: { beginAtZero: true } } }
//     });
//   }

//   // NEW: Customer Group Qty/Amount
//   function renderCustomerGroupQtyAmtChart(rows) {
//     rows = safeArray(rows);
//     $('cg_qty_amt_empty').style.display = rows.length ? 'none' : 'block';

//     destroyChart('cg_qty_amt');
//     if (!rows.length) return;

//     const labels = rows.map(r => r.customer_group || '(Not Set)');
//     const qty = rows.map(r => Number(r.qty || 0));
//     const amt = rows.map(r => Number(r.amount || 0));

//     const ctx = getCtx('chart_cg_qty_amt');
//     if (!ctx) return;

//     state.charts.cg_qty_amt = new Chart(ctx, {
//       type: 'bar',
//       data: { labels, datasets: [{ label: 'Qty', data: qty }, { label: 'Amount', data: amt }] },
//       options: { responsive: true, plugins: { legend: { position: 'top' } }, scales: { y: { beginAtZero: true } } }
//     });
//   }

//   // NEW: Customer Outstanding vs Cash Sales
//   function renderCustomerOutCashChart(rows) {
//     rows = safeArray(rows);
//     $('cust_out_cash_empty').style.display = rows.length ? 'none' : 'block';

//     destroyChart('cust_out_cash');
//     if (!rows.length) return;

//     const labels = rows.map(r => r.customer || '-');
//     const out = rows.map(r => Number(r.outstanding || 0));
//     const cash = rows.map(r => Number(r.cash_sales || 0));

//     const ctx = getCtx('chart_customer_out_cash');
//     if (!ctx) return;

//     state.charts.cust_out_cash = new Chart(ctx, {
//       type: 'bar',
//       data: { labels, datasets: [{ label: 'Outstanding', data: out }, { label: 'Cash Sales', data: cash }] },
//       options: { responsive: true, plugins: { legend: { position: 'top' } }, scales: { y: { beginAtZero: true } } }
//     });
//   }

//   function renderTable(containerId, rows, keys, headers) {
//     const el = $(containerId);
//     if (!el) return;

//     rows = safeArray(rows);
//     if (!rows.length) {
//       el.innerHTML = `<div class="ceo-empty">No data</div>`;
//       return;
//     }

//     const thead = headers.map(h => `<th>${h}</th>`).join('');
//     const tbody = rows.map(r => {
//       return `<tr>${keys.map(k => {
//         const v = r[k];
//         if (k === 'amount') return `<td>${fmtSAR(v)}</td>`;
//         return `<td>${escapeHtml(v ?? '')}</td>`;
//       }).join('')}</tr>`;
//     }).join('');

//     el.innerHTML = `
//       <table class="ceo-table">
//         <thead><tr>${thead}</tr></thead>
//         <tbody>${tbody}</tbody>
//       </table>
//     `;
//   }

//   // ----------------------------
//   // Refresh
//   // ----------------------------
//   async function refresh() {
//     showLoading(true);
//     try {
//       state.from_date = $('from_date').value;
//       state.to_date = $('to_date').value;

//       $('module_title').textContent =
//         state.module === 'selling' ? 'Selling (Sales Performance)' :
//         state.module === 'buying' ? 'Buying (Purchase Performance)' :
//         state.module === 'stock' ? 'Stock (Inventory Overview)' :
//         state.module === 'finance' ? 'Finance (Financial Overview)' :
//         'HR (Coming Soon)';

//       const res = await new Promise((resolve, reject) => {
//         frappe.call({
//           method: API.dashboard,
//           args: {
//             module: state.module,
//             from_date: state.from_date,
//             to_date: state.to_date,
//             filters: state.filters
//           },
//           callback: (r) => resolve(r),
//           error: (e) => reject(e)
//         });
//       });

//       const data = normalizeDashboardResponse(res);

//       renderKPIs(data.kpis || {});
//       if (state.module === 'selling') {
//         renderSellingContent(data);
//       } else {
//         $('module_content').innerHTML = `
//           <div class="card ceo-panel">
//             <h3>${escapeHtml(state.module)} Module</h3>
//             <div class="ceo-empty">Backend response received. UI renderer coming next.</div>
//             <pre style="margin-top:12px; max-height:320px; overflow:auto; font-size:12px;">${escapeHtml(JSON.stringify(res?.message || {}, null, 2))}</pre>
//           </div>
//         `;
//       }

//       setLastUpdated();
//     } catch (err) {
//       $('module_content').innerHTML = `
//         <div class="card ceo-panel" style="border-color: rgba(239, 68, 68, .5);">
//           <h3 style="color: var(--bad);">Error loading ${escapeHtml(state.module)}</h3>
//           <div class="ceo-empty">${escapeHtml(err?.message || err?.exc || String(err))}</div>
//         </div>
//       `;
//     } finally {
//       showLoading(false);
//     }
//   }

//   // ----------------------------
//   // Theme
//   // ----------------------------
//   function initTheme() {
//     const root = $('ceoRoot');
//     const saved = localStorage.getItem('ceo_theme') || 'light';
//     root.setAttribute('data-theme', saved);

//     const btn = $('btn_theme');
//     const setIcon = () => {
//       const dark = root.getAttribute('data-theme') === 'dark';
//       btn.innerHTML = dark ? `<i class="fa-solid fa-sun"></i>` : `<i class="fa-solid fa-moon"></i>`;
//     };
//     setIcon();

//     btn.onclick = () => {
//       const current = root.getAttribute('data-theme');
//       const next = current === 'dark' ? 'light' : 'dark';
//       root.setAttribute('data-theme', next);
//       localStorage.setItem('ceo_theme', next);
//       setIcon();
//     };
//   }

//   // ----------------------------
//   // Init
//   // ----------------------------
//   async function init() {
//     initTheme();
//     setDefaultDates();

//     $('range').addEventListener('change', async (e) => {
//       const v = e.target.value;
//       if (v !== 'custom') applyRangePreset(v);
//       await refresh();
//     });

//     $('btn_refresh').addEventListener('click', refresh);

//     document.querySelectorAll('.ceo-tab').forEach(btn => {
//       btn.addEventListener('click', async () => {
//         document.querySelectorAll('.ceo-tab').forEach(b => b.classList.remove('active'));
//         btn.classList.add('active');
//         state.module = btn.getAttribute('data-module');

//         const opts = await loadFilterOptions();
//         renderFiltersCard(opts);
//         await refresh();
//       });
//     });

//     const opts = await loadFilterOptions();
//     renderFiltersCard(opts);
//     await refresh();
//   }

//   frappe.ready(init);
// })();






// (() => {
//   // ----------------------------
//   // Config
//   // ----------------------------
//   const API = {
//     dashboard: 'ajial_exec_report.api.ceo_dashboard.get_dashboard',
//     filters: 'ajial_exec_report.api.ceo_dashboard.get_filter_options'
//   };

//   // ⚠️ If you want item_group fixed, keep it. Otherwise set to '' to avoid hiding data.
//   const DEFAULT_ITEM_GROUP = ''; // '02-Products';

//   let state = {
//     module: 'selling',
//     from_date: null,
//     to_date: null,
//     filters: {
//       territory: '',
//       salesman_user: '',     // ✅ FIXED KEY (backend expects salesman_user)
//       customer_group: '',
//       item_group: DEFAULT_ITEM_GROUP
//     },
//     charts: {} // chart instances
//   };

//   // ----------------------------
//   // Helpers
//   // ----------------------------
//   const $ = (id) => document.getElementById(id);

//   function showLoading(on) {
//     const el = $('loadingOverlay');
//     if (el) el.style.display = on ? 'flex' : 'none';
//   }

//   function fmtSAR(v) {
//     const n = Number(v || 0);
//     return `SAR ${n.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
//   }

//   function safeArray(x) {
//     return Array.isArray(x) ? x : [];
//   }

//   function escapeHtml(s) {
//     return String(s ?? '')
//       .replaceAll('&', '&amp;')
//       .replaceAll('<', '&lt;')
//       .replaceAll('>', '&gt;')
//       .replaceAll('"', '&quot;')
//       .replaceAll("'", '&#039;');
//   }

//   function destroyChart(key) {
//     if (state.charts[key]) {
//       state.charts[key].destroy();
//       state.charts[key] = null;
//     }
//   }

//   function setLastUpdated() {
//     const el = $('last_updated');
//     if (!el) return;
//     const now = new Date();
//     el.textContent = `Last updated: ${now.toLocaleString()}`;
//   }

//   function getCanvasCtx(id) {
//     const el = $(id);
//     if (!el) return null;
//     return el.getContext('2d');
//   }

//   // ----------------------------
//   // Normalize Backend Response (MATCHES selling.py)
//   // ----------------------------
//   function normalizeDashboardResponse(res) {
//     const data = res?.message || res || {};

//     // trend.this / trend.previous are list of {date, amount}
//     const thisTrend = safeArray(data?.trend?.this);
//     const prevTrend = safeArray(data?.trend?.previous);

//     const labels = thisTrend.map(r => String(r.date || ''));
//     const current = thisTrend.map(r => Number(r.amount || 0));
//     const previous = prevTrend.map(r => Number(r.amount || 0));

//     // sales_by_territory is list of {territory, amount}
//     const byTerr = safeArray(data.sales_by_territory);
//     const terrLabels = byTerr.map(r => r.territory || '(Not Set)');
//     const terrValues = byTerr.map(r => Number(r.amount || 0));

//     // NEW: sales_by_month [{month, amount}]
//     const byMonth = safeArray(data.sales_by_month);
//     const monthLabels = byMonth.map(r => String(r.month || ''));
//     const monthValues = byMonth.map(r => Number(r.amount || 0));

//     // NEW: sales_by_weekday [{day, dow, amount}]
//     const byWeekday = safeArray(data.sales_by_weekday);
//     const weekdayLabels = byWeekday.map(r => String(r.day || r.dow || ''));
//     const weekdayValues = byWeekday.map(r => Number(r.amount || 0));

//     // NEW: sales_by_payment_mode [{mode_of_payment, amount}]
//     const byPay = safeArray(data.sales_by_payment_mode);
//     const payLabels = byPay.map(r => String(r.mode_of_payment || '(Not Set)'));
//     const payValues = byPay.map(r => Number(r.amount || 0));

//     // NEW: returns_trend [{date, amount}]
//     const returnsTrend = safeArray(data.returns_trend);
//     const returnsLabels = returnsTrend.map(r => String(r.date || ''));
//     const returnsValues = returnsTrend.map(r => Number(r.amount || 0));

//     // NEW: net_trend [{date, sales, returns, net}]
//     const netTrend = safeArray(data.net_trend);
//     const netLabels = netTrend.map(r => String(r.date || ''));
//     const netSales = netTrend.map(r => Number(r.sales || 0));
//     const netReturns = netTrend.map(r => Number(r.returns || 0));
//     const netNet = netTrend.map(r => Number(r.net || 0));

//     return {
//       kpis: data.kpis || {},

//       trend: { labels, current, previous },
//       sales_by_territory: { labels: terrLabels, values: terrValues },

//       // existing tables
//       top_customers: safeArray(data.top_customers),
//       top_items: safeArray(data.top_items),

//       // NEW graphs datasets
//       sales_by_month: { labels: monthLabels, values: monthValues },
//       sales_by_weekday: { labels: weekdayLabels, values: weekdayValues },
//       sales_by_payment_mode: { labels: payLabels, values: payValues },
//       returns_trend: { labels: returnsLabels, values: returnsValues },
//       net_trend: { labels: netLabels, sales: netSales, returns: netReturns, net: netNet },

//       note: data.note || '',
//       raw: data
//     };
//   }

//   // ----------------------------
//   // Date range
//   // ----------------------------
//   function setDefaultDates() {
//     const today = new Date();
//     const yyyy = today.getFullYear();
//     const mm = String(today.getMonth() + 1).padStart(2, '0');
//     const dd = String(today.getDate()).padStart(2, '0');

//     const first = new Date(yyyy, today.getMonth(), 1);
//     const fmm = String(first.getMonth() + 1).padStart(2, '0');
//     const fdd = String(first.getDate()).padStart(2, '0');

//     $('from_date').value = `${first.getFullYear()}-${fmm}-${fdd}`;
//     $('to_date').value = `${yyyy}-${mm}-${dd}`;

//     state.from_date = $('from_date').value;
//     state.to_date = $('to_date').value;
//   }

//   function applyRangePreset(range) {
//     const now = new Date();
//     let from = new Date(now);
//     let to = new Date(now);

//     if (range === 'today') {
//       // same day
//     } else if (range === 'this_week') {
//       const day = now.getDay(); // 0 sun
//       const diff = (day === 0 ? 6 : day - 1); // monday start
//       from.setDate(now.getDate() - diff);
//     } else if (range === 'this_month') {
//       from = new Date(now.getFullYear(), now.getMonth(), 1);
//     } else if (range === 'this_year') {
//       from = new Date(now.getFullYear(), 0, 1);
//     } else {
//       return; // custom -> do nothing
//     }

//     const toISO = (d) => d.toISOString().slice(0, 10);
//     $('from_date').value = toISO(from);
//     $('to_date').value = toISO(to);

//     state.from_date = $('from_date').value;
//     state.to_date = $('to_date').value;
//   }

//   // ----------------------------
//   // Filters UI
//   // ----------------------------
//   async function loadFilterOptions() {
//     return new Promise((resolve) => {
//       frappe.call({
//         method: API.filters,
//         args: { module: state.module },
//         callback: (r) => resolve(r?.message || {})
//       });
//     });
//   }

//   function renderFiltersCard(options) {
//     const card = $('filters_card');
//     if (!card) return;

//     const territories = safeArray(options.territories);
//     const salesman_users = safeArray(options.salesman_users);
//     const customer_groups = safeArray(options.customer_groups);

//     card.innerHTML = `
//       <div class="ceo-filters-grid">
//         <div class="ceo-field">
//           <label>Territory</label>
//           <select id="flt_territory" class="ceo-select">
//             <option value="">All Territories</option>
//             ${territories.map(x => `<option value="${escapeHtml(x.value)}">${escapeHtml(x.label)}</option>`).join('')}
//           </select>
//         </div>

//         <div class="ceo-field">
//           <label>Salesman</label>
//           <select id="flt_salesman_user" class="ceo-select">
//             <option value="">All Salesmen</option>
//             ${salesman_users.map(x => `<option value="${escapeHtml(x.value)}">${escapeHtml(x.label)}</option>`).join('')}
//           </select>
//         </div>

//         <div class="ceo-field">
//           <label>Customer Group</label>
//           <select id="flt_customer_group" class="ceo-select">
//             <option value="">All Customer Groups</option>
//             ${customer_groups.map(x => `<option value="${escapeHtml(x.value)}">${escapeHtml(x.label)}</option>`).join('')}
//           </select>
//         </div>

//         <div class="ceo-actions">
//           ${DEFAULT_ITEM_GROUP ? `<div class="ceo-chip">Item Group fixed: <b style="margin-left:6px;">${escapeHtml(DEFAULT_ITEM_GROUP)}</b></div>` : ``}
//           <button id="btn_apply_filters" class="ceo-btn ceo-btn-primary">
//             <i class="fa-solid fa-filter"></i> Apply
//           </button>
//           <button id="btn_reset_filters" class="ceo-btn">
//             <i class="fa-solid fa-xmark"></i> Reset
//           </button>
//         </div>
//       </div>
//     `;

//     $('flt_territory').value = state.filters.territory || '';
//     $('flt_salesman_user').value = state.filters.salesman_user || '';
//     $('flt_customer_group').value = state.filters.customer_group || '';

//     $('btn_apply_filters').onclick = async () => {
//       state.filters.territory = $('flt_territory').value || '';
//       state.filters.salesman_user = $('flt_salesman_user').value || '';
//       state.filters.customer_group = $('flt_customer_group').value || '';
//       state.filters.item_group = DEFAULT_ITEM_GROUP || '';
//       await refresh();
//     };

//     $('btn_reset_filters').onclick = async () => {
//       state.filters = {
//         territory: '',
//         salesman_user: '',
//         customer_group: '',
//         item_group: DEFAULT_ITEM_GROUP || ''
//       };
//       renderFiltersCard(options);
//       await refresh();
//     };
//   }

//   // ----------------------------
//   // Rendering: KPIs / Charts / Tables
//   // ----------------------------
//   function badgePct(pct) {
//     if (pct === null || pct === undefined || pct === '') return '';
//     const n = Number(pct || 0);
//     const cls = n >= 0 ? 'good' : 'bad';
//     return `<span class="badge ${cls}">${n >= 0 ? '+' : ''}${n.toFixed(1)}%</span>`;
//   }

//   function kpiCard(label, value, sub, badgeHtml) {
//     return `
//       <div class="card ceo-kpi">
//         <div class="label">${label}</div>
//         <div class="value">${value}</div>
//         <div class="sub">
//           <span>${sub || ''}</span>
//           ${badgeHtml || ''}
//         </div>
//       </div>
//     `;
//   }

//   function renderKPIs(kpis) {
//     const row = $('kpi_row');
//     if (!row) return;

//     const gross = kpis.gross_sales || 0;
//     const net = kpis.net_sales || 0;
//     const invoices = kpis.invoices || 0;

//     row.innerHTML = `
//       ${kpiCard('Gross Sales', fmtSAR(gross), `Returns: ${fmtSAR(kpis.returns || 0)}`, badgePct(kpis.pct_change))}
//       ${kpiCard('Net Sales', fmtSAR(net), `Prev: ${fmtSAR(kpis.prev_sales || 0)}`, '')}
//       ${kpiCard('Invoices', `${invoices}`, `Avg: ${fmtSAR(kpis.avg_invoice || 0)}`, '')}
//       ${kpiCard('Top Salesman', `${escapeHtml(kpis.top_salesman || '-')}`, `${fmtSAR(kpis.top_salesman_amount || 0)}`, '')}
//       ${kpiCard('Top Territory', `${escapeHtml(kpis.top_territory || '-')}`, ``, '')}
//     `;
//   }

//   function renderSellingContent(data) {
//     const wrap = $('module_content');
//     if (!wrap) return;

//     // Existing panels + NEW panels appended (no breaking change)
//     wrap.innerHTML = `
//       <div class="card ceo-panel">
//         <h3>Sales Trend (This vs Previous)</h3>
//         <canvas id="chart_trend" height="140"></canvas>
//         <div id="trend_empty" class="ceo-empty" style="display:none;">No trend data for selected period.</div>
//       </div>

//       <div class="card ceo-panel">
//         <h3>Sales by Territory</h3>
//         <canvas id="chart_territory" height="140"></canvas>
//         <div id="territory_empty" class="ceo-empty" style="display:none;">No territory data.</div>
//       </div>

//       <div class="card ceo-panel" style="grid-column: 1 / span 1;">
//         <h3>Top 10 Customers</h3>
//         <div id="tbl_customers"></div>
//       </div>

//       <div class="card ceo-panel" style="grid-column: 2 / span 1;">
//         <h3>Top 10 Items</h3>
//         <div id="tbl_items"></div>
//       </div>

//       <!-- NEW GRAPHS -->
//       <div class="card ceo-panel" style="grid-column: 1 / span 1;">
//         <h3>Sales by Month</h3>
//         <canvas id="chart_month" height="140"></canvas>
//         <div id="month_empty" class="ceo-empty" style="display:none;">No monthly data.</div>
//       </div>

//       <div class="card ceo-panel" style="grid-column: 2 / span 1;">
//         <h3>Sales by Weekday</h3>
//         <canvas id="chart_weekday" height="140"></canvas>
//         <div id="weekday_empty" class="ceo-empty" style="display:none;">No weekday data.</div>
//       </div>

//       <div class="card ceo-panel" style="grid-column: 1 / span 1;">
//         <h3>Sales by Payment Mode</h3>
//         <canvas id="chart_paymode" height="140"></canvas>
//         <div id="paymode_empty" class="ceo-empty" style="display:none;">
//           No payment-mode data. (Tip: this requires Sales Invoice Payment records, usually POS.)
//         </div>
//       </div>

//       <div class="card ceo-panel" style="grid-column: 2 / span 1;">
//         <h3>Returns & Net Trend</h3>
//         <canvas id="chart_net" height="140"></canvas>
//         <div id="net_empty" class="ceo-empty" style="display:none;">No net/returns trend.</div>
//       </div>
//     `;

//     renderTrendChart(data.trend);
//     renderTerritoryChart(data.sales_by_territory);
//     renderTable('tbl_customers', data.top_customers, ['customer', 'amount'], ['Customer', 'Amount (SAR)']);
//     renderTable('tbl_items', data.top_items, ['item', 'qty', 'amount'], ['Item', 'Qty', 'Amount (SAR)']);

//     // NEW charts
//     renderMonthChart(data.sales_by_month);
//     renderWeekdayChart(data.sales_by_weekday);
//     renderPayModeChart(data.sales_by_payment_mode);
//     renderNetChart(data.net_trend, data.returns_trend);
//   }

//   function renderTrendChart(trend) {
//     const labels = safeArray(trend.labels);
//     const current = safeArray(trend.current);
//     const previous = safeArray(trend.previous);

//     const empty = labels.length === 0;
//     $('trend_empty').style.display = empty ? 'block' : 'none';

//     destroyChart('trend');
//     if (empty) return;

//     const ctx = getCanvasCtx('chart_trend');
//     if (!ctx) return;

//     state.charts.trend = new Chart(ctx, {
//       type: 'line',
//       data: {
//         labels,
//         datasets: [
//           { label: 'Current', data: current, tension: 0.35 },
//           { label: 'Previous', data: previous, tension: 0.35, borderDash: [6, 6] }
//         ]
//       },
//       options: {
//         responsive: true,
//         plugins: { legend: { position: 'top' } },
//         scales: { y: { beginAtZero: true } }
//       }
//     });
//   }

//   function renderTerritoryChart(obj) {
//     const labels = safeArray(obj.labels);
//     const values = safeArray(obj.values);

//     const empty = labels.length === 0;
//     $('territory_empty').style.display = empty ? 'block' : 'none';

//     destroyChart('territory');
//     if (empty) return;

//     const ctx = getCanvasCtx('chart_territory');
//     if (!ctx) return;

//     state.charts.territory = new Chart(ctx, {
//       type: 'bar',
//       data: {
//         labels,
//         datasets: [{ label: 'Sales', data: values }]
//       },
//       options: {
//         responsive: true,
//         plugins: { legend: { display: false } },
//         scales: { y: { beginAtZero: true } }
//       }
//     });
//   }

//   // NEW: Sales by Month
//   function renderMonthChart(obj) {
//     const labels = safeArray(obj.labels);
//     const values = safeArray(obj.values);

//     const empty = labels.length === 0;
//     $('month_empty').style.display = empty ? 'block' : 'none';

//     destroyChart('month');
//     if (empty) return;

//     const ctx = getCanvasCtx('chart_month');
//     if (!ctx) return;

//     state.charts.month = new Chart(ctx, {
//       type: 'bar',
//       data: { labels, datasets: [{ label: 'Sales', data: values }] },
//       options: {
//         responsive: true,
//         plugins: { legend: { display: false } },
//         scales: { y: { beginAtZero: true } }
//       }
//     });
//   }

//   // NEW: Sales by Weekday
//   function renderWeekdayChart(obj) {
//     const labels = safeArray(obj.labels);
//     const values = safeArray(obj.values);

//     const empty = labels.length === 0;
//     $('weekday_empty').style.display = empty ? 'block' : 'none';

//     destroyChart('weekday');
//     if (empty) return;

//     const ctx = getCanvasCtx('chart_weekday');
//     if (!ctx) return;

//     state.charts.weekday = new Chart(ctx, {
//       type: 'bar',
//       data: { labels, datasets: [{ label: 'Sales', data: values }] },
//       options: {
//         responsive: true,
//         plugins: { legend: { display: false } },
//         scales: { y: { beginAtZero: true } }
//       }
//     });
//   }

//   // NEW: Sales by Payment Mode
//   function renderPayModeChart(obj) {
//     const labels = safeArray(obj.labels);
//     const values = safeArray(obj.values);

//     const empty = labels.length === 0;
//     $('paymode_empty').style.display = empty ? 'block' : 'none';

//     destroyChart('paymode');
//     if (empty) return;

//     const ctx = getCanvasCtx('chart_paymode');
//     if (!ctx) return;

//     // Pie is best here
//     state.charts.paymode = new Chart(ctx, {
//       type: 'pie',
//       data: { labels, datasets: [{ data: values }] },
//       options: {
//         responsive: true,
//         plugins: { legend: { position: 'top' } }
//       }
//     });
//   }

//   // NEW: Returns & Net Trend
//   function renderNetChart(netTrend, returnsTrend) {
//     const labels = safeArray(netTrend.labels);
//     const sales = safeArray(netTrend.sales);
//     const returns = safeArray(netTrend.returns);
//     const net = safeArray(netTrend.net);

//     // If net trend empty, fallback to returns trend (just show returns)
//     const fallbackLabels = safeArray(returnsTrend.labels);
//     const fallbackReturns = safeArray(returnsTrend.values);

//     const empty = (labels.length === 0 && fallbackLabels.length === 0);
//     $('net_empty').style.display = empty ? 'block' : 'none';

//     destroyChart('net');
//     if (empty) return;

//     const ctx = getCanvasCtx('chart_net');
//     if (!ctx) return;

//     // choose labels
//     const usedLabels = labels.length ? labels : fallbackLabels;

//     const datasets = [];
//     if (labels.length) {
//       datasets.push({ label: 'Sales', data: sales, tension: 0.35 });
//       datasets.push({ label: 'Returns', data: returns, tension: 0.35, borderDash: [6, 6] });
//       datasets.push({ label: 'Net', data: net, tension: 0.35 });
//     } else {
//       datasets.push({ label: 'Returns', data: fallbackReturns, tension: 0.35 });
//     }

//     state.charts.net = new Chart(ctx, {
//       type: 'line',
//       data: { labels: usedLabels, datasets },
//       options: {
//         responsive: true,
//         plugins: { legend: { position: 'top' } },
//         scales: { y: { beginAtZero: true } }
//       }
//     });
//   }

//   function renderTable(containerId, rows, keys, headers) {
//     const el = $(containerId);
//     if (!el) return;

//     rows = safeArray(rows);

//     if (!rows.length) {
//       el.innerHTML = `<div class="ceo-empty">No data</div>`;
//       return;
//     }

//     const thead = headers.map(h => `<th>${h}</th>`).join('');
//     const tbody = rows.map(r => {
//       return `<tr>${keys.map(k => {
//         const v = r[k];
//         if (k === 'amount') return `<td>${fmtSAR(v)}</td>`;
//         return `<td>${escapeHtml(v ?? '')}</td>`;
//       }).join('')}</tr>`;
//     }).join('');

//     el.innerHTML = `
//       <table class="ceo-table">
//         <thead><tr>${thead}</tr></thead>
//         <tbody>${tbody}</tbody>
//       </table>
//     `;
//   }

//   // ----------------------------
//   // Main load/refresh
//   // ----------------------------
//   async function refresh() {
//     showLoading(true);
//     try {
//       state.from_date = $('from_date').value;
//       state.to_date = $('to_date').value;

//       $('module_title').textContent =
//         state.module === 'selling' ? 'Selling (Sales Performance)' :
//         state.module === 'buying' ? 'Buying (Purchase Performance)' :
//         state.module === 'stock' ? 'Stock (Inventory Overview)' :
//         state.module === 'finance' ? 'Finance (Financial Overview)' :
//         'HR (Coming Soon)';

//       const res = await new Promise((resolve, reject) => {
//         frappe.call({
//           method: API.dashboard,
//           args: {
//             module: state.module,
//             from_date: state.from_date,
//             to_date: state.to_date,
//             filters: state.filters
//           },
//           callback: (r) => resolve(r),
//           error: (e) => reject(e)
//         });
//       });

//       const data = normalizeDashboardResponse(res);

//       renderKPIs(data.kpis || {});

//       if (state.module === 'selling') {
//         renderSellingContent(data);
//       } else {
//         $('module_content').innerHTML = `
//           <div class="card ceo-panel">
//             <h3>${escapeHtml(state.module)} Module</h3>
//             <div class="ceo-empty">Backend response received. UI renderer coming next.</div>
//             <pre style="margin-top:12px; max-height:320px; overflow:auto; font-size:12px;">${escapeHtml(JSON.stringify(res?.message || {}, null, 2))}</pre>
//           </div>
//         `;
//       }

//       setLastUpdated();
//     } catch (err) {
//       $('module_content').innerHTML = `
//         <div class="card ceo-panel" style="border-color: rgba(239, 68, 68, .5);">
//           <h3 style="color: var(--bad);">Error loading ${escapeHtml(state.module)}</h3>
//           <div class="ceo-empty">${escapeHtml(err?.message || err?.exc || String(err))}</div>
//         </div>
//       `;
//     } finally {
//       showLoading(false);
//     }
//   }

//   // ----------------------------
//   // Theme
//   // ----------------------------
//   function initTheme() {
//     const root = $('ceoRoot');
//     const saved = localStorage.getItem('ceo_theme') || 'light';
//     root.setAttribute('data-theme', saved);

//     const btn = $('btn_theme');
//     const setIcon = () => {
//       const dark = root.getAttribute('data-theme') === 'dark';
//       btn.innerHTML = dark
//         ? `<i class="fa-solid fa-sun"></i>`
//         : `<i class="fa-solid fa-moon"></i>`;
//     };
//     setIcon();

//     btn.onclick = () => {
//       const current = root.getAttribute('data-theme');
//       const next = current === 'dark' ? 'light' : 'dark';
//       root.setAttribute('data-theme', next);
//       localStorage.setItem('ceo_theme', next);
//       setIcon();
//     };
//   }

//   // ----------------------------
//   // Init
//   // ----------------------------
//   async function init() {
//     initTheme();
//     setDefaultDates();

//     $('range').addEventListener('change', async (e) => {
//       const v = e.target.value;
//       if (v !== 'custom') applyRangePreset(v);
//       await refresh();
//     });

//     $('btn_refresh').addEventListener('click', refresh);

//     // tabs
//     document.querySelectorAll('.ceo-tab').forEach(btn => {
//       btn.addEventListener('click', async () => {
//         document.querySelectorAll('.ceo-tab').forEach(b => b.classList.remove('active'));
//         btn.classList.add('active');
//         state.module = btn.getAttribute('data-module');

//         const opts = await loadFilterOptions();
//         renderFiltersCard(opts);

//         await refresh();
//       });
//     });

//     // initial load
//     const opts = await loadFilterOptions();
//     renderFiltersCard(opts);
//     await refresh();
//   }

//   frappe.ready(init);
// })();




// // (() => {
// //   // ----------------------------
// //   // Config
// //   // ----------------------------
// //   const API = {
// //     dashboard: 'ajial_exec_report.api.ceo_dashboard.get_dashboard',
// //     filters: 'ajial_exec_report.api.ceo_dashboard.get_filter_options'
// //   };

// //   // ⚠️ If you want item_group fixed, keep it. Otherwise set to '' to avoid hiding data.
// //   const DEFAULT_ITEM_GROUP = ''; // '02-Products';

// //   let state = {
// //     module: 'selling',
// //     from_date: null,
// //     to_date: null,
// //     filters: {
// //       territory: '',
// //       salesman_user: '',     // ✅ FIXED KEY (backend expects salesman_user)
// //       customer_group: '',
// //       item_group: DEFAULT_ITEM_GROUP
// //     },
// //     charts: {} // chart instances
// //   };

// //   // ----------------------------
// //   // Helpers
// //   // ----------------------------
// //   const $ = (id) => document.getElementById(id);

// //   function showLoading(on) {
// //     const el = $('loadingOverlay');
// //     if (el) el.style.display = on ? 'flex' : 'none';
// //   }

// //   function fmtSAR(v) {
// //     const n = Number(v || 0);
// //     return `SAR ${n.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
// //   }

// //   function safeArray(x) {
// //     return Array.isArray(x) ? x : [];
// //   }

// //   function escapeHtml(s) {
// //     return String(s ?? '')
// //       .replaceAll('&', '&amp;')
// //       .replaceAll('<', '&lt;')
// //       .replaceAll('>', '&gt;')
// //       .replaceAll('"', '&quot;')
// //       .replaceAll("'", '&#039;');
// //   }

// //   function destroyChart(key) {
// //     if (state.charts[key]) {
// //       state.charts[key].destroy();
// //       state.charts[key] = null;
// //     }
// //   }

// //   function setLastUpdated() {
// //     const el = $('last_updated');
// //     if (!el) return;
// //     const now = new Date();
// //     el.textContent = `Last updated: ${now.toLocaleString()}`;
// //   }

// //   // ----------------------------
// //   // Normalize Backend Response (MATCHES YOUR selling.py)
// //   // ----------------------------
// //   function normalizeDashboardResponse(res) {
// //     const data = res?.message || res || {};

// //     // trend.this / trend.previous are list of {date, amount}
// //     const thisTrend = safeArray(data?.trend?.this);
// //     const prevTrend = safeArray(data?.trend?.previous);

// //     const labels = thisTrend.map(r => String(r.date || ''));
// //     const current = thisTrend.map(r => Number(r.amount || 0));
// //     const previous = prevTrend.map(r => Number(r.amount || 0));

// //     // sales_by_territory is list of {territory, amount}
// //     const byTerr = safeArray(data.sales_by_territory);
// //     const terrLabels = byTerr.map(r => r.territory || '(Not Set)');
// //     const terrValues = byTerr.map(r => Number(r.amount || 0));

// //     return {
// //       kpis: data.kpis || {},

// //       trend: { labels, current, previous },

// //       sales_by_territory: { labels: terrLabels, values: terrValues },

// //       top_customers: safeArray(data.top_customers),
// //       top_items: safeArray(data.top_items),

// //       note: data.note || ''
// //     };
// //   }

// //   // ----------------------------
// //   // Date range
// //   // ----------------------------
// //   function setDefaultDates() {
// //     const today = new Date();
// //     const yyyy = today.getFullYear();
// //     const mm = String(today.getMonth() + 1).padStart(2, '0');
// //     const dd = String(today.getDate()).padStart(2, '0');

// //     const first = new Date(yyyy, today.getMonth(), 1);
// //     const fmm = String(first.getMonth() + 1).padStart(2, '0');
// //     const fdd = String(first.getDate()).padStart(2, '0');

// //     $('from_date').value = `${first.getFullYear()}-${fmm}-${fdd}`;
// //     $('to_date').value = `${yyyy}-${mm}-${dd}`;

// //     state.from_date = $('from_date').value;
// //     state.to_date = $('to_date').value;
// //   }

// //   function applyRangePreset(range) {
// //     const now = new Date();
// //     let from = new Date(now);
// //     let to = new Date(now);

// //     if (range === 'today') {
// //       // same day
// //     } else if (range === 'this_week') {
// //       const day = now.getDay(); // 0 sun
// //       const diff = (day === 0 ? 6 : day - 1); // monday start
// //       from.setDate(now.getDate() - diff);
// //     } else if (range === 'this_month') {
// //       from = new Date(now.getFullYear(), now.getMonth(), 1);
// //     } else if (range === 'this_year') {
// //       from = new Date(now.getFullYear(), 0, 1);
// //     } else {
// //       return; // custom -> do nothing
// //     }

// //     const toISO = (d) => d.toISOString().slice(0, 10);
// //     $('from_date').value = toISO(from);
// //     $('to_date').value = toISO(to);

// //     state.from_date = $('from_date').value;
// //     state.to_date = $('to_date').value;
// //   }

// //   // ----------------------------
// //   // Filters UI (NOW MATCH BACKEND OPTIONS)
// //   // ----------------------------
// //   async function loadFilterOptions() {
// //     return new Promise((resolve) => {
// //       frappe.call({
// //         method: API.filters,
// //         args: { module: state.module },
// //         callback: (r) => resolve(r?.message || {})
// //       });
// //     });
// //   }

// //   function renderFiltersCard(options) {
// //     const card = $('filters_card');
// //     if (!card) return;

// //     // ✅ Backend returns lists of {label,value}
// //     const territories = safeArray(options.territories);
// //     const salesman_users = safeArray(options.salesman_users);
// //     const customer_groups = safeArray(options.customer_groups);

// //     card.innerHTML = `
// //       <div class="ceo-filters-grid">
// //         <div class="ceo-field">
// //           <label>Territory</label>
// //           <select id="flt_territory" class="ceo-select">
// //             <option value="">All Territories</option>
// //             ${territories.map(x => `<option value="${escapeHtml(x.value)}">${escapeHtml(x.label)}</option>`).join('')}
// //           </select>
// //         </div>

// //         <div class="ceo-field">
// //           <label>Salesman</label>
// //           <select id="flt_salesman_user" class="ceo-select">
// //             <option value="">All Salesmen</option>
// //             ${salesman_users.map(x => `<option value="${escapeHtml(x.value)}">${escapeHtml(x.label)}</option>`).join('')}
// //           </select>
// //         </div>

// //         <div class="ceo-field">
// //           <label>Customer Group</label>
// //           <select id="flt_customer_group" class="ceo-select">
// //             <option value="">All Customer Groups</option>
// //             ${customer_groups.map(x => `<option value="${escapeHtml(x.value)}">${escapeHtml(x.label)}</option>`).join('')}
// //           </select>
// //         </div>

// //         <div class="ceo-actions">
// //           ${DEFAULT_ITEM_GROUP ? `<div class="ceo-chip">Item Group fixed: <b style="margin-left:6px;">${escapeHtml(DEFAULT_ITEM_GROUP)}</b></div>` : ``}
// //           <button id="btn_apply_filters" class="ceo-btn ceo-btn-primary">
// //             <i class="fa-solid fa-filter"></i> Apply
// //           </button>
// //           <button id="btn_reset_filters" class="ceo-btn">
// //             <i class="fa-solid fa-xmark"></i> Reset
// //           </button>
// //         </div>
// //       </div>
// //     `;

// //     // restore current values
// //     $('flt_territory').value = state.filters.territory || '';
// //     $('flt_salesman_user').value = state.filters.salesman_user || '';
// //     $('flt_customer_group').value = state.filters.customer_group || '';

// //     $('btn_apply_filters').onclick = async () => {
// //       state.filters.territory = $('flt_territory').value || '';
// //       state.filters.salesman_user = $('flt_salesman_user').value || ''; // ✅ FIX
// //       state.filters.customer_group = $('flt_customer_group').value || '';
// //       state.filters.item_group = DEFAULT_ITEM_GROUP || '';
// //       await refresh();
// //     };

// //     $('btn_reset_filters').onclick = async () => {
// //       state.filters = {
// //         territory: '',
// //         salesman_user: '',
// //         customer_group: '',
// //         item_group: DEFAULT_ITEM_GROUP || ''
// //       };
// //       renderFiltersCard(options);
// //       await refresh();
// //     };
// //   }

// //   // ----------------------------
// //   // Rendering: KPIs / Charts / Tables
// //   // ----------------------------
// //   function badgePct(pct) {
// //     if (pct === null || pct === undefined || pct === '') return '';
// //     const n = Number(pct || 0);
// //     const cls = n >= 0 ? 'good' : 'bad';
// //     return `<span class="badge ${cls}">${n >= 0 ? '+' : ''}${n.toFixed(1)}%</span>`;
// //   }

// //   function kpiCard(label, value, sub, badgeHtml) {
// //     return `
// //       <div class="card ceo-kpi">
// //         <div class="label">${label}</div>
// //         <div class="value">${value}</div>
// //         <div class="sub">
// //           <span>${sub || ''}</span>
// //           ${badgeHtml || ''}
// //         </div>
// //       </div>
// //     `;
// //   }

// //   function renderKPIs(kpis) {
// //     const row = $('kpi_row');
// //     if (!row) return;

// //     const gross = kpis.gross_sales || 0;
// //     const net = kpis.net_sales || 0;
// //     const invoices = kpis.invoices || 0;

// //     row.innerHTML = `
// //       ${kpiCard('Gross Sales', fmtSAR(gross), `Returns: ${fmtSAR(kpis.returns || 0)}`, badgePct(kpis.pct_change))}
// //       ${kpiCard('Net Sales', fmtSAR(net), `Prev: ${fmtSAR(kpis.prev_sales || 0)}`, '')}
// //       ${kpiCard('Invoices', `${invoices}`, `Avg: ${fmtSAR(kpis.avg_invoice || 0)}`, '')}
// //       ${kpiCard('Top Salesman', `${escapeHtml(kpis.top_salesman || '-')}`, `${fmtSAR(kpis.top_salesman_amount || 0)}`, '')}
// //       ${kpiCard('Top Territory', `${escapeHtml(kpis.top_territory || '-')}`, ``, '')}
// //     `;
// //   }

// //   function renderSellingContent(data) {
// //     const wrap = $('module_content');
// //     if (!wrap) return;

// //     wrap.innerHTML = `
// //       <div class="card ceo-panel">
// //         <h3>Sales Trend (This vs Previous)</h3>
// //         <canvas id="chart_trend" height="140"></canvas>
// //         <div id="trend_empty" class="ceo-empty" style="display:none;">No trend data for selected period.</div>
// //       </div>

// //       <div class="card ceo-panel">
// //         <h3>Sales by Territory</h3>
// //         <canvas id="chart_territory" height="140"></canvas>
// //         <div id="territory_empty" class="ceo-empty" style="display:none;">No territory data.</div>
// //       </div>

// //       <div class="card ceo-panel" style="grid-column: 1 / span 1;">
// //         <h3>Top 10 Customers</h3>
// //         <div id="tbl_customers"></div>
// //       </div>

// //       <div class="card ceo-panel" style="grid-column: 2 / span 1;">
// //         <h3>Top 10 Items</h3>
// //         <div id="tbl_items"></div>
// //       </div>
// //     `;

// //     renderTrendChart(data.trend);
// //     renderTerritoryChart(data.sales_by_territory);
// //     renderTable('tbl_customers', data.top_customers, ['customer', 'amount'], ['Customer', 'Amount (SAR)']);
// //     renderTable('tbl_items', data.top_items, ['item', 'qty', 'amount'], ['Item', 'Qty', 'Amount (SAR)']);
// //   }

// //   function renderTrendChart(trend) {
// //     const labels = safeArray(trend.labels);
// //     const current = safeArray(trend.current);
// //     const previous = safeArray(trend.previous);

// //     const empty = labels.length === 0;
// //     $('trend_empty').style.display = empty ? 'block' : 'none';

// //     destroyChart('trend');
// //     if (empty) return;

// //     const ctx = $('chart_trend').getContext('2d');
// //     state.charts.trend = new Chart(ctx, {
// //       type: 'line',
// //       data: {
// //         labels,
// //         datasets: [
// //           { label: 'Current', data: current, tension: 0.35 },
// //           { label: 'Previous', data: previous, tension: 0.35, borderDash: [6, 6] }
// //         ]
// //       },
// //       options: {
// //         responsive: true,
// //         plugins: { legend: { position: 'top' } },
// //         scales: { y: { beginAtZero: true } }
// //       }
// //     });
// //   }

// //   function renderTerritoryChart(obj) {
// //     const labels = safeArray(obj.labels);
// //     const values = safeArray(obj.values);

// //     const empty = labels.length === 0;
// //     $('territory_empty').style.display = empty ? 'block' : 'none';

// //     destroyChart('territory');
// //     if (empty) return;

// //     const ctx = $('chart_territory').getContext('2d');
// //     state.charts.territory = new Chart(ctx, {
// //       type: 'bar',
// //       data: {
// //         labels,
// //         datasets: [{ label: 'Sales', data: values }]
// //       },
// //       options: {
// //         responsive: true,
// //         plugins: { legend: { display: false } },
// //         scales: { y: { beginAtZero: true } }
// //       }
// //     });
// //   }

// //   function renderTable(containerId, rows, keys, headers) {
// //     const el = $(containerId);
// //     if (!el) return;

// //     rows = safeArray(rows);

// //     if (!rows.length) {
// //       el.innerHTML = `<div class="ceo-empty">No data</div>`;
// //       return;
// //     }

// //     const thead = headers.map(h => `<th>${h}</th>`).join('');
// //     const tbody = rows.map(r => {
// //       return `<tr>${keys.map(k => {
// //         const v = r[k];
// //         if (k === 'amount') return `<td>${fmtSAR(v)}</td>`;
// //         return `<td>${escapeHtml(v ?? '')}</td>`;
// //       }).join('')}</tr>`;
// //     }).join('');

// //     el.innerHTML = `
// //       <table class="ceo-table">
// //         <thead><tr>${thead}</tr></thead>
// //         <tbody>${tbody}</tbody>
// //       </table>
// //     `;
// //   }

// //   // ----------------------------
// //   // Main load/refresh
// //   // ----------------------------
// //   async function refresh() {
// //     showLoading(true);
// //     try {
// //       state.from_date = $('from_date').value;
// //       state.to_date = $('to_date').value;

// //       $('module_title').textContent =
// //         state.module === 'selling' ? 'Selling (Sales Performance)' :
// //         state.module === 'buying' ? 'Buying (Purchase Performance)' :
// //         state.module === 'stock' ? 'Stock (Inventory Overview)' :
// //         state.module === 'finance' ? 'Finance (Financial Overview)' :
// //         'HR (Coming Soon)';

// //       const res = await new Promise((resolve, reject) => {
// //         frappe.call({
// //           method: API.dashboard,
// //           args: {
// //             module: state.module,
// //             from_date: state.from_date,
// //             to_date: state.to_date,
// //             filters: state.filters
// //           },
// //           callback: (r) => resolve(r),
// //           error: (e) => reject(e)
// //         });
// //       });

// //       const data = normalizeDashboardResponse(res);

// //       renderKPIs(data.kpis || {});

// //       if (state.module === 'selling') {
// //         renderSellingContent(data);
// //       } else {
// //         $('module_content').innerHTML = `
// //           <div class="card ceo-panel">
// //             <h3>${escapeHtml(state.module)} Module</h3>
// //             <div class="ceo-empty">Backend response received. UI renderer coming next.</div>
// //             <pre style="margin-top:12px; max-height:320px; overflow:auto; font-size:12px;">${escapeHtml(JSON.stringify(res?.message || {}, null, 2))}</pre>
// //           </div>
// //         `;
// //       }

// //       setLastUpdated();
// //     } catch (err) {
// //       $('module_content').innerHTML = `
// //         <div class="card ceo-panel" style="border-color: rgba(239, 68, 68, .5);">
// //           <h3 style="color: var(--bad);">Error loading ${escapeHtml(state.module)}</h3>
// //           <div class="ceo-empty">${escapeHtml(err?.message || err?.exc || String(err))}</div>
// //         </div>
// //       `;
// //     } finally {
// //       showLoading(false);
// //     }
// //   }

// //   // ----------------------------
// //   // Theme
// //   // ----------------------------
// //   function initTheme() {
// //     const root = $('ceoRoot');
// //     const saved = localStorage.getItem('ceo_theme') || 'light';
// //     root.setAttribute('data-theme', saved);

// //     const btn = $('btn_theme');
// //     const setIcon = () => {
// //       const dark = root.getAttribute('data-theme') === 'dark';
// //       btn.innerHTML = dark
// //         ? `<i class="fa-solid fa-sun"></i>`
// //         : `<i class="fa-solid fa-moon"></i>`;
// //     };
// //     setIcon();

// //     btn.onclick = () => {
// //       const current = root.getAttribute('data-theme');
// //       const next = current === 'dark' ? 'light' : 'dark';
// //       root.setAttribute('data-theme', next);
// //       localStorage.setItem('ceo_theme', next);
// //       setIcon();
// //     };
// //   }

// //   // ----------------------------
// //   // Init
// //   // ----------------------------
// //   async function init() {
// //     initTheme();
// //     setDefaultDates();

// //     $('range').addEventListener('change', async (e) => {
// //       const v = e.target.value;
// //       if (v !== 'custom') applyRangePreset(v);
// //       await refresh();
// //     });

// //     $('btn_refresh').addEventListener('click', refresh);

// //     // tabs
// //     document.querySelectorAll('.ceo-tab').forEach(btn => {
// //       btn.addEventListener('click', async () => {
// //         document.querySelectorAll('.ceo-tab').forEach(b => b.classList.remove('active'));
// //         btn.classList.add('active');
// //         state.module = btn.getAttribute('data-module');

// //         const opts = await loadFilterOptions();
// //         renderFiltersCard(opts);

// //         await refresh();
// //       });
// //     });

// //     // initial load
// //     const opts = await loadFilterOptions();
// //     renderFiltersCard(opts);
// //     await refresh();
// //   }

// //   frappe.ready(init);
// // })();
