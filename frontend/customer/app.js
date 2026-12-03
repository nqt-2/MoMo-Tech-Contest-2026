const API_BASE_URL =
  window.location.protocol.startsWith("http") && window.location.port === "8000"
    ? window.location.origin
    : "http://127.0.0.1:8000";

const AUTH_STORAGE_KEY = "momo_auth_session";
const SESSION_STORAGE_KEY = "momo_b2c_session_id";
const PROMO_POLL_INTERVAL_MS = 4000;
const QR_EXPIRE_SECONDS = 5 * 60;

// --- DOM Elements ---
const chatMessagesEl = document.getElementById("chat-messages");
const chatFormEl = document.getElementById("chat-form");
const chatInputEl = document.getElementById("chat-input");
const btnSendEl = document.getElementById("btn-send");
const userIdentityEl = document.getElementById("user-identity");
const userCityPillEl = document.getElementById("user-city-pill");
const btnResetEl = document.getElementById("btn-reset");
const btnLogoutEl = document.getElementById("btn-logout");

const promoBannerEl = document.getElementById("promo-banner");
const promoTitleEl = document.getElementById("promo-title");
const promoCodeEl = document.getElementById("promo-code");
const promoTextEl = document.getElementById("promo-text");
const btnUsePromoEl = document.getElementById("btn-use-promo");
const btnClosePromoEl = document.getElementById("btn-close-promo");

// --- Inline SVG Icons (Lucide style — no emoji UI icons) ---
const SVG_ICONS = {
  sparkles: `<svg class="icon icon-sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9.937 15.5A2 2 0 0 0 8.5 14.063l-6.135-1.582a.5.5 0 0 1 0-.962L8.5 9.936A2 2 0 0 0 9.937 8.5l1.582-6.135a.5.5 0 0 1 .963 0L14.063 8.5A2 2 0 0 0 15.5 9.937l6.135 1.581a.5.5 0 0 1 0 .964L15.5 14.063a2 2 0 0 0-1.437 1.437l-1.582 6.135a.5.5 0 0 1-.963 0z"/><path d="M20 3v4"/><path d="M22 5h-4"/></svg>`,
  shieldCheck: `<svg class="icon icon-sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z"/><path d="m9 12 2 2 4-4"/></svg>`,
  clock: `<svg class="icon icon-xs" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/></svg>`,
  copy: `<svg class="icon icon-xs" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect width="14" height="14" x="8" y="8" rx="2" ry="2"/><path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2"/></svg>`,
  check: `<svg class="icon icon-xs" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 6 9 17l-5-5"/></svg>`,
  checkCircle: `<svg class="icon icon-sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="10"/><path d="m9 12 2 2 4-4"/></svg>`,
  alertCircle: `<svg class="icon icon-sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="10"/><line x1="12" y1="8" x2="12" y2="12"/><line x1="12" y1="16" x2="12.01" y2="16"/></svg>`,
  truck: `<svg class="icon icon-sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14 18V6a2 2 0 0 0-2-2H4a2 2 0 0 0-2 2v11a1 1 0 0 0 1 1h2"/><path d="M15 18H9"/><path d="M19 18h2a1 1 0 0 0 1-1v-3.65a1 1 0 0 0-.22-.624l-3.48-4.35A1 1 0 0 0 17.52 8H14"/><circle cx="17" cy="18" r="2"/><circle cx="7" cy="18" r="2"/></svg>`,
};

// --- Auth Session & State ---
function loadCustomerSession() {
  try {
    const parsed = JSON.parse(sessionStorage.getItem(AUTH_STORAGE_KEY) || "null");
    if (parsed && parsed.token && parsed.role === "customer" && parsed.user) {
      return parsed;
    }
  } catch {
    // Dữ liệu session bị hỏng
  }
  return null;
}

function redirectToLogin() {
  sessionStorage.removeItem(AUTH_STORAGE_KEY);
  sessionStorage.removeItem(SESSION_STORAGE_KEY);
  window.location.replace("../login/index.html");
}

const authSession = loadCustomerSession();
if (!authSession) {
  redirectToLogin();
}

let currentUser = (authSession && authSession.user) || {};
let sessionId = getOrCreateSessionId();
let isSending = false;
let lastSeenPromoId = null;
let currentPromo = null;
let promoPollTimerId = null;
const activeQrTimers = new Set();
const qrCardRegistry = new Map();

function renderUserHeader() {
  if (!userIdentityEl) return;
  const name = currentUser.customer_name || "Khách hàng";
  const phone = currentUser.customer_phone || "";
  userIdentityEl.textContent = phone ? `${name} · ${phone}` : name;
  if (userCityPillEl) {
    if (currentUser.default_city) {
      userCityPillEl.textContent = currentUser.default_city;
      userCityPillEl.classList.remove("hidden");
    } else {
      userCityPillEl.classList.add("hidden");
    }
  }
}

async function authFetch(url, options = {}) {
  const headers = {
    ...(options.headers || {}),
    Authorization: `Bearer ${authSession ? authSession.token : ""}`,
  };
  const res = await fetch(url, { ...options, headers });
  if (res.status === 401 || res.status === 403) {
    redirectToLogin();
  }
  return res;
}

// --- Helpers ---
function generateSessionId() {
  return `sess_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
}

function getOrCreateSessionId() {
  let saved = sessionStorage.getItem(SESSION_STORAGE_KEY);
  if (!saved) {
    saved = generateSessionId();
    sessionStorage.setItem(SESSION_STORAGE_KEY, saved);
  }
  return saved;
}

function formatVND(amount) {
  return `${new Intl.NumberFormat("vi-VN").format(Number(amount || 0))}đ`;
}

function formatTimeNow() {
  return new Date().toLocaleTimeString("vi-VN", {
    hour: "2-digit",
    minute: "2-digit",
  });
}

function formatCountdown(totalSeconds) {
  const mins = String(Math.floor(totalSeconds / 60)).padStart(2, "0");
  const secs = String(totalSeconds % 60).padStart(2, "0");
  return `${mins}:${secs}`;
}

function escapeHtml(str) {
  return String(str ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function formatBotText(rawText) {
  const safe = escapeHtml(rawText);
  return safe
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\n/g, "<br>");
}

function scrollToBottom() {
  chatMessagesEl.scrollTop = chatMessagesEl.scrollHeight;
}

async function copyTextToClipboard(text, buttonEl) {
  try {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      await navigator.clipboard.writeText(text);
    } else {
      const temp = document.createElement("textarea");
      temp.value = text;
      temp.style.position = "fixed";
      temp.style.opacity = "0";
      document.body.appendChild(temp);
      temp.select();
      document.execCommand("copy");
      temp.remove();
    }

    const originalHtml = buttonEl.innerHTML;
    buttonEl.classList.add("is-copied");
    buttonEl.innerHTML = `${SVG_ICONS.check}<span>Đã chép</span>`;
    setTimeout(() => {
      buttonEl.classList.remove("is-copied");
      buttonEl.innerHTML = originalHtml;
    }, 1500);
  } catch {
    buttonEl.textContent = "Lỗi chép";
  }
}

// --- Render Chat Messages ---
function appendMessage(role, text, isError = false) {
  const row = document.createElement("div");
  row.className = `msg-row ${role}`;

  if (role === "bot") {
    const avatar = document.createElement("div");
    avatar.className = "bot-avatar";
    avatar.innerHTML = SVG_ICONS.sparkles;
    row.appendChild(avatar);
  }

  const col = document.createElement("div");
  col.className = "msg-col";

  const bubble = document.createElement("div");
  bubble.className = `bubble${isError ? " is-error" : ""}`;
  bubble.innerHTML = role === "bot" ? formatBotText(text) : escapeHtml(text);

  const time = document.createElement("span");
  time.className = "msg-time";
  time.textContent = formatTimeNow();

  col.appendChild(bubble);
  col.appendChild(time);
  row.appendChild(col);
  chatMessagesEl.appendChild(row);
  scrollToBottom();
  return row;
}

function appendTypingIndicator() {
  const row = document.createElement("div");
  row.className = "msg-row bot";
  row.id = "typing-row";
  row.innerHTML = `
    <div class="bot-avatar">${SVG_ICONS.sparkles}</div>
    <div class="msg-col">
      <div class="bubble" aria-label="Trợ lý AI đang soạn tin nhắn">
        <div class="typing-dots">
          <span></span><span></span><span></span>
        </div>
      </div>
    </div>
  `;
  chatMessagesEl.appendChild(row);
  scrollToBottom();
}

function removeTypingIndicator() {
  const el = document.getElementById("typing-row");
  if (el) el.remove();
}

// --- Render VietQR Digital Payment Receipt Card ---
function revokeQrCard(orderId, reasonText = "Đơn hàng đã hủy · Mã VietQR đã thu hồi.") {
  const entry = qrCardRegistry.get(orderId);
  if (!entry || entry.paid || entry.revoked) return false;

  entry.revoked = true;
  clearInterval(entry.timerId);
  activeQrTimers.delete(entry.timerId);

  entry.card.classList.add("is-revoked");
  entry.timerEl.classList.add("is-expired");
  entry.timerEl.innerHTML = `${SVG_ICONS.clock}<span>Đã thu hồi</span>`;

  if (entry.overlayEl) {
    entry.overlayEl.classList.remove("hidden");
  }
  if (entry.captionEl) {
    entry.captionEl.textContent = "Mã QR này đã bị thu hồi, vui lòng không chuyển khoản.";
  }

  entry.buttons.forEach((btn) => {
    btn.disabled = true;
  });
  entry.copyButtons.forEach((btn) => {
    btn.disabled = true;
  });

  entry.statusBox.className = "payment-status-box error";
  entry.statusBox.textContent = reasonText;
  scrollToBottom();
  return true;
}

async function notifyAiOrderExpired(orderId) {
  const fallbackMsg = `Mã VietQR của đơn **${orderId}** đã hết hạn sau 5 phút nên em đã thu hồi đơn và hoàn lại kho ạ. Anh/chị nhắn lại giúp em nếu muốn tạo mã mới hoặc đổi sang sản phẩm khác nhé!`;
  if (isSending) {
    appendMessage("bot", fallbackMsg);
    return;
  }

  isSending = true;
  chatInputEl.disabled = true;
  btnSendEl.disabled = true;
  appendTypingIndicator();

  const selectedPhone = currentUser.customer_phone || null;
  try {
    const res = await authFetch(`${API_BASE_URL}/chat`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        session_id: sessionId,
        message: `[Hệ thống: Mã VietQR của đơn ${orderId} đã hết hạn thanh toán sau 5 phút và đã được tự động thu hồi, hoàn kho. Hãy thông báo ngắn gọn cho khách và hỏi khách có muốn đặt lại hoặc tư vấn sản phẩm khác không.]`,
        customer_phone: selectedPhone,
      }),
    });
    const data = await res.json().catch(() => ({}));
    removeTypingIndicator();
    if (res.ok && data.reply) {
      appendMessage("bot", data.reply);
    } else {
      appendMessage("bot", fallbackMsg);
    }
  } catch {
    removeTypingIndicator();
    appendMessage("bot", fallbackMsg);
  } finally {
    isSending = false;
    chatInputEl.disabled = false;
    btnSendEl.disabled = false;
  }
}

async function handleQrExpired(orderId) {
  const entry = qrCardRegistry.get(orderId);
  if (!entry || entry.paid || entry.revoked) return;

  try {
    const res = await authFetch(
      `${API_BASE_URL}/orders/${encodeURIComponent(orderId)}/revoke`,
      { method: "POST" }
    );
    if (res.status === 400) {
      // Đơn vừa được thanh toán hoặc duyệt trên Dashboard ngay trước khi hết giờ
      entry.paid = true;
      clearInterval(entry.timerId);
      activeQrTimers.delete(entry.timerId);
      entry.timerEl.innerHTML = `${SVG_ICONS.check}<span>Đã xử lý</span>`;
      entry.buttons.forEach((btn) => {
        btn.disabled = true;
      });
      return;
    }
  } catch {
    // Nếu mạng chập chờn vẫn khóa thẻ QR ở phía khách để tránh chuyển khoản nhầm
  }

  const didRevoke = revokeQrCard(
    orderId,
    "Mã VietQR đã hết hạn sau 5 phút · Đơn hàng đã tự động thu hồi."
  );
  if (didRevoke) {
    await notifyAiOrderExpired(orderId);
  }
}

function startQrCountdown(orderId, timerEl) {
  let remaining = QR_EXPIRE_SECONDS;
  const intervalId = setInterval(() => {
    remaining -= 1;
    if (remaining <= 0) {
      clearInterval(intervalId);
      activeQrTimers.delete(intervalId);
      handleQrExpired(orderId);
      return;
    }
    timerEl.innerHTML = `${SVG_ICONS.clock}<span>${formatCountdown(remaining)}</span>`;
  }, 1000);
  activeQrTimers.add(intervalId);
  return intervalId;
}

function appendVietQRCard(vietqr, orderSummary = null) {
  const row = document.createElement("div");
  row.className = "msg-row bot qr-row";

  const avatar = document.createElement("div");
  avatar.className = "bot-avatar";
  avatar.innerHTML = SVG_ICONS.sparkles;
  row.appendChild(avatar);

  const expectedAmount = Number(vietqr.amount);
  const shortAmount =
    expectedAmount > 50000
      ? expectedAmount - 50000
      : Math.max(1, Math.floor(expectedAmount / 2));

  let itemsSummaryHtml = "";
  let recipientRowHtml = "";
  if (orderSummary) {
    const recipientName = orderSummary.recipient_name || orderSummary.customer_name;
    const recipientText = [recipientName, orderSummary.customer_phone]
      .filter(Boolean)
      .map((val) => escapeHtml(val))
      .join(" · ");
    if (recipientText) {
      recipientRowHtml = `
      <div class="receipt-row">
        <span class="receipt-label">Người nhận</span>
        <span class="receipt-value">${recipientText}</span>
      </div>`;
    }

    if (Array.isArray(orderSummary.items) && orderSummary.items.length > 0) {
      const itemsText = orderSummary.items
        .map((item) => `${escapeHtml(item.name || item.id)} x${escapeHtml(item.qty)}`)
        .join(", ");
      const discountNote =
        orderSummary.discount_amount > 0
          ? `<br><strong>Ưu đãi (${escapeHtml(orderSummary.discount_code)}):</strong> -${formatVND(orderSummary.discount_amount)}`
          : "";
      itemsSummaryHtml = `<div class="receipt-items"><strong>Sản phẩm:</strong> ${itemsText}${discountNote}</div>`;
    }
  }

  const card = document.createElement("article");
  card.className = "vietqr-card";
  card.setAttribute("aria-label", `Biên lai thanh toán VietQR đơn ${vietqr.order_id}`);

  card.innerHTML = `
    <div class="receipt-header">
      <span class="receipt-badge">
        ${SVG_ICONS.shieldCheck}
        <span>Xác thực VietQR · MoMo</span>
      </span>
      <span class="receipt-timer" title="Thời gian hiệu lực mã QR">
        ${SVG_ICONS.clock}
        <span>${formatCountdown(QR_EXPIRE_SECONDS)}</span>
      </span>
    </div>

    <div class="receipt-qr-section">
      <div class="qr-frame">
        <div class="qr-skeleton" aria-hidden="true"></div>
        <img
          src="${escapeHtml(vietqr.qr_url)}"
          alt="Mã VietQR thanh toán cho đơn ${escapeHtml(vietqr.order_id)}"
          loading="lazy"
        />
        <div class="qr-revoked-overlay hidden">Đã thu hồi / Hết hạn</div>
      </div>
      <p class="qr-caption">Quét mã bằng ứng dụng MoMo hoặc app ngân hàng bất kỳ</p>
    </div>

    <div class="receipt-divider" aria-hidden="true">
      <span class="cutout cutout-left"></span>
      <span class="cutout cutout-right"></span>
    </div>

    <div class="receipt-details">
      <div class="receipt-row">
        <span class="receipt-label">Số tiền thanh toán</span>
        <strong class="receipt-amount">${formatVND(expectedAmount)}</strong>
      </div>

      <div class="receipt-row">
        <span class="receipt-label">Mã đơn hàng</span>
        <span class="receipt-value">${escapeHtml(vietqr.order_id)}</span>
      </div>

      ${recipientRowHtml}

      <div class="receipt-row">
        <span class="receipt-label">Ngân hàng · STK</span>
        <span class="receipt-value-wrap">
          <span class="receipt-value">${escapeHtml(vietqr.bank_id)} · ${escapeHtml(vietqr.account_no)}</span>
          <button type="button" class="btn-copy" data-copy-account aria-label="Sao chép số tài khoản">
            ${SVG_ICONS.copy}
            <span>Chép</span>
          </button>
        </span>
      </div>

      <div class="receipt-row">
        <span class="receipt-label">Chủ tài khoản</span>
        <span class="receipt-value">${escapeHtml(vietqr.account_name)}</span>
      </div>

      <div class="receipt-row">
        <span class="receipt-label">Nội dung CK</span>
        <span class="receipt-value-wrap">
          <span class="receipt-value">${escapeHtml(vietqr.add_info)}</span>
          <button type="button" class="btn-copy" data-copy-info aria-label="Sao chép nội dung chuyển khoản">
            ${SVG_ICONS.copy}
            <span>Chép</span>
          </button>
        </span>
      </div>

      ${itemsSummaryHtml}

      <div class="receipt-actions">
        <button type="button" class="btn-sim btn-sim-paid">
          ${SVG_ICONS.checkCircle}
          <span>Thanh toán đủ</span>
        </button>
        <button type="button" class="btn-sim btn-sim-mismatch">
          ${SVG_ICONS.alertCircle}
          <span>Chuyển thiếu 50k</span>
        </button>
      </div>

      <div class="payment-status-box hidden" aria-live="polite"></div>
    </div>
  `;

  // Handle QR image skeleton hide & error fallback
  const qrImg = card.querySelector(".qr-frame img");
  const qrSkeleton = card.querySelector(".qr-skeleton");
  qrImg.addEventListener("load", () => {
    qrSkeleton.classList.add("hidden");
    scrollToBottom();
  });
  qrImg.addEventListener("error", () => {
    qrSkeleton.classList.add("hidden");
    qrImg.alt = "Không tải được ảnh VietQR. Vui lòng kiểm tra kết nối mạng.";
  });

  // Start 05:00 countdown
  const timerEl = card.querySelector(".receipt-timer");
  const timerId = startQrCountdown(vietqr.order_id, timerEl);

  // Copy buttons
  const btnCopyAccount = card.querySelector("[data-copy-account]");
  const btnCopyInfo = card.querySelector("[data-copy-info]");
  btnCopyAccount.addEventListener("click", () => {
    copyTextToClipboard(String(vietqr.account_no || ""), btnCopyAccount);
  });
  btnCopyInfo.addEventListener("click", () => {
    copyTextToClipboard(String(vietqr.add_info || ""), btnCopyInfo);
  });

  // Payment reconciliation simulation buttons
  const btnPaid = card.querySelector(".btn-sim-paid");
  const btnMismatch = card.querySelector(".btn-sim-mismatch");
  const statusBox = card.querySelector(".payment-status-box");
  const overlayEl = card.querySelector(".qr-revoked-overlay");
  const captionEl = card.querySelector(".qr-caption");

  qrCardRegistry.set(vietqr.order_id, {
    card,
    timerId,
    timerEl,
    statusBox,
    overlayEl,
    captionEl,
    buttons: [btnPaid, btnMismatch],
    copyButtons: [btnCopyAccount, btnCopyInfo],
    paid: false,
    revoked: false,
  });

  btnPaid.addEventListener("click", () => {
    simulatePayment(
      vietqr.order_id,
      expectedAmount,
      expectedAmount,
      statusBox,
      [btnPaid, btnMismatch],
      timerId,
      timerEl
    );
  });

  btnMismatch.addEventListener("click", () => {
    simulatePayment(
      vietqr.order_id,
      shortAmount,
      expectedAmount,
      statusBox,
      [btnPaid, btnMismatch],
      timerId,
      timerEl
    );
  });

  row.appendChild(card);
  chatMessagesEl.appendChild(row);
  scrollToBottom();
}

// --- Render Phiếu xác nhận đơn hàng COD (tuyệt đối không hiển thị risk_score cho khách) ---
function appendCodOrderCard(orderSummary) {
  const row = document.createElement("div");
  row.className = "msg-row bot qr-row";

  const avatar = document.createElement("div");
  avatar.className = "bot-avatar";
  avatar.innerHTML = SVG_ICONS.sparkles;
  row.appendChild(avatar);

  let itemsSummaryHtml = "";
  if (Array.isArray(orderSummary.items) && orderSummary.items.length > 0) {
    const itemsText = orderSummary.items
      .map((item) => `${escapeHtml(item.name || item.id)} x${escapeHtml(item.qty)}`)
      .join(", ");
    const discountNote =
      Number(orderSummary.discount_amount || 0) > 0
        ? `<br><strong>Ưu đãi (${escapeHtml(orderSummary.discount_code)}):</strong> -${formatVND(orderSummary.discount_amount)}`
        : "";
    itemsSummaryHtml = `<div class="receipt-items"><strong>Sản phẩm:</strong> ${itemsText}${discountNote}</div>`;
  }

  const orderId = String(orderSummary.order_id || "");
  const recipientText = [orderSummary.recipient_name || orderSummary.customer_name, orderSummary.customer_phone]
    .filter(Boolean)
    .map((val) => escapeHtml(val))
    .join(" · ");
  const addressText = orderSummary.delivery_city
    ? `${escapeHtml(orderSummary.delivery_address || "")} (${escapeHtml(orderSummary.delivery_city)})`
    : escapeHtml(orderSummary.delivery_address || "");

  const card = document.createElement("article");
  card.className = "vietqr-card cod-card";
  card.setAttribute("aria-label", `Phiếu xác nhận đơn COD ${orderId}`);

  card.innerHTML = `
    <div class="receipt-header cod-header">
      <span class="receipt-badge cod-badge">
        ${SVG_ICONS.truck}
        <span>Đơn hàng COD · Đã tiếp nhận</span>
      </span>
      <span class="receipt-timer cod-status-pill">
        ${SVG_ICONS.clock}
        <span>Chờ xác nhận</span>
      </span>
    </div>

    <div class="receipt-details cod-details">
      <div class="receipt-row">
        <span class="receipt-label">Tổng tiền thu hộ</span>
        <strong class="receipt-amount">${formatVND(orderSummary.total_amount)}</strong>
      </div>

      <div class="receipt-row">
        <span class="receipt-label">Mã đơn hàng</span>
        <span class="receipt-value-wrap">
          <span class="receipt-value">${escapeHtml(orderId)}</span>
          <button type="button" class="btn-copy" data-copy-order-id aria-label="Sao chép mã đơn hàng">
            ${SVG_ICONS.copy}
            <span>Chép</span>
          </button>
        </span>
      </div>

      <div class="receipt-row">
        <span class="receipt-label">Thanh toán</span>
        <span class="receipt-value">Thu hộ khi nhận hàng (COD)</span>
      </div>

      <div class="receipt-row">
        <span class="receipt-label">Người nhận</span>
        <span class="receipt-value">${recipientText}</span>
      </div>

      <div class="receipt-row">
        <span class="receipt-label">Địa chỉ giao</span>
        <span class="receipt-value">${addressText}</span>
      </div>

      ${itemsSummaryHtml}

      <div class="payment-status-box cod-notice" aria-live="polite">
        ${SVG_ICONS.checkCircle}
        <span>Shop đã tiếp nhận đơn COD và sẽ xác nhận sớm. Anh/chị vui lòng giữ liên lạc qua SĐT trên nhé!</span>
      </div>
    </div>
  `;

  const btnCopyOrderId = card.querySelector("[data-copy-order-id]");
  if (btnCopyOrderId) {
    btnCopyOrderId.addEventListener("click", () => {
      copyTextToClipboard(orderId, btnCopyOrderId);
    });
  }

  row.appendChild(card);
  chatMessagesEl.appendChild(row);
  scrollToBottom();
}

// --- Luồng API 2: Đối soát thanh toán (PATCH /orders/{order_id}/payment) ---
async function simulatePayment(
  orderId,
  paidAmount,
  expectedAmount,
  statusBox,
  buttons,
  timerId,
  timerEl
) {
  buttons.forEach((btn) => {
    btn.disabled = true;
  });

  statusBox.className = "payment-status-box";
  statusBox.textContent = "Đang gửi tín hiệu đối soát thanh toán...";

  const isExact = Number(paidAmount) === Number(expectedAmount);
  const diffAmount = Math.abs(Number(expectedAmount) - Number(paidAmount));
  let isOrderPaid = false;

  try {
    const res = await authFetch(
      `${API_BASE_URL}/orders/${encodeURIComponent(orderId)}/payment`,
      {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ paid_amount: paidAmount }),
      }
    );

    if (res.status === 404 || res.status === 405) {
      statusBox.className = `payment-status-box ${isExact ? "paid" : "mismatch"}`;
      if (isExact) {
        isOrderPaid = true;
        const reg = qrCardRegistry.get(orderId);
        if (reg) reg.paid = true;
        clearInterval(timerId);
        activeQrTimers.delete(timerId);
        timerEl.innerHTML = `${SVG_ICONS.check}<span>Đã thanh toán (Demo)</span>`;
        statusBox.innerHTML = `<strong>Mô phỏng đối soát (Fallback HTTP ${res.status}): Paid</strong><br>Đã ghi nhận cục bộ ${formatVND(paidAmount)} cho đơn ${escapeHtml(orderId)}.`;
      } else {
        statusBox.innerHTML = `<strong>Mô phỏng lệch tiền (Fallback HTTP ${res.status}): Mismatch</strong><br>Nhận ${formatVND(paidAmount)} / ${formatVND(expectedAmount)} (lệch ${formatVND(diffAmount)}).`;
      }
      return;
    }

    if (!res.ok) {
      const errData = await res.json().catch(() => ({}));
      throw new Error(errData.detail || `HTTP ${res.status}`);
    }

    const updated = await res.json();
    const statusText = updated.payment_status || (isExact ? "Paid" : "Mismatch");
    const isPaid = String(statusText).toLowerCase() === "paid";

    statusBox.className = `payment-status-box ${isPaid ? "paid" : "mismatch"}`;
    if (isPaid) {
      isOrderPaid = true;
      const reg = qrCardRegistry.get(orderId);
      if (reg) reg.paid = true;
      clearInterval(timerId);
      activeQrTimers.delete(timerId);
      timerEl.innerHTML = `${SVG_ICONS.check}<span>Đã thanh toán</span>`;
      statusBox.innerHTML = `<strong>Đối soát thành công: ${escapeHtml(statusText)}</strong><br>Đã nhận đủ ${formatVND(paidAmount)} cho đơn ${escapeHtml(orderId)}.`;
    } else {
      statusBox.innerHTML = `<strong>Cảnh báo lệch tiền: ${escapeHtml(statusText)}</strong><br>Nhận ${formatVND(paidAmount)} / ${formatVND(expectedAmount)} (lệch ${formatVND(diffAmount)}).`;
    }
  } catch (err) {
    statusBox.className = "payment-status-box error";
    statusBox.textContent = `Không thể gọi API đối soát: ${err.message}`;
  } finally {
    if (!isOrderPaid) {
      buttons.forEach((btn) => {
        btn.disabled = false;
      });
    }
    scrollToBottom();
  }
}

// --- Luồng API 1: Chat với Gemini Agent (POST /chat & POST /chat/reset?session_id=...) ---
async function sendMessage(text) {
  const trimmed = text.trim();
  if (!trimmed || isSending) return;

  isSending = true;
  chatInputEl.disabled = true;
  btnSendEl.disabled = true;

  appendMessage("user", trimmed);
  chatInputEl.value = "";
  appendTypingIndicator();

  const selectedPhone = currentUser.customer_phone || null;

  try {
    const res = await authFetch(`${API_BASE_URL}/chat`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        session_id: sessionId,
        message: trimmed,
        customer_phone: selectedPhone,
      }),
    });

    const data = await res.json().catch(() => ({}));
    removeTypingIndicator();

    if (!res.ok) {
      throw new Error(data.detail || `Lỗi máy chủ (${res.status})`);
    }

    if (data.cancelled_order_id) {
      revokeQrCard(
        data.cancelled_order_id,
        "Đơn hàng đã thu hồi theo yêu cầu · Mã VietQR không còn hiệu lực."
      );
    }

    appendMessage("bot", data.reply || "Hệ thống không có phản hồi.");

    if (data.vietqr) {
      appendVietQRCard(data.vietqr, data.order_summary || null);
    } else if (data.order_summary) {
      appendCodOrderCard(data.order_summary);
    }
  } catch (err) {
    removeTypingIndicator();
    appendMessage(
      "bot",
      `Không thể kết nối tới trợ lý AI: ${err.message}. Vui lòng kiểm tra Backend FastAPI đang chạy tại ${API_BASE_URL}.`,
      true
    );
  } finally {
    isSending = false;
    chatInputEl.disabled = false;
    btnSendEl.disabled = false;
    chatInputEl.focus();
  }
}

async function resetChat() {
  activeQrTimers.forEach((id) => clearInterval(id));
  activeQrTimers.clear();
  qrCardRegistry.clear();

  try {
    await authFetch(
      `${API_BASE_URL}/chat/reset?session_id=${encodeURIComponent(sessionId)}`,
      { method: "POST" }
    );
  } catch (err) {
    console.warn("Cảnh báo reset phiên trên server:", err);
  }

  sessionId = generateSessionId();
  sessionStorage.setItem(SESSION_STORAGE_KEY, sessionId);
  chatMessagesEl.innerHTML = "";
  showWelcomeMessage();
}

async function logoutCustomer() {
  if (promoPollTimerId) {
    clearInterval(promoPollTimerId);
    promoPollTimerId = null;
  }
  activeQrTimers.forEach((id) => clearInterval(id));
  activeQrTimers.clear();
  qrCardRegistry.clear();

  try {
    await fetch(
      `${API_BASE_URL}/chat/reset?session_id=${encodeURIComponent(sessionId)}`,
      {
        method: "POST",
        headers: { Authorization: `Bearer ${authSession ? authSession.token : ""}` },
      }
    );
  } catch {
    // Bỏ qua lỗi mạng khi thoát phiên
  }
  redirectToLogin();
}

function showWelcomeMessage() {
  const name = currentUser.customer_name ? ` **${currentUser.customer_name}**` : " anh/chị";
  appendMessage(
    "bot",
    `Xin chào${name}! Em là **Trợ lý AI của MoMo Demo Shop**.\nEm có thể giúp anh/chị kiểm tra tồn kho thực tế, tư vấn sản phẩm và tạo đơn thanh toán **VietQR động** nhanh chóng. Anh/chị đang quan tâm sản phẩm nào ạ?`
  );
}

// --- Luồng API 3: PR / Re-marketing (Polling 4s GET /promotions/latest — do Quản lý phát) ---
async function pollLatestPromotion() {
  try {
    const res = await authFetch(`${API_BASE_URL}/promotions/latest`);
    if (!res.ok) return;

    const promo = await res.json();
    if (!promo || !promo.promo_id) {
      if (currentPromo !== null) {
        currentPromo = null;
        lastSeenPromoId = null;
        promoBannerEl.classList.add("hidden");
      }
      return;
    }
    if (promo.promo_id === lastSeenPromoId) return;

    lastSeenPromoId = promo.promo_id;
    currentPromo = promo;
    renderPromoBanner(promo);
  } catch {
    // Bỏ qua lỗi mạng tạm thời trong lúc polling ngầm
  }
}

function renderPromoBanner(promo) {
  promoTitleEl.textContent = promo.title || "Ưu đãi mới từ MoMo Shop";
  promoTextEl.textContent = promo.content || "";

  if (promo.discount_code) {
    promoCodeEl.textContent = promo.discount_code;
    promoCodeEl.classList.remove("hidden");
  } else {
    promoCodeEl.classList.add("hidden");
  }

  promoBannerEl.classList.remove("hidden");
}

// --- Event Listeners ---
chatFormEl.addEventListener("submit", (event) => {
  event.preventDefault();
  sendMessage(chatInputEl.value);
});

document.querySelectorAll(".chip").forEach((chip) => {
  chip.addEventListener("click", () => {
    const msg = chip.getAttribute("data-msg");
    if (msg) sendMessage(msg);
  });
});

btnResetEl.addEventListener("click", resetChat);
if (btnLogoutEl) {
  btnLogoutEl.addEventListener("click", logoutCustomer);
}

btnClosePromoEl.addEventListener("click", () => {
  promoBannerEl.classList.add("hidden");
});

btnUsePromoEl.addEventListener("click", () => {
  promoBannerEl.classList.add("hidden");
  if (!currentPromo) return;
  const codeText = currentPromo.discount_code
    ? ` (mã ${currentPromo.discount_code})`
    : "";
  sendMessage(
    `Mình muốn áp dụng ưu đãi "${currentPromo.title}"${codeText}. Shop tư vấn giúp mình sản phẩm đang còn hàng nhé!`
  );
});

// --- Khởi chạy ---
async function initCustomerApp() {
  if (!authSession) return;
  renderUserHeader();

  try {
    const meRes = await authFetch(`${API_BASE_URL}/auth/me`);
    if (!meRes.ok) return;
    const meData = await meRes.json();
    if (meData.role !== "customer") {
      redirectToLogin();
      return;
    }
    currentUser = meData.user || currentUser;
    renderUserHeader();
  } catch {
    // Vẫn cho phép khởi tạo UI từ phiên đã lưu nếu mạng tạm gián đoạn
  }

  showWelcomeMessage();
  pollLatestPromotion();
  promoPollTimerId = setInterval(pollLatestPromotion, PROMO_POLL_INTERVAL_MS);
}

initCustomerApp();
