// Renders openapi.json as a short, readable reference. Text only (textContent), no external scripts.
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const base = (window.REDFLAGGED && window.REDFLAGGED.apiBase) || location.origin;

  function el(tag, text, cls) {
    const node = document.createElement(tag);
    if (text !== undefined && text !== null) node.textContent = text;
    if (cls) node.className = cls;
    return node;
  }

  $("quickstart").textContent = [
    `KEY=$(curl -s -X POST ${base}/v1/devices | python3 -c "import sys,json;print(json.load(sys.stdin)['api_key'])")`,
    `JOB=$(curl -s -X POST ${base}/v1/checks -H "X-Api-Key: $KEY" -H "Content-Type: application/json" \\`,
    `  -d '{"type":"text","text":"Share the OTP you got now"}' | python3 -c "import sys,json;print(json.load(sys.stdin)['job_id'])")`,
    `curl -s "${base}/v1/checks/$JOB?language=en" -H "X-Api-Key: $KEY"`,
  ].join("\n");

  fetch("openapi.json")
    .then((r) => r.json())
    .then((spec) => {
      $("intro").textContent = spec.info.summary;
      const root = $("endpoints");
      for (const tag of spec.tags.map((t) => t.name)) {
        const section = el("section", undefined, "panel");
        section.appendChild(el("h2", tag));
        for (const [path, ops] of Object.entries(spec.paths)) {
          for (const [method, op] of Object.entries(ops)) {
            if (!op.tags || !op.tags.includes(tag)) continue;
            const box = el("div", undefined, "endpoint");
            const title = el("p");
            title.append(el("code", method.toUpperCase(), "method"), el("code", path));
            box.append(title, el("p", op.summary));
            if (op.description) box.appendChild(el("p", op.description, "muted"));
            const open = Array.isArray(op.security) && op.security.length === 0;
            box.appendChild(el("p", open ? "No key needed." : "Needs X-Api-Key.", "muted"));
            const codes = Object.entries(op.responses || {})
              .map(([code, r]) => `${code}: ${r.description || (r.$ref || "").split("/").pop()}`)
              .join(" · ");
            box.appendChild(el("p", codes, "muted"));
            section.appendChild(box);
          }
        }
        root.appendChild(section);
      }
    })
    .catch(() => {
      $("intro").textContent = "The API description could not be loaded.";
    });
})();
