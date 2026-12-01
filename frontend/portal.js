(() => {
  "use strict";

  const TOKEN_KEY = "devi_portal_token";

  const state = {
    selectedLoginRole: "diagnostic",
    token: sessionStorage.getItem(TOKEN_KEY) || "",
    user: null,
    diagCurrentPatientId: "",
    docSelectedPatientId: "",
  };

  // -------------------- DOM REFERENCES --------------------
  const healthPill = document.getElementById("portal-health-pill");
  const healthText = document.getElementById("portal-health-text");
  const userSessionBar = document.getElementById("user-session-bar");
  const currentUserBadge = document.getElementById("current-user-badge");
  const logoutBtn = document.getElementById("logout-btn");

  const loginView = document.getElementById("login-view");
  const diagDashboard = document.getElementById("diagnostic-dashboard");
  const docDashboard = document.getElementById("doctor-dashboard");

  const roleTabs = document.querySelectorAll(".role-tab");
  const loginFormPanel = document.getElementById("login-form-panel");
  const loginRoleTitle = document.getElementById("login-role-title");
  const loginRoleHint = document.getElementById("login-role-hint");
  const loginSubmitBtn = document.getElementById("login-submit-btn");
  const loginForm = document.getElementById("portal-login-form");
  const loginUsername = document.getElementById("login-username");
  const loginPassword = document.getElementById("login-password");
  const loginError = document.getElementById("login-error");

  // Diagnostic controls
  const diagFacilitySub = document.getElementById("diag-facility-subtitle");
  const diagSearchForm = document.getElementById("diag-search-form");
  const diagSearchInput = document.getElementById("diag-patient-search");
  const diagSearchError = document.getElementById("diag-search-error");
  const diagPatientCard = document.getElementById("diag-patient-card");
  const diagUploadCard = document.getElementById("diag-upload-card");
  const diagUploadForm = document.getElementById("diag-upload-form");
  const diagUploadFeedback = document.getElementById("diag-upload-feedback");
  const diagHistoryTbody = document.getElementById("diag-history-tbody");
  const diagRefreshHistoryBtn = document.getElementById("diag-refresh-history-btn");
  const uploadProgressWrap = document.getElementById("upload-progress-wrap");
  const uploadProgressFill = document.getElementById("upload-progress-fill");
  const uploadProgressText = document.getElementById("upload-progress-text");
  const uploadSubmitBtn = document.getElementById("upload-submit-btn");

  // Doctor controls
  const docFacilitySub = document.getElementById("doc-facility-subtitle");
  const docRefreshBtn = document.getElementById("doc-refresh-btn");
  const docFilterForm = document.getElementById("doc-filter-form");
  const docSearchInput = document.getElementById("doc-search-input");
  const docStatusFilter = document.getElementById("doc-status-filter");
  const docPendingOnly = document.getElementById("doc-pending-only");
  const docFollowupOnly = document.getElementById("doc-followup-only");
  const docTableError = document.getElementById("doc-table-error");
  const docPatientsTbody = document.getElementById("doc-patients-tbody");
  const docDetailEmpty = document.getElementById("doc-detail-empty");
  const docDetailContent = document.getElementById("doc-detail-content");
  const docUpdateForm = document.getElementById("doc-update-form");
  const docUpdateFeedback = document.getElementById("doc-update-feedback");

  // Register patient dialog
  const openRegisterModalBtn = document.getElementById("open-register-modal-btn");
  const closeRegisterModalBtn = document.getElementById("close-register-modal-btn");
  const registerDialog = document.getElementById("register-patient-dialog");
  const registerForm = document.getElementById("register-patient-form");
  const regError = document.getElementById("reg-error");

  // -------------------- UTILITIES --------------------
  async function apiFetch(url, options = {}) {
    const headers = new Headers(options.headers || {});
    if (state.token) {
      headers.set("Authorization", `Bearer ${state.token}`);
    }
    const res = await fetch(url, { ...options, headers });
    if (res.status === 401 && state.token && !url.startsWith("/api/auth/login")) {
      signOut("Your session expired. Please sign in again.");
      throw new Error("Session expired");
    }
    return res;
  }

  function statusClass(statusText) {
    return `status-${String(statusText || "").toLowerCase().replace(/[^a-z0-9]+/g, "-")}`;
  }

  function formatDate(isoStr) {
    if (!isoStr) return "—";
    const d = new Date(isoStr);
    if (Number.isNaN(d.getTime())) return isoStr;
    return d.toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" });
  }

  function formatDateTime(isoStr) {
    if (!isoStr) return "—";
    const d = new Date(isoStr);
    if (Number.isNaN(d.getTime())) return isoStr;
    return d.toLocaleString(undefined, {
      year: "numeric",
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  }

  function showAlert(el, message, type = "error") {
    el.textContent = message;
    el.className = `alert ${type === "success" ? "alert-success" : "alert-error"}`;
    el.classList.remove("is-hidden");
  }

  function hideAlert(el) {
    el.classList.add("is-hidden");
    el.textContent = "";
  }

  async function checkHealth() {
    try {
      const res = await fetch("/health", { cache: "no-store" });
      const data = await res.json();
      const online = res.ok && data.status === "OK";
      healthPill.classList.toggle("is-online", online);
      healthPill.classList.toggle("is-offline", !online);
      healthText.textContent = online
        ? data.demo_mode
          ? "Backend Online (Demo Mode)"
          : "Backend & DB Online"
        : "Degraded";
    } catch {
      healthPill.classList.remove("is-online");
      healthPill.classList.add("is-offline");
      healthText.textContent = "Backend Offline";
    }
  }

  // -------------------- LOGIN & ROLE TABS --------------------
  function selectLoginTab(role) {
    state.selectedLoginRole = role;
    roleTabs.forEach((tab) => {
      const active = tab.dataset.role === role;
      tab.classList.toggle("is-active", active);
      tab.setAttribute("aria-selected", String(active));
    });

    const isDiag = role === "diagnostic";
    loginFormPanel.setAttribute("aria-labelledby", isDiag ? "tab-diagnostic" : "tab-doctor");
    loginRoleTitle.textContent = isDiag ? "Diagnostic Staff Sign In" : "Doctor / Hospital Staff Sign In";
    loginRoleHint.textContent = isDiag
      ? "Restricted scope: search by Patient ID to verify identity and upload diagnostic reports."
      : "Authorised hospital access: review referrals, open diagnostic reports, and update status or follow-ups.";
    loginUsername.placeholder = isDiag ? "e.g. diag.asha" : "e.g. dr.kavya";
    loginSubmitBtn.textContent = isDiag ? "Sign in to Diagnostic Portal" : "Sign in to Doctor Dashboard";
    hideAlert(loginError);
  }

  roleTabs.forEach((tab) => {
    tab.addEventListener("click", () => selectLoginTab(tab.dataset.role));
  });

  function renderActiveWorkspace() {
    if (!state.user) {
      loginView.classList.remove("is-hidden");
      diagDashboard.classList.add("is-hidden");
      docDashboard.classList.add("is-hidden");
      userSessionBar.classList.add("is-hidden");
      return;
    }

    loginView.classList.add("is-hidden");
    userSessionBar.classList.remove("is-hidden");
    const roleLabel = state.user.role === "diagnostic" ? "Diagnostic Staff" : "Hospital Doctor";
    currentUserBadge.textContent = `${state.user.full_name} · ${roleLabel}`;

    if (state.user.role === "diagnostic") {
      diagDashboard.classList.remove("is-hidden");
      docDashboard.classList.add("is-hidden");
      diagFacilitySub.textContent = state.user.facility_name;
      loadDiagnosticHistory();
    } else {
      docDashboard.classList.remove("is-hidden");
      diagDashboard.classList.add("is-hidden");
      docFacilitySub.textContent = state.user.facility_name;
      loadDoctorDashboard();
    }
  }

  function signOut(noticeMessage = "") {
    state.token = "";
    state.user = null;
    state.diagCurrentPatientId = "";
    state.docSelectedPatientId = "";
    sessionStorage.removeItem(TOKEN_KEY);
    diagPatientCard.classList.add("is-hidden");
    diagUploadCard.classList.add("is-hidden");
    docDetailContent.classList.add("is-hidden");
    docDetailEmpty.classList.remove("is-hidden");
    renderActiveWorkspace();
    if (noticeMessage) {
      showAlert(loginError, noticeMessage, "error");
    }
  }

  logoutBtn.addEventListener("click", () => signOut());

  loginForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    hideAlert(loginError);
    const username = loginUsername.value.trim();
    const password = loginPassword.value;
    if (!username || !password) {
      showAlert(loginError, "Please enter both username and password.");
      return;
    }

    loginSubmitBtn.disabled = true;
    try {
      const res = await fetch("/api/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          username,
          password,
          expected_role: state.selectedLoginRole,
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        showAlert(loginError, data.detail || "Sign in failed.");
        return;
      }
      state.token = data.access_token;
      state.user = data.user;
      sessionStorage.setItem(TOKEN_KEY, state.token);
      loginPassword.value = "";
      renderActiveWorkspace();
    } catch {
      showAlert(loginError, "Unable to reach the authentication server.");
    } finally {
      loginSubmitBtn.disabled = false;
    }
  });

  // -------------------- DIAGNOSTIC WORKSPACE --------------------
  async function searchDiagnosticPatient(patientId) {
    hideAlert(diagSearchError);
    hideAlert(diagUploadFeedback);
    const cleanId = patientId.trim().toUpperCase();
    if (!cleanId) return;

    try {
      const res = await apiFetch(`/api/diagnostic/patients/${encodeURIComponent(cleanId)}`);
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        diagPatientCard.classList.add("is-hidden");
        diagUploadCard.classList.add("is-hidden");
        showAlert(diagSearchError, data.detail || "Patient lookup failed.");
        return;
      }

      state.diagCurrentPatientId = data.patient_id;
      document.getElementById("diag-p-id").textContent = data.patient_id;
      document.getElementById("diag-p-name").textContent = data.patient_name;
      document.getElementById("diag-p-lang").textContent =
        data.preferred_language === "kn" ? "Kannada (kn)" : "English (en)";
      document.getElementById("diag-p-ref").textContent = data.referring_hospital;
      document.getElementById("diag-p-centre").textContent = data.diagnostic_centre || "—";
      document.getElementById("diag-p-count").textContent = String(data.report_count);

      const badge = document.getElementById("diag-patient-status-badge");
      badge.textContent = data.referral_status;
      badge.className = `status-pill ${statusClass(data.referral_status)}`;

      document.getElementById("upload-patient-id").value = data.patient_id;
      diagPatientCard.classList.remove("is-hidden");
      diagUploadCard.classList.remove("is-hidden");
      loadDiagnosticHistory(data.patient_id);
    } catch (err) {
      if (err.message !== "Session expired") {
        showAlert(diagSearchError, "Failed to search patient record.");
      }
    }
  }

  diagSearchForm.addEventListener("submit", (e) => {
    e.preventDefault();
    searchDiagnosticPatient(diagSearchInput.value);
  });

  document.querySelectorAll("[data-diag-pid]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const pid = btn.getAttribute("data-diag-pid");
      diagSearchInput.value = pid;
      searchDiagnosticPatient(pid);
    });
  });

  async function loadDiagnosticHistory(patientId = "") {
    try {
      const query = patientId ? `?patient_id=${encodeURIComponent(patientId)}` : "";
      const res = await apiFetch(`/api/diagnostic/reports${query}`);
      if (!res.ok) return;
      const rows = await res.json();
      diagHistoryTbody.innerHTML = "";
      if (!rows.length) {
        const tr = document.createElement("tr");
        const td = document.createElement("td");
        td.colSpan = 5;
        td.textContent = "No diagnostic reports uploaded yet.";
        tr.appendChild(td);
        diagHistoryTbody.appendChild(tr);
        return;
      }

      rows.forEach((rep) => {
        const tr = document.createElement("tr");

        const tdPid = document.createElement("td");
        tdPid.className = "mono-strong";
        tdPid.textContent = rep.patient_id;

        const tdType = document.createElement("td");
        tdType.innerHTML = `<div class="cell-primary"></div><div class="cell-sub"></div>`;
        tdType.querySelector(".cell-primary").textContent = rep.report_type;
        tdType.querySelector(".cell-sub").textContent = rep.lab_reference || "No lab ref";

        const tdFile = document.createElement("td");
        tdFile.textContent = `${rep.original_filename} (${Math.max(1, Math.round(rep.file_size_bytes / 1024))} KB)`;

        const tdDate = document.createElement("td");
        tdDate.textContent = formatDateTime(rep.uploaded_at);

        const tdLink = document.createElement("td");
        tdLink.innerHTML = `<span class="status-pill status-report-available">Linked</span>`;

        tr.append(tdPid, tdType, tdFile, tdDate, tdLink);
        diagHistoryTbody.appendChild(tr);
      });
    } catch {
      // handled gracefully
    }
  }

  diagRefreshHistoryBtn.addEventListener("click", () => loadDiagnosticHistory());

  diagUploadForm.addEventListener("submit", (event) => {
    event.preventDefault();
    hideAlert(diagUploadFeedback);

    const fileInput = document.getElementById("upload-file-input");
    const file = fileInput.files && fileInput.files[0];
    if (!file) {
      showAlert(diagUploadFeedback, "Please select a PDF, PNG, or JPG report file.");
      return;
    }
    if (file.size > 10 * 1024 * 1024) {
      showAlert(diagUploadFeedback, "File size must not exceed 10 MB.");
      return;
    }

    const formData = new FormData(diagUploadForm);
    uploadProgressWrap.classList.remove("is-hidden");
    uploadProgressFill.style.width = "10%";
    uploadProgressText.textContent = "Uploading report…";
    uploadSubmitBtn.disabled = true;

    const xhr = new XMLHttpRequest();
    xhr.open("POST", "/api/diagnostic/reports/upload");
    xhr.setRequestHeader("Authorization", `Bearer ${state.token}`);

    xhr.upload.addEventListener("progress", (e) => {
      if (e.lengthComputable) {
        const pct = Math.min(95, Math.round((e.loaded / e.total) * 100));
        uploadProgressFill.style.width = `${pct}%`;
        uploadProgressText.textContent = `Uploading (${pct}%)…`;
      }
    });

    xhr.onload = () => {
      uploadProgressWrap.classList.add("is-hidden");
      uploadSubmitBtn.disabled = false;
      let data = {};
      try {
        data = JSON.parse(xhr.responseText || "{}");
      } catch {
        data = {};
      }
      if (xhr.status >= 200 && xhr.status < 300) {
        uploadProgressFill.style.width = "100%";
        showAlert(
          diagUploadFeedback,
          `${data.message} Referral status is now "${data.updated_referral_status}".`,
          "success"
        );
        diagUploadForm.reset();
        document.getElementById("upload-patient-id").value = state.diagCurrentPatientId;
        searchDiagnosticPatient(state.diagCurrentPatientId);
      } else {
        showAlert(diagUploadFeedback, data.detail || "Upload failed. Check file format and try again.");
      }
    };

    xhr.onerror = () => {
      uploadProgressWrap.classList.add("is-hidden");
      uploadSubmitBtn.disabled = false;
      showAlert(diagUploadFeedback, "Network error occurred during report upload.");
    };

    xhr.send(formData);
  });

  // -------------------- DOCTOR WORKSPACE --------------------
  async function loadDoctorDashboard() {
    hideAlert(docTableError);
    const params = new URLSearchParams();
    if (docSearchInput.value.trim()) params.set("search", docSearchInput.value.trim());
    if (docStatusFilter.value) params.set("status", docStatusFilter.value);
    if (docPendingOnly.checked) params.set("pending_only", "true");
    if (docFollowupOnly.checked) params.set("follow_up_only", "true");

    try {
      const res = await apiFetch(`/api/doctor/dashboard?${params.toString()}`);
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        showAlert(docTableError, data.detail || "Could not load hospital dashboard.");
        return;
      }

      const s = data.stats;
      document.getElementById("kpi-total").textContent = s.total_patients;
      document.getElementById("kpi-referred").textContent = s.referred_count;
      document.getElementById("kpi-awaiting").textContent = s.awaiting_report_count;
      document.getElementById("kpi-report-avail").textContent = s.report_available_count;
      document.getElementById("kpi-appt").textContent = s.appointment_scheduled_count;
      document.getElementById("kpi-arrived").textContent = s.patient_arrived_count;
      document.getElementById("kpi-followup").textContent = s.follow_up_required_count;

      renderDoctorTable(data.patients || []);
    } catch (err) {
      if (err.message !== "Session expired") {
        showAlert(docTableError, "Unable to load referral records.");
      }
    }
  }

  function renderDoctorTable(patients) {
    docPatientsTbody.innerHTML = "";
    if (!patients.length) {
      const tr = document.createElement("tr");
      const td = document.createElement("td");
      td.colSpan = 6;
      td.textContent = "No patient referrals match the selected filters.";
      tr.appendChild(td);
      docPatientsTbody.appendChild(tr);
      return;
    }

    patients.forEach((p) => {
      const tr = document.createElement("tr");
      if (p.patient_id === state.docSelectedPatientId) {
        tr.classList.add("is-selected");
      }

      const tdPatient = document.createElement("td");
      tdPatient.innerHTML = `<div class="cell-primary"></div><div class="cell-sub"></div>`;
      tdPatient.querySelector(".cell-primary").textContent = `${p.patient_id} · ${p.patient_name}`;
      tdPatient.querySelector(".cell-sub").textContent = `${p.phone_number} · ${p.preferred_language.toUpperCase()}`;

      const tdRef = document.createElement("td");
      tdRef.textContent = p.referring_hospital;

      const tdStatus = document.createElement("td");
      const pill = document.createElement("span");
      pill.className = `status-pill ${statusClass(p.referral_status)}`;
      pill.textContent = p.referral_status;
      tdStatus.appendChild(pill);
      if (p.follow_up_required && p.referral_status !== "Follow-up required") {
        const fu = document.createElement("div");
        fu.className = "followup-badge";
        fu.textContent = "Follow-up flagged";
        tdStatus.appendChild(fu);
      }

      const tdReports = document.createElement("td");
      tdReports.textContent =
        p.report_count > 0
          ? `${p.report_count} file(s) · ${formatDate(p.latest_report_at)}`
          : "None yet";

      const tdAppt = document.createElement("td");
      tdAppt.textContent = p.appointment_date ? formatDate(p.appointment_date) : "Not scheduled";

      const tdAct = document.createElement("td");
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "btn btn-outline btn-sm";
      btn.textContent = "Review";
      btn.addEventListener("click", () => selectDoctorPatient(p.patient_id));
      tdAct.appendChild(btn);

      tr.append(tdPatient, tdRef, tdStatus, tdReports, tdAppt, tdAct);
      docPatientsTbody.appendChild(tr);
    });
  }

  async function selectDoctorPatient(patientId) {
    state.docSelectedPatientId = patientId;
    hideAlert(docUpdateFeedback);

    try {
      const res = await apiFetch(`/api/doctor/patients/${encodeURIComponent(patientId)}`);
      const p = await res.json().catch(() => ({}));
      if (!res.ok) return;

      docDetailEmpty.classList.add("is-hidden");
      docDetailContent.classList.remove("is-hidden");

      document.getElementById("det-patient-name").textContent = p.patient_name;
      document.getElementById("det-patient-id").textContent = `${p.patient_id} · Birth Year ${p.birth_year}`;

      const badge = document.getElementById("det-status-badge");
      badge.textContent = p.referral_status;
      badge.className = `status-pill ${statusClass(p.referral_status)}`;

      document.getElementById("det-phone").textContent = p.phone_number;
      document.getElementById("det-lang").textContent =
        p.preferred_language === "kn" ? "Kannada (kn)" : "English (en)";
      document.getElementById("det-ref-hosp").textContent = p.referring_hospital;
      document.getElementById("det-rec-hosp").textContent = p.receiving_hospital;
      document.getElementById("det-ref-date").textContent = formatDate(p.referral_date);
      document.getElementById("det-arrival").textContent = p.patient_arrived
        ? `Arrived (${formatDateTime(p.arrived_at)})`
        : "Pending arrival";

      const reportList = document.getElementById("det-reports-list");
      reportList.innerHTML = "";
      if (!p.reports || !p.reports.length) {
        const li = document.createElement("li");
        li.className = "cell-sub";
        li.textContent = "No diagnostic reports uploaded for this patient yet.";
        reportList.appendChild(li);
      } else {
        p.reports.forEach((rep) => {
          const li = document.createElement("li");
          li.className = "report-item";

          const info = document.createElement("div");
          info.innerHTML = `<div class="cell-primary"></div><div class="cell-sub"></div>`;
          info.querySelector(".cell-primary").textContent = `${rep.report_type} (${rep.original_filename})`;
          info.querySelector(".cell-sub").textContent = `Uploaded ${formatDateTime(rep.uploaded_at)} by ${rep.uploaded_by_name}`;

          const actions = document.createElement("div");
          actions.className = "report-item-actions";

          const viewBtn = document.createElement("button");
          viewBtn.type = "button";
          viewBtn.className = "btn btn-outline btn-sm";
          viewBtn.textContent = "Open";
          viewBtn.addEventListener("click", () => fetchAuthorisedReport(rep.id, rep.original_filename, false));

          const dlBtn = document.createElement("button");
          dlBtn.type = "button";
          dlBtn.className = "btn btn-primary btn-sm";
          dlBtn.textContent = "Download";
          dlBtn.addEventListener("click", () => fetchAuthorisedReport(rep.id, rep.original_filename, true));

          actions.append(viewBtn, dlBtn);
          li.append(info, actions);
          reportList.appendChild(li);
        });
      }

      document.getElementById("upd-status").value = p.referral_status;
      document.getElementById("upd-appt-date").value = p.appointment_date || "";
      document.getElementById("upd-arrived").checked = Boolean(p.patient_arrived);
      document.getElementById("upd-followup").checked = Boolean(p.follow_up_required);
      document.getElementById("upd-followup-notes").value = p.follow_up_notes || "";
      document.getElementById("upd-clinical-notes").value = p.clinical_notes || "";

      loadDoctorDashboard();
    } catch {
      // handled
    }
  }

  async function fetchAuthorisedReport(reportId, filename, download) {
    try {
      const res = await apiFetch(
        `/api/doctor/reports/${reportId}/file?download=${download ? "true" : "false"}`
      );
      if (!res.ok) {
        showAlert(docUpdateFeedback, "Could not retrieve authorised report file.");
        return;
      }
      const blob = await res.blob();
      const blobUrl = URL.createObjectURL(blob);
      if (download) {
        const a = document.createElement("a");
        a.href = blobUrl;
        a.download = filename;
        document.body.appendChild(a);
        a.click();
        a.remove();
      } else {
        window.open(blobUrl, "_blank", "noopener,noreferrer");
      }
      window.setTimeout(() => URL.revokeObjectURL(blobUrl), 60000);
    } catch {
      showAlert(docUpdateFeedback, "Failed to open authorised report.");
    }
  }

  docUpdateForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!state.docSelectedPatientId) return;
    hideAlert(docUpdateFeedback);

    const apptVal = document.getElementById("upd-appt-date").value;
    const payload = {
      referral_status: document.getElementById("upd-status").value,
      patient_arrived: document.getElementById("upd-arrived").checked,
      follow_up_required: document.getElementById("upd-followup").checked,
      follow_up_notes: document.getElementById("upd-followup-notes").value,
      clinical_notes: document.getElementById("upd-clinical-notes").value,
      appointment_date: apptVal || null,
      clear_appointment_date: !apptVal,
    };

    try {
      const res = await apiFetch(
        `/api/doctor/patients/${encodeURIComponent(state.docSelectedPatientId)}/status`,
        {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        }
      );
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        showAlert(docUpdateFeedback, data.detail || "Failed to update referral record.");
        return;
      }
      showAlert(
        docUpdateFeedback,
        `Updated ${data.patient_id} to "${data.referral_status}". Voice assistant queries now reflect this change.`,
        "success"
      );
      await selectDoctorPatient(state.docSelectedPatientId);
    } catch {
      showAlert(docUpdateFeedback, "Error saving referral status update.");
    }
  });

  docFilterForm.addEventListener("submit", (e) => {
    e.preventDefault();
    loadDoctorDashboard();
  });
  docStatusFilter.addEventListener("change", loadDoctorDashboard);
  docPendingOnly.addEventListener("change", loadDoctorDashboard);
  docFollowupOnly.addEventListener("change", loadDoctorDashboard);
  docRefreshBtn.addEventListener("click", loadDoctorDashboard);

  // -------------------- REGISTER DEMO PATIENT MODAL --------------------
  openRegisterModalBtn.addEventListener("click", () => {
    hideAlert(regError);
    document.getElementById("reg-ref-date").value = new Date().toISOString().slice(0, 10);
    registerDialog.showModal();
  });

  closeRegisterModalBtn.addEventListener("click", () => registerDialog.close());

  registerForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    hideAlert(regError);

    const payload = {
      patient_id: document.getElementById("reg-patient-id").value.trim().toUpperCase(),
      patient_name: document.getElementById("reg-patient-name").value.trim(),
      phone_number: document.getElementById("reg-phone").value.trim(),
      preferred_language: document.getElementById("reg-lang").value,
      birth_year: Number(document.getElementById("reg-birth-year").value),
      verification_pin: document.getElementById("reg-pin").value.trim(),
      referring_hospital: document.getElementById("reg-ref-hosp").value.trim(),
      receiving_hospital: document.getElementById("reg-rec-hosp").value.trim(),
      diagnostic_centre: document.getElementById("reg-diag-centre").value.trim(),
      referral_date: document.getElementById("reg-ref-date").value,
      referral_status: "Referred",
    };

    try {
      const res = await apiFetch("/api/doctor/patients", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        showAlert(regError, data.detail || "Could not create patient record.");
        return;
      }
      registerDialog.close();
      registerForm.reset();
      await selectDoctorPatient(data.patient_id);
    } catch {
      showAlert(regError, "Network error creating patient record.");
    }
  });

  // -------------------- INITIALIZE --------------------
  async function init() {
    checkHealth();
    window.setInterval(checkHealth, 30000);
    if (state.token) {
      try {
        const res = await apiFetch("/api/auth/me");
        if (res.ok) {
          state.user = await res.json();
        } else {
          state.token = "";
          sessionStorage.removeItem(TOKEN_KEY);
        }
      } catch {
        state.token = "";
      }
    }
    renderActiveWorkspace();
  }

  init();
})();
