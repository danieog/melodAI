"use strict";

// All text from the server is inserted with textContent, never as HTML.

const STORAGE_KEY = "melodai.v1";
const STRATEGIES = [["balanced", "Balanced"], ["genre_first", "Genre first"], ["mood_first", "Mood first"]];
const MAX_SONGS = 10;
const SVG = "http://www.w3.org/2000/svg";

const defaults = () => ({
  settings: {
    genre: "Any", mood: "Any", energy: 5, acoustic: 5, useEnergy: true, useAcoustic: true,
    strategy: "balanced", vibe: "", liked: "",
  },
  count: 5,
  favorites: [],
  result: null,
  resultFor: "",
});

function load() {
  try {
    const saved = JSON.parse(localStorage.getItem(STORAGE_KEY));
    if (!saved) return defaults();
    const base = defaults();
    return { ...base, ...saved, settings: { ...base.settings, ...saved.settings } };
  } catch {
    return defaults();
  }
}

const state = load();
const view = { playing: false, open: -1, crate: false, busy: false, message: "", queries: { genre: "", mood: "" } };
let options = { genres: [], moods: [] };

function save() {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
  } catch {
    view.message = "This browser is not allowing data to be saved.";
  }
}

const $ = (id) => document.getElementById(id);

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(attrs)) {
    if (name === "text") node.textContent = value;
    else if (name.startsWith("on")) node.addEventListener(name.slice(2), value);
    else node.setAttribute(name, value);
  }
  node.append(...children);
  return node;
}

function svg(tag, attrs, ...children) {
  const node = document.createElementNS(SVG, tag);
  for (const [name, value] of Object.entries(attrs)) node.setAttribute(name, value);
  node.append(...children);
  return node;
}

// ── Dials ────────────────────────────────────────────────────────────────────

const dials = [["energy", "useEnergy", "ENERGY"], ["acoustic", "useAcoustic", "ACOUSTIC"]].map(
  ([key, flag, name]) => {
    const pointer = svg("g", { class: "pointer" },
      svg("rect", { x: 63, y: 32, width: 6, height: 24, rx: 3, fill: "#b4532a" }));
    const circle = (r, attrs) => svg("circle", { cx: 66, cy: 66, r, ...attrs });
    const face = svg("svg", { viewBox: "0 0 132 132", "aria-hidden": "true" },
      circle(60, { fill: "none", stroke: "#1c1b19", "stroke-width": 7, "stroke-dasharray": "2 24.9", pathLength: 360 }),
      circle(48, { fill: "#2a2a28" }),
      circle(44, { fill: "none", stroke: "#6a6a65", "stroke-width": 6, "stroke-dasharray": "2 4" }),
      circle(36, { fill: "#e3e3df" }),
      pointer);
    const set = (value) => {
      state.settings[key] = Math.max(1, Math.min(10, value));
      changed();
    };
    const range = el("input", { type: "range", min: 1, max: 10, "aria-label": name,
      oninput: (e) => set(Number(e.target.value)) });
    const output = el("output");
    const toggle = el("button", { type: "button", class: "toggle", onclick: () => {
      state.settings[flag] = !state.settings[flag];
      changed();
    } });
    $("dials").append(el("div", { class: "dial" },
      el("span", { class: "caps", text: name }),
      el("div", { class: "knob" }, face, range),
      el("div", { class: "stepper" },
        el("button", { type: "button", class: "round", "aria-label": `Lower ${name}`, text: "-", onclick: () => set(state.settings[key] - 1) }),
        output,
        el("button", { type: "button", class: "round", "aria-label": `Raise ${name}`, text: "+", onclick: () => set(state.settings[key] + 1) })),
      toggle));
    return () => {
      const value = state.settings[key];
      range.value = value;
      output.textContent = `${value} / 10`;
      pointer.style.transform = `rotate(${-135 + (value - 1) * 30}deg)`;
      toggle.textContent = state.settings[flag] ? "Matching: on" : "Matching: off";
      toggle.setAttribute("aria-pressed", state.settings[flag]);
    };
  });

// ── CD inserts ───────────────────────────────────────────────────────────────

const inserts = [["mood", "MOODS", "Mood", "Search moods", "moods"], ["genre", "GENRES", "Genre", "Search genres", "genres"]].map(
  ([key, spine, heading, placeholder, list]) => {
    const picked = el("strong");
    const grid = el("div", { class: "options" });
    const search = el("input", { type: "search", placeholder, "aria-label": placeholder,
      oninput: (e) => { view.queries[key] = e.target.value; draw(); } });
    $("inserts").append(el("section", { class: "insert" },
      el("div", { class: "spine" }, el("span", { text: spine })),
      el("div", { class: "insert-body" },
        el("div", { class: "insert-head" }, el("h2", { text: heading }), el("span", {}, "Picked: ", picked)),
        search, grid)));
    const draw = () => {
      picked.textContent = state.settings[key];
      const query = view.queries[key].toLowerCase();
      const found = ["Any", ...options[list]].filter((n) => n.toLowerCase().includes(query));
      const scroll = grid.scrollTop;
      grid.replaceChildren(...found.map((name) => el("button", {
        type: "button", text: name, "aria-pressed": name === state.settings[key],
        onclick: () => {
          state.settings[key] = name;
          changed();
          [...grid.children].find((b) => b.textContent === name)?.focus();
        },
      })));
      if (!found.length) grid.append(el("p", { class: "empty", text: "Nothing in the library by that name." }));
      grid.scrollTop = scroll;
    };
    return draw;
  });

// ── Requests ─────────────────────────────────────────────────────────────────

function requestBody() {
  const s = state.settings;
  return {
    profile: {
      genre: s.genre === "Any" ? null : s.genre,
      mood: s.mood === "Any" ? null : s.mood,
      energy: s.useEnergy ? s.energy / 10 : null,
      acousticness: s.useAcoustic ? s.acoustic / 10 : null,
      vibe: s.vibe,
      liked: s.liked.split(",").map((t) => t.trim()).filter(Boolean).slice(0, 20),
    },
    strategy: s.strategy,
    k: MAX_SONGS,
  };
}

async function dropNeedle() {
  if (view.playing) {
    view.playing = false;
    return render();
  }
  const body = JSON.stringify(requestBody());
  view.busy = true;
  view.message = "Looking through the records...";
  render();
  try {
    const response = await fetch("recommend", { method: "POST", headers: { "Content-Type": "application/json" }, body });
    if (!response.ok) throw new Error(`the server answered ${response.status}`);
    state.result = await response.json();
    state.resultFor = body;
    view.open = -1;
    view.playing = state.result.recommendations.length > 0;
    view.message = view.playing ? "" : "No songs found.";
    save();
  } catch (error) {
    view.message = `Could not get recommendations: ${error.message}.`;
  }
  view.busy = false;
  render();
}

// ── Rendering ────────────────────────────────────────────────────────────────

const percent = (value) => Math.round(value * 100);
const label = (confidence) => (confidence >= 0.7 ? "High" : confidence >= 0.45 ? "Medium" : "Low");
const shown = () => (state.result ? state.result.recommendations.slice(0, state.count) : []);
const isFavorite = (song) => state.favorites.some((f) => f.id === song.id);

function toggleFavorite(song) {
  const { id, title, artist } = song;
  state.favorites = isFavorite(song)
    ? state.favorites.filter((f) => f.id !== id)
    : [...state.favorites, { id, title, artist }];
  save();
  render();
}

function meter(name, value) {
  return el("div", { class: "meter" },
    el("span", { text: name }),
    el("progress", { max: 100, value: percent(value), "aria-label": name }),
    el("span", { text: `${percent(value)}%` }));
}

function whyItWorks(rec) {
  const { song, content_score: content, semantic_score: meaning, confidence } = rec;
  const article = /^[aeiou]/i.test(song.genre) ? "An" : "A";
  const summary = `${article} ${song.genre} song with a ${song.mood} mood. `
    + `Energy ${(song.energy * 10).toFixed(1)} and acoustic ${(song.acousticness * 10).toFixed(1)} out of 10.`;
  const meters = [];
  if (content !== null) meters.push(meter("Preference match", content));
  if (meaning !== null) meters.push(meter("Meaning match", meaning));
  meters.push(meter("Confidence", confidence));
  if (content !== null && meaning !== null) {
    meters.push(el("span", { text: "Score = 70% preference match + 30% meaning match" }));
  }
  const actions = el("div", { class: "why-actions" },
    el("button", { type: "button", class: "plain", text: isFavorite(song) ? "Remove from favorites" : "Add to favorites", onclick: () => toggleFavorite(song) }));
  if (song.youtube_url.startsWith("https://")) {
    actions.append(el("a", { href: song.youtube_url, target: "_blank", rel: "noopener noreferrer", text: "Search on YouTube" }));
  }
  return el("div", { class: "why" },
    el("span", { class: "caps", text: "WHY IT WORKS" }),
    el("p", { text: summary }),
    ...meters,
    el("ul", {}, ...rec.reasons.map((reason) => el("li", { text: reason }))),
    actions);
}

function renderTracks() {
  const recs = shown();
  if (!recs.length) {
    $("tracks").replaceChildren(el("p", { class: "empty", text: "No songs yet." }));
    return;
  }
  $("tracks").replaceChildren(...recs.map((rec, i) => {
    const open = view.open === i;
    const button = el("button", { type: "button", class: "track-button", "aria-expanded": open, onclick: () => {
      view.open = open ? -1 : i;
      view.playing = !open;
      render();
      $("tracks").children[i]?.firstChild.focus();
    } },
      el("span", { class: "track-no", text: `A${i + 1}` }),
      el("span", { class: "track-name" }, el("strong", { text: rec.song.title }), el("span", { text: rec.song.artist })),
      el("span", { class: "track-score" }, `${(rec.score * 10).toFixed(1)}/10`, el("br"), `${label(rec.confidence)} ${percent(rec.confidence)}%`));
    const track = el("div", { class: open ? "track open" : "track" }, button);
    if (open) track.append(whyItWorks(rec));
    return track;
  }));
}

function renderFavorites() {
  if (!state.favorites.length) {
    $("favorites").replaceChildren(el("p", { class: "empty", text: "No favorites yet. Open a song on Side A and add it." }));
    return;
  }
  $("favorites").replaceChildren(...state.favorites.map((song) => el("div", { class: "favorite" },
    el("span", {}, el("strong", { text: song.title }), el("br"), song.artist),
    el("button", { type: "button", text: "Remove", "aria-label": `Remove ${song.title} from favorites`, onclick: () => toggleFavorite(song) }))));
}

function renderNotes() {
  const result = state.result;
  if (!result) return;
  $("notes").textContent = result.explanation;
  $("notes-source").textContent = result.explanation_source === "llm"
    ? "AI-written from retrieved notes"
    : result.error ? "AI unavailable, showing scoring reasons" : "Scoring reasons";
  $("crate-toggle").hidden = !result.context_docs.length && !result.semantic_hits.length;
  $("crate-toggle").textContent = view.crate ? "Hide what was retrieved" : "Show what was retrieved";
  $("crate-toggle").setAttribute("aria-expanded", view.crate);
  $("crate").hidden = !view.crate || $("crate-toggle").hidden;
  $("docs").replaceChildren(...result.context_docs.map((doc) => el("p", { text: doc })));
  $("hits").replaceChildren(...result.semantic_hits.map((s) => el("li", { text: `${s.title}, ${s.artist}` })));
}

function statusText() {
  if (view.message) return view.message;
  if (!state.result) return "";
  if (state.resultFor !== JSON.stringify(requestBody())) return "Settings changed. Drop the needle again.";
  if (state.result.warning) return state.result.warning;
  const recs = shown();
  if (recs.length && recs.every((r) => label(r.confidence) === "Low")) {
    return "These are weak matches. Try adding or changing a setting.";
  }
  return "";
}

function render() {
  dials.forEach((draw) => draw());
  inserts.forEach((draw) => draw());
  $("strategies").replaceChildren(...STRATEGIES.map(([value, name]) => el("button", {
    type: "button", class: "toggle", text: name, "aria-pressed": state.settings.strategy === value,
    onclick: () => { state.settings.strategy = value; changed(); },
  })));
  $("count").textContent = state.count;
  renderTracks();
  renderFavorites();
  renderNotes();

  const playing = view.playing && shown().length > 0;
  const track = Math.max(0, view.open);
  $("record").classList.toggle("playing", playing);
  $("tonearm").style.transform = `rotate(${playing ? 24 + track * 2 : 0}deg)`;
  $("lamp").setAttribute("fill", playing ? "#ffb347" : "#3a2416");
  $("label-artist").textContent = (shown()[track]?.song.artist || "").slice(0, 24);
  // A changed setting means the next press should fetch, not just lift.
  if (view.playing && state.resultFor !== JSON.stringify(requestBody())) view.playing = false;
  $("needle").textContent = view.playing ? "LIFT THE NEEDLE" : "DROP THE NEEDLE";
  $("needle").disabled = view.busy;
  $("status").textContent = statusText();
}

function changed() {
  view.message = "";
  view.playing = false;
  save();
  render();
}

function setCount(count) {
  state.count = Math.max(1, Math.min(MAX_SONGS, count));
  if (view.open >= state.count) {
    view.open = -1;
    view.playing = false;
  }
  save();
  render();
}

async function start() {
  for (const key of ["vibe", "liked"]) {
    $(key).value = state.settings[key];
    $(key).addEventListener("input", (e) => { state.settings[key] = e.target.value; changed(); });
  }
  $("needle").addEventListener("click", dropNeedle);
  $("fewer").addEventListener("click", () => setCount(state.count - 1));
  $("more").addEventListener("click", () => setCount(state.count + 1));
  $("crate-toggle").addEventListener("click", () => { view.crate = !view.crate; render(); });

  try {
    const response = await fetch("options");
    if (!response.ok) throw new Error(`the server answered ${response.status}`);
    options = await response.json();
    $("library").textContent = `${options.songs.toLocaleString("en-US")} records in the library`
      + (options.llm ? "" : " · no AI key, notes come from scoring reasons");
    // Drop saved picks the current catalog no longer offers.
    if (!options.genres.includes(state.settings.genre)) state.settings.genre = "Any";
    if (!options.moods.includes(state.settings.mood)) state.settings.mood = "Any";
  } catch (error) {
    view.message = `Could not reach the server: ${error.message}.`;
  }
  render();
}

start();
