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

function shown(value, grouped = 10000) {
  if (value === null || value === undefined) return "–";
  if (typeof value !== "number") return String(value);
  const size = Math.abs(value);
  // Six digits that count below 1, so that nothing small becomes 0. Above it only the noise of
  // floating point goes. A year is a number too: no separator below 10,000.
  return value.toLocaleString("en-US", {
    maximumSignificantDigits: size < 1 ? 6 : 15, useGrouping: size >= grouped,
  });
}

// The charts: the server says which, from the rows (packages/web/charts.py). The table below has
// every number, so a screen reader gets a chart's name only.
function chart(parent, found) {
  const box = add(parent, "div", undefined, "chart");
  if (found.title) add(box, "p", found.title, "title");
  if (found.kind === "lines") lines(box, found);
  else if (found.kind === "pies") pies(box, found);
  else bars(box, found);
  if (found.note) add(box, "p", found.note, "quiet");
  return box;
}

function key(parent, name, at, dashed) {
  const line = add(parent, "span", undefined, "key");
  if (dashed) {
    const sample = draw(line, "svg", { width: 28, height: 10, "aria-hidden": "true" });
    draw(sample, "path", { d: "M1 5L27 5", class: `line series${at}` });
  } else add(line, "span", undefined, `swatch series${at}`);
  add(line, "span", name);
  return line;
}

function bars(box, found) {
  const pair = found.series.length > 1;
  box.setAttribute("role", "img");
  box.setAttribute("aria-label", `Bars: ${found.title || found.groups[0].label}. The table has the numbers.`);
  // The last period stands out.
  const colours = [["1"], ["before", "1"], ["before", "middle", "1"]][found.series.length - 1];
  if (pair) {
    const legend = add(box, "p", undefined, "legend");
    found.series.forEach((name, at) => key(legend, name, colours[at]));
  }
  const size = found.high - found.low || 1;
  const grid = add(box, "div", undefined, "bars");
  for (const group of found.groups) {
    const name = add(grid, "div", group.label, "name");
    if (group.change !== undefined) {
      add(name, "span", `${group.change > 0 ? "+" : ""}${shown(group.change, 1000)}`, "quiet");
    }
    const all = add(grid, "div", undefined, "group");
    group.values.forEach((value, at) => {
      const line = add(all, "div", undefined, "bar");
      const room = add(line, "div", undefined, "room");
      if (value) {
        const bar = add(room, "div", undefined, `series${colours[at]}${value < 0 ? " below" : ""}`);
        bar.style.left = `${100 * (Math.min(value, 0) - found.low) / size}%`;
        bar.style.width = `${100 * Math.abs(value) / size}%`;
      }
      if (found.low < 0) add(room, "div", undefined, "zero").style.left = `${100 * -found.low / size}%`;
      add(line, "span", shown(value, 1000), "value");
    });
  }
}

// A pie for each period, with the same order and colours. The shares stand beside the slices, and
// each name with its number in the list, so that nothing hangs on a colour.
function pies(box, found) {
  const place = add(box, "div", undefined, "pies");
  for (const pie of found.pies) {
    const one = add(place, "figure");
    const head = add(one, "figcaption", pie.label ? `${pie.label}: ` : "");
    add(head, "strong", shown(pie.total, 1000));
    head.append(" in all");
    const svg = draw(one, "svg", {
      viewBox: "0 0 270 200", role: "img",
      "aria-label": `Pie: ${found.title}${pie.label ? `, ${pie.label}` : ""}. The list has the numbers.`,
    });
    const list = add(one, "ul");
    const share = (value) => (value === null ? "–" : `${(100 * value / pie.total).toFixed(1)}%`);
    const placed = [];
    const at = (part, far) => {
      const angle = 2 * Math.PI * part;
      return `${135 + far * Math.sin(angle)} ${100 - far * Math.cos(angle)}`;
    };
    let from = 0;
    found.names.forEach((name, n) => {
      const value = pie.values[n];
      const colour = `series${n < 7 ? n + 1 : "before"}`;
      const size = value / pie.total;
      const to = from + size;
      if (size > 0.9999) draw(svg, "circle", { cx: 135, cy: 100, r: 74, class: `slice ${colour}` });
      else if (value) {
        draw(svg, "path", { class: `slice ${colour}`,
          d: `M135 100L${at(from, 74)}A74 74 0 ${size > 0.5 ? 1 : 0} 1 ${at(to, 74)}Z` });
      }
      if (size >= 0.04) {
        const [x, y] = at(from + size / 2, 84).split(" ").map(Number);
        const anchor = Math.abs(x - 135) < 20 ? "middle" : x > 135 ? "start" : "end";
        const said = `${name.length < 4 ? `${name} ` : ""}${Math.round(100 * size)}%`;
        const low = y + 4 + (y - 100) / 12;
        const wide = 7.5 * said.length;
        const left = x - { start: 0, middle: wide / 2, end: wide }[anchor];
        // One that would stand on another is left to the list.
        if (!placed.some(([a, b, c]) => Math.abs(c - low) < 13 && left < b && a < left + wide)) {
          placed.push([left, left + wide, low]);
          draw(svg, "text", { x, y: low, "text-anchor": anchor }, said);
        }
      }
      from = to;
      const line = add(list, "li");
      add(line, "span", undefined, `swatch ${colour}`);
      add(line, "span", name, "name");
      add(line, "span", shown(value, 1000), "value");
      add(line, "span", share(value), "quiet");
    });
  }
}

function draw(parent, tag, given, text) {
  const made = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [name, value] of Object.entries(given)) made.setAttribute(name, value);
  if (text !== undefined) made.textContent = text;
  parent.append(made);
  return made;
}

// Round numbers from `low` to `high`, both ends included in what they span.
function scale(low, high) {
  const rough = (high - low) / 4;
  const power = 10 ** Math.floor(Math.log10(rough));
  const size = [1, 2, 5, 10].find((one) => one * power >= rough) * power;
  const ticks = [];
  for (let at = Math.floor(low / size); ; at += 1) {
    ticks.push(at * size);
    if (at * size >= high) return ticks;
  }
}

function lines(box, found) {
  const several = found.series.length > 1;
  const legend = add(box, "p", undefined, "legend");
  const when = add(legend, "span", undefined, "quiet");
  const values = found.series.map((one, at) => {
    const line = several ? key(legend, one.name, at + 1, true) : legend;
    return add(line, "strong");
  });
  const svg = draw(box, "svg", {
    role: "img", tabindex: 0, height: 200,
    "aria-label": `Line: ${found.title}. Left and right show each point. The table has the numbers.`,
  });
  const last = found.labels.length - 1;
  let chosen = last;
  let place = () => 0;
  let cross = null;

  function choose(at) {
    chosen = Math.max(0, Math.min(last, at));
    when.textContent = found.labels[chosen];
    found.series.forEach((one, n) => { values[n].textContent = shown(one.values[chosen], 1000); });
    if (!cross) return;
    cross.setAttribute("x1", place(chosen));
    cross.setAttribute("x2", place(chosen));
  }

  function redraw(width) {
    svg.replaceChildren();
    svg.setAttribute("width", width);
    const ticks = scale(found.low, found.high > found.low ? found.high : found.low + 1);
    const big = Math.max(...ticks.map(Math.abs)) >= 10000;
    const said = ticks.map((one) => one.toLocaleString("en-US", big
      ? { notation: "compact", maximumFractionDigits: 2 } : { maximumSignificantDigits: 6 }));
    const left = 12 + 7.5 * Math.max(...said.map((one) => one.length));
    const [top, bottom, right] = [10, 172, width - 14];
    place = (at) => left + (right - left) * at / last;
    const y = (value) => bottom - (bottom - top) * (value - ticks[0]) / (ticks.at(-1) - ticks[0]);
    ticks.forEach((one, at) => {
      draw(svg, "line", { x1: left, x2: right, y1: y(one), y2: y(one), class: one ? "grid" : "zero" });
      draw(svg, "text", { x: left - 6, y: y(one) + 4, "text-anchor": "end" }, said[at]);
    });
    const every = Math.ceil(found.ticks.length / Math.max(1, Math.floor((right - left) / 75)));
    found.ticks.forEach((name, at) => {
      if (at % every) return;
      const anchor = at === 0 ? "start" : at === last ? "end" : "middle";
      draw(svg, "text", { x: place(at), y: 192, "text-anchor": anchor }, name);
    });
    cross = draw(svg, "line", { y1: top, y2: bottom, class: "cross" });
    found.series.forEach((one, n) => {
      const known = (at) => one.values[at] !== null && one.values[at] !== undefined;
      let path = "";
      one.values.forEach((value, at) => {
        if (!known(at)) return;
        path += `${known(at - 1) ? "L" : "M"}${place(at)} ${y(value)}`;
      });
      draw(svg, "path", { d: path, class: `line series${n + 1}` });
      one.values.forEach((value, at) => {
        // One that has no neighbour to be joined to, and every point where there is room: between
        // several lines' points their dashes have to show.
        if (known(at) && ((right - left) / last > (several ? 40 : 10) || (!known(at - 1) && !known(at + 1)))) {
          draw(svg, "circle", { cx: place(at), cy: y(value), r: 4, class: `series${n + 1}` });
        }
      });
    });
    choose(chosen);
  }

  svg.addEventListener("pointermove", (event) => {
    const [first, end] = [place(0), place(last)];
    choose(Math.round((event.clientX - svg.getBoundingClientRect().left - first) / (end - first) * last));
  });
  svg.addEventListener("pointerleave", () => choose(last));
  svg.addEventListener("keydown", (event) => {
    const move = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
    if (!move) return;
    event.preventDefault();
    choose(chosen + move);
  });
  // A screen reader says the values that the keys choose, and not those of the pointer.
  svg.addEventListener("focus", () => legend.setAttribute("aria-live", "polite"));
  svg.addEventListener("blur", () => legend.removeAttribute("aria-live"));
  choose(last);
  // It has no width while its step is folded.
  let drawn = 0;
  new ResizeObserver(([{ contentRect: { width } }]) => {
    if (width && Math.round(width) !== drawn) redraw(drawn = Math.round(width));
  }).observe(box);
}

function table(parent, found) {
  if (found.title) add(parent, "h3", found.title);
  if (!found.rows.length) {
    add(parent, "p", "No rows.", "quiet");
    return;
  }
  let place = parent;
  if (found.charts.length) {
    // As wide in all of them, so that bars of one scale can be compared.
    const digits = Math.max(0, ...found.charts.flatMap((one) => (one.groups || [])
      .flatMap((group) => group.values.map((value) => shown(value, 1000).length))));
    for (const one of found.charts) chart(parent, one).style.setProperty("--digits", `${digits}ch`);
    place = add(parent, "details", undefined, "numbers");
    add(place, "summary", "Table");
  }
  const made = add(add(place, "div", undefined, "scroll"), "table");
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
  if (found.redrawn) redrawn(card, found.redrawn, "drawn by this page");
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

// Another chart of numbers that are there already.
function redrawn(card, found, by = "drawn again without asking Claude") {
  add(card, "p", `The numbers of “${found.question}”, ${by}.`, "quiet");
  for (const one of found.steps) step(card, one, true);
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
      if (["stopped", "answer", "redrawn"].includes(message.type)) {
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
      } else if (message.type === "redrawn") {
        ended = true;
        spoken.textContent = "The chart is ready.";
        progress.remove();
        redrawn(card, message);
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
    else if (turn.shown.type === "redrawn") redrawn(card, turn.shown);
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
