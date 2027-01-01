/* Phase 11 — Local Receipt Scanner & OCR client (CSP-safe DOM-only rendering) */
(function () {
  "use strict";

  const bootstrapEl = document.getElementById("receiptsBootstrap");
  if (!bootstrapEl) return;

  let bootstrap = {};
  try {
    bootstrap = JSON.parse(bootstrapEl.textContent || "{}");
  } catch (_e) {
    return;
  }

  const csrfMeta = document.querySelector('meta[name="csrf-token"]');
  const csrfToken = csrfMeta ? csrfMeta.getAttribute("content") || "" : "";

  const state = {
    selectedFile: null,
    currentScan: null,
    recentScans: Array.isArray(bootstrap.recentScans) ? bootstrap.recentScans : [],
    statusFilter: "",
    searchQuery: "",
    zoom: 100,
    cameraStream: null,
    currencySymbols: bootstrap.currencySymbols || { INR: "₹", USD: "$", EUR: "€", GBP: "£" },
  };

  // Elements
  const alertHost = document.getElementById("receiptAlertHost");
  const dropzone = document.getElementById("receiptDropzone");
  const fileInput = document.getElementById("receiptFileInput");
  const cameraInput = document.getElementById("receiptCameraInput");
  const browseBtn = document.getElementById("browseReceiptBtn");
  const captureBtn = document.getElementById("captureReceiptBtn");
  const fileChip = document.getElementById("selectedFileChip");
  const langSelect = document.getElementById("ocrLanguageSelect");
  const profileSelect = document.getElementById("ocrProfileSelect");
  const storeToggle = document.getElementById("storeImageToggle");
  const scanBtn = document.getElementById("scanSubmitBtn");
  const progressBar = document.getElementById("scanProgressBar");
  const progressText = document.getElementById("scanProgressText");

  const reviewWorkspace = document.getElementById("reviewWorkspace");
  const reviewStatusBadge = document.getElementById("reviewStatusBadge");
  const reviewConfidenceBadge = document.getElementById("reviewConfidenceBadge");
  const reviewWarningsBox = document.getElementById("reviewWarningsBox");
  const reviewConfirmedBanner = document.getElementById("reviewConfirmedBanner");
  const previewFileName = document.getElementById("previewFileName");
  const previewViewport = document.getElementById("previewViewport");
  const rescanBar = document.getElementById("rescanBar");
  const rescanLangSelect = document.getElementById("rescanLangSelect");
  const rescanProfileSelect = document.getElementById("rescanProfileSelect");
  const rescanBtn = document.getElementById("rescanBtn");
  const scanMetaGrid = document.getElementById("scanMetaGrid");
  const zoomInBtn = document.getElementById("zoomInBtn");
  const zoomOutBtn = document.getElementById("zoomOutBtn");
  const zoomResetBtn = document.getElementById("zoomResetBtn");

  const confirmForm = document.getElementById("confirmReceiptForm");
  const revTitle = document.getElementById("revTitle");
  const revAmount = document.getElementById("revAmount");
  const revCurrencySymbol = document.getElementById("revCurrencySymbol");
  const revCategory = document.getElementById("revCategory");
  const revDate = document.getElementById("revDate");
  const revPaymentMethod = document.getElementById("revPaymentMethod");
  const revDescription = document.getElementById("revDescription");
  const learnCategoryCheck = document.getElementById("learnCategoryCheck");
  const confirmSaveBtn = document.getElementById("confirmSaveBtn");
  const discardScanBtn = document.getElementById("discardScanBtn");
  const scanAnotherBtn = document.getElementById("scanAnotherBtn");
  const breakdownRow = document.getElementById("breakdownRow");
  const lineItemsCount = document.getElementById("lineItemsCount");
  const lineItemsContainer = document.getElementById("lineItemsContainer");
  const appendItemsBtn = document.getElementById("appendItemsBtn");
  const rawOcrTextPre = document.getElementById("rawOcrTextPre");

  const confMerchant = document.getElementById("confMerchant");
  const confTotal = document.getElementById("confTotal");
  const confCategory = document.getElementById("confCategory");
  const confDate = document.getElementById("confDate");

  const errTitle = document.getElementById("errTitle");
  const errAmount = document.getElementById("errAmount");
  const errCategory = document.getElementById("errCategory");
  const errDate = document.getElementById("errDate");

  const statusFilters = document.getElementById("scanStatusFilters");
  const searchInput = document.getElementById("scanSearchInput");
  const recentScansTbody = document.getElementById("recentScansTbody");

  const cameraModalEl = document.getElementById("cameraCaptureModal");
  const cameraVideo = document.getElementById("cameraVideo");
  const cameraCanvas = document.getElementById("cameraCanvas");
  const cameraErrorMsg = document.getElementById("cameraErrorMsg");
  const cameraSnapBtn = document.getElementById("cameraSnapBtn");
  const cameraFallbackFileBtn = document.getElementById("cameraFallbackFileBtn");
  let cameraModal = null;

  function el(tag, attrs, text) {
    const node = document.createElement(tag);
    if (attrs) {
      Object.keys(attrs).forEach(function (k) {
        if (k === "className") node.className = attrs[k];
        else if (attrs[k] !== null && attrs[k] !== undefined) node.setAttribute(k, String(attrs[k]));
      });
    }
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function clearEl(node) {
    while (node.firstChild) node.removeChild(node.firstChild);
  }

  function showAlert(message, type) {
    clearEl(alertHost);
    const box = el("div", {
      className: "alert alert-" + (type || "info") + " alert-dismissible fade show saas-alert",
      role: "alert",
    });
    box.appendChild(el("span", null, message));
    const btn = el("button", {
      type: "button",
      className: "btn-close",
      "data-bs-dismiss": "alert",
      "aria-label": "Close",
    });
    box.appendChild(btn);
    alertHost.appendChild(box);
  }

  function formatBytes(bytes) {
    if (!bytes) return "0 B";
    if (bytes < 1024) return bytes + " B";
    if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + " KB";
    return (bytes / (1024 * 1024)).toFixed(2) + " MB";
  }

  function confClass(score) {
    if (score >= 78) return "conf-high";
    if (score >= 50) return "conf-mid";
    return "conf-low";
  }

  function confLabel(score) {
    if (score >= 78) return "High";
    if (score >= 50) return "Medium";
    return "Low";
  }

  function populateSelectOptions() {
    clearEl(revCategory);
    (bootstrap.categories || []).forEach(function (cat) {
      revCategory.appendChild(el("option", { value: cat }, cat));
    });
    clearEl(revPaymentMethod);
    (bootstrap.paymentMethods || ["Cash", "UPI", "Credit Card", "Debit Card", "Other"]).forEach(function (m) {
      revPaymentMethod.appendChild(el("option", { value: m }, m));
    });
  }

  function setSelectedFile(file) {
    if (!file) return;
    const isPdf = (file.type === "application/pdf") || /\.pdf$/i.test(file.name || "");
    const maxMb = isPdf ? (bootstrap.maxPdfMb || 15) : (bootstrap.maxImageMb || bootstrap.maxUploadMb || 10);
    const maxBytes = maxMb * 1024 * 1024;
    if (file.size > maxBytes) {
      showAlert((isPdf ? "PDF receipt" : "Receipt image") + " exceeds the " + maxMb + " MB upload limit.", "danger");
      return;
    }
    state.selectedFile = file;
    clearEl(fileChip);
    fileChip.appendChild(el("i", { className: "bi bi-file-earmark-check text-success" }));
    fileChip.appendChild(el("span", { className: "text-truncate" }, file.name + " (" + formatBytes(file.size) + ")"));
    const rmBtn = el("button", {
      type: "button",
      className: "btn-close btn-close-sm ms-1",
      "aria-label": "Remove selected file",
      style: "font-size:0.65rem;",
    });
    rmBtn.addEventListener("click", function (ev) {
      ev.stopPropagation();
      state.selectedFile = null;
      fileInput.value = "";
      fileChip.classList.add("d-none");
      scanBtn.disabled = true;
    });
    fileChip.appendChild(rmBtn);
    fileChip.classList.remove("d-none");
    scanBtn.disabled = false;
  }

  function clearFieldErrors() {
    [errTitle, errAmount, errCategory, errDate].forEach(function (n) { n.textContent = ""; });
    [revTitle, revAmount, revCategory, revDate].forEach(function (n) { n.classList.remove("is-invalid"); });
  }

  function applyZoom() {
    const img = previewViewport.querySelector("img.receipt-preview-img");
    if (img) {
      img.style.width = state.zoom + "%";
      img.style.maxWidth = state.zoom === 100 ? "100%" : "none";
    }
  }

  function renderPreview(scan) {
    clearEl(previewViewport);
    state.zoom = 100;
    previewFileName.textContent = scan.original_filename || "receipt";
    if (!scan.has_file || !scan.file_url) {
      previewViewport.appendChild(
        el("p", { className: "text-muted small mb-0 p-4 text-center" }, "No image copy stored for this scan.")
      );
      rescanBar.classList.add("d-none");
      return;
    }
    if (scan.is_pdf) {
      const obj = el("object", {
        data: scan.file_url,
        type: "application/pdf",
        className: "receipt-preview-pdf",
      });
      const fallback = el("p", { className: "p-3 small text-muted text-center" }, "PDF preview unavailable in this browser. ");
      fallback.appendChild(el("a", { href: scan.file_url + "?download=1", target: "_blank", rel: "noopener" }, "Open PDF"));
      obj.appendChild(fallback);
      previewViewport.appendChild(obj);
    } else {
      previewViewport.appendChild(
        el("img", {
          src: scan.file_url,
          alt: "Uploaded receipt preview",
          className: "receipt-preview-img",
        })
      );
    }
    rescanLangSelect.value = scan.ocr_language || "eng";
    rescanProfileSelect.value = scan.preprocessing_profile || "auto";
    rescanBar.classList.toggle("d-none", scan.status === "confirmed");
  }

  function renderMetaGrid(scan) {
    clearEl(scanMetaGrid);
    const items = [
      ["Engine", scan.ocr_engine || "tesseract"],
      ["Language", scan.ocr_language || "eng"],
      ["Processing", (scan.processing_ms || 0) + " ms"],
      ["Pages", String(scan.page_count || 1)],
    ];
    items.forEach(function (pair) {
      const cell = el("div", { className: "receipt-meta-cell" });
      cell.appendChild(el("strong", null, pair[0]));
      cell.appendChild(el("span", null, pair[1]));
      scanMetaGrid.appendChild(cell);
    });
  }

  function renderLineItems(items) {
    lineItemsCount.textContent = String(items.length);
    clearEl(lineItemsContainer);
    appendItemsBtn.classList.toggle("d-none", items.length === 0);
    if (!items.length) {
      lineItemsContainer.appendChild(el("div", { className: "text-muted p-2" }, "No individual line items detected."));
      return;
    }
    const table = el("table", { className: "table table-sm mb-0" });
    const thead = el("thead");
    const hrow = el("tr");
    ["Item", "Qty", "Rate", "Amount"].forEach(function (h, idx) {
      hrow.appendChild(el("th", { className: idx > 0 ? "text-end" : "" }, h));
    });
    thead.appendChild(hrow);
    table.appendChild(thead);
    const tbody = el("tbody");
    items.forEach(function (item) {
      const tr = el("tr");
      tr.appendChild(el("td", null, item.description || ""));
      tr.appendChild(el("td", { className: "text-end" }, item.quantity || "—"));
      tr.appendChild(el("td", { className: "text-end" }, item.unit_price || "—"));
      tr.appendChild(el("td", { className: "text-end fw-semibold" }, item.amount || "—"));
      tbody.appendChild(tr);
    });
    table.appendChild(tbody);
    lineItemsContainer.appendChild(table);
  }

  function setFieldConf(node, score, suffix) {
    if (!score && score !== 0) {
      node.textContent = "";
      return;
    }
    node.textContent = confLabel(score) + " (" + score + "%)" + (suffix ? " · " + suffix : "");
  }

  function renderScanInWorkspace(scan) {
    state.currentScan = scan;
    clearFieldErrors();
    reviewWorkspace.classList.remove("d-none");

    const statusMap = {
      parsed: ["Needs Review", "text-bg-warning"],
      confirmed: ["Saved as Expense", "text-bg-success"],
      discarded: ["Discarded", "text-bg-secondary"],
      failed: ["Failed", "text-bg-danger"],
    };
    const st = statusMap[scan.status] || [scan.status, "text-bg-secondary"];
    reviewStatusBadge.textContent = st[0];
    reviewStatusBadge.className = "badge " + st[1];

    const score = Math.round(Number(scan.confidence_score || 0));
    reviewConfidenceBadge.textContent = "Confidence: " + score + "% (" + confLabel(score) + ")";
    reviewConfidenceBadge.className = "badge receipt-conf-badge " + confClass(score);

    // Warnings & duplicates
    clearEl(reviewWarningsBox);
    const warnings = Array.isArray(scan.warnings) ? scan.warnings : [];
    if (warnings.length) {
      const wAlert = el("div", { className: "alert alert-warning py-2 px-3 small mb-0" });
      wAlert.appendChild(el("strong", { className: "d-block mb-1" }, "Review Notes"));
      const ul = el("ul", { className: "mb-0 ps-3" });
      warnings.forEach(function (w) {
        ul.appendChild(el("li", null, w));
      });
      wAlert.appendChild(ul);
      reviewWarningsBox.appendChild(wAlert);
      reviewWarningsBox.classList.remove("d-none");
    } else {
      reviewWarningsBox.classList.add("d-none");
    }

    // Confirmed banner
    clearEl(reviewConfirmedBanner);
    if (scan.status === "confirmed" && scan.expense_id) {
      reviewConfirmedBanner.appendChild(el("i", { className: "bi bi-check-circle-fill me-2" }));
      reviewConfirmedBanner.appendChild(el("span", null, "Saved as Expense #" + scan.expense_id + ". "));
      reviewConfirmedBanner.appendChild(
        el("a", { href: "/edit/" + scan.expense_id, className: "alert-link" }, "View / edit expense")
      );
      reviewConfirmedBanner.classList.remove("d-none");
    } else {
      reviewConfirmedBanner.classList.add("d-none");
    }

    // Populate form fields
    const fc = scan.field_confidence || {};
    revTitle.value = scan.parsed_merchant || "";
    revAmount.value = scan.parsed_total || "";
    revCurrencySymbol.textContent = state.currencySymbols[scan.parsed_currency] || "₹";
    revCategory.value = scan.parsed_category || "Others";
    revDate.value = scan.parsed_date || new Date().toISOString().slice(0, 10);
    revPaymentMethod.value = scan.parsed_payment_method || "Cash";

    const descParts = [];
    if (scan.parsed_invoice_number) descParts.push("Invoice: " + scan.parsed_invoice_number);
    revDescription.value = descParts.join(" | ");

    setFieldConf(confMerchant, fc.merchant);
    setFieldConf(confTotal, fc.total);
    setFieldConf(
      confCategory,
      fc.category,
      scan.category_source === "user_preference" ? "learned" : ""
    );
    setFieldConf(confDate, fc.date);

    // Disable edits once confirmed
    const locked = scan.status === "confirmed";
    [revTitle, revAmount, revCategory, revDate, revPaymentMethod, revDescription, learnCategoryCheck].forEach(
      function (input) { input.disabled = locked; }
    );
    confirmSaveBtn.disabled = locked;
    discardScanBtn.disabled = locked || scan.status === "discarded";

    // Subtotal/tax/discount breakdown
    clearEl(breakdownRow);
    const pieces = [];
    if (scan.parsed_subtotal) pieces.push(["Subtotal", scan.parsed_subtotal]);
    if (scan.parsed_tax) pieces.push(["Tax / GST", scan.parsed_tax]);
    if (scan.parsed_discount) pieces.push(["Discount", "-" + scan.parsed_discount]);
    if (scan.parsed_total) pieces.push(["Total", scan.parsed_total]);
    if (pieces.length > 1) {
      const sym = state.currencySymbols[scan.parsed_currency] || "₹";
      pieces.forEach(function (pair) {
        const span = el("span");
        span.appendChild(el("span", { className: "text-muted me-1" }, pair[0] + ":"));
        span.appendChild(el("strong", null, sym + pair[1]));
        breakdownRow.appendChild(span);
      });
      breakdownRow.classList.remove("d-none");
    } else {
      breakdownRow.classList.add("d-none");
    }

    renderPreview(scan);
    renderMetaGrid(scan);
    renderLineItems(scan.line_items || []);
    rawOcrTextPre.textContent = scan.raw_text || "(No text extracted)";
    reviewWorkspace.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  function renderRecentScans() {
    clearEl(recentScansTbody);
    if (!state.recentScans.length) {
      const tr = el("tr");
      tr.appendChild(el("td", { colspan: "7", className: "text-center text-muted py-4" }, "No matching receipt scans found."));
      recentScansTbody.appendChild(tr);
      return;
    }

    state.recentScans.forEach(function (scan) {
      const tr = el("tr");
      const nameTd = el("td");
      nameTd.appendChild(el("div", { className: "fw-semibold" }, scan.parsed_merchant || scan.original_filename || "Receipt #" + scan.id));
      nameTd.appendChild(el("div", { className: "small text-muted text-truncate", style: "max-width:220px;" }, scan.original_filename || ""));
      tr.appendChild(nameTd);

      tr.appendChild(el("td", { className: "text-nowrap text-muted" }, scan.parsed_date || "—"));
      const catTd = el("td");
      catTd.appendChild(el("span", { className: "category-badge category-" + String(scan.parsed_category || "others").toLowerCase() }, scan.parsed_category || "Others"));
      tr.appendChild(catTd);

      const sym = state.currencySymbols[scan.parsed_currency] || "₹";
      tr.appendChild(el("td", { className: "text-end fw-semibold text-nowrap" }, scan.parsed_total ? sym + scan.parsed_total : "—"));

      const confTd = el("td");
      const score = Math.round(Number(scan.confidence_score || 0));
      confTd.appendChild(el("span", { className: "badge receipt-conf-badge " + confClass(score) }, score + "%"));
      tr.appendChild(confTd);

      const statusTd = el("td");
      const stClass = scan.status === "confirmed" ? "text-bg-success" : scan.status === "parsed" ? "text-bg-warning" : "text-bg-secondary";
      const stLabel = scan.status === "parsed" ? "Needs Review" : scan.status === "confirmed" ? "Confirmed" : scan.status;
      statusTd.appendChild(el("span", { className: "badge " + stClass }, stLabel));
      tr.appendChild(statusTd);

      const actTd = el("td", { className: "text-end text-nowrap" });
      const openBtn = el("button", { type: "button", className: "btn btn-sm btn-icon-action", title: "Open review", "aria-label": "Review scan" });
      openBtn.appendChild(el("i", { className: "bi bi-eye" }));
      openBtn.addEventListener("click", function () { loadScan(scan.id); });
      actTd.appendChild(openBtn);

      const delBtn = el("button", { type: "button", className: "btn btn-sm btn-icon-action btn-icon-danger", title: "Delete scan", "aria-label": "Delete scan" });
      delBtn.appendChild(el("i", { className: "bi bi-trash3" }));
      delBtn.addEventListener("click", function () { deleteScan(scan.id); });
      actTd.appendChild(delBtn);

      tr.appendChild(actTd);
      recentScansTbody.appendChild(tr);
    });
  }

  async function refreshRecentScans() {
    const params = new URLSearchParams();
    if (state.statusFilter) params.set("status", state.statusFilter);
    if (state.searchQuery) params.set("q", state.searchQuery);
    const resp = await fetch("/receipts/api/scans?" + params.toString(), { credentials: "same-origin" });
    if (!resp.ok) return;
    const data = await resp.json();
    if (data.ok) {
      state.recentScans = data.scans || [];
      renderRecentScans();
    }
  }

  async function loadScan(scanId) {
    try {
      const resp = await fetch("/receipts/api/scans/" + encodeURIComponent(scanId), { credentials: "same-origin" });
      const data = await resp.json();
      if (!resp.ok || !data.ok) {
        showAlert(data.error || "Could not load receipt scan.", "danger");
        return;
      }
      renderScanInWorkspace(data.scan);
    } catch (_e) {
      showAlert("Network error while loading receipt scan.", "danger");
    }
  }

  function submitScan() {
    if (!state.selectedFile) return;
    scanBtn.disabled = true;
    const fill = document.getElementById("scanUploadProgressFill");
    if (fill) {
      fill.style.width = "0%";
      fill.setAttribute("aria-valuenow", "0");
    }
    progressBar.classList.remove("d-none");
    progressText.textContent = "Uploading receipt securely (0%)...";

    const formData = new FormData();
    formData.append("receipt", state.selectedFile);
    formData.append("language", langSelect.value || "eng");
    formData.append("profile", profileSelect.value || "auto");
    formData.append("store_image", storeToggle && !storeToggle.disabled && storeToggle.checked ? "true" : "false");

    const xhr = new XMLHttpRequest();
    xhr.open("POST", "/receipts/api/scan", true);
    xhr.setRequestHeader("X-CSRFToken", csrfToken);
    xhr.withCredentials = true;

    xhr.upload.onprogress = function (ev) {
      if (ev.lengthComputable && ev.total > 0) {
        const pct = Math.min(100, Math.round((ev.loaded / ev.total) * 100));
        if (fill) {
          fill.style.width = pct + "%";
          fill.setAttribute("aria-valuenow", String(pct));
        }
        progressText.textContent = pct < 100
          ? "Uploading receipt securely (" + pct + "%)..."
          : "Preprocessing & running local OCR (no cloud upload)...";
      }
    };

    xhr.onload = function () {
      progressBar.classList.add("d-none");
      scanBtn.disabled = !state.selectedFile;
      let data = {};
      try { data = JSON.parse(xhr.responseText || "{}"); } catch (_e) {}
      if (xhr.status < 200 || xhr.status >= 300 || !data.ok) {
        showAlert(data.error || "Receipt scan failed.", "danger");
        return;
      }
      showAlert("Receipt scanned locally. Review the fields below and click Confirm & Save Expense.", "info");
      renderScanInWorkspace(data.scan);
      refreshRecentScans();
    };

    xhr.onerror = function () {
      progressBar.classList.add("d-none");
      scanBtn.disabled = !state.selectedFile;
      showAlert("Could not complete scan. Please check your connection and try again.", "danger");
    };

    xhr.send(formData);
  }

  async function handleRescan() {
    if (!state.currentScan) return;
    rescanBtn.disabled = true;
    progressBar.classList.remove("d-none");
    progressText.textContent = "Re-running local OCR with updated settings...";
    try {
      const resp = await fetch("/receipts/api/scans/" + state.currentScan.id + "/rescan", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": csrfToken,
        },
        body: JSON.stringify({
          language: rescanLangSelect.value,
          profile: rescanProfileSelect.value,
        }),
        credentials: "same-origin",
      });
      const data = await resp.json();
      if (!resp.ok || !data.ok) {
        showAlert(data.error || "Rescan failed.", "danger");
        return;
      }
      renderScanInWorkspace(data.scan);
      refreshRecentScans();
      showAlert("Re-scan complete.", "success");
    } catch (_e) {
      showAlert("Network error during re-scan.", "danger");
    } finally {
      progressBar.classList.add("d-none");
      rescanBtn.disabled = false;
    }
  }

  async function handleConfirm(ev) {
    ev.preventDefault();
    if (!state.currentScan) return;
    clearFieldErrors();
    confirmSaveBtn.disabled = true;
    const payload = {
      title: revTitle.value.trim(),
      amount: revAmount.value.trim(),
      category: revCategory.value,
      date: revDate.value,
      payment_method: revPaymentMethod.value,
      description: revDescription.value.trim(),
      learn_category: learnCategoryCheck.checked,
    };
    try {
      const resp = await fetch("/receipts/api/scans/" + state.currentScan.id + "/confirm", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": csrfToken,
        },
        body: JSON.stringify(payload),
        credentials: "same-origin",
      });
      const data = await resp.json();
      if (!resp.ok || !data.ok) {
        if (data.field_errors) {
          if (data.field_errors.title) { errTitle.textContent = data.field_errors.title; revTitle.classList.add("is-invalid"); }
          if (data.field_errors.amount) { errAmount.textContent = data.field_errors.amount; revAmount.classList.add("is-invalid"); }
          if (data.field_errors.category) { errCategory.textContent = data.field_errors.category; revCategory.classList.add("is-invalid"); }
          if (data.field_errors.date) { errDate.textContent = data.field_errors.date; revDate.classList.add("is-invalid"); }
        }
        showAlert(data.error || "Could not save expense.", "danger");
        confirmSaveBtn.disabled = false;
        return;
      }
      renderScanInWorkspace(data.scan);
      refreshRecentScans();
      showAlert("Expense saved from receipt successfully.", "success");
    } catch (_e) {
      showAlert("Network error while saving expense.", "danger");
      confirmSaveBtn.disabled = false;
    }
  }

  async function handleDiscard() {
    if (!state.currentScan) return;
    try {
      const resp = await fetch("/receipts/api/scans/" + state.currentScan.id + "/discard", {
        method: "POST",
        headers: { "X-CSRFToken": csrfToken },
        credentials: "same-origin",
      });
      const data = await resp.json();
      if (!resp.ok || !data.ok) {
        showAlert(data.error || "Could not discard scan.", "danger");
        return;
      }
      renderScanInWorkspace(data.scan);
      refreshRecentScans();
      showAlert("Receipt scan marked as discarded.", "info");
    } catch (_e) {
      showAlert("Network error while discarding scan.", "danger");
    }
  }

  async function deleteScan(scanId) {
    if (!window.confirm("Delete this receipt scan and its stored local file?")) return;
    try {
      const resp = await fetch("/receipts/api/scans/" + encodeURIComponent(scanId), {
        method: "DELETE",
        headers: { "X-CSRFToken": csrfToken },
        credentials: "same-origin",
      });
      const data = await resp.json();
      if (!resp.ok || !data.ok) {
        showAlert(data.error || "Could not delete scan.", "danger");
        return;
      }
      if (state.currentScan && state.currentScan.id === scanId) {
        state.currentScan = null;
        reviewWorkspace.classList.add("d-none");
      }
      refreshRecentScans();
      showAlert("Receipt scan deleted.", "info");
    } catch (_e) {
      showAlert("Network error while deleting scan.", "danger");
    }
  }

  function stopCamera() {
    if (state.cameraStream) {
      state.cameraStream.getTracks().forEach(function (track) { track.stop(); });
      state.cameraStream = null;
    }
    cameraVideo.srcObject = null;
  }

  async function openCameraModal() {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      cameraInput.click();
      return;
    }
    cameraErrorMsg.classList.add("d-none");
    cameraSnapBtn.disabled = false;
    if (!cameraModal && window.bootstrap) {
      cameraModal = new window.bootstrap.Modal(cameraModalEl);
    }
    if (cameraModal) cameraModal.show();
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: { ideal: "environment" } },
        audio: false,
      });
      state.cameraStream = stream;
      cameraVideo.srcObject = stream;
    } catch (_e) {
      cameraErrorMsg.textContent = "Camera permission was denied or unavailable. Use Device Camera / File instead.";
      cameraErrorMsg.classList.remove("d-none");
      cameraSnapBtn.disabled = true;
    }
  }

  function snapCameraPhoto() {
    if (!cameraVideo.videoWidth) return;
    cameraCanvas.width = cameraVideo.videoWidth;
    cameraCanvas.height = cameraVideo.videoHeight;
    const ctx = cameraCanvas.getContext("2d");
    ctx.drawImage(cameraVideo, 0, 0);
    cameraCanvas.toBlob(function (blob) {
      if (!blob) return;
      const file = new File([blob], "camera-receipt-" + Date.now() + ".jpg", { type: "image/jpeg" });
      setSelectedFile(file);
      stopCamera();
      if (cameraModal) cameraModal.hide();
    }, "image/jpeg", 0.92);
  }

  // Event bindings
  populateSelectOptions();
  renderRecentScans();
  if (bootstrap.initialScan) {
    renderScanInWorkspace(bootstrap.initialScan);
  }

  const dropzoneDisabled = dropzone.getAttribute("data-demo-disabled") === "true";
  browseBtn.addEventListener("click", function (ev) {
    ev.stopPropagation();
    if (dropzoneDisabled || browseBtn.disabled) return;
    fileInput.click();
  });
  captureBtn.addEventListener("click", function (ev) {
    ev.stopPropagation();
    if (dropzoneDisabled || captureBtn.disabled) return;
    openCameraModal();
  });
  dropzone.addEventListener("click", function (ev) {
    if (dropzoneDisabled) return;
    if (ev.target && ev.target.closest("button, a, input, select, label")) return;
    fileInput.click();
  });
  ["dragenter", "dragover"].forEach(function (evtName) {
    dropzone.addEventListener(evtName, function (ev) {
      ev.preventDefault();
      if (dropzoneDisabled) return;
      dropzone.classList.add("is-dragover");
    });
  });
  ["dragleave", "drop"].forEach(function (evtName) {
    dropzone.addEventListener(evtName, function (ev) {
      ev.preventDefault();
      dropzone.classList.remove("is-dragover");
    });
  });
  dropzone.addEventListener("drop", function (ev) {
    if (dropzoneDisabled) return;
    if (ev.dataTransfer && ev.dataTransfer.files && ev.dataTransfer.files[0]) {
      setSelectedFile(ev.dataTransfer.files[0]);
    }
  });

  fileInput.addEventListener("change", function () {
    if (fileInput.files && fileInput.files[0]) setSelectedFile(fileInput.files[0]);
  });
  cameraInput.addEventListener("change", function () {
    if (cameraInput.files && cameraInput.files[0]) setSelectedFile(cameraInput.files[0]);
  });

  scanBtn.addEventListener("click", submitScan);
  rescanBtn.addEventListener("click", handleRescan);
  confirmForm.addEventListener("submit", handleConfirm);
  discardScanBtn.addEventListener("click", handleDiscard);
  scanAnotherBtn.addEventListener("click", function () {
    state.selectedFile = null;
    fileInput.value = "";
    fileChip.classList.add("d-none");
    scanBtn.disabled = true;
    reviewWorkspace.scrollIntoView({ behavior: "smooth", block: "end" });
    document.getElementById("uploadSection").scrollIntoView({ behavior: "smooth", block: "start" });
  });

  zoomInBtn.addEventListener("click", function () { state.zoom = Math.min(250, state.zoom + 25); applyZoom(); });
  zoomOutBtn.addEventListener("click", function () { state.zoom = Math.max(50, state.zoom - 25); applyZoom(); });
  zoomResetBtn.addEventListener("click", function () { state.zoom = 100; applyZoom(); });

  appendItemsBtn.addEventListener("click", function () {
    if (!state.currentScan || !Array.isArray(state.currentScan.line_items)) return;
    const summary = state.currentScan.line_items
      .slice(0, 8)
      .map(function (item) { return item.description + (item.amount ? " (" + item.amount + ")" : ""); })
      .join(", ");
    const prefix = revDescription.value.trim();
    revDescription.value = (prefix ? prefix + " | " : "") + summary;
    revDescription.value = revDescription.value.slice(0, 300);
  });

  statusFilters.addEventListener("click", function (ev) {
    const btn = ev.target.closest("button[data-status]");
    if (!btn) return;
    statusFilters.querySelectorAll("button").forEach(function (b) { b.classList.remove("active"); });
    btn.classList.add("active");
    state.statusFilter = btn.getAttribute("data-status") || "";
    refreshRecentScans();
  });

  let searchTimer = null;
  searchInput.addEventListener("input", function () {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(function () {
      state.searchQuery = searchInput.value.trim();
      refreshRecentScans();
    }, 220);
  });

  if (cameraModalEl) {
    cameraModalEl.addEventListener("hidden.bs.modal", stopCamera);
  }
  cameraSnapBtn.addEventListener("click", snapCameraPhoto);
  cameraFallbackFileBtn.addEventListener("click", function () {
    stopCamera();
    if (cameraModal) cameraModal.hide();
    cameraInput.click();
  });
})();
