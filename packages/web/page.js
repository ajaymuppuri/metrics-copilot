// Everything is put in as text: no HTML from Claude or the data is ever read as HTML (ADR-0045).
"use strict";

const TAGS = ["p", "h3", "ul", "ol", "li", "strong", "code", "pre", "table", "tr", "th", "td"];
const form = document.getElementById("form");
const question = document.getElementById("question");
const askButton = document.getElementById("ask");
const stopButton = document.getElementById("stop");
const notice = document.getElementById("notice");
const answers = document.getElementById("answers");
const spoken = document.getElementById("spoken"); // for a screen reader

function add(parent, tag, text, name) {
  const made = document.createElement(tag);
  if (text !== undefined) made.textContent = text;
  if (name) made.className = name;
  parent.append(made);
  return made;
}

// The answer's text, as the server took it apart: strings and [tag, children].
function write(parent, nodes) {
  for (const node of nodes) {
    if (typeof node === "string") {
      parent.append(node);
    } else if (TAGS.includes(node[0])) {
      const place = node[0] === "table" ? add(parent, "div", undefined, "scroll") : parent;
      write(add(place, node[0]), node[1]);
    }
  }
}

function shown(value) {
  if (value === null || value === undefined) return "–";
  if (typeof value !== "number") return String(value);
  const size = Math.abs(value);
  // Six digits that count below 1, so that nothing small becomes 0. Above it only the noise of
  // floating point goes. A year is a number too: no separator below 10,000.
  return value.toLocaleString("en-US", {
    maximumSignificantDigits: size < 1 ? 6 : 15, useGrouping: size >= 10000,
  });
}

function table(parent, found) {
  if (found.title) add(parent, "h3", found.title);
  if (!found.rows.length) {
    add(parent, "p", "No rows.", "quiet");
    return;
  }
  const made = add(add(parent, "div", undefined, "scroll"), "table");
  const head = add(made, "tr");
  for (const name of found.columns) add(head, "th", name).scope = "col";
  for (const row of found.rows) {
    const line = add(made, "tr");
    for (const value of row) {
      add(line, "td", shown(value), typeof value === "number" ? "number" : "");
    }
  }
}

function label(parent, certified) {
  const name = certified ? "certified" : "uncertified";
  add(parent, "span", certified ? "Certified" : "Uncertified", `label ${name}`);
}

function step(parent, found, open) {
  if (found.error === undefined && !found.tables) {
    add(parent, "p", found.words, "quiet");
    return;
  }
  const box = add(parent, "details");
  box.open = open;
  add(box, "summary", found.words);
  if (found.error !== undefined) {
    if (found.certified !== undefined) label(add(box, "p"), found.certified);
    add(box, "p", found.error);
    return;
  }
  const line = add(box, "p", undefined, "quiet");
  label(line, found.certified);
  line.append(`${found.sources.join(", ")} · ${found.seconds.toFixed(1)} s`);
  for (const one of found.warnings) add(box, "p", one, "care");
  for (const one of found.tables) table(box, one);
  for (const one of found.notes) add(box, "p", one, "quiet");
  if (found.sql) {
    const sql = add(box, "details");
    add(sql, "summary", "SQL");
    add(sql, "pre", found.sql);
  } else {
    add(box, "p", found.no_sql, "quiet");
  }
}

function answer(card, found) {
  if (found.problem) add(card, "p", found.problem, "care").setAttribute("role", "alert");
  if (found.label !== "none") {
    const line = add(card, "p");
    label(line, found.label === "certified");
    add(line, "span", found.sources.join(", "), "quiet");
  }
  write(card, found.text);
  if (found.warnings.length) {
    const box = add(card, "div", undefined, "care");
    add(box, "p", "What the copilot told Claude to pass on:");
    const list = add(box, "ul");
    for (const one of found.warnings) add(list, "li", one);
  }
  if (found.steps.length) {
    add(card, "h3", "Steps");
    const last = found.steps.findLastIndex((one) => one.tables);
    found.steps.forEach((one, at) => step(card, one, at === last));
  }
  const cost = found.cost_usd === null
    ? "cost not known" : `$${found.cost_usd.toFixed(4)} at API prices, not what your plan is charged`;
  const back = found.sent_back ? ` · sent back by the check ${found.sent_back} time(s)` : "";
  add(card, "p", `${found.seconds.toFixed(1)} s · ${found.tokens.toLocaleString("en-US")} tokens · ${cost}${back}`, "quiet");
}

function post(path, body) {
  return fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Secret": location.hash.slice(1) },
    body: JSON.stringify(body),
  });
}

function say(text) {
  notice.textContent = text;
  notice.hidden = !text;
}

async function read(reply, card, progress) {
  const reader = reply.body.pipeThrough(new TextDecoderStream()).getReader();
  let rest = "";
  let ended = false;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    const lines = (rest + value).split("\n");
    rest = lines.pop();
    for (const message of lines.map((line) => JSON.parse(line))) {
      if (message.type === "step") {
        add(progress, "li", message.words);
        spoken.textContent = message.words;
      } else if (message.type === "stopped") {
        ended = true;
        spoken.textContent = "Stopped.";
        add(card, "p", `Stopped after ${message.seconds.toFixed(1)} s. What it used until then isn't known.`, "care");
      } else if (message.type === "answer") {
        ended = true;
        spoken.textContent = "The answer is ready.";
        progress.remove();
        answer(card, message);
      }
    }
  }
  if (!ended) throw new Error("ended early");
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const asked = question.value.trim();
  if (!asked || askButton.disabled) return;
  say("");
  askButton.disabled = true;
  stopButton.hidden = false;
  const began = Date.now();
  const card = document.createElement("article");
  add(card, "h2", asked);
  const state = add(card, "p", "Working…", "quiet");
  state.setAttribute("aria-hidden", "true");
  const progress = add(card, "ol", undefined, "quiet");
  const clock = setInterval(() => {
    state.textContent = `Working… ${Math.round((Date.now() - began) / 1000)} s`;
  }, 1000);
  try {
    const reply = await post("/ask", { question: asked });
    if (!reply.ok) {
      say((await reply.json()).message);
      return;
    }
    answers.prepend(card);
    question.value = "";
    await read(reply, card, progress);
  } catch {
    say("The page lost its server. Is `make web` still running? Its last address is the one to open.");
  } finally {
    clearInterval(clock);
    state.remove();
    askButton.disabled = false;
    if (document.activeElement === stopButton) question.focus();
    stopButton.hidden = true;
  }
});

question.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    form.requestSubmit();
  }
});

stopButton.addEventListener("click", () => post("/stop", {}).catch(() => {}));
