const API_BASE_URL =
  window.location.protocol.startsWith("http") && window.location.port === "8000"
    ? window.location.origin
    : "http://127.0.0.1:8000";
const AUTH_STORAGE_KEY = "momo_auth_session";
const POLL_INTERVAL_MS = 5000;

function loadAdminSession() {
  try {
    const parsed = JSON.parse(sessionStorage.getItem(AUTH_STORAGE_KEY) || "null");
    if (parsed && parsed.token && parsed.role === "admin") {
      return parsed;
    }
  } catch {
    // Dữ liệu session bị hỏng
  }
  return null;
}

function redirectToLogin() {
  sessionStorage.removeItem(AUTH_STORAGE_KEY);
  window.location.replace("../login/index.html");
}

const authSession = loadAdminSession();
if (!authSession) {
  redirectToLogin();
}

async function authFetch(url, options = {}) {
  const headers = {
    ...(options.headers || {}),
    Authorization: `Bearer ${authSession ? authSession.token : ""}`,
  };
  const res = await fetch(url, { ...options, headers });
  if (res.status === 401 || res.status === 403) {
    if (pollTimerId) {
      clearInterval(pollTimerId);
      pollTimerId = null;
    }
    redirectToLogin();
  }
  return res;
}

// --- Inline SVG Icons (Lucide style — đồng bộ với frontend/customer/app.js) ---
const SVG_ICONS = {
  shieldCheck: `<svg class="icon icon-xs" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z"/><path d="m9 12 2 2 4-4"/></svg>`,
  alertTriangle: `<svg class="icon icon-xs" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3Z"/><path d="M12 9v4"/><path d="M12 17h.01"/></svg>`,
  alertCircle: `<svg class="icon icon-xs" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="10"/><line x1="12" y1="8" x2="12" y2="12"/><line x1="12" y1="16" x2="12.01" y2="16"/></svg>`,
  check: `<svg class="icon icon-xs" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 6 9 17l-5-5"/></svg>`,
  x: `<svg class="icon icon-xs" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M18 6 6 18"/><path d="m6 6 12 12"/></svg>`,
  clock: `<svg class="icon icon-xs" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/></svg>`,
};

// --- DOM Elements ---
const syncDotEl = document.getElementById("sync-dot");
const syncStatusTextEl = document.getElementById("sync-status-text");
const btnTogglePollEl = document.getElementById("btn-toggle-poll");
const pollLabelEl = document.getElementById("poll-label");
const btnRefreshEl = document.getElementById("btn-refresh");
const btnLogoutEl = document.getElementById("btn-logout");
const errorBannerEl = document.getElementById("error-banner");
const errorBannerTextEl = document.getElementById("error-banner-text");

const kpiPaidRevenueEl = document.getElementById("kpi-paid-revenue");
const kpiTotalOrdersEl = document.getElementById("kpi-total-orders");
const kpiPendingAmountEl = document.getElementById("kpi-pending-amount");
const kpiRedCardEl = document.getElementById("kpi-red-card");
const kpiRedAlertsEl = document.getElementById("kpi-red-alerts");
const kpiMismatchCardEl = document.getElementById("kpi-mismatch-card");
const kpiMismatchCountEl = document.getElementById("kpi-mismatch-count");
const kpiMismatchSubEl = document.getElementById("kpi-mismatch-sub");

const riskLegendEl = document.getElementById("risk-legend");

const promoFormEl = document.getElementById("promo-form");
const promoTitleInputEl = document.getElementById("promo-title-input");
const promoCodeInputEl = document.getElementById("promo-code-input");
const promoTargetSelectEl = document.getElementById("promo-target-select");
const promoDurationInputEl = document.getElementById("promo-duration-input");
const promoContentInputEl = document.getElementById("promo-content-input");
const btnBroadcastEl = document.getElementById("btn-broadcast");
const btnClearPromoEl = document.getElementById("btn-clear-promo");
const promoStatusBadgeEl = document.getElementById("promo-status-badge");
const promoFeedbackEl = document.getElementById("promo-feedback");

const mismatchBadgeEl = document.getElementById("mismatch-badge");
const mismatchEmptyEl = document.getElementById("mismatch-empty");
const mismatchTableWrapEl = document.getElementById("mismatch-table-wrap");
const mismatchTbodyEl = document.getElementById("mismatch-tbody");

const stockBadgeEl = document.getElementById("stock-badge");
const productsTbodyEl = document.getElementById("products-tbody");

const orderSearchEl = document.getElementById("order-search");
const ordersTbodyEl = document.getElementById("orders-tbody");
const toastEl = document.getElementById("toast");

// --- State ---
let dashboardData = null;
let activeFilter = "ALL";
let searchQuery = "";
let isPollingEnabled = true;
let pollTimerId = null;
let isFetching = false;
let toastTimerId = null;

let revenueChart = null;
let riskChart = null;

// --- Helpers ---
function formatVND(amount) {
  return `${new Intl.NumberFormat("vi-VN").format(Number(amount || 0))}đ`;
}

function escapeHtml(str) {
  return String(str ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function formatRecipientTitle(order) {
  const recipient = String(order.recipient_name || order.customer_name || "Khách mới").trim();
  const owner = String(order.customer_name || "").trim();
  if (owner && owner !== "Khách mới" && recipient.toLowerCase() !== owner.toLowerCase()) {
    return `${escapeHtml(recipient)} <span class="cell-sub" style="font-weight:400">(Đặt bởi: ${escapeHtml(owner)})</span>`;
  }
  return escapeHtml(recipient);
}

function formatTimeNow() {
  return new Date().toLocaleTimeString("vi-VN", {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

function showToast(message, isError = false) {
  if (toastTimerId) clearTimeout(toastTimerId);
  toastEl.textContent = message;
  toastEl.className = `toast${isError ? " is-error" : ""}`;
  toastTimerId = setTimeout(() => {
    toastEl.classList.add("hidden");
  }, 3200);
}

// --- Render Badges ---
function renderRiskBadge(riskScore) {
  const risk = String(riskScore || "Green");
  if (risk === "Red") {
    return `<span class="badge badge-red">${SVG_ICONS.alertTriangle}<span>Red · Nguy cơ bom</span></span>`;
  }
  if (risk === "Yellow") {
    return `<span class="badge badge-yellow">${SVG_ICONS.alertCircle}<span>Yellow · Lưu ý</span></span>`;
  }
  return `<span class="badge badge-green">${SVG_ICONS.shieldCheck}<span>Green · An toàn</span></span>`;
}

function renderPaymentBadge(order) {
  const status = String(order.payment_status || "Pending");
  const method = escapeHtml(order.payment_method || "COD");
  if (status === "Paid") {
    return `<span class="badge badge-green">${SVG_ICONS.check}<span>Paid · ${method}</span></span>`;
  }
  if (status === "Mismatch") {
    const paid = formatVND(order.paid_amount);
    return `<span class="badge badge-yellow" title="Đã nhận ${paid}">${SVG_ICONS.alertTriangle}<span>Lệch (${paid})</span></span>`;
  }
  return `<span class="badge badge-neutral">${SVG_ICONS.clock}<span>Pending · ${method}</span></span>`;
}

function renderOrderStatusBadge(orderStatus) {
  const st = String(orderStatus || "Pending");
  if (st === "Completed") {
    return `<span class="badge badge-green">${SVG_ICONS.check}<span>Completed</span></span>`;
  }
  if (st === "Confirmed") {
    return `<span class="badge badge-brand">${SVG_ICONS.check}<span>Confirmed</span></span>`;
  }
  if (st === "Cancelled") {
    return `<span class="badge badge-red">${SVG_ICONS.x}<span>Cancelled</span></span>`;
  }
  return `<span class="badge badge-neutral">${SVG_ICONS.clock}<span>Pending</span></span>`;
}

// --- Render KPIs ---
function renderKpis(kpis) {
  kpiPaidRevenueEl.textContent = formatVND(kpis.paid_revenue);
  kpiTotalOrdersEl.textContent = `Trên tổng ${kpis.total_orders} đơn hàng`;
  kpiPendingAmountEl.textContent = formatVND(kpis.pending_amount);

  kpiRedAlertsEl.textContent = `${kpis.red_alert_count} đơn`;
  kpiRedCardEl.classList.toggle("has-danger", kpis.red_alert_count > 0);

  kpiMismatchCountEl.textContent = `${kpis.mismatch_count} đơn lệch`;
  kpiMismatchSubEl.textContent = `Thiếu ${formatVND(kpis.mismatch_shortfall)} · ${kpis.low_stock_count} mã SP tồn kho ≤ 2`;
  kpiMismatchCardEl.classList.toggle(
    "has-warn",
    kpis.mismatch_count > 0 || kpis.low_stock_count > 0
  );
}

// --- Render Charts (Chart.js) ---
function renderCharts(charts) {
  const revList = charts.revenue_by_date || [];
  const labels = revList.map((d) => d.date.slice(5));
  const values = revList.map((d) => d.revenue);

  const riskCounts = charts.risk_counts || { Green: 0, Yellow: 0, Red: 0 };
  const greenCount = Number(riskCounts.Green || 0);
  const yellowCount = Number(riskCounts.Yellow || 0);
  const redCount = Number(riskCounts.Red || 0);

  riskLegendEl.innerHTML = `
    <span class="legend-pill"><span class="legend-dot" style="background:#059669"></span>Green: ${greenCount}</span>
    <span class="legend-pill"><span class="legend-dot" style="background:#d97706"></span>Yellow: ${yellowCount}</span>
    <span class="legend-pill"><span class="legend-dot" style="background:#b91c1c"></span>Red: ${redCount}</span>
  `;

  if (typeof window.Chart === "undefined") return;

  const revCtx = document.getElementById("revenue-chart");
  if (!revenueChart) {
    revenueChart = new window.Chart(revCtx, {
      type: "line",
      data: {
        labels,
        datasets: [
          {
            label: "Doanh thu (VNĐ)",
            data: values,
            borderColor: "#a50064",
            backgroundColor: "rgba(216, 45, 139, 0.13)",
            borderWidth: 2.4,
            pointRadius: 3.5,
            pointBackgroundColor: "#a50064",
            fill: true,
            tension: 0.3,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: { display: false },
          tooltip: {
            callbacks: {
              label: (ctx) => ` ${formatVND(ctx.parsed.y)}`,
            },
          },
        },
        scales: {
          y: {
            beginAtZero: true,
            ticks: {
              font: { family: "IBM Plex Sans", size: 11 },
              callback: (v) => `${Math.round(v / 1000)}k`,
            },
            grid: { color: "#e2e8f0" },
          },
          x: {
            ticks: { font: { family: "IBM Plex Sans", size: 11 } },
            grid: { display: false },
          },
        },
      },
    });
  } else {
    revenueChart.data.labels = labels;
    revenueChart.data.datasets[0].data = values;
    revenueChart.update("none");
  }

  const riskCtx = document.getElementById("risk-chart");
  const riskData = [greenCount, yellowCount, redCount];
  if (!riskChart) {
    riskChart = new window.Chart(riskCtx, {
      type: "doughnut",
      data: {
        labels: ["Green (An toàn)", "Yellow (Lưu ý)", "Red (Nguy cơ bom)"],
        datasets: [
          {
            data: riskData,
            backgroundColor: ["#059669", "#d97706", "#b91c1c"],
            borderColor: "#ffffff",
            borderWidth: 2,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        cutout: "62%",
        plugins: {
          legend: { display: false },
        },
      },
    });
  } else {
    riskChart.data.datasets[0].data = riskData;
    riskChart.update("none");
  }
}

// --- Render Customer Target Select for PR ---
function renderCustomerOptions(customers) {
  const prevValue = promoTargetSelectEl.value;
  const optionsHtml = [
    `<option value="">Tất cả khách hàng đang mở khung Chat</option>`,
    ...customers.map(
      (c) =>
        `<option value="${escapeHtml(c.customer_phone)}">${escapeHtml(c.customer_phone)} · ${escapeHtml(c.customer_name)} (${escapeHtml(c.default_city)})</option>`
    ),
  ];
  promoTargetSelectEl.innerHTML = optionsHtml.join("");
  promoTargetSelectEl.value = prevValue;
}

// --- Render Financial Reconciliation Table (Mismatch) ---
function renderMismatchTable(mismatchOrders) {
  const count = mismatchOrders.length;
  mismatchBadgeEl.textContent = count > 0 ? `${count} lệch số` : "Khớp 100%";
  mismatchBadgeEl.className = `count-pill ${count > 0 ? "warn" : "ok"}`;

  if (count === 0) {
    mismatchEmptyEl.classList.remove("hidden");
    mismatchTableWrapEl.classList.add("hidden");
    mismatchTbodyEl.innerHTML = "";
    return;
  }

  mismatchEmptyEl.classList.add("hidden");
  mismatchTableWrapEl.classList.remove("hidden");

  mismatchTbodyEl.innerHTML = mismatchOrders
    .map((o) => {
      const overpaid = Number(o.overpaid || 0);
      const diffCell =
        overpaid > 0
          ? `<td class="num text-warn"><strong>+${formatVND(overpaid)} (Dư)</strong></td>`
          : `<td class="num text-danger"><strong>-${formatVND(o.shortfall)}</strong></td>`;

      return `
      <tr>
        <td>
          <div class="cell-primary">${escapeHtml(o.order_id)}</div>
          <div class="cell-sub">${escapeHtml(o.timestamp)}</div>
        </td>
        <td>
          <div class="cell-primary">${formatRecipientTitle(o)}</div>
          <div class="cell-sub">${escapeHtml(o.customer_phone)}</div>
        </td>
        <td class="num cell-primary">${formatVND(o.total_amount)}</td>
        <td class="num">${formatVND(o.paid_amount)}</td>
        ${diffCell}
        <td class="actions-col">
          <button
            type="button"
            class="btn-sm btn-reconcile"
            data-action="reconcile"
            data-order-id="${escapeHtml(o.order_id)}"
            data-amount="${Number(o.total_amount)}"
          >
            ${SVG_ICONS.check}
            <span>Khớp đủ tiền</span>
          </button>
        </td>
      </tr>
    `;
    })
    .join("");
}

// --- Render Products Stock Table ---
function renderProductsTable(products) {
  stockBadgeEl.textContent = `${products.length} sản phẩm`;
  productsTbodyEl.innerHTML = products
    .map((p) => {
      const stock = Number(p.stock_quantity || 0);
      let statusBadge = `<span class="badge badge-green">Còn hàng</span>`;
      if (stock <= 0) {
        statusBadge = `<span class="badge badge-red">Hết hàng</span>`;
      } else if (stock <= 2) {
        statusBadge = `<span class="badge badge-yellow">Sắp hết</span>`;
      }

      return `
        <tr>
          <td class="cell-primary">${escapeHtml(p.product_id)}</td>
          <td>
            <div class="cell-primary">${escapeHtml(p.product_name)}</div>
            <div class="cell-sub">${escapeHtml(p.category)}</div>
          </td>
          <td class="num">${formatVND(p.price)}</td>
          <td class="num cell-primary">${stock}</td>
          <td>${statusBadge}</td>
        </tr>
      `;
    })
    .join("");
}

// --- Filter & Render Orders Table ---
function updateFilterCounts(orders) {
  document.getElementById("count-all").textContent = orders.length;
  document.getElementById("count-red").textContent = orders.filter(
    (o) => o.risk_score === "Red" && o.order_status === "Pending"
  ).length;
  document.getElementById("count-mismatch").textContent = orders.filter(
    (o) => o.payment_status === "Mismatch" && o.order_status !== "Cancelled"
  ).length;
  document.getElementById("count-pending").textContent = orders.filter(
    (o) => o.order_status === "Pending"
  ).length;
  document.getElementById("count-confirmed").textContent = orders.filter(
    (o) => o.order_status === "Confirmed" || o.order_status === "Completed"
  ).length;
  document.getElementById("count-cancelled").textContent = orders.filter(
    (o) => o.order_status === "Cancelled"
  ).length;
}

function matchesActiveFilter(order) {
  if (activeFilter === "RED_PENDING") {
    return order.risk_score === "Red" && order.order_status === "Pending";
  }
  if (activeFilter === "MISMATCH") {
    return order.payment_status === "Mismatch" && order.order_status !== "Cancelled";
  }
  if (activeFilter === "PENDING") {
    return order.order_status === "Pending";
  }
  if (activeFilter === "CONFIRMED") {
    return order.order_status === "Confirmed" || order.order_status === "Completed";
  }
  if (activeFilter === "CANCELLED") {
    return order.order_status === "Cancelled";
  }
  return true;
}

function renderRowActions(order) {
  const oid = escapeHtml(order.order_id);
  const status = String(order.order_status || "Pending");
  const buttons = [];

  if (order.payment_status === "Mismatch" && status !== "Cancelled") {
    buttons.push(`
      <button type="button" class="btn-sm btn-reconcile" data-action="reconcile" data-order-id="${oid}" data-amount="${Number(order.total_amount)}">
        ${SVG_ICONS.check}<span>Khớp tiền</span>
      </button>
    `);
  }

  if (status === "Pending") {
    const approveText = order.risk_score === "Red" ? "Gọi & Duyệt" : "Duyệt đơn";
    buttons.push(`
      <button type="button" class="btn-sm btn-approve" data-action="status" data-order-id="${oid}" data-status="Confirmed">
        ${SVG_ICONS.check}<span>${approveText}</span>
      </button>
      <button type="button" class="btn-sm btn-reject" data-action="status" data-order-id="${oid}" data-status="Cancelled">
        ${SVG_ICONS.x}<span>Từ chối</span>
      </button>
    `);
  } else if (status === "Confirmed") {
    buttons.push(`
      <button type="button" class="btn-sm btn-complete" data-action="status" data-order-id="${oid}" data-status="Completed">
        ${SVG_ICONS.check}<span>Hoàn tất</span>
      </button>
      <button type="button" class="btn-sm btn-reject" data-action="status" data-order-id="${oid}" data-status="Cancelled">
        ${SVG_ICONS.x}<span>Hủy</span>
      </button>
    `);
  }

  if (buttons.length === 0) {
    return `<span class="cell-sub">—</span>`;
  }
  return `<div class="row-actions">${buttons.join("")}</div>`;
}

function renderOrdersTable(orders) {
  updateFilterCounts(orders);

  const q = searchQuery.trim().toLowerCase();
  const filtered = orders.filter((order) => {
    if (!matchesActiveFilter(order)) return false;
    if (!q) return true;
    const haystack = `${order.order_id} ${order.recipient_name || ""} ${order.customer_name || ""} ${order.customer_phone} ${order.delivery_city}`.toLowerCase();
    return haystack.includes(q);
  });

  if (filtered.length === 0) {
    ordersTbodyEl.innerHTML = `
      <tr>
        <td colspan="8" style="text-align:center; padding: 24px; color: var(--text-muted);">
          Không có đơn hàng nào khớp bộ lọc hiện tại.
        </td>
      </tr>
    `;
    return;
  }

  ordersTbodyEl.innerHTML = filtered
    .map((o) => {
      const isRedPending = o.risk_score === "Red" && o.order_status === "Pending";
      const isCancelled = o.order_status === "Cancelled";
      const rowClass = isRedPending ? "row-red-alert" : isCancelled ? "row-cancelled" : "";

      const itemsText = (o.items || [])
        .map((i) => `${escapeHtml(i.name || i.id)} ×${escapeHtml(i.qty)}`)
        .join(", ");

      return `
        <tr class="${rowClass}">
          <td>
            <div class="cell-primary">${escapeHtml(o.order_id)}</div>
            <div class="cell-sub">${escapeHtml(o.timestamp)}</div>
          </td>
          <td>
            <div class="cell-primary">${formatRecipientTitle(o)} · ${escapeHtml(o.customer_phone)}</div>
            <div class="cell-sub">${escapeHtml(o.delivery_address)} (${escapeHtml(o.delivery_city)})</div>
          </td>
          <td>
            <div class="items-list">${itemsText || "—"}</div>
            <div class="cell-sub">SL: ${escapeHtml(o.total_quantity)} món</div>
          </td>
          <td class="num cell-primary">${formatVND(o.total_amount)}</td>
          <td>${renderPaymentBadge(o)}</td>
          <td>${renderRiskBadge(o.risk_score)}</td>
          <td>${renderOrderStatusBadge(o.order_status)}</td>
          <td class="actions-col">${renderRowActions(o)}</td>
        </tr>
      `;
    })
    .join("");
}

// --- API Actions ---
async function fetchDashboard() {
  if (!authSession || isFetching) return;
  isFetching = true;

  try {
    const res = await authFetch(`${API_BASE_URL}/dashboard/summary`);
    const data = await res.json().catch(() => ({}));

    if (!res.ok) {
      throw new Error(data.detail || `HTTP ${res.status}`);
    }

    dashboardData = data;
    errorBannerEl.classList.add("hidden");
    syncDotEl.classList.remove("is-error");
    syncStatusTextEl.textContent = isPollingEnabled
      ? `Đồng bộ trực tuyến · Cập nhật lúc ${formatTimeNow()}`
      : `Đang tạm dừng tự động · Bản chụp lúc ${formatTimeNow()}`;

    renderKpis(data.kpis);
    renderCharts(data.charts);
    renderCustomerOptions(data.customers || []);
    renderMismatchTable(data.mismatch_orders || []);
    renderProductsTable(data.products || []);
    renderOrdersTable(data.orders || []);
    fetchActivePromoStatus();
  } catch (err) {
    syncDotEl.classList.add("is-error");
    syncStatusTextEl.textContent = "Mất kết nối tới Backend FastAPI";
    errorBannerTextEl.textContent = `Không thể tải dữ liệu Dashboard: ${err.message}. Hãy kiểm tra uvicorn đang chạy tại ${API_BASE_URL}.`;
    errorBannerEl.classList.remove("hidden");
  } finally {
    isFetching = false;
  }
}

async function handleOrderStatusChange(orderId, nextStatus, buttonEl) {
  buttonEl.disabled = true;
  try {
    const res = await authFetch(
      `${API_BASE_URL}/orders/${encodeURIComponent(orderId)}/status`,
      {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ order_status: nextStatus }),
      }
    );
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.detail || `HTTP ${res.status}`);
    }

    const msg =
      nextStatus === "Cancelled"
        ? `Đã hủy đơn ${orderId} và hoàn lại tồn kho.`
        : `Đã cập nhật đơn ${orderId} sang ${nextStatus}.`;
    showToast(msg);
    await fetchDashboard();
  } catch (err) {
    showToast(`Lỗi cập nhật đơn ${orderId}: ${err.message}`, true);
    buttonEl.disabled = false;
  }
}

async function handleReconcilePayment(orderId, fullAmount, buttonEl) {
  buttonEl.disabled = true;
  try {
    const res = await authFetch(
      `${API_BASE_URL}/orders/${encodeURIComponent(orderId)}/payment`,
      {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ paid_amount: Number(fullAmount) }),
      }
    );
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.detail || `HTTP ${res.status}`);
    }

    showToast(`Đã đối soát khớp đủ ${formatVND(fullAmount)} cho đơn ${orderId}.`);
    await fetchDashboard();
  } catch (err) {
    showToast(`Lỗi đối soát đơn ${orderId}: ${err.message}`, true);
    buttonEl.disabled = false;
  }
}

function renderPromoStatus(promo) {
  if (!promo || !promo.promo_id) {
    promoStatusBadgeEl.className = "count-pill neutral";
    promoStatusBadgeEl.textContent = "Đang tắt";
    btnClearPromoEl.disabled = true;
    return;
  }
  const codeLabel = promo.discount_code ? `Mã ${promo.discount_code}` : promo.title;
  const expTime = promo.expires_at ? promo.expires_at.slice(11, 16) : "";
  promoStatusBadgeEl.className = "count-pill ok";
  promoStatusBadgeEl.textContent = expTime
    ? `Đang bật: ${codeLabel} · đến ${expTime}`
    : `Đang bật: ${codeLabel}`;
  btnClearPromoEl.disabled = false;
}

async function fetchActivePromoStatus() {
  try {
    const res = await authFetch(`${API_BASE_URL}/promotions/latest`);
    if (!res.ok) return;
    const promo = await res.json();
    renderPromoStatus(promo);
  } catch {
    // Bỏ qua lỗi mạng phụ khi đồng bộ nhãn khuyến mãi
  }
}

async function handleBroadcastPromo(event) {
  event.preventDefault();
  const title = promoTitleInputEl.value.trim();
  const content = promoContentInputEl.value.trim();
  const discountCode = promoCodeInputEl.value.trim().toUpperCase() || null;
  const targetPhone = promoTargetSelectEl.value || null;
  const durationMinutes = Math.max(1, Math.min(10080, Number(promoDurationInputEl.value) || 60));

  if (!title || !content) {
    promoFeedbackEl.className = "feedback-box err";
    promoFeedbackEl.textContent = "Vui lòng nhập đầy đủ tiêu đề và nội dung chiến dịch.";
    promoFeedbackEl.classList.remove("hidden");
    return;
  }

  btnBroadcastEl.disabled = true;
  try {
    const res = await authFetch(`${API_BASE_URL}/promotions/broadcast`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        title,
        content,
        discount_code: discountCode,
        target_phone: targetPhone,
        duration_minutes: durationMinutes,
      }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.detail || `HTTP ${res.status}`);
    }

    renderPromoStatus(data);
    const targetLabel = targetPhone ? `SĐT ${targetPhone}` : "tất cả khách hàng";
    promoFeedbackEl.className = "feedback-box ok";
    promoFeedbackEl.textContent = `Đã bật "${data.title}" (${discountCode || "không mã"}) tới ${targetLabel} trong ${durationMinutes} phút (hết hạn ${data.expires_at || ""})!`;
    promoFeedbackEl.classList.remove("hidden");
    showToast("Đã bật khuyến mãi và phát PR sang khung Chat B2C!");
  } catch (err) {
    promoFeedbackEl.className = "feedback-box err";
    promoFeedbackEl.textContent = `Lỗi phát thông báo: ${err.message}`;
    promoFeedbackEl.classList.remove("hidden");
  } finally {
    btnBroadcastEl.disabled = false;
  }
}

async function handleClearPromo() {
  btnClearPromoEl.disabled = true;
  try {
    const res = await authFetch(`${API_BASE_URL}/promotions/clear`, { method: "POST" });
    if (!res.ok) {
      throw new Error(`HTTP ${res.status}`);
    }
    renderPromoStatus(null);
    promoFeedbackEl.className = "feedback-box";
    promoFeedbackEl.textContent = "Đã tắt chương trình khuyến mãi và vô hiệu hóa mã giảm giá.";
    promoFeedbackEl.classList.remove("hidden");
    showToast("Đã tắt chương trình khuyến mãi.");
  } catch (err) {
    btnClearPromoEl.disabled = false;
    showToast(`Lỗi tắt khuyến mãi: ${err.message}`, true);
  }
}

// --- Event Listeners ---
btnRefreshEl.addEventListener("click", () => {
  fetchDashboard();
});

if (btnLogoutEl) {
  btnLogoutEl.addEventListener("click", () => {
    if (pollTimerId) {
      clearInterval(pollTimerId);
      pollTimerId = null;
    }
    redirectToLogin();
  });
}

btnTogglePollEl.addEventListener("click", () => {
  isPollingEnabled = !isPollingEnabled;
  btnTogglePollEl.setAttribute("aria-pressed", String(isPollingEnabled));
  syncDotEl.classList.toggle("is-paused", !isPollingEnabled);
  pollLabelEl.textContent = isPollingEnabled ? "Tự động: 5s" : "Đã tạm dừng";

  if (isPollingEnabled) {
    fetchDashboard();
    pollTimerId = setInterval(fetchDashboard, POLL_INTERVAL_MS);
  } else if (pollTimerId) {
    clearInterval(pollTimerId);
    pollTimerId = null;
    syncStatusTextEl.textContent = `Đang tạm dừng tự động · Bản chụp lúc ${formatTimeNow()}`;
  }
});

document.querySelectorAll(".preset-chip").forEach((chip) => {
  chip.addEventListener("click", () => {
    promoTitleInputEl.value = chip.dataset.title || "";
    promoCodeInputEl.value = chip.dataset.code || "";
    promoContentInputEl.value = chip.dataset.content || "";
  });
});

promoFormEl.addEventListener("submit", handleBroadcastPromo);
btnClearPromoEl.addEventListener("click", handleClearPromo);

document.querySelectorAll(".filter-chip").forEach((chip) => {
  chip.addEventListener("click", () => {
    document.querySelectorAll(".filter-chip").forEach((c) => c.classList.remove("is-active"));
    chip.classList.add("is-active");
    activeFilter = chip.dataset.filter || "ALL";
    if (dashboardData) {
      renderOrdersTable(dashboardData.orders || []);
    }
  });
});

orderSearchEl.addEventListener("input", () => {
  searchQuery = orderSearchEl.value;
  if (dashboardData) {
    renderOrdersTable(dashboardData.orders || []);
  }
});

document.addEventListener("click", (event) => {
  const btn = event.target.closest("button[data-action]");
  if (!btn) return;

  const action = btn.dataset.action;
  const orderId = btn.dataset.orderId;
  if (action === "status" && orderId && btn.dataset.status) {
    handleOrderStatusChange(orderId, btn.dataset.status, btn);
  } else if (action === "reconcile" && orderId && btn.dataset.amount) {
    handleReconcilePayment(orderId, Number(btn.dataset.amount), btn);
  }
});

// --- Initialize ---
if (authSession) {
  fetchDashboard();
  pollTimerId = setInterval(fetchDashboard, POLL_INTERVAL_MS);
}
