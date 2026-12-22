# PlantLab Clipper (Manifest V3)

Compliance-first browser extension for sending paper metadata and user-selected excerpts from your currently open, legitimately authenticated browser tab to your PlantLab workspace.

## Privacy & Copyright Guarantees

- Only reads DOM `<meta>` tags (`citation_title`, `citation_doi`, `citation_author`, `DC.identifier`, `citation_abstract`), page URL, and text you explicitly highlight on the active tab.
- Requests minimal permissions (`activeTab`, `storage`).
- Never reads or transmits browser cookies, session tokens, or university passwords.
- Never bypasses paywalls or fetches publisher pages from the backend.
- Optional local PDF uploads default to `retain_pdf=false` (in-memory parsing only).

## Installation (Chrome / Edge / Brave)

1. Open `chrome://extensions` (or `edge://extensions`).
2. Enable **Developer mode**.
3. Click **Load unpacked** and select this directory (`extensions/plantlab-clipper`).
4. Pin **PlantLab Clipper** to your toolbar.

## Configuration

1. Click the extension icon and select **连接设置**.
2. Set **PlantLab API 地址** (default `http://localhost:8000`).
3. If running PlantLab in `AUTH_MODE=multi`, paste your Bearer token and optional Workspace ID. Values are stored locally in `chrome.storage.local`.
4. Open any paper page in your browser, optionally highlight key method paragraphs, and click **发送到 PlantLab**.
