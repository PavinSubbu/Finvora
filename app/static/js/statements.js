/* Phase 12 — Bank Statement Import client (CSP-safe DOM-only rendering) */
(function () {
  "use strict";
  const bootEl = document.getElementById("stmtBootstrap");
  if (!bootEl) return;
  let boot = {};
  try { boot = JSON.parse(bootEl.textContent || "{}"); } catch (_e) { return; }

  const csrfMeta = document.querySelector('meta[name="csrf-token"]');
  const csrfToken = csrfMeta ? csrfMeta.getAttribute("content") || "" : "";

  const state = { current: null, recent: boot.recentImports || [] };
  const alertHost = document.getElementById("stmtAlertHost");
  const form = document.getElementById("stmtUploadForm");
  const fileInput = document.getElementById("stmtFileInput");
  const uploadBtn = document.getElementById("stmtUploadBtn");
  const progress = document.getElementById("stmtProgress");
  const progressFill = document.getElementById("stmtProgressFill");
  const previewSection = document.getElementById("stmtPreviewSection");
  const previewTitle = document.getElementById("stmtPreviewTitle");
  const previewMeta = document.getElementById("stmtPreviewMeta");
  const previewTbody = document.getElementById("stmtPreviewTbody");
  const selectAll = document.getElementById("stmtSelectAll");
  const confirmBtn = document.getElementById("stmtConfirmBtn");
  const discardBtn = document.getElementById("stmtDiscardBtn");
  const historyTbody = document.getElementById("stmtHistoryTbody");

  function el(tag, attrs, text) {
    const n = document.createElement(tag);
    if (attrs) Object.keys(attrs).forEach(function (k) {
      if (k === "className") n.className = attrs[k];
      else if (k === "checked") n.checked = !!attrs[k];
      else if (attrs[k] !== null && attrs[k] !== undefined) n.setAttribute(k, String(attrs[k]));
    });
    if (text !== undefined && text !== null) n.textContent = String(text);
    return n;
  }

  function clear(n) { while (n.firstChild) n.removeChild(n.firstChild); }

  function alertMsg(msg, type) {
    clear(alertHost);
    alertHost.appendChild(el("div", { className: "alert alert-" + (type || "info") + " saas-alert", role: "alert" }, msg));
  }

  function catsFor(type) {
    return type === "income" ? (boot.incomeCategories || ["Other"]) : (boot.expenseCategories || ["Others"]);
  }

  function renderHistory() {
    clear(historyTbody);
    if (!state.recent.length) {
      const tr = el("tr");
      tr.appendChild(el("td", { colspan: "6", className: "text-center text-muted py-4" }, "No statement imports yet."));
      historyTbody.appendChild(tr);
      return;
    }
    state.recent.forEach(function (imp) {
      const tr = el("tr");
      tr.appendChild(el("td", { className: "fw-semibold" }, imp.filename));
      tr.appendChild(el("td", null, String(imp.bank_format || "generic").toUpperCase() + " (" + imp.file_type + ")"));
      tr.appendChild(el("td", null, imp.status));
      tr.appendChild(el("td", { className: "text-end" }, String(imp.row_count)));
      tr.appendChild(el("td", { className: "text-end" }, String(imp.imported_count)));
      const td = el("td", { className: "text-end" });
      const viewBtn = el("button", { type: "button", className: "btn btn-sm btn-outline-primary me-1" }, "Open");
      viewBtn.addEventListener("click", function () { loadImport(imp.id); });
      td.appendChild(viewBtn);
      tr.appendChild(td);
      historyTbody.appendChild(tr);
    });
  }

  function renderPreview(stmt) {
    state.current = stmt;
    previewSection.classList.remove("d-none");
    previewTitle.textContent = stmt.filename + " (" + String(stmt.bank_format || "").toUpperCase() + ")";
    previewMeta.textContent = stmt.row_count + " rows · Status: " + stmt.status;
    confirmBtn.disabled = stmt.status !== "preview";
    discardBtn.disabled = stmt.status !== "preview";
    clear(previewTbody);

    (stmt.transactions || []).forEach(function (tx) {
      const tr = el("tr", { "data-tx-id": String(tx.id) });
      const chkTd = el("td");
      const chk = el("input", { type: "checkbox", className: "form-check-input stmt-row-chk", checked: tx.selected });
      chk.disabled = stmt.status !== "preview";
      chkTd.appendChild(chk);
      tr.appendChild(chkTd);

      tr.appendChild(el("td", { className: "text-nowrap" }, tx.tx_date));

      const descTd = el("td");
      const descIn = el("input", { type: "text", className: "form-control form-control-sm stmt-row-desc", value: tx.description, maxlength: "255" });
      descIn.disabled = stmt.status !== "preview";
      descTd.appendChild(descIn);
      tr.appendChild(descTd);

      const typeTd = el("td");
      const typeSel = el("select", { className: "form-select form-select-sm stmt-row-type" });
      ["expense", "income", "transfer"].forEach(function (t) {
        const o = el("option", { value: t }, t);
        if (tx.tx_type === t) o.selected = true;
        typeSel.appendChild(o);
      });
      typeSel.disabled = stmt.status !== "preview";
      typeTd.appendChild(typeSel);
      tr.appendChild(typeTd);

      const catTd = el("td");
      const catSel = el("select", { className: "form-select form-select-sm stmt-row-cat" });
      function fillCats(t, chosen) {
        clear(catSel);
        catsFor(t).forEach(function (c) {
          const o = el("option", { value: c }, c);
          if (c === chosen) o.selected = true;
          catSel.appendChild(o);
        });
      }
      fillCats(tx.tx_type, tx.category);
      typeSel.addEventListener("change", function () { fillCats(typeSel.value, ""); });
      catSel.disabled = stmt.status !== "preview";
      catTd.appendChild(catSel);
      tr.appendChild(catTd);

      tr.appendChild(el("td", { className: "text-end text-danger text-nowrap" }, tx.debit || "—"));
      tr.appendChild(el("td", { className: "text-end text-success text-nowrap" }, tx.credit || "—"));

      const flagTd = el("td");
      if (tx.is_duplicate) flagTd.appendChild(el("span", { className: "badge text-bg-warning me-1", title: tx.duplicate_reason }, "Duplicate"));
      if (tx.is_internal_transfer) flagTd.appendChild(el("span", { className: "badge text-bg-info" }, "Transfer"));
      tr.appendChild(flagTd);

      previewTbody.appendChild(tr);
    });
  }

  async function refreshHistory() {
    const r = await fetch("/statements/api/imports", { credentials: "same-origin" });
    if (!r.ok) return;
    const d = await r.json();
    if (d.ok) { state.recent = d.imports || []; renderHistory(); }
  }

  async function loadImport(id) {
    const r = await fetch("/statements/api/imports/" + encodeURIComponent(id), { credentials: "same-origin" });
    const d = await r.json();
    if (r.ok && d.ok) renderPreview(d.statement);
    else alertMsg(d.error || "Could not load statement.", "danger");
  }

  form.addEventListener("submit", function (ev) {
    ev.preventDefault();
    const file = fileInput.files && fileInput.files[0];
    if (!file) return;
    uploadBtn.disabled = true;
    progress.classList.remove("d-none");
    progressFill.style.width = "0%";
    const fd = new FormData();
    fd.append("statement", file);
    const xhr = new XMLHttpRequest();
    xhr.open("POST", "/statements/api/upload", true);
    xhr.setRequestHeader("X-CSRFToken", csrfToken);
    xhr.withCredentials = true;
    xhr.upload.onprogress = function (e) {
      if (e.lengthComputable && e.total > 0) progressFill.style.width = Math.round((e.loaded / e.total) * 100) + "%";
    };
    xhr.onload = function () {
      progress.classList.add("d-none");
      uploadBtn.disabled = false;
      let d = {};
      try { d = JSON.parse(xhr.responseText || "{}"); } catch (_e) {}
      if (xhr.status >= 200 && xhr.status < 300 && d.ok) {
        alertMsg("Statement parsed. Review rows and click Import Selected Atomically.", "info");
        renderPreview(d.statement);
        refreshHistory();
      } else {
        alertMsg(d.error || "Statement upload failed.", "danger");
      }
    };
    xhr.onerror = function () {
      progress.classList.add("d-none");
      uploadBtn.disabled = false;
      alertMsg("Upload failed due to a network error.", "danger");
    };
    xhr.send(fd);
  });

  selectAll.addEventListener("change", function () {
    previewTbody.querySelectorAll(".stmt-row-chk").forEach(function (chk) { chk.checked = selectAll.checked; });
  });

  confirmBtn.addEventListener("click", async function () {
    if (!state.current) return;
    const rows = Array.from(previewTbody.querySelectorAll("tr")).map(function (tr) {
      return {
        id: Number(tr.getAttribute("data-tx-id")),
        selected: tr.querySelector(".stmt-row-chk").checked,
        description: tr.querySelector(".stmt-row-desc").value,
        tx_type: tr.querySelector(".stmt-row-type").value,
        category: tr.querySelector(".stmt-row-cat").value,
      };
    });
    const r = await fetch("/statements/api/imports/" + state.current.id + "/confirm", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-CSRFToken": csrfToken },
      body: JSON.stringify({ transactions: rows }),
      credentials: "same-origin",
    });
    const d = await r.json();
    if (r.ok && d.ok) {
      alertMsg("Imported " + d.statement.imported_count + " transaction(s) (" + d.statement.skipped_count + " skipped).", "success");
      renderPreview(d.statement);
      refreshHistory();
    } else {
      alertMsg(d.error || "Import failed.", "danger");
    }
  });

  discardBtn.addEventListener("click", async function () {
    if (!state.current) return;
    const r = await fetch("/statements/api/imports/" + state.current.id + "/discard", {
      method: "POST",
      headers: { "X-CSRFToken": csrfToken },
      credentials: "same-origin",
    });
    const d = await r.json();
    if (r.ok && d.ok) {
      alertMsg("Statement preview discarded.", "info");
      renderPreview(d.statement);
      refreshHistory();
    }
  });

  renderHistory();
})();
