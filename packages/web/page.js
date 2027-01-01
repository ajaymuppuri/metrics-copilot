// Everything is put in as text: no HTML from Claude or the data is ever read as HTML (ADR-0045).
"use strict";

const LOST = "The page lost its server. Is `make web` still running? Its last address is the one to open.";
const NOT_REMEMBERED = "Claude doesn't remember this question when you ask on.";
const TAGS = ["p", "h3", "ul", "ol", "li", "strong", "code", "pre", "table", "tr", "th", "td"];
const form = document.getElementById("form");
const question = document.getElementById("question");
const askButton = document.getElementById("ask");
const stopButton = document.getElementById("stop");
const notice = document.getElementById("notice");
const answers = document.getElementById("answers");
const newButton = document.getElementById("new");
const threads = document.getElementById("threads");
const asking = document.getElementById("asking");
let current = null; // the open conversation's id, null for a new one
let last = sessionStorage.getItem("thread"); // the one to open again after a reload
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

function answer(card, found, last) {
  if (found.problem) add(card, "p", found.problem, "care").setAttribute("role", "alert");
  if (found.label !== "none") {
    const line = add(card, "p");
    label(line, found.label === "certified");
    add(line, "span", found.sources.join(", "), "quiet");
  }
  write(card, found.text);
  for (const one of found.earlier) add(card, "p", one, "care");
  if (found.warnings.length) {
    const box = add(card, "div", undefined, "care");
    add(box, "p", "What the copilot told Claude to pass on:");
    const list = add(box, "ul");
    for (const one of found.warnings) add(list, "li", one);
  }
  if (found.steps.length) {
    add(card, "h3", "Steps");
    const open = last ? found.steps.findLastIndex((one) => one.tables) : -1;
    found.steps.forEach((one, at) => step(card, one, at === open));
  }
  const cost = found.cost_usd === null
    ? "cost not known" : `$${found.cost_usd.toFixed(4)} at API prices, not what your plan is charged`;
  const back = found.sent_back ? ` · sent back by the check ${found.sent_back} time(s)` : "";
  add(card, "p", `${found.seconds.toFixed(1)} s · ${found.tokens.toLocaleString("en-US")} tokens · ${cost}${back}`, "quiet");
  if (!found.remembered) add(card, "p", NOT_REMEMBERED, "quiet");
}

function stopped(card, found) {
  add(card, "p", `Stopped after ${found.seconds.toFixed(1)} s. What it used until then isn't known.`, "care");
  add(card, "p", NOT_REMEMBERED, "quiet");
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
  let turns = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    const lines = (rest + value).split("\n");
    rest = lines.pop();
    for (const message of lines.map((line) => JSON.parse(line))) {
      if (message.type === "stopped" || message.type === "answer") {
        current = message.thread;
        turns = message.turns;
        say(message.notice);
      }
      if (message.type === "step") {
        add(progress, "li", message.words);
        spoken.textContent = message.words;
      } else if (message.type === "stopped") {
        ended = true;
        spoken.textContent = "Stopped.";
        stopped(card, message);
      } else if (message.type === "answer") {
        ended = true;
        spoken.textContent = "The answer is ready.";
        progress.remove();
        answer(card, message, true);
      }
    }
  }
  if (!ended) throw new Error("ended early");
  return turns;
}

// What the server gives for a request that answers at once. Null, with a notice, if it refuses.
async function get(path, body) {
  try {
    const reply = await post(path, body);
    const found = await reply.json();
    if (reply.ok) return found;
    say(found.message);
  } catch {
    say(LOST);
  }
  return null;
}

// Whether a question runs: then the open conversation stays open.
function busy() {
  return askButton.disabled;
}

function free() {
  if (busy()) say("A question is still running. Wait for it, or stop it first.");
  return !busy();
}

function show(id) {
  current = id;
  // For a reload of this tab only.
  if (id) sessionStorage.setItem("thread", id); else sessionStorage.removeItem("thread");
  asking.textContent = id ? "Ask a follow-up question" : "Ask about the metrics";
  question.placeholder = id ? "And by country?" : "What was net revenue in November 2026?";
  for (const one of threads.querySelectorAll(".open")) {
    if (one.dataset.thread === id) one.setAttribute("aria-current", "true");
    else one.removeAttribute("aria-current");
  }
}

function start() {
  last = null;
  say("");
  answers.replaceChildren();
  show(null);
  question.focus();
}

async function open(id, running = false) {
  const found = await get("/thread", { thread: id });
  if (!found || (busy() && !running)) return;
  answers.replaceChildren();
  found.turns.forEach((turn, at) => {
    const card = add(answers, "article");
    add(card, "h2", turn.question);
    add(card, "p", new Date(turn.time).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" }), "quiet");
    if (turn.shown.type === "stopped") stopped(card, turn.shown);
    else answer(card, turn.shown, at === found.turns.length - 1);
  });
  show(id);
  say(found.notice);
  answers.lastElementChild.scrollIntoView();
}

async function list() {
  const found = await get("/threads", {});
  if (!found) return false;
  threads.replaceChildren();
  for (const one of found.threads) {
    const line = add(threads, "li");
    const name = add(line, "button", one.title, "open");
    name.type = "button";
    name.title = one.title;
    name.dataset.thread = one.id;
    name.addEventListener("click", () => { if (free()) open(one.id); });
    const remove = add(line, "button", "Delete", "delete");
    remove.type = "button";
    remove.setAttribute("aria-label", `Delete: ${one.title}`);
    remove.addEventListener("click", async () => {
      if (!free()) return;
      if (!confirm(`Delete this conversation? It can't be undone.\n\n${one.title}`)) return;
      if (!(await get("/delete", { thread: one.id }))) return;
      if (current === one.id) start();
      await list();
      newButton.focus();
    });
  }
  show(current);
  return found.busy;
}

newButton.addEventListener("click", () => { if (free()) start(); });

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
    const reply = await post("/ask", { question: asked, thread: current });
    if (!reply.ok) {
      say((await reply.json()).message);
      return;
    }
    answers.append(card);
    card.scrollIntoView();
    question.value = "";
    const turns = await read(reply, card, progress);
    card.scrollIntoView();
    await list();
    // Another tab has asked in this conversation too. An answer that isn't saved is one more here.
    if (current && answers.children.length < turns) await open(current, true);
  } catch {
    say(LOST);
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

(async () => {
  // A reload stops the question that ran, which takes a moment to be saved.
  for (let tries = 0; await list() && tries < 6; tries += 1) {
    await new Promise((done) => setTimeout(done, 500));
  }
  if (current || busy()) return; // used in the meantime
  if ([...threads.querySelectorAll(".open")].some((one) => one.dataset.thread === last)) open(last);
})();
