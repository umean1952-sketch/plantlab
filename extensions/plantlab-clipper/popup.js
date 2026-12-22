/* PlantLab Clipper popup controller.
 * Stores only apiBaseUrl, optional bearerToken, and workspaceId in chrome.storage.local.
 * Never reads browser cookies or publisher credentials.
 */
(() => {
  const DEFAULT_API_BASE = "http://localhost:8000";
  const STORAGE_KEYS = ["apiBaseUrl", "bearerToken", "workspaceId"];

  const el = {
    toggleSettingsBtn: document.getElementById("toggle-settings-btn"),
    settingsSection: document.getElementById("settings-section"),
    apiBaseUrl: document.getElementById("api-base-url"),
    bearerToken: document.getElementById("bearer-token"),
    workspaceId: document.getElementById("workspace-id"),
    saveSettingsBtn: document.getElementById("save-settings-btn"),
    clipForm: document.getElementById("clip-form"),
    titleInput: document.getElementById("title-input"),
    doiInput: document.getElementById("doi-input"),
    authorsInput: document.getElementById("authors-input"),
    urlInput: document.getElementById("url-input"),
    abstractInput: document.getElementById("abstract-input"),
    pdfFileInput: document.getElementById("pdf-file-input"),
    retainPdfInput: document.getElementById("retain-pdf-input"),
    statusBox: document.getElementById("status-box"),
    refreshBtn: document.getElementById("refresh-btn"),
    submitBtn: document.getElementById("submit-btn"),
  };

  let capturedAbstract = "";
  let capturedSelectedText = "";

  function setStatus(message, kind) {
    if (!el.statusBox) return;
    el.statusBox.textContent = message;
    el.statusBox.className = `status-box ${kind || ""}`.trim();
    el.statusBox.classList.remove("hidden");
  }

  function clearStatus() {
    if (!el.statusBox) return;
    el.statusBox.textContent = "";
    el.statusBox.classList.add("hidden");
  }

  function normalizeBaseUrl(raw) {
    const trimmed = (raw || "").trim().replace(/\/+$/, "");
    if (!trimmed) return DEFAULT_API_BASE;
    if (!/^https?:\/\//i.test(trimmed)) {
      throw new Error("API 地址必须以 http:// 或 https:// 开头");
    }
    return trimmed;
  }

  function loadSettings() {
    return new Promise((resolve) => {
      chrome.storage.local.get(STORAGE_KEYS, (result) => {
        const apiBaseUrl = result.apiBaseUrl || DEFAULT_API_BASE;
        const bearerToken = result.bearerToken || "";
        const workspaceId = result.workspaceId || "";
        if (el.apiBaseUrl) el.apiBaseUrl.value = apiBaseUrl;
        if (el.bearerToken) el.bearerToken.value = bearerToken;
        if (el.workspaceId) el.workspaceId.value = workspaceId;
        resolve({ apiBaseUrl, bearerToken, workspaceId });
      });
    });
  }

  function saveSettings() {
    try {
      const apiBaseUrl = normalizeBaseUrl(el.apiBaseUrl ? el.apiBaseUrl.value : "");
      const bearerToken = el.bearerToken ? el.bearerToken.value.trim() : "";
      const workspaceId = el.workspaceId ? el.workspaceId.value.trim() : "";
      chrome.storage.local.set({ apiBaseUrl, bearerToken, workspaceId }, () => {
        setStatus("连接设置已保存在本地扩展存储。", "ok");
      });
    } catch (err) {
      setStatus(err instanceof Error ? err.message : "保存失败", "err");
    }
  }

  function populateFromTab() {
    clearStatus();
    chrome.tabs.query({ active: true, currentWindow: true }, (tabs) => {
      const activeTab = tabs && tabs[0];
      if (!activeTab || typeof activeTab.id !== "number") {
        setStatus("未找到当前活动标签页。", "err");
        return;
      }

      if (el.titleInput && !el.titleInput.value && activeTab.title) {
        el.titleInput.value = activeTab.title;
      }
      if (el.urlInput && activeTab.url && /^https?:\/\//i.test(activeTab.url)) {
        el.urlInput.value = activeTab.url;
      }

      chrome.tabs.sendMessage(
        activeTab.id,
        { type: "PLANTLAB_EXTRACT_PAGE" },
        (response) => {
          if (chrome.runtime.lastError || !response || !response.ok) {
            setStatus("当前页面无法自动读取 meta 标签，请手动补充字段后提交。", "err");
            return;
          }
          const data = response.data || {};
          if (el.titleInput && data.title) el.titleInput.value = data.title;
          if (el.doiInput && data.doi) el.doiInput.value = data.doi;
          if (el.authorsInput && Array.isArray(data.authors) && data.authors.length > 0) {
            el.authorsInput.value = data.authors.join(", ");
          }
          if (el.urlInput && data.url) el.urlInput.value = data.url;

          capturedAbstract = data.abstract || "";
          capturedSelectedText = data.selected_text || "";

          if (el.abstractInput) {
            if (capturedSelectedText && capturedAbstract) {
              el.abstractInput.value = `${capturedSelectedText}\n\n${capturedAbstract}`;
            } else {
              el.abstractInput.value = capturedSelectedText || capturedAbstract || "";
            }
          }
        }
      );
    });
  }

  function readFileAsBase64(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => {
        const result = typeof reader.result === "string" ? reader.result : "";
        const commaIdx = result.indexOf(",");
        resolve(commaIdx >= 0 ? result.slice(commaIdx + 1) : result);
      };
      reader.onerror = () => reject(new Error("读取本地 PDF 文件失败"));
      reader.readAsDataURL(file);
    });
  }

  async function handleSubmit(event) {
    event.preventDefault();
    clearStatus();

    const title = el.titleInput ? el.titleInput.value.trim() : "";
    if (!title) {
      setStatus("请填写论文标题。", "err");
      return;
    }

    if (el.submitBtn) {
      el.submitBtn.disabled = true;
      el.submitBtn.textContent = "发送中...";
    }

    try {
      const cfg = await loadSettings();
      const apiBaseUrl = normalizeBaseUrl(el.apiBaseUrl ? el.apiBaseUrl.value : cfg.apiBaseUrl);
      const bearerToken = el.bearerToken ? el.bearerToken.value.trim() : cfg.bearerToken;
      const workspaceId = el.workspaceId ? el.workspaceId.value.trim() : cfg.workspaceId;

      const authorsRaw = el.authorsInput ? el.authorsInput.value : "";
      const authors = authorsRaw
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);

      const textBoxValue = el.abstractInput ? el.abstractInput.value.trim() : "";
      let pdfBase64 = null;
      let pdfFilename = null;
      const pickedFile =
        el.pdfFileInput && el.pdfFileInput.files && el.pdfFileInput.files[0]
          ? el.pdfFileInput.files[0]
          : null;

      if (pickedFile) {
        pdfBase64 = await readFileAsBase64(pickedFile);
        pdfFilename = pickedFile.name;
      }

      const payload = {
        title,
        doi: el.doiInput && el.doiInput.value.trim() ? el.doiInput.value.trim() : null,
        url: el.urlInput && el.urlInput.value.trim() ? el.urlInput.value.trim() : null,
        authors,
        abstract: capturedAbstract || (capturedSelectedText ? null : textBoxValue || null),
        selected_text: capturedSelectedText || (capturedAbstract ? null : textBoxValue || null),
        pdf_base64: pdfBase64,
        pdf_filename: pdfFilename,
        retain_pdf: Boolean(el.retainPdfInput && el.retainPdfInput.checked),
      };

      const headers = { "Content-Type": "application/json" };
      if (bearerToken) headers["Authorization"] = `Bearer ${bearerToken}`;
      if (workspaceId) headers["X-Workspace-Id"] = workspaceId;

      const resp = await fetch(`${apiBaseUrl}/api/integrations/clip`, {
        method: "POST",
        headers,
        body: JSON.stringify(payload),
      });

      if (!resp.ok) {
        let detail = `HTTP ${resp.status}`;
        try {
          const errJson = await resp.json();
          if (errJson && errJson.detail) {
            detail =
              typeof errJson.detail === "string"
                ? errJson.detail
                : JSON.stringify(errJson.detail);
          }
        } catch {
          // ignore non-json body
        }
        throw new Error(detail);
      }

      const data = await resp.json();
      const actionLabel = data.action === "updated" ? "已更新精读卡" : "已创建精读卡";
      const geneCount =
        data.card && Array.isArray(data.card.detected_gene_ids)
          ? data.card.detected_gene_ids.length
          : 0;
      setStatus(`${actionLabel}：${data.card.title}（识别 ${geneCount} 个基因号）`, "ok");
    } catch (err) {
      setStatus(err instanceof Error ? err.message : "发送失败", "err");
    } finally {
      if (el.submitBtn) {
        el.submitBtn.disabled = false;
        el.submitBtn.textContent = "发送到 PlantLab";
      }
    }
  }

  if (el.toggleSettingsBtn && el.settingsSection) {
    el.toggleSettingsBtn.addEventListener("click", () => {
      const isHidden = el.settingsSection.classList.toggle("hidden");
      el.toggleSettingsBtn.setAttribute("aria-expanded", String(!isHidden));
    });
  }

  if (el.saveSettingsBtn) {
    el.saveSettingsBtn.addEventListener("click", saveSettings);
  }

  if (el.refreshBtn) {
    el.refreshBtn.addEventListener("click", populateFromTab);
  }

  if (el.clipForm) {
    el.clipForm.addEventListener("submit", handleSubmit);
  }

  loadSettings().then(populateFromTab);
})();
