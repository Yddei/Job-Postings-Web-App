const form = document.getElementById("web-search-form");
const mode = document.getElementById("search-mode");
const booleanControls = document.getElementById("boolean-controls");
const jobControls = document.getElementById("root");
const webResults = document.getElementById("web-results");
const webStatus = document.getElementById("web-status");
const webMatches = document.getElementById("web-matches");
const button = form.querySelector("button");

function applyMode() {
  const booleanMode = mode.value === "boolean";
  jobControls.hidden = booleanMode;
  booleanControls.hidden = !booleanMode;
  webResults.hidden = !booleanMode;
  const jobResults = document.getElementById("matches");
  if (jobResults) jobResults.hidden = booleanMode;
  document.body.classList.toggle("boolean-mode", booleanMode);
}

mode.value = location.pathname === "/web-search" ? "boolean" : "jobs";
applyMode();
mode.addEventListener("change", applyMode);

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (mode.value !== "boolean" || button.disabled) return;
  button.disabled = true;
  webMatches.replaceChildren();
  webStatus.textContent = "Searching with LangSearch…";

  try {
    const response = await fetch("/api/web-search", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(Object.fromEntries(new FormData(form))),
    });
    const data = await response.json();
    if (!response.ok) {
      webStatus.textContent = typeof data.detail === "string" ? data.detail : "Check the search fields.";
      return;
    }
    const tokens = data.usage.input_tokens + data.usage.output_tokens;
    webStatus.textContent = `${data.results.length} of ${data.candidates} candidates matched · ${tokens.toLocaleString()} tokens`;
    for (const result of data.results) {
      const row = document.createElement("li");
      row.className = "row";
      const link = document.createElement("a");
      link.href = result.url;
      link.textContent = result.title || result.domain;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      const domain = document.createElement("span");
      domain.className = "place";
      domain.textContent = result.domain;
      const snippet = document.createElement("span");
      snippet.textContent = result.snippet;
      row.append(link, domain, snippet);
      webMatches.append(row);
    }
  } catch {
    webStatus.textContent = "Couldn’t load the results. Please retry your search.";
  } finally {
    button.disabled = false;
  }
});
