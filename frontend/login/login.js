const API_BASE_URL =
  window.location.protocol.startsWith("http") && window.location.port === "8000"
    ? window.location.origin
    : "http://127.0.0.1:8000";

const AUTH_STORAGE_KEY = "momo_auth_session";
const CHAT_SESSION_KEY = "momo_b2c_session_id";

const tabLoginEl = document.getElementById("tab-login");
const tabRegisterEl = document.getElementById("tab-register");
const loginFormEl = document.getElementById("login-form");
const registerFormEl = document.getElementById("register-form");
const feedbackEl = document.getElementById("auth-feedback");

const loginIdentifierEl = document.getElementById("login-identifier");
const loginPasswordEl = document.getElementById("login-password");
const btnLoginSubmitEl = document.getElementById("btn-login-submit");

const regPhoneEl = document.getElementById("reg-phone");
const regNameEl = document.getElementById("reg-name");
const regCityEl = document.getElementById("reg-city");
const regPasswordEl = document.getElementById("reg-password");
const btnRegisterSubmitEl = document.getElementById("btn-register-submit");

function showError(message) {
  feedbackEl.textContent = message;
  feedbackEl.classList.remove("hidden");
}

function clearError() {
  feedbackEl.textContent = "";
  feedbackEl.classList.add("hidden");
}

function redirectByRole(role) {
  if (role === "admin") {
    window.location.replace("../dashboard/index.html");
  } else {
    window.location.replace("../customer/index.html");
  }
}

function saveAuthAndRedirect(data) {
  sessionStorage.setItem(
    AUTH_STORAGE_KEY,
    JSON.stringify({
      token: data.token,
      role: data.role,
      user: data.user || {},
    })
  );
  sessionStorage.removeItem(CHAT_SESSION_KEY);
  redirectByRole(data.role);
}

function switchTab(mode) {
  clearError();
  const isLogin = mode === "login";
  tabLoginEl.classList.toggle("is-active", isLogin);
  tabLoginEl.setAttribute("aria-selected", String(isLogin));
  tabRegisterEl.classList.toggle("is-active", !isLogin);
  tabRegisterEl.setAttribute("aria-selected", String(!isLogin));

  loginFormEl.classList.toggle("hidden", !isLogin);
  registerFormEl.classList.toggle("hidden", isLogin);
  if (isLogin) {
    loginIdentifierEl.focus();
  } else {
    regPhoneEl.focus();
  }
}

async function checkExistingSession() {
  const raw = sessionStorage.getItem(AUTH_STORAGE_KEY);
  if (!raw) return;
  try {
    const parsed = JSON.parse(raw);
    if (!parsed || !parsed.token) return;
    const res = await fetch(`${API_BASE_URL}/auth/me`, {
      headers: { Authorization: `Bearer ${parsed.token}` },
    });
    if (res.ok) {
      const me = await res.json();
      redirectByRole(me.role);
      return;
    }
  } catch {
    // Nếu mạng chập chờn hoặc token hỏng thì cho phép đăng nhập lại
  }
  sessionStorage.removeItem(AUTH_STORAGE_KEY);
}

tabLoginEl.addEventListener("click", () => switchTab("login"));
tabRegisterEl.addEventListener("click", () => switchTab("register"));

document.querySelectorAll(".btn-toggle-pw").forEach((btn) => {
  btn.addEventListener("click", () => {
    const input = document.getElementById(btn.dataset.target);
    if (!input) return;
    const isHidden = input.type === "password";
    input.type = isHidden ? "text" : "password";
    btn.textContent = isHidden ? "Ẩn" : "Hiện";
  });
});

loginFormEl.addEventListener("submit", async (event) => {
  event.preventDefault();
  clearError();

  const identifier = loginIdentifierEl.value.trim();
  const password = loginPasswordEl.value;
  if (!identifier || !password) {
    showError("Vui lòng nhập đầy đủ số điện thoại/tài khoản và mật khẩu.");
    return;
  }

  btnLoginSubmitEl.disabled = true;
  try {
    const res = await fetch(`${API_BASE_URL}/auth/login`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ identifier, password }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.detail || `Đăng nhập thất bại (${res.status})`);
    }
    saveAuthAndRedirect(data);
  } catch (err) {
    showError(err.message || "Không thể kết nối máy chủ xác thực.");
  } finally {
    btnLoginSubmitEl.disabled = false;
  }
});

registerFormEl.addEventListener("submit", async (event) => {
  event.preventDefault();
  clearError();

  const phone = regPhoneEl.value.trim();
  const name = regNameEl.value.trim();
  const city = regCityEl.value.trim();
  const password = regPasswordEl.value;

  if (!/^0\d{9}$/.test(phone)) {
    showError("Số điện thoại phải gồm đúng 10 chữ số và bắt đầu bằng số 0.");
    return;
  }
  if (!name) {
    showError("Vui lòng nhập họ và tên của bạn.");
    return;
  }
  if (!city) {
    showError("Vui lòng nhập tỉnh/thành phố nhận hàng mặc định.");
    return;
  }
  if (password.length < 6) {
    showError("Mật khẩu cần có tối thiểu 6 ký tự.");
    return;
  }

  btnRegisterSubmitEl.disabled = true;
  try {
    const res = await fetch(`${API_BASE_URL}/auth/register`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        customer_phone: phone,
        customer_name: name,
        default_city: city,
        password,
      }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.detail || `Đăng ký thất bại (${res.status})`);
    }
    saveAuthAndRedirect(data);
  } catch (err) {
    showError(err.message || "Không thể tạo tài khoản lúc này.");
  } finally {
    btnRegisterSubmitEl.disabled = false;
  }
});

checkExistingSession();
