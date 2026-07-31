/* PricePilot Market Watch — Cognito auth + live API (no mock data). */
const CFG = window.PRICEPILOT_CONFIG || {};
const TOKEN_KEY = "pricepilot_id_token";
const REGION = "us-east-1";
const COGNITO = `https://cognito-idp.${REGION}.amazonaws.com/`;

let watches = [];
let memorySummary = "";
let authMode = "signin"; // signin | signup | confirm
let pendingConfirmEmail = "";
const filterState = { verdict: "all", store: "all", sort: "verdict" };

/* ---------------------------- Cognito helpers ---------------------------- */
async function cognito(target, body) {
  const res = await fetch(COGNITO, {
    method: "POST",
    headers: {
      "Content-Type": "application/x-amz-json-1.1",
      "X-Amz-Target": `AWSCognitoIdentityProviderService.${target}`,
    },
    body: JSON.stringify(body),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const msg = data.message || data.__type || "Auth request failed";
    throw new Error(msg.replace(/^.*Exception:\s*/i, "").replace(/^\w+#/, ""));
  }
  return data;
}

async function cognitoSignIn(email, password) {
  const data = await cognito("InitiateAuth", {
    AuthFlow: "USER_PASSWORD_AUTH",
    ClientId: CFG.userPoolClientId,
    AuthParameters: { USERNAME: email, PASSWORD: password },
  });
  const token = data.AuthenticationResult && data.AuthenticationResult.IdToken;
  if (!token) throw new Error("Sign-in did not return a token.");
  sessionStorage.setItem(TOKEN_KEY, token);
  return token;
}

async function cognitoSignUp(email, password, name) {
  return cognito("SignUp", {
    ClientId: CFG.userPoolClientId,
    Username: email,
    Password: password,
    UserAttributes: [
      { Name: "email", Value: email },
      ...(name ? [{ Name: "name", Value: name }] : []),
    ],
  });
}

async function cognitoConfirm(email, code) {
  return cognito("ConfirmSignUp", {
    ClientId: CFG.userPoolClientId,
    Username: email,
    ConfirmationCode: code,
  });
}

function getToken() {
  return sessionStorage.getItem(TOKEN_KEY);
}

function decodeClaims(token) {
  try {
    return JSON.parse(atob(token.split(".")[1]));
  } catch {
    return {};
  }
}

function decodeEmail(token) {
  return decodeClaims(token).email || "signed in";
}

function initials(email) {
  const local = (email || "PP").split("@")[0];
  return (local.slice(0, 2) || "PP").toUpperCase();
}

function hostedLogoutUrl() {
  const redirect = CFG.redirectUri || location.origin;
  return (
    `${CFG.hostedUiDomain}/logout?client_id=${CFG.userPoolClientId}` +
    `&logout_uri=${encodeURIComponent(redirect)}`
  );
}

function captureTokenFromHash() {
  if (!location.hash.includes("id_token")) return;
  const params = new URLSearchParams(location.hash.slice(1));
  const token = params.get("id_token");
  if (token) {
    sessionStorage.setItem(TOKEN_KEY, token);
    history.replaceState(null, "", location.pathname || "/");
  }
}

/* --------------------------------- API ---------------------------------- */
async function api(path, options = {}) {
  const res = await fetch(CFG.apiBaseUrl + path, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      Authorization: "Bearer " + getToken(),
      ...(options.headers || {}),
    },
  });
  if (res.status === 401) {
    sessionStorage.removeItem(TOKEN_KEY);
    showLogin();
    throw new Error("Session expired — please sign in again.");
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || "Request failed");
  return data;
}

/* ------------------------------ formatting ------------------------------ */
function money(cur, val) {
  if (val == null) return "—";
  const n = Number(val);
  if (Number.isNaN(n)) return "—";
  const symbol = (cur || "USD") === "USD" ? "$" : `${cur} `;
  return `${symbol}${n.toFixed(n % 1 ? 2 : 0)}`;
}

function fmtDelta(history) {
  const pts = (history || []).map((h) => h.price).filter((p) => p != null);
  if (pts.length < 2) return { text: "—", cls: "" };
  const last = pts[pts.length - 1];
  const prev = pts[pts.length - 2];
  const diff = last - prev;
  if (Math.abs(diff) < 0.01) return { text: "flat", cls: "" };
  const pct = ((diff / prev) * 100).toFixed(1);
  return diff < 0
    ? { text: `▼ ${Math.abs(pct)}%`, cls: "down" }
    : { text: `▲ ${pct}%`, cls: "up" };
}

function verdictClass(watch) {
  const status = watch.status || "active";
  if (status === "checking") return "checking";
  if (status === "unavailable") return "unavailable";
  const d = ((watch.verdict || {}).decision || "wait").toLowerCase();
  return d === "buy" ? "buy" : "wait";
}

function verdictLabel(watch) {
  const status = watch.status || "active";
  if (status === "checking") return "CHECKING…";
  if (status === "unavailable") return "NO PRICE";
  const d = ((watch.verdict || {}).decision || "wait").toLowerCase();
  return d === "buy" ? "BUY NOW" : "WAIT";
}

/* -------------------------------- draw ---------------------------------- */
function drawSpark(canvas, data, color) {
  if (!canvas || !data || data.length < 2) return;
  const ctx = canvas.getContext("2d");
  const dpr = window.devicePixelRatio || 1;
  const w = canvas.clientWidth || 300;
  const h = canvas.clientHeight || 44;
  canvas.width = w * dpr;
  canvas.height = h * dpr;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  const min = Math.min(...data);
  const max = Math.max(...data);
  const pad = 4;
  const xStep = (w - pad * 2) / (data.length - 1);
  const norm = (v) => h - pad - ((v - min) / (max - min || 1)) * (h - pad * 2);

  const grad = ctx.createLinearGradient(0, 0, 0, h);
  grad.addColorStop(0, color + "55");
  grad.addColorStop(1, color + "00");
  ctx.beginPath();
  data.forEach((v, i) => {
    const x = pad + i * xStep;
    const y = norm(v);
    if (i === 0) ctx.moveTo(x, y);
    else ctx.lineTo(x, y);
  });
  ctx.lineTo(w - pad, h);
  ctx.lineTo(pad, h);
  ctx.closePath();
  ctx.fillStyle = grad;
  ctx.fill();

  ctx.beginPath();
  data.forEach((v, i) => {
    const x = pad + i * xStep;
    const y = norm(v);
    if (i === 0) ctx.moveTo(x, y);
    else ctx.lineTo(x, y);
  });
  ctx.strokeStyle = color;
  ctx.lineWidth = 1.8;
  ctx.lineJoin = "round";
  ctx.stroke();

  const lastX = pad + (data.length - 1) * xStep;
  const lastY = norm(data[data.length - 1]);
  ctx.beginPath();
  ctx.arc(lastX, lastY, 2.6, 0, Math.PI * 2);
  ctx.fillStyle = color;
  ctx.fill();
}

/* ------------------------------ auth UI --------------------------------- */
function setAuthMode(mode) {
  authMode = mode;
  const err = document.getElementById("loginError");
  err.classList.remove("show");
  err.textContent = "";

  const isSignup = mode === "signup";
  const isConfirm = mode === "confirm";
  document.getElementById("formHeading").textContent = isConfirm
    ? "Verify your email"
    : isSignup
      ? "Create your account"
      : "Welcome back";
  document.getElementById("formSub").textContent = isConfirm
    ? `Enter the code we sent to ${pendingConfirmEmail}.`
    : isSignup
      ? "Set up PricePilot and Nova will start watching the moment you add your first item."
      : "Sign in to see what Nova's been watching while you were away.";

  document.getElementById("nameField").hidden = !isSignup;
  document.getElementById("confirmField").hidden = !isSignup;
  document.getElementById("codeField").hidden = !isConfirm;
  document.getElementById("password").closest(".field").hidden = isConfirm;
  document.getElementById("email").closest(".field").hidden = isConfirm;
  document.getElementById("submitLabel").textContent = isConfirm
    ? "Confirm account"
    : isSignup
      ? "Create account"
      : "Sign in";
  document.getElementById("demoNote").textContent = isConfirm
    ? "Check your inbox (and spam) for the Cognito verification code."
    : "Real Cognito account — passwords must be at least 8 characters.";

  const switchEl = document.getElementById("modeSwitch");
  if (isConfirm) {
    switchEl.innerHTML = `Didn't get a code? <a href="#" id="modeToggle">Back to sign in</a>`;
  } else if (isSignup) {
    switchEl.innerHTML = `Already have an account? <a href="#" id="modeToggle">Sign in</a>`;
  } else {
    switchEl.innerHTML = `New to PricePilot? <a href="#" id="modeToggle">Create an account</a>`;
  }
  document.getElementById("modeToggle").onclick = (e) => {
    e.preventDefault();
    setAuthMode(isSignup || isConfirm ? "signin" : "signup");
  };
}

function showLogin() {
  document.getElementById("loginScreen").classList.remove("hidden");
  document.getElementById("app").classList.remove("visible");
}

function showApp() {
  document.getElementById("loginScreen").classList.add("hidden");
  document.getElementById("app").classList.add("visible");
  const email = decodeEmail(getToken());
  document.getElementById("avatarBtn").textContent = initials(email);
  document.getElementById("userEmailLabel").textContent = email;
  loadAll();
}

function showError(msg) {
  const err = document.getElementById("loginError");
  err.textContent = msg;
  err.classList.add("show");
}

async function attemptAuth() {
  const submit = document.getElementById("loginSubmit");
  const email = document.getElementById("email").value.trim();
  const password = document.getElementById("password").value;
  const name = document.getElementById("fullName").value.trim();
  const confirm = document.getElementById("confirmPassword").value;
  const code = document.getElementById("confirmCode").value.trim();

  submit.classList.add("loading");
  try {
    if (authMode === "confirm") {
      if (!code) throw new Error("Enter the verification code from your email.");
      await cognitoConfirm(pendingConfirmEmail, code);
      await cognitoSignIn(pendingConfirmEmail, password || sessionStorage.getItem("pp_pending_pw") || "");
      sessionStorage.removeItem("pp_pending_pw");
      showApp();
      return;
    }
    if (!email || !password) throw new Error("Enter an email and password.");
    if (password.length < 8) throw new Error("Password must be at least 8 characters.");

    if (authMode === "signup") {
      if (password !== confirm) throw new Error("Passwords don't match.");
      await cognitoSignUp(email, password, name);
      pendingConfirmEmail = email;
      sessionStorage.setItem("pp_pending_pw", password);
      setAuthMode("confirm");
      showError("Account created — check your email for the verification code.");
      return;
    }

    await cognitoSignIn(email, password);
    showApp();
  } catch (e) {
    // Cognito sometimes returns UsernameExistsException after signup without confirm
    if (String(e.message).toLowerCase().includes("confirm")) {
      pendingConfirmEmail = email;
      sessionStorage.setItem("pp_pending_pw", password);
      setAuthMode("confirm");
    }
    showError(e.message || "Authentication failed.");
  } finally {
    submit.classList.remove("loading");
  }
}

/* ------------------------------ data load ------------------------------- */
async function loadAll() {
  await Promise.all([loadWatches(), loadMemory()]);
}

async function loadWatches() {
  const data = await api("/watches");
  watches = data.watches || [];
  renderAll();
  if (watches.some((w) => (w.status || "") === "checking")) pollWatches();
  return watches;
}

async function loadMemory() {
  try {
    const data = await api("/memory");
    memorySummary = (data.memory && data.memory.summary) || "";
    document.getElementById("memoryText").textContent =
      memorySummary || "Nothing yet — I'll learn as you add watches and mark buy/skip.";
    document.getElementById("statMemory").textContent = memorySummary ? "ON" : "—";
  } catch {
    document.getElementById("memoryText").textContent = "Couldn't load memory.";
  }
}

function pollWatches(times = 8, delay = 5000) {
  let n = 0;
  const timer = setInterval(async () => {
    n += 1;
    try {
      await loadWatches();
    } catch { /* ignore */ }
    if (n >= times || !watches.some((w) => (w.status || "") === "checking")) clearInterval(timer);
  }, delay);
}

/* ------------------------------- render --------------------------------- */
function getFiltered() {
  let items = watches.filter((w) => {
    const vc = verdictClass(w);
    if (filterState.verdict === "buy" && vc !== "buy") return false;
    if (filterState.verdict === "wait" && vc !== "wait") return false;
    if (filterState.store !== "all") {
      const stores = (w.sources || []).map((s) => s.store);
      if (!stores.includes(filterState.store) && w.bestStore !== filterState.store) return false;
    }
    return true;
  });
  items = items.slice().sort((a, b) => {
    switch (filterState.sort) {
      case "price-asc":
        return (a.bestPrice ?? 1e12) - (b.bestPrice ?? 1e12);
      case "price-desc":
        return (b.bestPrice ?? -1) - (a.bestPrice ?? -1);
      case "name":
        return (a.title || "").localeCompare(b.title || "");
      case "verdict":
      default: {
        const rank = (w) => (verdictClass(w) === "buy" ? 0 : verdictClass(w) === "checking" ? 1 : 2);
        return rank(a) - rank(b) || (b.updatedAt || 0) - (a.updatedAt || 0);
      }
    }
  });
  return items;
}

function updateStats() {
  const buys = watches.filter((w) => verdictClass(w) === "buy").length;
  const waits = watches.filter((w) => verdictClass(w) === "wait").length;
  const checking = watches.filter((w) => (w.status || "") === "checking").length;
  const stores = new Set();
  watches.forEach((w) => (w.sources || []).forEach((s) => s.store && stores.add(s.store)));

  document.getElementById("statDeals").textContent = String(buys);
  document.getElementById("statWatching").textContent = String(watches.length);
  document.getElementById("statChecking").textContent = String(checking);
  document.getElementById("statStores").textContent = `across ${stores.size} retailer${stores.size === 1 ? "" : "s"}`;
  document.getElementById("count-all").textContent = String(watches.length);
  document.getElementById("count-buy").textContent = String(buys);
  document.getElementById("count-wait").textContent = String(waits);
  document.getElementById("syncStatus").textContent =
    `WATCHING ${watches.length} ITEM${watches.length === 1 ? "" : "S"}` +
    (checking ? ` · ${checking} CHECKING` : "");

  const sel = document.getElementById("storeFilter");
  const current = sel.value;
  sel.innerHTML =
    '<option value="all">All stores</option>' +
    [...stores].sort().map((s) => `<option value="${s}">${s}</option>`).join("");
  sel.value = [...stores].includes(current) ? current : "all";
}

function buildTicker() {
  const track = document.getElementById("tickerTrack");
  if (!watches.length) {
    track.innerHTML = `<span class="ticker-item"><b>NO WATCHES YET</b> paste a product link to start</span>`.repeat(2);
    return;
  }
  const rows = watches.map((w) => {
    const d = fmtDelta(w.history);
    const cls = d.cls === "down" ? "delta-down" : d.cls === "up" ? "delta-up" : "";
    const short = (w.title || "PRODUCT").split(" ").slice(0, 4).join(" ").toUpperCase();
    return `<span class="ticker-item"><b>${short}</b> ${money(w.currency, w.bestPrice)} <span class="${cls}">${d.text}</span> <span style="color:var(--text-faint)">${w.bestStore || ""}</span></span>`;
  });
  track.innerHTML = rows.join("") + rows.join("");
}

function buildCards() {
  const grid = document.getElementById("grid");
  const items = getFiltered();
  document.getElementById("itemCount").textContent =
    `${items.length} item${items.length === 1 ? "" : "s"}`;

  if (!watches.length) {
    grid.innerHTML = `<div class="empty-state">No watches yet — paste a product link above and tell Nova your target.</div>`;
    return;
  }
  if (!items.length) {
    grid.innerHTML = `<div class="empty-state">Nothing matches those filters. <span id="emptyClear" style="color:var(--brand-soft);cursor:pointer;text-decoration:underline;">Clear them</span>.</div>`;
    const link = document.getElementById("emptyClear");
    if (link) link.onclick = clearFilters;
    return;
  }

  grid.innerHTML = items.map((w) => {
    const vc = verdictClass(w);
    const d = fmtDelta(w.history);
    const deltaCls = d.cls === "down" ? "down" : d.cls === "up" ? "up" : "";
    const stores = w.sources || [];
    const conf = ((w.verdict || {}).confidence || "").toUpperCase();
    const reason = (w.verdict || {}).reason || "";
    const thumb = w.image
      ? `<img src="${w.image}" alt="" />`
      : "◎";
    const target = w.targetPrice != null
      ? `Target: <b>under ${money(w.currency, w.targetPrice)}</b>`
      : `Goal: <b>${w.note || "notify on a good deal"}</b>`;
    const hist = (w.history || []).map((h) => h.price).filter((p) => p != null);
    const low = hist.length
      ? `tracked ${hist.length} check${hist.length === 1 ? "" : "s"}`
      : "awaiting first price";

    return `
    <div class="card ${vc}" data-id="${w.watchId}">
      <div class="card-top">
        <div class="thumb">${thumb}</div>
        <div class="card-title-wrap">
          <div class="card-title">${w.title || "Tracked product"}</div>
          <div class="card-store">${w.bestStore || stores[0]?.store || "—"}
            ${stores.length > 1 ? `<span class="store-count">+${stores.length - 1} more</span>` : ""}
          </div>
        </div>
      </div>
      <div class="price-row">
        <span class="price-now">${money(w.currency, w.bestPrice)}</span>
        <span class="price-delta ${deltaCls}">${d.text}</span>
      </div>
      <div class="target-note">${target}</div>
      <canvas class="sparkline" id="spark-${w.watchId}"></canvas>
      <div class="verdict ${vc}">
        <div class="verdict-left">
          <span class="verdict-badge"><span class="glow-dot"></span>${verdictLabel(w)}</span>
        </div>
        <span class="confidence">${conf}</span>
      </div>
      <div class="verdict-reason">${reason}</div>
      <div class="card-footer">
        <div class="card-actions">
          <button class="mini-btn" data-act="check">Check now</button>
          <button class="mini-btn ok" data-act="bought">I bought it</button>
          <button class="mini-btn" data-act="skip">Skip</button>
          <button class="mini-btn danger" data-act="delete">Delete</button>
        </div>
        <span class="low-tag">${low}</span>
      </div>
      ${stores.length > 1 ? `<div style="margin-top:10px">${stores.map((s) =>
        `<div style="display:flex;justify-content:space-between;font-family:var(--font-mono);font-size:11px;color:var(--text-dim);padding:4px 0;border-top:1px solid var(--line)">
          <a class="compare-link" href="${s.url}" target="_blank" rel="noopener">${s.store}</a>
          <span>${money(s.currency || w.currency, s.price)}</span>
        </div>`).join("")}</div>` : ""}
    </div>`;
  }).join("");

  items.forEach((w) => {
    const canvas = document.getElementById(`spark-${w.watchId}`);
    const pts = (w.history || []).map((h) => h.price).filter((p) => p != null);
    const color = verdictClass(w) === "buy" ? "#31e08a" : "#ffb02e";
    drawSpark(canvas, pts, color);
  });

  grid.querySelectorAll(".card").forEach((card) => {
    const id = card.dataset.id;
    card.querySelectorAll("[data-act]").forEach((btn) => {
      btn.onclick = () => handleAction(id, btn.dataset.act, btn);
    });
  });
}

function renderAll() {
  updateStats();
  buildTicker();
  buildCards();
}

function clearFilters() {
  filterState.verdict = "all";
  filterState.store = "all";
  filterState.sort = "verdict";
  document.querySelectorAll(".filter-chip").forEach((c) =>
    c.classList.toggle("active", c.dataset.filter === "all"));
  document.getElementById("storeFilter").value = "all";
  document.getElementById("sortSelect").value = "verdict";
  buildCards();
}

/* ------------------------------ actions --------------------------------- */
async function handleAction(watchId, act, btn) {
  try {
    if (act === "check") {
      btn.textContent = "…";
      await api(`/watches/${watchId}/check`, { method: "POST" });
      await loadWatches();
      pollWatches();
    } else if (act === "bought" || act === "skip") {
      await api(`/watches/${watchId}/decision`, {
        method: "POST",
        body: JSON.stringify({ action: act === "bought" ? "bought" : "skipped" }),
      });
      await loadMemory();
    } else if (act === "delete") {
      if (!confirm("Delete this watch?")) return;
      await api(`/watches/${watchId}`, { method: "DELETE" });
      await loadWatches();
    }
  } catch (e) {
    alert(e.message);
  } finally {
    if (act === "check") btn.textContent = "Check now";
  }
}

async function addWatch() {
  const url = document.getElementById("linkInput").value.trim();
  const text = document.getElementById("commandInput").value.trim();
  const hint = document.getElementById("watchHint");
  if (!url) {
    hint.textContent = "Paste a product link first.";
    hint.style.color = "var(--wait)";
    document.getElementById("linkInput").focus();
    return;
  }
  hint.textContent = "Adding… Nova will read the price in the background (hard sites can take up to a minute).";
  hint.style.color = "var(--brand-soft)";
  try {
    await api("/watches", { method: "POST", body: JSON.stringify({ url, text }) });
    document.getElementById("linkInput").value = "";
    document.getElementById("commandInput").value = "";
    hint.textContent = "Watch created — checking the price now.";
    hint.style.color = "var(--buy)";
    await Promise.all([loadWatches(), loadMemory()]);
    pollWatches();
  } catch (e) {
    hint.textContent = e.message;
    hint.style.color = "var(--wait)";
  }
}

/* -------------------------------- boot ---------------------------------- */
function tickClock() {
  document.getElementById("clock").textContent = new Date().toLocaleTimeString([], {
    hour: "2-digit", minute: "2-digit", second: "2-digit",
  });
}

function init() {
  if (!CFG.apiBaseUrl || String(CFG.apiBaseUrl).startsWith("REPLACE")) {
    document.body.innerHTML =
      '<p style="padding:40px;font-family:sans-serif;color:#eee">Configure <code>config.js</code> with your deploy outputs first.</p>';
    return;
  }

  captureTokenFromHash();
  setAuthMode("signin");

  document.getElementById("loginSubmit").onclick = attemptAuth;
  document.querySelectorAll("#loginForm input").forEach((input) => {
    input.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        attemptAuth();
      }
    });
  });
  document.getElementById("avatarBtn").onclick = () =>
    document.getElementById("avatarMenu").classList.toggle("open");
  document.addEventListener("click", (e) => {
    const menu = document.getElementById("avatarMenu");
    const btn = document.getElementById("avatarBtn");
    if (!btn.contains(e.target) && !menu.contains(e.target)) menu.classList.remove("open");
  });
  document.getElementById("signOutBtn").onclick = () => {
    sessionStorage.removeItem(TOKEN_KEY);
    location.href = hostedLogoutUrl();
  };

  document.getElementById("watchBtn").onclick = addWatch;
  ["linkInput", "commandInput"].forEach((id) => {
    document.getElementById(id).addEventListener("keydown", (e) => {
      if (e.key === "Enter") addWatch();
    });
  });
  document.getElementById("refreshAll").onclick = async (e) => {
    e.target.disabled = true;
    e.target.textContent = "Queuing…";
    try {
      for (const w of watches) await api(`/watches/${w.watchId}/check`, { method: "POST" });
      await loadWatches();
      pollWatches();
    } catch (err) {
      alert(err.message);
    } finally {
      e.target.disabled = false;
      e.target.textContent = "Check all now";
    }
  };

  document.querySelectorAll(".filter-chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      document.querySelectorAll(".filter-chip").forEach((c) => c.classList.remove("active"));
      chip.classList.add("active");
      filterState.verdict = chip.dataset.filter;
      buildCards();
    });
  });
  document.getElementById("storeFilter").onchange = (e) => {
    filterState.store = e.target.value;
    buildCards();
  };
  document.getElementById("sortSelect").onchange = (e) => {
    filterState.sort = e.target.value;
    buildCards();
  };
  document.getElementById("filterClear").onclick = clearFilters;

  setInterval(tickClock, 1000);
  tickClock();
  window.addEventListener("resize", () => buildCards());

  if (getToken()) showApp();
  else showLogin();
}

document.addEventListener("DOMContentLoaded", init);
