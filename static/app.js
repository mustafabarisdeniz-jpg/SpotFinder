const API_BASE = "/api/v1";
const SESSION_TOKEN_KEY = "sf_session_token";
const LEGACY_LOCAL_KEY = "sf_token";

// Eski localStorage kalıntısını temizle (sekmeler arası hesap karışmasını kesin olarak önler)
try {
  localStorage.removeItem(LEGACY_LOCAL_KEY);
} catch (_) {}

const state = {
  token: sessionStorage.getItem(SESSION_TOKEN_KEY) || null,
  user: null,
  facilities: [],
  selectedFacilityId: null,
  spots: [],
  activeReservations: [],
  joinedLobbies: [],
  lobbies: [],
  filters: {
    zoneType: "",
    powerOnly: false,
    availableOnly: false,
  },
};

const DEMO_ACCOUNTS = {
  1: {
    full_name: "Ayşe Demir",
    email: "ayse.demir@ogr.deu.edu.tr",
    password: "SpotFinder2026!",
    department: "Yönetim Bilişim Sistemleri",
  },
  2: {
    full_name: "Mehmet Kaya",
    email: "mehmet.kaya@ogr.deu.edu.tr",
    password: "SpotFinder2026!",
    department: "İktisat",
  },
};

function clearUserSessionState() {
  state.token = null;
  state.user = null;
  state.activeReservations = [];
  state.joinedLobbies = [];
  try {
    sessionStorage.removeItem(SESSION_TOKEN_KEY);
    localStorage.removeItem(LEGACY_LOCAL_KEY);
  } catch (_) {}
}

function showToast(message, type = "info") {
  const container = document.getElementById("toastContainer");
  const el = document.createElement("div");
  el.className = `toast ${type}`;
  el.textContent = message;
  container.appendChild(el);
  setTimeout(() => el.remove(), 4200);
}

function escapeHtml(str) {
  if (str === null || str === undefined) return "";
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

async function apiFetch(path, options = {}) {
  const currentToken = sessionStorage.getItem(SESSION_TOKEN_KEY);
  state.token = currentToken || null;

  const headers = {
    "Content-Type": "application/json",
    "Cache-Control": "no-cache, no-store, must-revalidate",
    Pragma: "no-cache",
    ...(options.headers || {}),
  };
  if (state.token) {
    headers["Authorization"] = `Bearer ${state.token}`;
  }

  const resp = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
    cache: "no-store",
  });

  let data = null;
  try {
    data = await resp.json();
  } catch (_) {
    data = null;
  }
  if (!resp.ok) {
    let msg = "İşlem sırasında bir hata oluştu.";
    if (data && typeof data.detail === "string") {
      msg = data.detail;
    } else if (data && Array.isArray(data.detail) && data.detail.length > 0) {
      msg = data.detail[0].msg || msg;
    }
    const err = new Error(msg);
    err.status = resp.status;
    throw err;
  }
  return data;
}

/* ==================== AUTH & SEKME İZOLE OTURUM ==================== */

function switchAuthTab(tab) {
  const isLogin = tab === "login";
  document.getElementById("tabLoginBtn").classList.toggle("active", isLogin);
  document.getElementById("tabRegisterBtn").classList.toggle("active", !isLogin);
  document.getElementById("loginForm").classList.toggle("hidden", !isLogin);
  document.getElementById("registerForm").classList.toggle("hidden", isLogin);
}

async function handleLogin(event) {
  event.preventDefault();
  const email = document.getElementById("loginEmail").value.trim();
  const password = document.getElementById("loginPassword").value;

  clearUserSessionState();
  try {
    const res = await apiFetch("/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    });
    setAuthenticated(res.access_token, res.user);
    document.getElementById("loginForm").reset();
    showToast(`Hoş geldiniz, ${res.user.full_name}!`, "success");
    await refreshAll();
  } catch (err) {
    renderUserUI();
    renderActiveReservations();
    renderLobbies();
    showToast(err.message, "error");
  }
}

async function handleRegister(event) {
  event.preventDefault();
  const full_name = document.getElementById("regFullName").value.trim();
  const email = document.getElementById("regEmail").value.trim();
  const department = document.getElementById("regDepartment").value.trim();
  const password = document.getElementById("regPassword").value;

  clearUserSessionState();
  try {
    await apiFetch("/auth/register", {
      method: "POST",
      body: JSON.stringify({ full_name, email, password, department: department || null }),
    });
    const loginRes = await apiFetch("/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    });
    setAuthenticated(loginRes.access_token, loginRes.user);
    document.getElementById("registerForm").reset();
    showToast("Kurumsal .edu.tr kaydınız tamamlandı ve giriş yapıldı!", "success");
    await refreshAll();
  } catch (err) {
    renderUserUI();
    renderActiveReservations();
    renderLobbies();
    showToast(err.message, "error");
  }
}

async function quickDemoLogin(slot) {
  const acc = DEMO_ACCOUNTS[slot];
  if (!acc) return;

  clearUserSessionState();
  try {
    const res = await apiFetch("/auth/login", {
      method: "POST",
      body: JSON.stringify({ email: acc.email, password: acc.password }),
    });
    setAuthenticated(res.access_token, res.user);
    showToast(`Bu sekmede aktif hesap: ${res.user.full_name}`, "success");
    await refreshAll();
  } catch (err) {
    if (err.status === 401) {
      try {
        await apiFetch("/auth/register", {
          method: "POST",
          body: JSON.stringify(acc),
        });
        const res = await apiFetch("/auth/login", {
          method: "POST",
          body: JSON.stringify({ email: acc.email, password: acc.password }),
        });
        setAuthenticated(res.access_token, res.user);
        showToast(`Demo hesabı hazırlandı: ${res.user.full_name}`, "success");
        await refreshAll();
      } catch (regErr) {
        renderUserUI();
        showToast(regErr.message, "error");
      }
    } else {
      renderUserUI();
      showToast(err.message, "error");
    }
  }
}

function badgeLabel(badge) {
  const map = {
    ALTIN_SPOT: "🏆 ALTIN SPOT",
    GUMUS_SPOT: "🥈 GÜMÜŞ SPOT",
    BRONZ_SPOT: "🥉 BRONZ SPOT",
    KISITLI: "⚠️ KISITLI",
  };
  return map[badge] || badge;
}

function setAuthenticated(token, user) {
  clearUserSessionState();
  state.token = token;
  state.user = user;
  sessionStorage.setItem(SESSION_TOKEN_KEY, token);
  renderUserUI();
}

function logout() {
  clearUserSessionState();
  const loginForm = document.getElementById("loginForm");
  const registerForm = document.getElementById("registerForm");
  if (loginForm) loginForm.reset();
  if (registerForm) registerForm.reset();
  renderUserUI();
  renderActiveReservations();
  renderLobbies();
  showToast("Oturumunuz güvenli şekilde kapatıldı.", "info");
}

async function loadCurrentUser() {
  const storedToken = sessionStorage.getItem(SESSION_TOKEN_KEY);
  if (!storedToken) {
    clearUserSessionState();
    renderUserUI();
    return;
  }
  state.token = storedToken;
  try {
    state.user = await apiFetch("/users/me");
    renderUserUI();
  } catch (_) {
    clearUserSessionState();
    renderUserUI();
  }
}

function renderUserUI() {
  const isLogged = Boolean(state.user && state.token);
  document.getElementById("authSection").classList.toggle("hidden", isLogged);
  document.getElementById("userHeaderStrip").classList.toggle("hidden", !isLogged);
  document.getElementById("logoutBtn").classList.toggle("hidden", !isLogged);
  document.getElementById("prioritySection").classList.toggle("hidden", !isLogged);
  document.getElementById("openCreateLobbyBtn").classList.toggle("hidden", !isLogged);

  if (!isLogged) return;

  const u = state.user;
  document.getElementById("headerUserName").textContent = u.full_name;
  document.getElementById("headerUserDept").textContent = u.department || u.email;

  const headerBadge = document.getElementById("headerSpotBadge");
  headerBadge.className = `badge-pill badge-${u.spot_badge}`;
  headerBadge.textContent = `${badgeLabel(u.spot_badge)} · ${u.reliability_score}`;

  const bannerBadge = document.getElementById("bannerBadgePill");
  bannerBadge.className = `badge-pill badge-${u.spot_badge}`;
  bannerBadge.textContent = badgeLabel(u.spot_badge);

  document.getElementById("bannerScoreText").textContent = `${u.reliability_score} / 100 Puan`;
  document.getElementById("bannerScoreFill").style.width = `${u.reliability_score}%`;
}

/* ==================== TESİSLER, TAHMİN VE MASALAR ==================== */

function occupancyColor(rate) {
  if (rate > 85) return "var(--rose)";
  if (rate >= 60) return "var(--amber)";
  return "var(--emerald)";
}

async function loadFacilities() {
  try {
    state.facilities = await apiFetch("/facilities");
    if (!state.selectedFacilityId && state.facilities.length > 0) {
      const merkez = state.facilities.find((f) => f.name.includes("Merkez Kütüphane"));
      state.selectedFacilityId = merkez ? merkez.id : state.facilities[0].id;
    }
    renderFacilities();
    if (state.selectedFacilityId) {
      await Promise.all([loadForecast(state.selectedFacilityId), loadSpots()]);
    }
  } catch (err) {
    showToast(err.message, "error");
  }
}

function selectFacility(facilityId) {
  state.selectedFacilityId = facilityId;
  renderFacilities();
  loadForecast(facilityId);
  loadSpots();
}

function renderFacilities() {
  const grid = document.getElementById("facilitiesGrid");
  grid.innerHTML = state.facilities
    .map((f) => {
      const selected = f.id === state.selectedFacilityId ? "selected" : "";
      const color = occupancyColor(f.occupancy_rate);
      const hours =
        f.open_time && f.close_time
          ? `${f.open_time.slice(0, 5)} - ${f.close_time.slice(0, 5)}`
          : "09:00 - 22:00";
      return `
        <div class="card facility-card ${selected}" onclick="selectFacility('${f.id}')">
          <div class="fac-top">
            <div class="min-w-0">
              <div class="fac-name">${escapeHtml(f.name)}</div>
              <div class="fac-campus">📍 ${escapeHtml(f.campus_or_district || "")} · 🕒 ${hours}</div>
            </div>
            ${f.is_exam_week_mode ? '<span class="exam-tag">🔥 Sınav 7/24</span>' : ""}
          </div>
          <div style="display:flex; justify-content:space-between; align-items:baseline; margin-top:6px;">
            <span style="font-size:0.78rem; color:var(--text-secondary);">Anlık Masa Doluluğu</span>
            <strong style="font-size:1.1rem; color:${color};">%${f.occupancy_rate}</strong>
          </div>
          <div class="occ-bar-track">
            <div class="occ-bar-fill" style="width:${Math.min(100, f.occupancy_rate)}%; background:${color};"></div>
          </div>
          <div class="fac-stats">
            <span style="color:#6ee7b7;">● ${f.available_spots} Boş</span>
            <span style="color:#fcd34d;">● ${f.reserved_spots} Rezerve</span>
            <span style="color:#fda4af;">● ${f.occupied_spots} Dolu</span>
            <span style="color:#d8b4fe;">● ${f.on_break_spots} Mola</span>
          </div>
        </div>
      `;
    })
    .join("");
}

async function loadForecast(facilityId) {
  try {
    const fc = await apiFetch(`/facilities/${facilityId}/forecast`);
    document.getElementById("forecastSubTitle").textContent =
      `${fc.facility_name} (${fc.campus_or_district || ""}) — Geçmiş kullanım verilerine dayalı tahmin`;

    const peakBadge = document.getElementById("forecastPeakBadge");
    peakBadge.className = `badge-pill ${fc.is_high_occupancy_alert ? "badge-KISITLI" : "badge-ALTIN_SPOT"}`;
    peakBadge.textContent = fc.is_high_occupancy_alert
      ? `⚠️ Zirve: %${fc.peak_predicted_rate}`
      : `✓ Tahmin: %${fc.predicted_occupancy_rate}`;

    document.getElementById("forecastHoursGrid").innerHTML = fc.hourly_forecasts
      .map((pt) => {
        const c = occupancyColor(pt.predicted_occupancy_rate);
        return `
          <div class="forecast-slot">
            <div class="forecast-hour-label">🕒 ${escapeHtml(pt.hour_label)}</div>
            <div class="forecast-rate" style="color:${c};">%${pt.predicted_occupancy_rate}</div>
            <div class="occ-bar-track" style="margin:6px 0 0;">
              <div class="occ-bar-fill" style="width:${pt.predicted_occupancy_rate}%; background:${c};"></div>
            </div>
          </div>
        `;
      })
      .join("");

    const advBox = document.getElementById("forecastAdvisoryBox");
    if (fc.is_high_occupancy_alert && fc.recommended_alternative) {
      const alt = fc.recommended_alternative;
      advBox.innerHTML = `
        <div class="alt-alert-box">
          <div class="min-w-0" style="flex:1;">
            <div style="font-weight:700; color:#fde68a; font-size:0.88rem; margin-bottom:3px;">
              ⚠️ Yüksek Yoğunluk Uyarısı (%85 Üzeri) — Akıllı Alternatif Önerisi
            </div>
            <div style="font-size:0.82rem; color:#f1f5f9;">
              ${escapeHtml(alt.recommendation_reason)}
            </div>
          </div>
          <button class="btn btn-sm btn-amber" onclick="selectFacility('${alt.facility_id}')">
            🚀 ${escapeHtml(alt.name)} Masalarını Gör
          </button>
        </div>
      `;
    } else {
      advBox.innerHTML = `<div class="calm-ok-box">✅ ${escapeHtml(fc.advisory_message)}</div>`;
    }
  } catch (err) {
    showToast(err.message, "error");
  }
}

function setZoneFilter(zoneType) {
  state.filters.zoneType = zoneType;
  document.querySelectorAll("[data-zone]").forEach((btn) => {
    btn.classList.toggle("active", btn.getAttribute("data-zone") === zoneType);
  });
  loadSpots();
}

function togglePowerFilter() {
  state.filters.powerOnly = !state.filters.powerOnly;
  document.getElementById("powerFilterChip").classList.toggle("active", state.filters.powerOnly);
  loadSpots();
}

function toggleAvailableFilter() {
  state.filters.availableOnly = !state.filters.availableOnly;
  document
    .getElementById("availableFilterChip")
    .classList.toggle("active", state.filters.availableOnly);
  loadSpots();
}

async function loadSpots() {
  if (!state.selectedFacilityId) return;
  const params = new URLSearchParams();
  if (state.filters.zoneType) params.set("zone_type", state.filters.zoneType);
  if (state.filters.powerOnly) params.set("has_power_outlet", "true");
  if (state.filters.availableOnly) params.set("status", "AVAILABLE");

  const fac = state.facilities.find((f) => f.id === state.selectedFacilityId);
  document.getElementById("spotsSectionTitle").textContent = fac
    ? `🪑 ${fac.name} – Masalar`
    : "🪑 Kat & Bölge Masa Haritası";

  try {
    const qs = params.toString() ? `?${params.toString()}` : "";
    state.spots = await apiFetch(`/facilities/${state.selectedFacilityId}/spots${qs}`);
    renderSpots();
  } catch (err) {
    showToast(err.message, "error");
  }
}

function statusTr(st) {
  const map = {
    AVAILABLE: "Boş",
    RESERVED: "Rezerve",
    OCCUPIED: "Dolu",
    ON_BREAK: "Molada",
    MAINTENANCE: "Bakımda",
  };
  return map[st] || st;
}

function zoneTypeBadge(zt) {
  if (zt === "SILENT") return "🤫 Sessiz Alan";
  if (zt === "COLLABORATIVE") return "🤝 Ortak Çalışma";
  return "♟️ Sosyal / Etkinlik";
}

function renderSpots() {
  const container = document.getElementById("spotsContainer");
  if (!state.spots.length) {
    container.innerHTML =
      '<p class="section-subtitle" style="padding:18px 0;">Seçilen filtrelere uygun masa bulunamadı.</p>';
    return;
  }

  const grouped = {};
  for (const s of state.spots) {
    if (!grouped[s.zone_name]) {
      grouped[s.zone_name] = { zone_type: s.zone_type, items: [] };
    }
    grouped[s.zone_name].items.push(s);
  }

  container.innerHTML = Object.entries(grouped)
    .map(([zoneName, group]) => {
      const tiles = group.items
        .map((s) => {
          const canReserve = s.status === "AVAILABLE";
          return `
            <div class="spot-tile status-${s.status}">
              <div>
                <div style="display:flex; justify-content:space-between; align-items:center; gap:4px;">
                  <span class="spot-code">${escapeHtml(s.spot_code)}</span>
                  <span title="${s.has_power_outlet ? "Elektrik Prizi Var" : "Priz Yok"}">
                    ${s.has_power_outlet ? "🔌" : "🪑"}
                  </span>
                </div>
                <div class="spot-meta" style="margin-top:6px;">
                  <span><i class="status-dot dot-${s.status}"></i>${statusTr(s.status)}</span>
                  <span>${s.has_power_outlet ? "Prizli" : "Standart"}</span>
                </div>
              </div>
              ${
                canReserve
                  ? `<button class="btn btn-sm btn-emerald spot-action-btn" onclick="reserveSpot('${s.id}', '${escapeHtml(s.spot_code)}')">
                      Tek Tıkla Ayırt
                    </button>`
                  : `<button class="btn btn-sm btn-ghost spot-action-btn" disabled>
                      ${statusTr(s.status)}
                    </button>`
              }
            </div>
          `;
        })
        .join("");

      return `
        <div class="zone-block">
          <div class="zone-header">
            <div class="zone-title">${escapeHtml(zoneName)}</div>
            <span class="perk-chip">${zoneTypeBadge(group.zone_type)}</span>
          </div>
          <div class="spots-grid">${tiles}</div>
        </div>
      `;
    })
    .join("");
}

/* ==================== REZERVASYON, QR, MOLA & KATILIMCI LOBİ OTURUMLARI ==================== */

async function reserveSpot(spotId, spotCode) {
  if (!state.user) {
    showToast("Masa rezerve etmek için lütfen giriş yapın veya üstteki Demo butonunu kullanın.", "warning");
    window.scrollTo({ top: 0, behavior: "smooth" });
    return;
  }

  const hours = parseInt(document.getElementById("durationSelect").value || "2", 10);
  const now = new Date();
  const start = new Date(now.getTime() + 60 * 1000);
  const end = new Date(start.getTime() + hours * 3600 * 1000);

  try {
    await apiFetch("/reservations", {
      method: "POST",
      body: JSON.stringify({
        spot_id: spotId,
        start_time: start.toISOString(),
        end_time: end.toISOString(),
      }),
    });
    showToast(
      `${spotCode} masası ${hours} saatliğine ayrıldı! Şimdi QR Check-in simülasyonu yapabilirsiniz.`,
      "success"
    );
    await refreshAll();
  } catch (err) {
    showToast(err.message, "error");
  }
}

async function loadActiveSessions() {
  if (!state.user || !state.token) {
    state.activeReservations = [];
    state.joinedLobbies = [];
    renderActiveReservations();
    return;
  }
  try {
    const [reservations, joined] = await Promise.all([
      apiFetch("/reservations?active_only=true"),
      apiFetch("/lobbies/joined"),
    ]);
    state.activeReservations = Array.isArray(reservations) ? reservations : [];
    state.joinedLobbies = Array.isArray(joined) ? joined : [];
    renderActiveReservations();
  } catch (_) {
    state.activeReservations = [];
    state.joinedLobbies = [];
    renderActiveReservations();
  }
}

function formatRemaining(deadlineIso) {
  if (!deadlineIso) return "";
  const diffMs = new Date(deadlineIso).getTime() - Date.now();
  if (diffMs <= 0) return "Süre doldu";
  const mins = Math.floor(diffMs / 60000);
  const secs = Math.floor((diffMs % 60000) / 1000);
  return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
}

function renderActiveReservations() {
  const sec = document.getElementById("activeReservationSection");
  const box = document.getElementById("activeReservationsContainer");

  const hasOwnRes = state.user && state.activeReservations.length > 0;
  const hasJoinedLobby = state.user && state.joinedLobbies.length > 0;

  if (!hasOwnRes && !hasJoinedLobby) {
    sec.classList.add("hidden");
    box.innerHTML = "";
    return;
  }

  sec.classList.remove("hidden");

  const ownCardsHtml = state.activeReservations
    .map((r) => {
      let statusBadge = "";
      let timerHtml = "";
      let actionsHtml = "";

      if (r.status === "PENDING_CHECKIN") {
        statusBadge = '<span class="badge-pill badge-BRONZ_SPOT">⏳ QR GİRİŞ BEKLENİYOR</span>';
        timerHtml = `<span class="countdown-pill" data-deadline="${r.checkin_deadline}">Son Giriş: ${formatRemaining(r.checkin_deadline)}</span>`;
        actionsHtml = `
          <button class="btn btn-sm btn-emerald" onclick="simulateQrCheckin('${r.id}', '${escapeHtml(r.demo_qr_token || "")}')">
            📷 QR Check-in Simülasyonu
          </button>
          <button class="btn btn-sm btn-amber" onclick="triggerBusDelay('${r.id}')" ${r.is_delay_used ? "disabled" : ""}>
            ${r.is_delay_used ? "✓ +10 dk Gecikme Eklendi" : "🚌 +10 dk Otobüs Gecikmesi"}
          </button>
          <button class="btn btn-sm btn-rose" onclick="triggerCheckout('${r.id}')">
            🚪 İptal / Boşa Çıkar
          </button>
        `;
      } else if (r.status === "ACTIVE") {
        statusBadge = '<span class="badge-pill badge-ALTIN_SPOT">🟢 AKTİF MASA OTURUMU</span>';
        const endStr = new Date(r.end_time).toLocaleTimeString("tr-TR", {
          hour: "2-digit",
          minute: "2-digit",
        });
        timerHtml = `<span class="perk-chip">Bitiş: ${endStr}</span>`;
        const canLobby = r.zone_type && r.zone_type !== "SILENT";
        actionsHtml = `
          <button class="btn btn-sm btn-amber" onclick="triggerStartBreak('${r.id}')">
            ☕ 45 dk Akıllı Mola Başlat
          </button>
          ${
            canLobby
              ? `<button class="btn btn-sm btn-sky" onclick="openLobbyModal('${r.id}')">
                  🤝 Çalışma Lobisi Aç
                </button>`
              : `<span class="perk-chip" title="Sessiz salonda grup lobisi açılamaz">🤫 Sessiz Salon</span>`
          }
          <button class="btn btn-sm btn-rose" onclick="triggerCheckout('${r.id}')">
            🚪 Check-out (+2 Puan)
          </button>
        `;
      } else if (r.status === "ON_BREAK") {
        statusBadge = '<span class="badge-pill badge-GUMUS_SPOT">☕ AKILLI MOLADA</span>';
        timerHtml = `<span class="countdown-pill" data-deadline="${r.break_deadline}">Mola Kalan: ${formatRemaining(r.break_deadline)}</span>`;
        actionsHtml = `
          <button class="btn btn-sm btn-emerald" onclick="simulateQrCheckin('${r.id}', '${escapeHtml(r.demo_qr_token || "")}')">
            📷 QR Okut & Moladan Dön
          </button>
          <button class="btn btn-sm btn-amber" onclick="triggerExtendBreak('${r.id}')" ${r.is_break_extended ? "disabled" : ""}>
            ${r.is_break_extended ? "✓ +15 dk Uzatıldı" : "⏱️ +15 dk Mola Uzat"}
          </button>
          <button class="btn btn-sm btn-rose" onclick="triggerCheckout('${r.id}')">
            🚪 Check-out
          </button>
        `;
      }

      return `
        <div class="active-res-card">
          <div class="min-w-0">
            <div class="active-res-header">
              <strong style="font-size:1.02rem;">${escapeHtml(r.spot_code)}</strong>
              <span style="font-size:0.84rem; color:var(--text-secondary);">
                ${escapeHtml(r.facility_name)} · ${escapeHtml(r.zone_name)}
              </span>
              ${statusBadge}
              ${timerHtml}
            </div>
            <div class="qr-code-line">
              Simülasyon Masa QR: <code>${escapeHtml(r.demo_qr_token || "-")}</code>
            </div>
          </div>
          <div class="action-row">${actionsHtml}</div>
        </div>
      `;
    })
    .join("");

  const joinedLobbyCardsHtml = state.joinedLobbies
    .map((lb) => {
      const myPart = lb.participants.find((p) => state.user && p.user_id === state.user.id);
      const isAccepted = myPart && myPart.status === "ACCEPTED";
      const statusBadge = isAccepted
        ? '<span class="badge-pill badge-ALTIN_SPOT">🤝 AKTİF GRUP ÇALIŞMASI (KATILIMCI)</span>'
        : '<span class="badge-pill badge-BRONZ_SPOT">⏳ LOBİ ONAYI BEKLENİYOR</span>';
      const endStr = new Date(lb.reservation_end_time).toLocaleTimeString("tr-TR", {
        hour: "2-digit",
        minute: "2-digit",
      });
      const leaveLabel = isAccepted
        ? "🚪 Çıkış Yap (Check-out / Lobiden Ayrıl)"
        : "✕ Katılım İsteğini İptal Et / Ayrıl";

      return `
        <div class="active-res-card joined-lobby-session">
          <div class="min-w-0">
            <div class="active-res-header">
              <span class="topic-badge">${escapeHtml(lb.topic_tag)}</span>
              <strong>${escapeHtml(lb.spot_code)}</strong>
              <span style="font-size:0.84rem; color:var(--text-secondary);">
                ${escapeHtml(lb.facility_name)} · ${escapeHtml(lb.zone_name)}
              </span>
              ${statusBadge}
              <span class="perk-chip">Bitiş: ${endStr}</span>
            </div>
            <div class="qr-code-line">
              Kurucu: <strong>${escapeHtml(lb.host_full_name)}</strong> · Kontenjan: ${lb.accepted_participants_count}/${lb.max_participants} Kişi
            </div>
          </div>
          <div class="action-row">
            <button class="btn btn-sm btn-rose" onclick="leaveLobby('${lb.id}')">
              ${leaveLabel}
            </button>
          </div>
        </div>
      `;
    })
    .join("");

  box.innerHTML = ownCardsHtml + joinedLobbyCardsHtml;
}

async function simulateQrCheckin(resId, qrToken) {
  try {
    await apiFetch(`/reservations/${resId}/checkin`, {
      method: "POST",
      body: JSON.stringify({ qr_token: qrToken }),
    });
    showToast("QR kod doğrulandı! Masa oturumunuz AKTİF durumda.", "success");
    await refreshAll();
  } catch (err) {
    showToast(err.message, "error");
  }
}

async function triggerBusDelay(resId) {
  try {
    await apiFetch(`/reservations/${resId}/delay`, { method: "POST" });
    showToast("Otobüs gecikmesi esnekliği (+10 dk) tanımlandı!", "success");
    await refreshAll();
  } catch (err) {
    showToast(err.message, "error");
  }
}

async function triggerStartBreak(resId) {
  try {
    await apiFetch(`/reservations/${resId}/break`, { method: "POST" });
    showToast("45 dakikalık akıllı molanız başladı. Afiyet olsun!", "success");
    await refreshAll();
  } catch (err) {
    showToast(err.message, "error");
  }
}

async function triggerExtendBreak(resId) {
  try {
    await apiFetch(`/reservations/${resId}/break/extend`, { method: "POST" });
    showToast("Mola süreniz tek seferlik +15 dakika uzatıldı!", "success");
    await refreshAll();
  } catch (err) {
    showToast(err.message, "error");
  }
}

async function triggerCheckout(resId) {
  try {
    await apiFetch(`/reservations/${resId}/checkout`, { method: "POST" });
    showToast("Check-out tamamlandı! Masanız diğer öğrenciler için boşa çıkarıldı.", "success");
    await refreshAll();
  } catch (err) {
    showToast(err.message, "error");
  }
}

/* ==================== MİKRO-LOBİ (ÇALIŞMA ARKADAŞI) PANOSU ==================== */

let lobbyDebounceTimer = null;
function debouncedLoadLobbies() {
  clearTimeout(lobbyDebounceTimer);
  lobbyDebounceTimer = setTimeout(() => loadLobbies(), 260);
}

function quickTagSearch(tag) {
  document.getElementById("lobbySearchInput").value = tag;
  loadLobbies();
}

function clearLobbyFilter() {
  document.getElementById("lobbySearchInput").value = "";
  loadLobbies();
}

async function loadLobbies() {
  const tag = document.getElementById("lobbySearchInput").value.trim();
  const params = new URLSearchParams({ only_open: "false" });
  if (tag) params.set("topic_tag", tag);

  try {
    state.lobbies = await apiFetch(`/lobbies?${params.toString()}`);
    renderLobbies();
  } catch (err) {
    showToast(err.message, "error");
  }
}

function renderLobbies() {
  const box = document.getElementById("lobbiesContainer");
  if (!state.lobbies.length) {
    box.innerHTML = `
      <div class="empty-lobby-box">
        Şu an açık çalışma lobisi bulunmuyor.<br/>
        <strong>Ortak Çalışma</strong> veya <strong>Sosyal</strong> bir masa ayırtarak ilk lobiyi siz açabilirsiniz!
      </div>
    `;
    return;
  }

  box.innerHTML = state.lobbies
    .map((lb) => {
      const isHost = state.user && state.user.id === lb.host_user_id;
      const myReq = state.user
        ? lb.participants.find((p) => p.user_id === state.user.id)
        : null;

      let actionArea = "";
      if (isHost) {
        const pendingOrAll = lb.participants;
        if (pendingOrAll.length === 0) {
          actionArea = `<div style="font-size:0.77rem; color:var(--text-muted);">Henüz katılım isteği gelmedi.</div>`;
        } else {
          actionArea = `
            <div class="participant-requests">
              <div style="font-size:0.75rem; font-weight:700; color:#cbd5e1;">Gelen Katılım İstekleri:</div>
              ${pendingOrAll
                .map((p) => {
                  const controls =
                    p.status === "REQUESTED"
                      ? `
                        <div class="req-btn-group">
                          <button class="btn btn-sm btn-emerald" onclick="decideParticipant('${lb.id}', '${p.user_id}', 'ACCEPTED')">✓ Onayla</button>
                          <button class="btn btn-sm btn-rose" onclick="decideParticipant('${lb.id}', '${p.user_id}', 'REJECTED')">✕ Reddet</button>
                        </div>
                      `
                      : `<span class="perk-chip">${p.status === "ACCEPTED" ? "✅ Onaylandı" : "❌ Reddedildi"}</span>`;
                  return `
                    <div class="req-row">
                      <div class="min-w-0">
                        <strong>${escapeHtml(p.user_full_name)}</strong>
                        <span style="color:var(--text-secondary);">(${escapeHtml(p.user_department || "Öğrenci")} · ${p.user_reliability_score}p)</span>
                      </div>
                      ${controls}
                    </div>
                  `;
                })
                .join("")}
            </div>
          `;
        }
      } else if (myReq) {
        if (myReq.status === "ACCEPTED") {
          actionArea = `
            <div class="my-lobby-status-row">
              <span class="perk-chip">✅ Lobide Yeriniz Onaylandı</span>
              <button class="btn btn-sm btn-rose" onclick="leaveLobby('${lb.id}')">
                🚪 Çıkış Yap (Lobiden Ayrıl)
              </button>
            </div>
          `;
        } else if (myReq.status === "REQUESTED") {
          actionArea = `
            <div class="my-lobby-status-row">
              <span class="perk-chip">⏳ Kurucu Onayı Bekleniyor</span>
              <button class="btn btn-sm btn-ghost" onclick="leaveLobby('${lb.id}')">
                ✕ İsteği Geri Çek / Ayrıl
              </button>
            </div>
          `;
        } else {
          actionArea = `<span class="perk-chip">❌ İstek Reddedildi</span>`;
        }
      } else if (lb.is_open) {
        actionArea = `
          <button class="btn btn-sm btn-primary btn-block" onclick="joinLobby('${lb.id}')">
            ✋ Katılım İsteği Gönder
          </button>
        `;
      } else {
        actionArea = `<span class="perk-chip">Kontenjan Dolu</span>`;
      }

      return `
        <div class="lobby-card">
          <div class="lobby-top">
            <span class="topic-badge">${escapeHtml(lb.topic_tag)}</span>
            <span class="capacity-pill">👥 ${lb.accepted_participants_count} / ${lb.max_participants} Kişi</span>
          </div>
          ${lb.description ? `<div class="lobby-desc">${escapeHtml(lb.description)}</div>` : ""}
          <div class="lobby-host">
            📍 <strong>${escapeHtml(lb.facility_name)}</strong> · ${escapeHtml(lb.zone_name)} (${escapeHtml(lb.spot_code)})<br/>
            👤 Kurucu: <strong>${escapeHtml(lb.host_full_name)}</strong> (${escapeHtml(lb.host_department || "DEÜ")}) · ${badgeLabel(lb.host_spot_badge)}
          </div>
          ${actionArea}
        </div>
      `;
    })
    .join("");
}

function openLobbyModal(preselectedResId = null) {
  const eligible = state.activeReservations.filter(
    (r) => r.zone_type && r.zone_type !== "SILENT"
  );
  if (!eligible.length) {
    showToast(
      "Lobi açmak için önce 'Ortak Çalışma' (Grup) veya 'Sosyal Etkinlik' alanında aktif bir masa rezervasyonunuz olmalıdır.",
      "warning"
    );
    return;
  }

  const sel = document.getElementById("lobbyReservationSelect");
  sel.innerHTML = eligible
    .map(
      (r) =>
        `<option value="${r.id}" ${r.id === preselectedResId ? "selected" : ""}>
          ${escapeHtml(r.spot_code)} — ${escapeHtml(r.facility_name)} (${escapeHtml(r.zone_name)})
        </option>`
    )
    .join("");

  document.getElementById("lobbyModal").classList.add("open");
}

function closeLobbyModal() {
  document.getElementById("lobbyModal").classList.remove("open");
}

async function handleCreateLobby(event) {
  event.preventDefault();
  const reservation_id = document.getElementById("lobbyReservationSelect").value;
  const topic_tag = document.getElementById("lobbyTopicInput").value.trim();
  const description = document.getElementById("lobbyDescInput").value.trim();
  const max_participants = parseInt(
    document.getElementById("lobbyMaxParticipants").value,
    10
  );

  try {
    await apiFetch("/lobbies", {
      method: "POST",
      body: JSON.stringify({
        reservation_id,
        topic_tag,
        description: description || null,
        max_participants,
      }),
    });
    closeLobbyModal();
    document.getElementById("lobbyTopicInput").value = "";
    document.getElementById("lobbyDescInput").value = "";
    showToast("Çalışma lobiniz panoda yayınlandı!", "success");
    await refreshAll();
  } catch (err) {
    showToast(err.message, "error");
  }
}

async function joinLobby(lobbyId) {
  if (!state.user) {
    showToast("Lobiye katılmak için lütfen giriş yapın veya Demo butonunu kullanın.", "warning");
    window.scrollTo({ top: 0, behavior: "smooth" });
    return;
  }
  try {
    await apiFetch(`/lobbies/${lobbyId}/join`, { method: "POST" });
    showToast("Katılım isteğiniz lobi kurucusuna iletildi!", "success");
    await refreshAll();
  } catch (err) {
    showToast(err.message, "error");
  }
}

async function leaveLobby(lobbyId) {
  try {
    await apiFetch(`/lobbies/${lobbyId}/leave`, { method: "POST" });
    showToast("Çalışma grubundan çıkış yapıldı! Lobideki boş kontenjan +1 güncellendi.", "success");
    await refreshAll();
  } catch (err) {
    showToast(err.message, "error");
  }
}

async function decideParticipant(lobbyId, userId, decisionStatus) {
  try {
    await apiFetch(`/lobbies/${lobbyId}/participants/${userId}`, {
      method: "PATCH",
      body: JSON.stringify({ status: decisionStatus }),
    });
    showToast(
      decisionStatus === "ACCEPTED"
        ? "Çalışma arkadaşınız lobiye kabul edildi!"
        : "Katılım isteği reddedildi.",
      "success"
    );
    await refreshAll();
  } catch (err) {
    showToast(err.message, "error");
  }
}

/* ==================== CANLI SAYAÇ VE BAŞLATMA ==================== */

setInterval(() => {
  document.querySelectorAll("[data-deadline]").forEach((el) => {
    const dl = el.getAttribute("data-deadline");
    if (!dl) return;
    const prefix = el.textContent.includes("Mola") ? "Mola Kalan: " : "Son Giriş: ";
    el.textContent = prefix + formatRemaining(dl);
  });
}, 1000);

async function refreshAll() {
  await loadCurrentUser();
  await Promise.all([loadFacilities(), loadActiveSessions(), loadLobbies()]);
}

document.addEventListener("DOMContentLoaded", () => {
  refreshAll();
});
