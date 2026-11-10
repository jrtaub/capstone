const form = document.getElementById("search-form");
const input = document.getElementById("bill-input");
const result = document.getElementById("result");
const recentList = document.getElementById("recent-list");

function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  Object.assign(node, props);
  for (const child of children) {
    if (child != null) node.append(child);
  }
  return node;
}

function section(title, ...content) {
  return [el("h3", { textContent: title }), ...content];
}

function list(items) {
  return el("ul", {}, ...items.map((text) => el("li", { textContent: text })));
}

function linkList(links) {
  const ul = el("ul", { className: "links" });
  for (const { label, url } of links) {
    const host = new URL(url).hostname.replace(/^www\./, "");
    ul.append(el("li", {},
      el("a", { href: url, textContent: label, target: "_blank", rel: "noopener" }),
      el("span", { className: "domain", textContent: host }),
    ));
  }
  return ul;
}

function renderAnswer({ answer, bills, links }) {
  const card = el("article", { className: "result-card" });
  card.append(el("p", { className: "answer", textContent: answer }));
  for (const b of bills) {
    card.append(el("div", { className: "bill-result" },
      el("h3", { textContent: `${b.label}: ${b.title}` }),
      el("p", { className: "bill-meta", textContent: b.congress_label }),
      el("p", { textContent: b.simple_explanation }),
      el("p", { className: "why", textContent: b.why_it_matches }),
      el("p", { className: "status" }, el("strong", { textContent: "Where it stands: " }), b.status),
      linkList(b.links),
      el("button", {
        type: "button", className: "secondary", textContent: "Full plain-English breakdown",
        onclick: () => run(`/api/explain?bill=${encodeURIComponent(b.bill)}&congress=${b.congress}`),
      }),
    ));
  }
  if (links.length) card.append(...section(bills.length ? "Get involved" : "Official sources", linkList(links)));
  return card;
}

function renderExplanation({ bill, explanation: ex, links }) {
  const card = el("article", { className: "result-card" });
  const sponsors = bill.sponsors.length ? `Sponsor: ${bill.sponsors.join(", ")}` : "";
  card.append(
    el("h2", { textContent: `${bill.label}: ${bill.title}` }),
    el("p", { className: "bill-meta", textContent: [`Introduced ${bill.introduced}`, sponsors].filter(Boolean).join(" · ") }),
    el("p", { className: "headline", textContent: ex.headline }),
    ...section("What it means", ...ex.plain_summary.split(/\n\s*\n/).map((p) => el("p", { textContent: p }))),
    ...section("Key points", list(ex.key_points)),
    ...section("Who it affects", list(ex.who_it_affects)),
    ...section("Where it stands", el("p", { textContent: ex.where_it_stands })),
  );

  if (ex.glossary.length) {
    const dl = el("dl", { className: "glossary" });
    for (const { term, meaning } of ex.glossary) {
      dl.append(el("dt", { textContent: term }), el("dd", { textContent: meaning }));
    }
    card.append(...section("Jargon, decoded", dl));
  }

  card.append(...section("Official sources", linkList(links)));

  if (ex.limitations) {
    card.append(el("p", { className: "notice", textContent: ex.limitations }));
  }
  return card;
}

async function run(url) {
  const button = form.querySelector("button[type=submit]");
  button.disabled = true;
  button.textContent = "Searching…";
  result.hidden = false;
  result.replaceChildren(el("p", { className: "muted", textContent: "Searching official government records and writing a plain-English answer. This can take up to a minute." }));
  result.scrollIntoView({ behavior: "smooth", block: "start" });
  try {
    const resp = await fetch(url);
    const data = await resp.json();
    if (!resp.ok) throw new Error(data.error || "Something went wrong.");
    result.replaceChildren(data.type === "bill" ? renderExplanation(data) : renderAnswer(data));
  } catch (err) {
    result.replaceChildren(el("p", { className: "error", textContent: err.message }));
  } finally {
    button.disabled = false;
    button.textContent = "Ask";
    result.scrollIntoView({ behavior: "smooth", block: "start" });
  }
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  ask(input.value.trim());
});

function ask(question) {
  run(`/api/ask?q=${encodeURIComponent(question)}`);
}

for (const chip of document.querySelectorAll("#examples .chip")) {
  chip.addEventListener("click", () => { input.value = chip.textContent; ask(chip.textContent); });
}

async function loadRecent() {
  try {
    const resp = await fetch("/api/recent");
    const data = await resp.json();
    if (!resp.ok) throw new Error(data.error);
    if (!data.bills.length) {
      recentList.replaceChildren(el("li", { className: "muted", textContent: "No recently updated education bills found." }));
      return;
    }
    recentList.replaceChildren(...data.bills.map((b) => el("li", {},
      el("button", { type: "button", onclick: () => run(`/api/explain?bill=${encodeURIComponent(b.id)}`) },
        el("strong", { textContent: b.label }),
        b.title,
        el("span", { className: "action", textContent: `${b.action_date}: ${b.latest_action}` }),
      ),
    )));
  } catch (err) {
    recentList.replaceChildren(el("li", { className: "muted", textContent: `Could not load recent bills. ${err.message || ""}` }));
  }
}

loadRecent();
