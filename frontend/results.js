function element(tag, cls, text) {
  const node = document.createElement(tag);
  node.className = cls;
  if (text) node.textContent = text;
  return node;
}

// Only copy text and basic formatting from employer HTML.
function description(html) {
  const template = document.createElement("template");
  template.innerHTML = html;
  const copy = element("div", "copy");
  function append(source, target) {
    for (const child of source.childNodes) {
      if (child.nodeType === Node.TEXT_NODE) target.append(child.data);
      else if (child.nodeType === Node.ELEMENT_NODE && !/^(SCRIPT|STYLE|IFRAME)$/.test(child.tagName)) {
        const tag = child.tagName.toLowerCase();
        const safe = /^(p|ul|ol|li|br|strong|b|em|div)$/.test(tag) ? tag : /^h[1-6]$/.test(tag) ? "h3" : "span";
        const next = document.createElement(safe);
        target.append(next);
        append(child, next);
      }
    }
  }
  append(template.content, copy);
  if (!copy.textContent.trim()) copy.textContent = "See the original posting for details.";
  return copy;
}

async function results() {
  document.body.classList.add("results");
  const query = new URLSearchParams(location.search);
  for (const input of document.querySelectorAll("#root input")) input.value = query.get(input.name) || "";
  document.title = (query.get("role") || "Results") + " — Job Post";
  const section = document.createElement("section");
  section.id = "matches";
  section.hidden = document.body.classList.contains("boolean-mode");
  const status = element("p", "", "Searching job boards…");
  status.id = "status";
  status.setAttribute("role", "status");
  section.append(status);
  document.body.append(section);
  try {
    const response = await fetch("/search" + location.search);
    const data = await response.json();
    if (!response.ok) {
      status.textContent = typeof data.detail === "string" ? data.detail : "Check the search fields.";
      return;
    }
    const {jobs, total, pages, page, page_size: pageSize} = data;
    status.textContent = total + (total === 1 ? " job" : " jobs");
    if (!data.synced) status.textContent = "No listings available yet.";
    if (data.refreshing) {
      status.textContent += " - Updating listings...";
      if (!total) {
        setTimeout(() => {
          section.remove();
          results();
        }, 3000);
        return;
      }
      const reload = element("a", "company", " Refresh results");
      reload.href = location.href;
      status.append(reload);
    }
    if (!jobs.length) return;
    const panes = element("div", "panes");
    const rows = element("div", "rows");
    const detail = document.createElement("article");
    detail.setAttribute("aria-live", "polite");
    panes.append(rows, detail);
    section.append(panes);
    let selected;

    const nav = element("nav", "pagination");
    nav.setAttribute("aria-label", "Job results pages");
    const prev = element("button", "", "Previous");
    const next = element("button", "", "Next");
    const count = element("span", "");
    count.setAttribute("aria-live", "polite");
    nav.append(prev, count, next);
    if (pages > 1) section.insertBefore(nav, panes);

    function goTo(target) {
      query.set("page", target);
      location.assign("/results?" + query);
    }

    const start = (page - 1) * pageSize;
    const end = Math.min(start + pageSize, total);
    count.textContent = `Page ${page} of ${pages} · Jobs ${start + 1}–${end}`;
    prev.disabled = page === 1;
    next.disabled = page === pages;
    prev.onclick = () => goTo(page - 1);
    next.onclick = () => goTo(page + 1);
    rows.replaceChildren();
    rows.scrollTop = 0;
    selected = null;
    for (const job of jobs) {
      const button = element("button", "row");
      const place = job.location || "Location unspecified";
      button.append(element("div","company",job.company), element("strong","",job.title), element("div","place",place));
      button.setAttribute("aria-pressed","false");
      button.onclick = async () => {
        selected?.setAttribute("aria-pressed","false");
        selected = button;
        selected.setAttribute("aria-pressed","true");
        detail.replaceChildren(element("div","company",job.company), element("h2","",job.title), element("div","place",place));
        detail.scrollTop = 0;
        if (job.provider === "smartrecruiters" && !job.description) {
          const loading = element("p", "copy", "Loading description...");
          detail.append(loading);
          try {
            const params = new URLSearchParams({token: job.board_token, job_id: job.id});
            const response = await fetch("/smartrecruiters/details?" + params);
            if (response.ok) Object.assign(job, await response.json());
          } catch {
            // The original posting is still available when the detail request fails.
          }
          if (!loading.isConnected) return;
          loading.remove();
        }
        if (/^https:\/\//i.test(job.url)) {
          const link = element("a","apply","View posting ↗");
          Object.assign(link, {href:job.url, target:"_blank", rel:"noopener noreferrer"});
          detail.append(link);
        }
        detail.append(description(job.description || ""));
        detail.scrollTop = 0;
      };
      rows.append(button);
    }
    rows.firstElementChild.click();
  } catch {
    status.textContent = "Couldn’t load the results. Please retry your search.";
  }
}
if (location.pathname === "/results") results();
