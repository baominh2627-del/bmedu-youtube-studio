/* BM Education YouTube Studio Frontend Logic */

let APP_STATE = {
  brand: {},
  groups: [],
  settings: {},
  auth: {},
  visualDataUri: "",
  driveQueueItems: [],
  editingGroupId: null,
  jobPollTimer: null,
};

function showToast(msg, isError = false) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.style.borderColor = isError ? "#EF4444" : "#38BDF8";
  el.classList.remove("hidden");
  clearTimeout(window._toastTimer);
  window._toastTimer = setTimeout(() => el.classList.add("hidden"), 3400);
}

async function apiJson(url, options = {}) {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.detail || data.error || `HTTP ${res.status}`);
  }
  return data;
}

/* ==================== CO GIÃN KHUNG LIVE PREVIEW 16:9 ==================== */
function fitThumbnailIframe() {
  const stage = document.getElementById("thumb-stage");
  const iframe = document.getElementById("thumb-iframe");
  if (!stage || !iframe) return;
  const w = stage.getBoundingClientRect().width;
  if (w > 0) {
    const scale = w / 1280;
    iframe.style.transform = `scale(${scale})`;
  }
}
window.addEventListener("resize", fitThumbnailIframe);
if (typeof ResizeObserver !== "undefined") {
  const stageEl = document.getElementById("thumb-stage");
  if (stageEl) new ResizeObserver(fitThumbnailIframe).observe(stageEl);
}

/* ==================== TABS ==================== */
document.querySelectorAll(".tab-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    document.getElementById(btn.dataset.tab).classList.add("active");
    if (btn.dataset.tab === "tab-studio") setTimeout(fitThumbnailIframe, 30);
    if (btn.dataset.tab === "tab-drive") loadHistory();
  });
});

/* ==================== KHỞI TẠO DỮ LIỆU ==================== */
async function bootstrap() {
  try {
    const data = await apiJson("/api/bootstrap");
    APP_STATE.brand = data.brand;
    APP_STATE.groups = data.groups;
    APP_STATE.settings = data.settings;
    APP_STATE.auth = data.auth;

    renderAuthStatus(data.auth);
    populateGroupDropdowns();
    populateConfigForms();
    await refreshPreview();
    fitThumbnailIframe();
  } catch (err) {
    showToast("Lỗi tải cấu hình: " + err.message, true);
  }
}

function renderAuthStatus(auth) {
  const badge = document.getElementById("auth-badge");
  const btn = document.getElementById("btn-connect-google");
  if (auth && auth.connected) {
    badge.className = "status-pill online";
    badge.textContent = `✅ Đã kết nối: ${auth.channel_title || "YouTube"}`;
    btn.textContent = "🔄 Đổi tài khoản Google";
  } else {
    badge.className = "status-pill offline";
    badge.textContent = auth && auth.has_credentials_file
      ? "⚠️ Chưa cấp quyền OAuth (Bấm Kết nối)"
      : "⚡ Chế độ Offline (Tạo Ảnh bìa & Mô tả dùng ngay)";
    btn.textContent = "🔗 Kết nối Google";
  }
}

function populateGroupDropdowns() {
  const sel = document.getElementById("sel-group");
  const currentVal = sel.value || APP_STATE.settings.default_group_id || "";
  sel.innerHTML = "";
  APP_STATE.groups.forEach((g) => {
    const opt = document.createElement("option");
    opt.value = g.id;
    opt.textContent = `${g.label} (${g.privacy_status === "public" ? "Công khai" : "Unlisted"})`;
    sel.appendChild(opt);
  });
  if (currentVal && APP_STATE.groups.some((g) => g.id === currentVal)) {
    sel.value = currentVal;
  }

  // Render chip danh sách nhóm ở Tab 3
  const chipsWrap = document.getElementById("groups-list");
  chipsWrap.innerHTML = "";
  APP_STATE.groups.forEach((g) => {
    const chip = document.createElement("button");
    chip.type = "button";
    chip.className = "grp-chip" + (APP_STATE.editingGroupId === g.id ? " active" : "");
    chip.style.borderLeft = `4px solid ${g.theme_color || "#38BDF8"}`;
    chip.textContent = g.label;
    chip.addEventListener("click", () => loadGroupIntoEditor(g.id));
    chipsWrap.appendChild(chip);
  });
  if (!APP_STATE.editingGroupId && APP_STATE.groups.length > 0) {
    loadGroupIntoEditor(APP_STATE.groups[0].id);
  }
}

/* ==================== LIVE PREVIEW & STUDIO ==================== */
let previewDebounce = null;
function schedulePreview() {
  clearTimeout(previewDebounce);
  previewDebounce = setTimeout(refreshPreview, 140);
}

function getStudioPayload() {
  return {
    title: document.getElementById("inp-title").value,
    group_id: document.getElementById("sel-group").value,
    session_badge: document.getElementById("inp-session").value,
    lesson_notes: document.getElementById("inp-notes").value,
    hook_tag: document.getElementById("inp-hook").value,
    layout_override: document.getElementById("sel-layout").value || null,
    privacy_override: document.getElementById("sel-privacy").value || null,
    visual_data_uri: APP_STATE.visualDataUri || "",
  };
}

async function refreshPreview() {
  try {
    const data = await apiJson("/api/preview", {
      method: "POST",
      body: JSON.stringify(getStudioPayload()),
    });
    const iframe = document.getElementById("thumb-iframe");
    iframe.srcdoc = data.thumbnail_html;
    fitThumbnailIframe();

    const m = data.metadata;
    document.getElementById("out-yt-title").value = m.youtube_title;
    document.getElementById("title-char-count").textContent = m.youtube_title.length;
    document.getElementById("out-yt-desc").value = m.description;
    document.getElementById("out-yt-tags").value = m.tags_csv;
    document.getElementById("out-zalo-msg").value = m.zalo_message;
  } catch (err) {
    console.error("Preview error:", err);
  }
}

["inp-title", "sel-group", "inp-session", "inp-notes", "inp-hook", "sel-layout", "sel-privacy"].forEach((id) => {
  const el = document.getElementById(id);
  el.addEventListener("input", schedulePreview);
  el.addEventListener("change", schedulePreview);
});

// Đọc ảnh minh họa phụ từ máy tính sang Data URI cho Layout 2
document.getElementById("inp-visual-img").addEventListener("change", (e) => {
  const file = e.target.files[0];
  if (!file) {
    APP_STATE.visualDataUri = "";
    schedulePreview();
    return;
  }
  const reader = new FileReader();
  reader.onload = () => {
    APP_STATE.visualDataUri = reader.result;
    if (!document.getElementById("sel-layout").value) {
      document.getElementById("sel-layout").value = "lecture_visual";
    }
    schedulePreview();
  };
  reader.readAsDataURL(file);
});

// Nút tách nhanh tên file
async function applyFilenameParse(rawName) {
  if (!rawName || !rawName.trim()) return;
  try {
    const parsed = await apiJson("/api/parse-filename", {
      method: "POST",
      body: JSON.stringify({ filename: rawName.trim() }),
    });
    if (parsed.group_id) document.getElementById("sel-group").value = parsed.group_id;
    document.getElementById("inp-session").value = parsed.session_badge || "";
    document.getElementById("inp-title").value = parsed.title || "";
    await refreshPreview();
    showToast(`Đã nhận diện: ${parsed.group_label} · ${parsed.title}`);
  } catch (err) {
    showToast(err.message, true);
  }
}

document.getElementById("btn-parse-filename").addEventListener("click", () => {
  applyFilenameParse(document.getElementById("inp-raw-filename").value);
});

document.getElementById("inp-local-video-file").addEventListener("change", (e) => {
  const f = e.target.files[0];
  if (f) {
    document.getElementById("inp-raw-filename").value = f.name;
    applyFilenameParse(f.name);
  }
});

// AI gợi ý nội dung bài học
document.getElementById("btn-ai-suggest").addEventListener("click", async () => {
  const btn = document.getElementById("btn-ai-suggest");
  btn.disabled = true;
  btn.textContent = "⏳ Đang gọi AI...";
  try {
    const res = await apiJson("/api/ai-suggest", {
      method: "POST",
      body: JSON.stringify({
        title: document.getElementById("inp-title").value,
        group_id: document.getElementById("sel-group").value,
        session_badge: document.getElementById("inp-session").value,
        lesson_notes: document.getElementById("inp-notes").value,
      }),
    });
    if (!res.ok) {
      showToast(res.error || "Chưa bật GEMINI_API_KEY (Vào Tab 3 để điền nếu muốn dùng AI).", true);
    } else if (res.data) {
      if (res.data.lesson_bullets && res.data.lesson_bullets.length) {
        document.getElementById("inp-notes").value = res.data.lesson_bullets.map((b) => `- ${b}`).join("\n");
      }
      if (res.data.hook_tag && !document.getElementById("inp-hook").value) {
        document.getElementById("inp-hook").value = res.data.hook_tag;
      }
      await refreshPreview();
      showToast("✨ Đã điền gợi ý nội dung bài học từ Gemini AI!");
    }
  } catch (err) {
    showToast(err.message, true);
  } finally {
    btn.disabled = false;
    btn.textContent = "✨ AI gợi ý nội dung";
  }
});

// Xuất Ảnh bìa .JPG + Gói Text
document.getElementById("btn-export-package").addEventListener("click", async () => {
  const btn = document.getElementById("btn-export-package");
  btn.disabled = true;
  btn.textContent = "⏳ Đang xuất Ảnh bìa 1280×720...";
  try {
    const res = await apiJson("/api/export-package", {
      method: "POST",
      body: JSON.stringify({ ...getStudioPayload(), use_ai: false }),
    });
    const badge = document.getElementById("export-result-link");
    badge.innerHTML = `<a href="/api/download-output/${encodeURIComponent(res.download_filename)}" download>✅ Tải xuống ${res.download_filename}</a>`;
    badge.classList.remove("hidden");

    // Tự động kích hoạt tải file JPG về trình duyệt
    const a = document.createElement("a");
    a.href = `/api/download-output/${encodeURIComponent(res.download_filename)}`;
    a.download = res.download_filename;
    document.body.appendChild(a);
    a.click();
    a.remove();

    showToast("✅ Đã xuất Ảnh bìa JPG (<2MB) & lưu vào thư mục outputs!");
  } catch (err) {
    showToast("Lỗi xuất ảnh bìa: " + err.message, true);
  } finally {
    btn.disabled = false;
    btn.textContent = "📥 Xuất Ảnh Bìa (.JPG) + Lưu Gói Text";
  }
});

// Copy 1 chạm
document.querySelectorAll(".btn-copy").forEach((btn) => {
  btn.addEventListener("click", async () => {
    const target = document.getElementById(btn.dataset.copyTarget);
    if (!target) return;
    await navigator.clipboard.writeText(target.value);
    const old = btn.textContent;
    btn.textContent = "✅ Đã Copy!";
    setTimeout(() => (btn.textContent = old), 1400);
    showToast("Đã sao chép vào bộ nhớ tạm!");
  });
});

// Mở thư mục Outputs & Kết nối Google
document.getElementById("btn-open-outputs").addEventListener("click", async () => {
  await apiJson("/api/open-outputs-folder", { method: "POST" });
});

document.getElementById("btn-connect-google").addEventListener("click", async () => {
  showToast("Đang mở cửa sổ đăng nhập Google trên trình duyệt...");
  try {
    const auth = await apiJson("/api/auth/connect", { method: "POST" });
    APP_STATE.auth = auth;
    renderAuthStatus(auth);
    showToast("✅ Kết nối Google Drive & YouTube thành công!");
  } catch (err) {
    showToast(err.message, true);
  }
});

/* ==================== POLLING TIẾN TRÌNH UPLOAD ==================== */
function startJobPolling() {
  const bar = document.getElementById("global-job-bar");
  bar.classList.remove("hidden");
  clearInterval(APP_STATE.jobPollTimer);
  APP_STATE.jobPollTimer = setInterval(async () => {
    try {
      const st = await apiJson("/api/job-status");
      document.getElementById("job-status-text").textContent = st.message || "Đang xử lý...";
      document.getElementById("job-percent-text").textContent = `${st.percent || 0}%`;
      document.getElementById("job-progress-fill").style.width = `${st.percent || 0}%`;

      if (st.status === "done") {
        clearInterval(APP_STATE.jobPollTimer);
        showToast("🎉 Đã hoàn tất đăng video lên YouTube!");
        if (st.result && st.result.zalo_message) {
          document.getElementById("out-zalo-msg").value = st.result.zalo_message;
        }
        loadHistory();
        setTimeout(() => bar.classList.add("hidden"), 5000);
      } else if (st.status === "error") {
        clearInterval(APP_STATE.jobPollTimer);
        showToast(st.error || "Có lỗi khi upload", true);
      }
    } catch (_) {}
  }, 1200);
}

// Upload trực tiếp bằng đường dẫn file trên máy
document.getElementById("btn-upload-by-path").addEventListener("click", async () => {
  const pathVal = document.getElementById("inp-local-video-path").value.trim();
  if (!pathVal) return showToast("Hãy dán đường dẫn file video trên máy tính.", true);
  try {
    await apiJson("/api/upload-local-path", {
      method: "POST",
      body: JSON.stringify({ ...getStudioPayload(), video_path: pathVal }),
    });
    startJobPolling();
  } catch (err) {
    showToast(err.message, true);
  }
});

// Upload trực tiếp bằng file chọn từ trình duyệt
document.getElementById("btn-upload-by-file").addEventListener("click", async () => {
  const fileInput = document.getElementById("inp-local-video-file");
  if (!fileInput.files.length) return showToast("Hãy chọn 1 file video trước.", true);
  const p = getStudioPayload();
  const fd = new FormData();
  fd.append("video_file", fileInput.files[0]);
  fd.append("title", p.title);
  fd.append("group_id", p.group_id || "");
  fd.append("session_badge", p.session_badge || "");
  fd.append("lesson_notes", p.lesson_notes || "");
  fd.append("hook_tag", p.hook_tag || "");
  fd.append("layout_override", p.layout_override || "");
  fd.append("privacy_override", p.privacy_override || "");

  try {
    const res = await fetch("/api/upload-local-file", { method: "POST", body: fd });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Lỗi upload");
    startJobPolling();
  } catch (err) {
    showToast(err.message, true);
  }
});

/* ==================== TAB 2: GOOGLE DRIVE QUEUE & HISTORY ==================== */
document.getElementById("btn-init-drive-queue").addEventListener("click", async () => {
  try {
    showToast("Đang khởi tạo cấu trúc thư mục YouTube_Auto_Queue trên Drive...");
    const res = await apiJson("/api/drive/init-queue-folders", { method: "POST" });
    document.getElementById("cfg-set-queueroot").value = res.auto_queue_root_folder_id;
    showToast("✅ Đã tạo cây thư mục hàng đợi tự động trên Google Drive!");
    window.open(res.folder_url, "_blank");
  } catch (err) {
    showToast(err.message, true);
  }
});

document.getElementById("btn-scan-drive").addEventListener("click", async () => {
  const tbody = document.getElementById("drive-queue-tbody");
  tbody.innerHTML = `<tr><td colspan="7" class="empty-cell">⏳ Đang quét Google Drive...</td></tr>`;
  try {
    const res = await apiJson("/api/drive/scan");
    APP_STATE.driveQueueItems = res.items || [];
    renderDriveQueueTable();
  } catch (err) {
    tbody.innerHTML = `<tr><td colspan="7" class="empty-cell">⚠️ ${err.message}</td></tr>`;
    showToast(err.message, true);
  }
});

function renderDriveQueueTable() {
  const tbody = document.getElementById("drive-queue-tbody");
  const toolbar = document.getElementById("drive-queue-toolbar");
  const items = APP_STATE.driveQueueItems;

  if (!items.length) {
    toolbar.classList.add("hidden");
    tbody.innerHTML = `<tr><td colspan="7" class="empty-cell">🎉 Không có video mới nào chờ đăng!</td></tr>`;
    return;
  }

  toolbar.classList.remove("hidden");
  document.getElementById("drive-count-label").textContent = items.length;
  tbody.innerHTML = "";

  items.forEach((it, idx) => {
    const tr = document.createElement("tr");
    const groupOpts = APP_STATE.groups
      .map((g) => `<option value="${g.id}" ${g.id === it.group_id ? "selected" : ""}>${g.label}</option>`)
      .join("");

    tr.innerHTML = `
      <td><input type="checkbox" class="drv-row-chk" data-idx="${idx}" checked></td>
      <td>
        <div style="font-weight:600">${it.filename}</div>
        <div style="font-size:11.5px;color:#94A3B8">📁 ${it.drive_folder_name}</div>
      </td>
      <td><select class="drv-grp" data-idx="${idx}">${groupOpts}</select></td>
      <td><input type="text" class="drv-session" data-idx="${idx}" value="${it.session_badge || ""}" style="width:110px"></td>
      <td><input type="text" class="drv-title" data-idx="${idx}" value="${it.title || ""}"></td>
      <td>
        <select class="drv-privacy" data-idx="${idx}" style="width:125px">
          <option value="unlisted" ${it.privacy_status === "unlisted" ? "selected" : ""}>Unlisted</option>
          <option value="public" ${it.privacy_status === "public" ? "selected" : ""}>Public</option>
          <option value="private" ${it.privacy_status === "private" ? "selected" : ""}>Private</option>
        </select>
      </td>
      <td>${it.size_mb} MB</td>
    `;
    tbody.appendChild(tr);
  });
}

document.getElementById("chk-select-all-drive").addEventListener("change", (e) => {
  document.querySelectorAll(".drv-row-chk").forEach((chk) => (chk.checked = e.target.checked));
});

function collectSelectedDriveItems() {
  const selected = [];
  document.querySelectorAll(".drv-row-chk").forEach((chk) => {
    if (!chk.checked) return;
    const idx = Number(chk.dataset.idx);
    const item = { ...APP_STATE.driveQueueItems[idx] };
    item.group_id = document.querySelector(`.drv-grp[data-idx="${idx}"]`).value;
    item.session_badge = document.querySelector(`.drv-session[data-idx="${idx}"]`).value;
    item.title = document.querySelector(`.drv-title[data-idx="${idx}"]`).value;
    item.privacy_status = document.querySelector(`.drv-privacy[data-idx="${idx}"]`).value;
    selected.push(item);
  });
  return selected;
}

async function triggerDriveBatch(generateOnly = false) {
  const items = collectSelectedDriveItems();
  if (!items.length) return showToast("Chưa chọn video nào.", true);
  try {
    await apiJson("/api/drive/upload-selected", {
      method: "POST",
      body: JSON.stringify({ items, generate_only: generateOnly }),
    });
    startJobPolling();
  } catch (err) {
    showToast(err.message, true);
  }
}

document.getElementById("btn-drive-upload-selected").addEventListener("click", () => triggerDriveBatch(false));
document.getElementById("btn-drive-generate-only").addEventListener("click", () => triggerDriveBatch(true));

async function loadHistory() {
  const tbody = document.getElementById("history-tbody");
  try {
    const res = await apiJson("/api/history");
    const items = res.items || [];
    if (!items.length) {
      tbody.innerHTML = `<tr><td colspan="6" class="empty-cell">Chưa có lịch sử upload nào.</td></tr>`;
      return;
    }
    tbody.innerHTML = "";
    items.forEach((it) => {
      const tr = document.createElement("tr");
      const isOk = it.status === "UPLOADED";
      const badgeCls = isOk ? "ok" : "err";
      const linkHtml = it.youtube_url
        ? `<a href="${it.youtube_url}" target="_blank" style="color:#38BDF8;font-weight:600;margin-right:8px">▶ Mở YouTube</a>`
        : "";
      tr.innerHTML = `
        <td style="white-space:nowrap;font-size:12px;color:#94A3B8">${(it.updated_at || "").replace("T", " ").slice(0, 16)}</td>
        <td>${it.group_label || ""}</td>
        <td>
          <div style="font-weight:600">${it.title || it.filename}</div>
          ${it.last_error ? `<div style="color:#F87171;font-size:11.5px">${it.last_error}</div>` : ""}
          ${(it.warnings || []).map((w) => `<div style="color:#FBBF24;font-size:11.5px">⚠️ ${w}</div>`).join("")}
        </td>
        <td><span class="badge-status ${badgeCls}">${it.status}</span></td>
        <td>${it.privacy_status || ""}</td>
        <td>
          ${linkHtml}
          ${it.zalo_message ? `<button class="btn btn-copy btn-xs btn-hist-zalo" type="button">📋 Copy Zalo</button>` : ""}
        </td>
      `;
      if (it.zalo_message) {
        tr.querySelector(".btn-hist-zalo").addEventListener("click", async () => {
          await navigator.clipboard.writeText(it.zalo_message);
          showToast("Đã copy tin nhắn gửi nhóm Zalo!");
        });
      }
      tbody.appendChild(tr);
    });
  } catch (err) {
    console.error(err);
  }
}

document.getElementById("btn-refresh-history").addEventListener("click", loadHistory);

/* ==================== TAB 3: QUẢN LÝ CẤU HÌNH ==================== */
function loadGroupIntoEditor(groupId) {
  const g = APP_STATE.groups.find((x) => x.id === groupId);
  if (!g) return;
  APP_STATE.editingGroupId = g.id;
  document.getElementById("cfg-grp-id").value = g.id || "";
  document.getElementById("cfg-grp-label").value = g.label || "";
  document.getElementById("cfg-grp-subject").value = g.subject || "";
  document.getElementById("cfg-grp-subtitle").value = g.badge_subtitle || "";
  document.getElementById("cfg-grp-theme").value = g.theme_color || "#38BDF8";
  document.getElementById("cfg-grp-accent").value = g.accent_color || "#FBBF24";
  document.getElementById("cfg-grp-layout").value = g.thumbnail_layout || "class_session";
  document.getElementById("cfg-grp-privacy").value = g.privacy_status || "unlisted";
  document.getElementById("cfg-grp-subfolder").value = g.drive_subfolder_name || "";
  document.getElementById("cfg-grp-playlist").value = g.youtube_playlist_id || "";
  document.getElementById("cfg-grp-keywords").value = (g.filename_keywords || []).join(", ");
  document.getElementById("cfg-grp-hashtags").value = (g.hashtags || []).join(" ");
  document.getElementById("cfg-grp-autoupload").checked = Boolean(g.auto_upload);

  document.querySelectorAll(".grp-chip").forEach((c) => {
    c.classList.toggle("active", c.textContent === g.label);
  });
}

document.getElementById("btn-new-group").addEventListener("click", () => {
  APP_STATE.editingGroupId = null;
  document.getElementById("cfg-grp-id").value = "";
  document.getElementById("cfg-grp-label").value = "";
  document.getElementById("cfg-grp-subject").value = "Vật Lý 12";
  document.getElementById("cfg-grp-subtitle").value = "LỚP VẬT LÝ CHUYÊN SÂU";
  document.getElementById("cfg-grp-subfolder").value = "";
  document.getElementById("cfg-grp-playlist").value = "";
  document.getElementById("cfg-grp-keywords").value = "";
  document.getElementById("cfg-grp-hashtags").value = "#BMEducation #VatLy #WebLuyenDe";
  document.getElementById("cfg-grp-privacy").value = "unlisted";
  document.getElementById("cfg-grp-autoupload").checked = true;
  document.getElementById("cfg-grp-id").focus();
});

document.getElementById("form-group-edit").addEventListener("submit", async (e) => {
  e.preventDefault();
  const id = document.getElementById("cfg-grp-id").value.trim();
  const existing = APP_STATE.groups.find((x) => x.id === id) || {};
  const payload = {
    ...existing,
    id,
    label: document.getElementById("cfg-grp-label").value.trim(),
    subject: document.getElementById("cfg-grp-subject").value.trim(),
    badge_subtitle: document.getElementById("cfg-grp-subtitle").value.trim(),
    theme_color: document.getElementById("cfg-grp-theme").value,
    accent_color: document.getElementById("cfg-grp-accent").value,
    thumbnail_layout: document.getElementById("cfg-grp-layout").value,
    privacy_status: document.getElementById("cfg-grp-privacy").value,
    drive_subfolder_name: document.getElementById("cfg-grp-subfolder").value.trim() || id.toUpperCase(),
    youtube_playlist_id: document.getElementById("cfg-grp-playlist").value.trim(),
    filename_keywords: document.getElementById("cfg-grp-keywords").value.split(",").map((s) => s.trim()).filter(Boolean),
    hashtags: document.getElementById("cfg-grp-hashtags").value.split(/\s+/).map((s) => s.trim()).filter(Boolean),
    auto_upload: document.getElementById("cfg-grp-autoupload").checked,
    title_template: existing.title_template || "[{group_label}] {title}{session_suffix} | BM Education",
    default_tags: existing.default_tags || ["BM Education", document.getElementById("cfg-grp-subject").value.trim()],
  };
  try {
    const res = await apiJson("/api/config/group", { method: "POST", body: JSON.stringify(payload) });
    APP_STATE.groups = res.groups;
    APP_STATE.editingGroupId = id;
    populateGroupDropdowns();
    await refreshPreview();
    showToast(`✅ Đã lưu nhóm '${payload.label}'!`);
  } catch (err) {
    showToast(err.message, true);
  }
});

document.getElementById("btn-delete-group").addEventListener("click", async () => {
  const id = document.getElementById("cfg-grp-id").value.trim();
  if (!id || !confirm(`Xóa nhóm '${id}'?`)) return;
  try {
    const res = await apiJson(`/api/config/group/${encodeURIComponent(id)}`, { method: "DELETE" });
    APP_STATE.groups = res.groups;
    APP_STATE.editingGroupId = null;
    populateGroupDropdowns();
    showToast("Đã xóa nhóm.");
  } catch (err) {
    showToast(err.message, true);
  }
});

document.getElementById("btn-load-playlists").addEventListener("click", async () => {
  try {
    const res = await apiJson("/api/youtube/playlists");
    const sel = document.getElementById("sel-channel-playlists");
    sel.innerHTML = `<option value="">-- Chọn Playlist trên kênh --</option>`;
    (res.playlists || []).forEach((p) => {
      const opt = document.createElement("option");
      opt.value = p.id;
      opt.textContent = `${p.title} (${p.item_count} video)`;
      sel.appendChild(opt);
    });
    sel.classList.remove("hidden");
    sel.onchange = () => {
      if (sel.value) document.getElementById("cfg-grp-playlist").value = sel.value;
    };
    showToast(`Đã tải ${res.playlists.length} Playlist từ kênh YouTube!`);
  } catch (err) {
    showToast(err.message, true);
  }
});

function populateConfigForms() {
  const b = APP_STATE.brand;
  document.getElementById("cfg-brand-url").value = b.website_url || "";
  document.getElementById("cfg-brand-short").value = b.website_short_display || "";
  document.getElementById("cfg-brand-tagline").value = b.website_tagline || "";
  document.getElementById("cfg-brand-zalo").value = b.zalo_contact || "";
  document.getElementById("cfg-brand-highlights").value = (b.website_highlights || []).join("\n");

  const s = APP_STATE.settings;
  document.getElementById("cfg-set-queueroot").value = s.auto_queue_root_folder_id || "";
  document.getElementById("cfg-set-maxrun").value = s.max_uploads_per_run || 5;
  document.getElementById("cfg-set-minmb").value = s.min_size_mb ?? 5;
  document.getElementById("cfg-set-moveafter").checked = s.move_after_upload !== false;
  document.getElementById("cfg-set-aienabled").checked = Boolean(s.ai_enabled);
  document.getElementById("cfg-set-geminikey").value = "***";
}

document.getElementById("btn-save-brand").addEventListener("click", async () => {
  const updated = {
    ...APP_STATE.brand,
    website_url: document.getElementById("cfg-brand-url").value.trim(),
    website_short_display: document.getElementById("cfg-brand-short").value.trim(),
    website_tagline: document.getElementById("cfg-brand-tagline").value.trim(),
    zalo_contact: document.getElementById("cfg-brand-zalo").value.trim(),
    website_highlights: document
      .getElementById("cfg-brand-highlights")
      .value.split("\n")
      .map((x) => x.trim().replace(/^[•\-*]\s*/, ""))
      .filter(Boolean),
  };
  try {
    const res = await apiJson("/api/config/brand", { method: "POST", body: JSON.stringify(updated) });
    APP_STATE.brand = res.brand;
    await refreshPreview();
    showToast("✅ Đã lưu thông tin Web Luyện Đề!");
  } catch (err) {
    showToast(err.message, true);
  }
});

document.getElementById("btn-save-settings").addEventListener("click", async () => {
  const updated = {
    ...APP_STATE.settings,
    auto_queue_root_folder_id: document.getElementById("cfg-set-queueroot").value.trim(),
    max_uploads_per_run: Number(document.getElementById("cfg-set-maxrun").value) || 5,
    min_size_mb: Number(document.getElementById("cfg-set-minmb").value) || 0,
    move_after_upload: document.getElementById("cfg-set-moveafter").checked,
    ai_enabled: document.getElementById("cfg-set-aienabled").checked,
  };
  const keyVal = document.getElementById("cfg-set-geminikey").value;
  try {
    const res = await apiJson("/api/config/settings", {
      method: "POST",
      body: JSON.stringify({ settings: updated, gemini_api_key: keyVal }),
    });
    APP_STATE.settings = res.settings;
    showToast("✅ Đã lưu cấu hình tự động hóa!");
  } catch (err) {
    showToast(err.message, true);
  }
});

bootstrap();
