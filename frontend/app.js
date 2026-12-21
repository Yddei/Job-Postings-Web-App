import { createElement as h, useState } from "https://esm.sh/react@18.3.1";
import { createRoot } from "https://esm.sh/react-dom@18.3.1/client";

function icon(d) {
  return h("svg", { width: 21, height: 21, viewBox: "0 0 24 24", fill: "none",
    stroke: "currentColor", strokeWidth: 1.8, strokeLinecap: "round",
    strokeLinejoin: "round", "aria-hidden": true }, h("path", { d }));
}

function SearchBar({ initial }) {
  const [pending, setPending] = useState(false);
  function field(name, placeholder, path) {
    return h("label", { className: "transition-colors" }, icon(path),
      h("input", { name, placeholder, "aria-label": name === "role" ? "Job role" : "Location",
        defaultValue: initial.get(name), maxLength: 120, required: name === "role",
        pattern: name === "role" ? ".*\\S.*" : undefined }));
  }
  return h("form", { method: "get", action: "/results", className: "transition-colors duration-200",
      onSubmit: () => setPending(true) },
    field("role", "Job role", "M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0Zm-2 5 6 6"),
    field("location", "All locations", "M20 10c0 5-8 12-8 12S4 15 4 10a8 8 0 1 1 16 0ZM15 10a3 3 0 1 1-6 0 3 3 0 1 1 6 0Z"),
    h("button", { type: "submit", "aria-label": "Search jobs",
      className: "transition hover:brightness-110 active:scale-95 focus-visible:ring-2 ring-white ring-offset-2 ring-offset-zinc-900" },
      pending ? ">" : icon("M4 12h16m-7-7 7 7-7 7")));
}

const root = document.getElementById("root");
const initial = location.pathname === "/results" ? new URLSearchParams(location.search) : new FormData(root.querySelector("form"));
createRoot(root).render(h(SearchBar, { initial }));
