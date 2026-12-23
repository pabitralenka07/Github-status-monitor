(() => {
  "use strict";

  const API_ENDPOINT = "/api/status";

  const STATUS_ICONS = {
    operational: "\u2713",
    under_maintenance: "\u2699",
    degraded_performance: "\u25b2",
    partial_outage: "!",
    major_outage: "\u2715",
    unknown: "?",
  };

  const OVERALL_ICONS = {
    none: "\u2713",
    minor: "\u25b2",
    major: "!",
    critical: "\u2715",
    unknown: "?",
  };

  const refreshBtn = document.getElementById("refresh-btn");
  const liveAnnouncer = document.getElementById("live-announcer");
  const errorBanner = document.getElementById("error-banner");
  const errorDetail = document.getElementById("error-detail");
  const overallBanner = document.getElementById("overall-banner");
  const overallIcon = document.getElementById("overall-icon");
  const overallDescription = document.getElementById("overall-description");
  const issueSummary = document.getElementById("issue-summary");
  const staleBadge = document.getElementById("stale-badge");
  const lastUpdated = document.getElementById("last-updated");
  const incidentsSection = document.getElementById("incidents-section");
  const incidentsList = document.getElementById("incidents-list");
  const componentsList = document.getElementById("components-list");
  const componentsCount = document.getElementById("components-count");

  let isFetching = false;
  let hasLoadedOnce = false;

  function announce(message) {
    liveAnnouncer.textContent = "";
    // Defer assignment by a tick so repeated identical updates still announce politely.
    window.setTimeout(() => {
      liveAnnouncer.textContent = message;
    }, 10);
  }

  function setLoadingState(loading) {
    isFetching = loading;
    refreshBtn.disabled = loading;
    refreshBtn.textContent = loading ? "Fetching..." : "Get Status";
    refreshBtn.setAttribute("aria-busy", loading ? "true" : "false");
  }

  function clearError() {
    errorBanner.hidden = true;
    errorDetail.textContent = "";
    staleBadge.hidden = true;
    overallBanner.removeAttribute("data-stale");
  }

  function showError(message) {
    errorDetail.textContent = message;
    errorBanner.hidden = false;

    if (hasLoadedOnce) {
      staleBadge.hidden = false;
      overallBanner.dataset.stale = "true";
    } else {
      overallDescription.textContent = "Could not load GitHub status";
      issueSummary.textContent = "Try clicking Get Status again.";
    }
  }

  function formatTimestamp(isoString) {
    if (!isoString) {
      return "Unknown";
    }
    const parsed = new Date(isoString);
    if (Number.isNaN(parsed.getTime())) {
      return isoString;
    }
    return parsed.toLocaleString();
  }

  function buildIssueSummaryText(components) {
    const total = components.length;
    if (total === 0) {
      return "No components returned by upstream API";
    }
    const issueCount = components.filter((item) => item.severity > 0).length;
    if (issueCount === 0) {
      return `All ${total} components operational`;
    }
    const noun = issueCount === 1 ? "component has" : "components have";
    return `${issueCount} of ${total} ${noun} issues`;
  }

  function renderOverall(data) {
    const indicator =
      data.overall && typeof data.overall.indicator === "string"
        ? data.overall.indicator
        : "unknown";
    const description =
      data.overall && typeof data.overall.description === "string"
        ? data.overall.description
        : "Status unavailable";

    overallBanner.dataset.indicator = indicator;
    overallIcon.textContent = OVERALL_ICONS[indicator] || OVERALL_ICONS.unknown;
    overallDescription.textContent = description;

    const components = Array.isArray(data.components) ? data.components : [];
    const summaryText = buildIssueSummaryText(components);
    issueSummary.textContent = summaryText;

    const fetchedText = formatTimestamp(data.fetched_at);
    const cacheText = data.cached
      ? `cached (${Math.round(data.cache_age_seconds || 0)}s old)`
      : "live";
    lastUpdated.textContent = `Last updated: ${fetchedText} · Source: ${cacheText}`;

    return `${description}. ${summaryText}.`;
  }

  function createSafeExternalLink(url) {
    if (typeof url !== "string" || !url.trim()) {
      return null;
    }
    try {
      const parsed = new URL(url, window.location.origin);
      if (parsed.protocol !== "https:" && parsed.protocol !== "http:") {
        return null;
      }
      const link = document.createElement("a");
      link.className = "incident-link";
      link.href = parsed.href;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      link.textContent = "View incident details";
      return link;
    } catch {
      return null;
    }
  }

  function renderIncidents(incidents) {
    incidentsList.replaceChildren();
    if (!Array.isArray(incidents) || incidents.length === 0) {
      incidentsSection.hidden = true;
      return;
    }

    const fragment = document.createDocumentFragment();
    for (const incident of incidents) {
      const li = document.createElement("li");
      li.className = "incident-row";

      const title = document.createElement("div");
      title.className = "incident-title";
      title.textContent = incident.name || "Active incident";
      li.appendChild(title);

      const meta = document.createElement("p");
      meta.className = "incident-meta";
      meta.textContent = `Impact: ${incident.impact || "unknown"} · Status: ${incident.status || "unknown"}`;
      li.appendChild(meta);

      const link = createSafeExternalLink(incident.url);
      if (link) {
        li.appendChild(link);
      }

      fragment.appendChild(li);
    }

    incidentsList.appendChild(fragment);
    incidentsSection.hidden = false;
  }

  function renderComponents(components) {
    componentsList.replaceChildren();

    if (!Array.isArray(components) || components.length === 0) {
      componentsCount.hidden = true;
      componentsCount.textContent = "";
      const empty = document.createElement("li");
      empty.className = "empty-state";
      empty.textContent = "No service components were returned.";
      componentsList.appendChild(empty);
      return;
    }

    componentsCount.textContent = `${components.length} services`;
    componentsCount.hidden = false;

    const fragment = document.createDocumentFragment();
    for (const component of components) {
      const statusKey =
        typeof component.status === "string" && component.status in STATUS_ICONS
          ? component.status
          : "unknown";

      const li = document.createElement("li");
      li.className = "component-row";
      li.dataset.status = statusKey;

      const main = document.createElement("div");
      main.className = "component-main";

      const nameEl = document.createElement("span");
      nameEl.className = "component-name";
      nameEl.textContent = component.name || "Unnamed component";
      main.appendChild(nameEl);

      if (component.description) {
        const descEl = document.createElement("span");
        descEl.className = "component-desc";
        descEl.textContent = component.description;
        main.appendChild(descEl);
      }

      const badge = document.createElement("span");
      badge.className = "status-badge";

      const icon = document.createElement("span");
      icon.className = "status-icon";
      icon.setAttribute("aria-hidden", "true");
      icon.textContent = STATUS_ICONS[statusKey];

      const label = document.createElement("span");
      label.textContent = component.label || "Unknown";

      badge.appendChild(icon);
      badge.appendChild(label);

      li.appendChild(main);
      li.appendChild(badge);
      fragment.appendChild(li);
    }

    componentsList.appendChild(fragment);
  }

  async function fetchAndRenderStatus() {
    if (isFetching) {
      return;
    }

    setLoadingState(true);
    announce("Fetching latest GitHub status.");

    try {
      const response = await fetch(API_ENDPOINT, {
        headers: { Accept: "application/json" },
      });

      let payload = null;
      try {
        payload = await response.json();
      } catch {
        payload = null;
      }

      if (!response.ok) {
        const serverDetail =
          payload && typeof payload.detail === "string"
            ? payload.detail
            : `Server returned HTTP ${response.status}.`;
        throw new Error(serverDetail);
      }

      if (!payload || typeof payload !== "object") {
        throw new Error("Received an invalid response from the status API.");
      }

      clearError();
      const announcement = renderOverall(payload);
      renderIncidents(payload.incidents);
      renderComponents(payload.components);
      hasLoadedOnce = true;
      announce(announcement);
    } catch (error) {
      const message =
        error instanceof Error && error.message
          ? error.message
          : "Network request failed.";
      showError(message);
      announce(`Error refreshing GitHub status: ${message}`);
    } finally {
      setLoadingState(false);
    }
  }

  refreshBtn.addEventListener("click", () => {
    void fetchAndRenderStatus();
  });

  window.addEventListener("DOMContentLoaded", () => {
    void fetchAndRenderStatus();
  });
})();
