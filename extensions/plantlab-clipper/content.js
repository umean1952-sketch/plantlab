/* PlantLab Clipper content script.
 * Strictly read-only DOM extraction triggered explicitly by the popup on the active tab.
 * Never reads cookies, passwords, localStorage credentials, or bypasses publisher paywalls.
 */
(() => {
  const DOI_REGEX = /\b(10\.\d{4,9}\/[-._;()/:A-Z0-9]+)\b/i;

  function queryMetaValues(selectors) {
    const values = [];
    for (const selector of selectors) {
      const nodes = document.querySelectorAll(selector);
      for (const node of nodes) {
        const content = (node.getAttribute("content") || "").trim();
        if (content && !values.includes(content)) {
          values.push(content);
        }
      }
    }
    return values;
  }

  function firstMeta(selectors) {
    const vals = queryMetaValues(selectors);
    return vals.length > 0 ? vals[0] : "";
  }

  function extractDoi() {
    const candidates = queryMetaValues([
      'meta[name="citation_doi" i]',
      'meta[name="prism.doi" i]',
      'meta[name="dc.identifier" i]',
      'meta[name="dcterms.identifier" i]',
      'meta[property="citation_doi" i]',
    ]);
    for (const raw of candidates) {
      const cleaned = raw
        .replace(/^https?:\/\/(dx\.)?doi\.org\//i, "")
        .replace(/^doi:\s*/i, "")
        .trim();
      const match = cleaned.match(DOI_REGEX);
      if (match) {
        return match[1];
      }
    }
    const urlMatch = window.location.href.match(DOI_REGEX);
    return urlMatch ? urlMatch[1] : "";
  }

  function extractPageMetadata() {
    const title =
      firstMeta([
        'meta[name="citation_title" i]',
        'meta[name="dc.title" i]',
        'meta[name="dcterms.title" i]',
        'meta[property="og:title" i]',
      ]) || document.title.trim();

    const authors = queryMetaValues([
      'meta[name="citation_author" i]',
      'meta[name="dc.creator" i]',
      'meta[name="dcterms.creator" i]',
    ]);

    const abstractText = firstMeta([
      'meta[name="citation_abstract" i]',
      'meta[name="dc.description" i]',
      'meta[name="dcterms.abstract" i]',
      'meta[name="description" i]',
      'meta[property="og:description" i]',
    ]);

    const selection = window.getSelection ? window.getSelection().toString().trim() : "";

    return {
      title,
      doi: extractDoi(),
      authors,
      abstract: abstractText,
      selected_text: selection,
      url: window.location.href,
    };
  }

  chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
    if (message && message.type === "PLANTLAB_EXTRACT_PAGE") {
      try {
        sendResponse({ ok: true, data: extractPageMetadata() });
      } catch (err) {
        sendResponse({
          ok: false,
          error: err instanceof Error ? err.message : "Failed to inspect page metadata",
        });
      }
      return true;
    }
    return false;
  });
})();
