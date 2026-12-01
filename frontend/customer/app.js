// Khi deploy lên AWS S3 ở Bước 4, chỉ cần đổi duy nhất dòng này sang URL EC2 của Dev B
const API_BASE_URL = "http://127.0.0.1:8000";
const SESSION_STORAGE_KEY = "momo_b2c_session_id";
const PROMO_POLL_INTERVAL_MS = 4000;

// --- DOM Elements ---
const chatMessagesEl = document.getElementById("chat-messages");
const chatFormEl = document.getElementById("chat-form");
const chatInputEl = document.getElementById("chat-input");
const btnSendEl = document.getElementById("btn-send");
const personaSelectEl = document.getElementById("persona-select");
const btnTestPrEl = document.getElementById("btn-test-pr");
const btnResetEl = document.getElementById("btn-reset");

const promoBannerEl = document.getElementById("promo-banner");
const promoTitleEl = document.getElementById("promo-title");
const promoCodeEl = document.getElementById("promo-code");
const promoTextEl = document.getElementById("promo-text");
const btnUsePromoEl = document.getElementById("btn-use-promo");
const btnClosePromoEl = document.getElementById("btn-close-promo");

// --- State ---
let sessionId = getOrCreateSessionId();
let isSending = false;
let lastSeenPromoId = null;
let currentPromo = null;

// --- Helpers ---
function generateSessionId() {
  return `sess_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
}

function getOrCreateSessionId() {
  let saved = localStorage.getItem(SESSION_STORAGE_KEY);
  if (!saved) {
    saved = generateSessionId();
    localStorage.setItem(SESSION_STORAGE_KEY, saved);
  }
  return saved;
}

function formatVND(amount) {
  return new Intl.NumberFormat("vi-VN").format(Number(amount || 0)) + "đ";
}

function escapeHtml(str) {
  return String(str)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function formatBotText(rawText) {
  // Escape HTML trước để chống XSS, sau đó chuyển **in đậm** và xuống dòng
  const safe = escapeHtml(rawText);
  return safe
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    .replace(/\n/g, "<br>");
}

function scrollToBottom() {
  chatMessagesEl.scrollTop = chatMessagesEl.scrollHeight;
}

function appendMessage(role, text, isError = false) {
  const row = document.createElement("div");
  row.className = `msg-row ${role}`;

  const bubble = document.createElement("div");
  bubble.className = `bubble${isError ? " error" : ""}`;
  bubble.innerHTML = role === "bot" ? formatBotText(text) : escapeHtml(text);

  row.appendChild(bubble);
  chatMessagesEl.appendChild(row);
  scrollToBottom();
  return row;
}

function appendTypingIndicator() {
  const row = document.createElement("div");
  row.className = "msg-row bot";
  row.id = "typing-row";
  row.innerHTML = `
    <div class="bubble">
      <div class="typing-dots">
        <span></span><span></span><span></span>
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

// --- Render thẻ VietQR động & nút mô phỏng đối soát ---
function appendVietQRCard(vietqr) {
  const row = document.createElement("div");
  row.className = "msg-row bot";

  const expectedAmount = Number(vietqr.amount);
  const shortAmount = Math.max(1000, expectedAmount - 50000);

  const card = document.createElement("div");
  card.className = "vietqr-card";
  card.innerHTML = `
    <div class="vietqr-badge">💳 Thanh toán VietQR / MoMo</div>
    <div class="vietqr-img-wrap">
      <img src="${escapeHtml(vietqr.qr_url)}" alt="Mã VietQR đơn ${escapeHtml(vietqr.order_id)}" loading="lazy" />
    </div>
    <div class="vietqr-info">
      <div class="vietqr-info-row">
        <span>Mã đơn hàng:</span>
        <strong>${escapeHtml(vietqr.order_id)}</strong>
      </div>
      <div class="vietqr-info-row">
        <span>Số tiền:</span>
        <strong class="vietqr-amount">${formatVND(expectedAmount)}</strong>
      </div>
      <div class="vietqr-info-row">
        <span>Ngân hàng:</span>
        <strong>${escapeHtml(vietqr.bank_id)} — ${escapeHtml(vietqr.account_no)}</strong>
      </div>
      <div class="vietqr-info-row">
        <span>Chủ TK:</span>
        <strong>${escapeHtml(vietqr.account_name)}</strong>
      </div>
      <div class="vietqr-info-row">
        <span>Nội dung CK:</span>
        <strong>${escapeHtml(vietqr.add_info)}</strong>
      </div>
    </div>
    <div class="vietqr-actions">
      <button type="button" class="btn-sim btn-sim-paid">✅ Thanh toán đủ</button>
      <button type="button" class="btn-sim btn-sim-mismatch">⚠️ Chuyển thiếu 50k</button>
    </div>
    <div class="payment-status-box hidden"></div>
  `;

  const btnPaid = card.querySelector(".btn-sim-paid");
  const btnMismatch = card.querySelector(".btn-sim-mismatch");
  const statusBox = card.querySelector(".payment-status-box");

  btnPaid.addEventListener("click", () => {
    simulatePayment(vietqr.order_id, expectedAmount, expectedAmount, statusBox, [btnPaid, btnMismatch]);
  });

  btnMismatch.addEventListener("click", () => {
    simulatePayment(vietqr.order_id, shortAmount, expectedAmount, statusBox, [btnPaid, btnMismatch]);
  });

  row.appendChild(card);
  chatMessagesEl.appendChild(row);
  scrollToBottom();
}

async function simulatePayment(orderId, paidAmount, expectedAmount, statusBox, buttons) {
  buttons.forEach((b) => (b.disabled = true));
  statusBox.className = "payment-status-box";
  statusBox.textContent = "Đang gửi tín hiệu đối soát thanh toán...";

  const isExact = paidAmount >= expectedAmount;

  try {
    const res = await fetch(
      `${API_BASE_URL}/orders/${encodeURIComponent(orderId)}/payment`,
      {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ paid_amount: paidAmount }),
      }
    );

    // Fallback UI khi Dev B chưa mở route PATCH /orders/{order_id}/payment
    if (res.status === 404 || res.status === 405) {
      statusBox.className = `payment-status-box ${isExact ? "paid" : "mismatch"}`;
      statusBox.innerHTML = isExact
        ? `<strong>[Demo Fallback] Trạng thái: Paid</strong><br>Đã ghi nhận đủ ${formatVND(paidAmount)}. (Chờ Dev B mở route PATCH /orders/{id}/payment để đồng bộ Sheets)`
        : `<strong>[Demo Fallback] Trạng thái: Mismatch</strong><br>Khách chuyển ${formatVND(paidAmount)} / ${formatVND(expectedAmount)} — thiếu ${formatVND(expectedAmount - paidAmount)}.`;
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
    statusBox.innerHTML = isPaid
      ? `<strong>✅ Đối soát thành công: ${escapeHtml(statusText)}</strong><br>Đã nhận đủ ${formatVND(paidAmount)} cho đơn ${escapeHtml(orderId)}.`
      : `<strong>⚠️ Cảnh báo lệch tiền: ${escapeHtml(statusText)}</strong><br>Nhận ${formatVND(paidAmount)} / ${formatVND(expectedAmount)} (lệch ${formatVND(expectedAmount - paidAmount)}).`;
  } catch (err) {
    statusBox.className = "payment-status-box error";
    statusBox.textContent = `Không gọi được API đối soát: ${err.message}`;
  } finally {
    buttons.forEach((b) => (b.disabled = false));
  }
}

// --- Gửi tin nhắn tới POST /chat ---
async function sendMessage(text) {
  const trimmed = text.trim();
  if (!trimmed || isSending) return;

  isSending = true;
  chatInputEl.disabled = true;
  btnSendEl.disabled = true;

  appendMessage("user", trimmed);
  chatInputEl.value = "";
  appendTypingIndicator();

  const selectedPhone = personaSelectEl.value || null;

  try {
    const res = await fetch(`${API_BASE_URL}/chat`, {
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

    appendMessage("bot", data.reply);

    if (data.vietqr) {
      appendVietQRCard(data.vietqr);
    }
  } catch (err) {
    removeTypingIndicator();
    appendMessage(
      "bot",
      `Không thể kết nối trợ lý AI: ${err.message}. Hãy kiểm tra server FastAPI đang chạy ở cổng 8000 nhé!`,
      true
    );
  } finally {
    isSending = false;
    chatInputEl.disabled = false;
    btnSendEl.disabled = false;
    chatInputEl.focus();
  }
}

// --- Làm mới phiên chat (Lưu ý: session_id truyền qua query string đúng theo chat.py) ---
async function resetChat() {
  try {
    await fetch(
      `${API_BASE_URL}/chat/reset?session_id=${encodeURIComponent(sessionId)}`,
      { method: "POST" }
    );
  } catch (err) {
    console.warn("Reset backend warning:", err);
  }

  sessionId = generateSessionId();
  localStorage.setItem(SESSION_STORAGE_KEY, sessionId);
  chatMessagesEl.innerHTML = "";
  showWelcomeMessage();
}

function showWelcomeMessage() {
  appendMessage(
    "bot",
    "Xin chào anh/chị! Em là **Trợ lý AI của MoMo Demo Shop** 🛍️\nEm có thể giúp anh/chị kiểm tra tồn kho, tư vấn sản phẩm và tạo đơn thanh toán VietQR nhanh chóng. Anh/chị đang tìm món đồ nào ạ?"
  );
}

// --- Polling & Broadcast PR/Re-marketing ---
async function pollLatestPromotion() {
  const phone = personaSelectEl.value;
  const query = phone ? `?phone=${encodeURIComponent(phone)}` : "";

  try {
    const res = await fetch(`${API_BASE_URL}/promotions/latest${query}`);
    if (!res.ok) return;

    const promo = await res.json();
    if (!promo || !promo.promo_id) return;
    if (promo.promo_id === lastSeenPromoId) return;

    lastSeenPromoId = promo.promo_id;
    currentPromo = promo;
    renderPromoBanner(promo);
  } catch {
    // Bỏ qua lỗi mạng tạm thời khi polling ngầm để tránh spam giao diện
  }
}

function renderPromoBanner(promo) {
  promoTitleEl.textContent = promo.title || "Ưu đãi đặc biệt!";
  promoTextEl.textContent = promo.content || "";

  if (promo.discount_code) {
    promoCodeEl.textContent = promo.discount_code;
    promoCodeEl.classList.remove("hidden");
  } else {
    promoCodeEl.classList.add("hidden");
  }

  promoBannerEl.classList.remove("hidden");
}

async function triggerTestPromo() {
  const phone = personaSelectEl.value || null;
  try {
    const res = await fetch(`${API_BASE_URL}/promotions/broadcast`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        title: "🎉 Flash Sale Tri Ân Khách MoMo!",
        content: "Giảm ngay 20% cho đơn đặt hàng hôm nay qua VietQR MoMo.",
        discount_code: "MOMO20",
        target_phone: phone,
      }),
    });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    // Gọi poll ngay lập tức để hiện banner không cần đợi hết 4 giây
    await pollLatestPromotion();
  } catch (err) {
    appendMessage("bot", `Không phát được thông báo PR thử nghiệm: ${err.message}`, true);
  }
}

// --- Event Listeners ---
chatFormEl.addEventListener("submit", (e) => {
  e.preventDefault();
  sendMessage(chatInputEl.value);
});

document.querySelectorAll(".chip").forEach((chip) => {
  chip.addEventListener("click", () => {
    const msg = chip.getAttribute("data-msg");
    if (msg) sendMessage(msg);
  });
});

btnResetEl.addEventListener("click", resetChat);
btnTestPrEl.addEventListener("click", triggerTestPromo);

btnClosePromoEl.addEventListener("click", () => {
  promoBannerEl.classList.add("hidden");
});

btnUsePromoEl.addEventListener("click", () => {
  promoBannerEl.classList.add("hidden");
  if (!currentPromo) return;
  const codePart = currentPromo.discount_code
    ? ` (mã ${currentPromo.discount_code})`
    : "";
  sendMessage(
    `Mình muốn áp dụng ưu đãi "${currentPromo.title}"${codePart}. Shop tư vấn giúp mình sản phẩm đang còn hàng nhé!`
  );
});

personaSelectEl.addEventListener("change", () => {
  // Kiểm tra lại xem persona vừa chọn có ưu đãi riêng nào không
  lastSeenPromoId = null;
  pollLatestPromotion();
});

// --- Khởi chạy ---
showWelcomeMessage();
pollLatestPromotion();
setInterval(pollLatestPromotion, PROMO_POLL_INTERVAL_MS);