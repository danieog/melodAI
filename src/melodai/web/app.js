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
  if (view.busy) return;
  unlockAudio(); // browsers only allow sound that starts from a click or key press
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
    if (view.playing) scratch();
    save();
  } catch (error) {
    view.message = `Could not get recommendations: ${error.message}.`;
  }
  view.busy = false;
  render();
}

function liftNeedle() {
  view.playing = false;
  render();
}

const toggleNeedle = () => (view.playing ? liftNeedle() : dropNeedle());

// ── Record scratch ───────────────────────────────────────────────────────────

// Made with Web Audio, so there is no sound file: noise through a narrow filter
// that sweeps up and down like a record dragged back and forth.
let audio = null;

function unlockAudio() {
  const Context = window.AudioContext || window.webkitAudioContext;
  if (!Context) return;
  audio = audio || new Context();
  if (audio.state === "suspended") audio.resume();
}

function scratch() {
  if (!audio) return;
  const start = audio.currentTime;
  const length = 0.5;
  const buffer = audio.createBuffer(1, Math.ceil(audio.sampleRate * length), audio.sampleRate);
  const samples = buffer.getChannelData(0);
  for (let i = 0; i < samples.length; i += 1) samples[i] = Math.random() * 2 - 1;

  const noise = audio.createBufferSource();
  noise.buffer = buffer;
  const filter = audio.createBiquadFilter();
  filter.type = "bandpass";
  filter.Q.value = 6;
  const volume = audio.createGain();
  filter.frequency.setValueAtTime(500, start);
  volume.gain.setValueAtTime(0, start);
  // [seconds, filter pitch in Hz, volume]
  for (const [time, pitch, level] of [
    [0.04, 1400, 0.9], [0.12, 3200, 0.7], [0.17, 700, 0.05],
    [0.23, 2600, 0.8], [0.34, 600, 0.5], [length, 250, 0],
  ]) {
    filter.frequency.linearRampToValueAtTime(pitch, start + time);
    volume.gain.linearRampToValueAtTime(level, start + time);
  }
  noise.connect(filter).connect(volume).connect(audio.destination);
  noise.start(start);
}

// ── Song previews ────────────────────────────────────────────────────────────

// 30-second previews from Apple, played while the needle is on the record.
const player = new Audio();
const previews = new Map();
let wanted = null; // id of the song that should be heard
let previewTimer = 0;

function showPreview(text, link) {
  $("now-playing").hidden = !text;
  $("preview-text").textContent = text;
  $("preview-link").hidden = !link;
  if (link) $("preview-link").href = link;
}

function syncPreview(song) {
  const id = song ? song.id : null;
  if (id === wanted) return;
  wanted = id;
  clearTimeout(previewTimer);
  player.pause();
  showPreview("");
  // A short wait, so sweeping across songs does not request each one.
  if (song) previewTimer = setTimeout(() => playPreview(song), 250);
}

async function playPreview(song) {
  try {
    let found = previews.get(song.id);
    if (!found) {
      const response = await fetch(`preview/${song.id}`);
      if (!response.ok) throw new Error("unavailable");
      found = await response.json();
      previews.set(song.id, found);
    }
    if (wanted !== song.id) return; // the needle has moved on
    if (!found.url) return showPreview(`No preview found for ${song.title}.`);
    player.src = found.url;
    showPreview(`Playing a preview of ${song.title}, courtesy of iTunes.`, found.link);
    await player.play();
  } catch {
    if (wanted === song.id) showPreview(`Could not play ${song.title}.`);
  }
}

// ── Tonearm ──────────────────────────────────────────────────────────────────

// Degrees of swing from the resting position, about the pivot in the drawing.
const PIVOT = { x: 650, y: 108 };
const TIP = { x: 625, y: 445 };
const ON_RECORD = 18;
const MAX_SWING = 44;
const trackAngle = (index) => 24 + index * 2;
let drag = null;

function pointerAngle(event) {
  const turntable = $("tonearm").ownerSVGElement;
  const at = new DOMPoint(event.clientX, event.clientY)
    .matrixTransform(turntable.getScreenCTM().inverse());
  const degrees = (point) => Math.atan2(point.y - PIVOT.y, point.x - PIVOT.x) * 180 / Math.PI;
  return degrees(at) - degrees(TIP);
}

// The song under the needle at this angle, if the results are still current.
function songAt(angle) {
  const recs = shown();
  if (angle < ON_RECORD || !recs.length || state.resultFor !== JSON.stringify(requestBody())) return null;
  return recs[Math.max(0, Math.min(recs.length - 1, Math.round((angle - trackAngle(0)) / 2)))].song;
}

function releaseNeedle(angle) {
  if (angle < ON_RECORD) return liftNeedle();
  const recs = shown();
  const current = state.resultFor === JSON.stringify(requestBody());
  if (!current || !recs.length) return dropNeedle(); // nothing current to play yet
  // Where the needle lands chooses the song.
  const index = Math.max(0, Math.min(recs.length - 1, Math.round((angle - trackAngle(0)) / 2)));
  view.playing = true;
  view.open = index;
  view.message = "";
  scratch();
  render();
}

function setUpTonearm() {
  const arm = $("tonearm");
  arm.addEventListener("pointerdown", (event) => {
    if (view.busy || event.button !== 0) return;
    event.preventDefault();
    unlockAudio();
    arm.setPointerCapture(event.pointerId);
    const from = view.playing ? trackAngle(Math.max(0, view.open)) : 0;
    drag = { x: event.clientX, y: event.clientY, offset: from - pointerAngle(event), angle: from, moved: false };
  });
  arm.addEventListener("pointermove", (event) => {
    if (!drag) return;
    // A few pixels of wobble still counts as a click.
    drag.moved = drag.moved || Math.hypot(event.clientX - drag.x, event.clientY - drag.y) > 5;
    if (!drag.moved) return;
    drag.angle = Math.max(0, Math.min(MAX_SWING, pointerAngle(event) + drag.offset));
    arm.classList.add("dragging");
    arm.style.transform = `rotate(${drag.angle}deg)`;
    const song = songAt(drag.angle);
    syncPreview(song);
    $("record").classList.toggle("playing", Boolean(song));
  });
  const end = (event) => {
    if (!drag) return;
    const { moved, angle } = drag;
    drag = null;
    arm.classList.remove("dragging");
    if (event.type === "pointercancel") render();
    else if (moved) releaseNeedle(angle);
    else toggleNeedle();
  };
  arm.addEventListener("pointerup", end);
  arm.addEventListener("pointercancel", end);
  arm.addEventListener("keydown", (event) => {
    if (event.key !== "Enter" && event.key !== " ") return;
    event.preventDefault();
    if (!event.repeat) toggleNeedle();
  });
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
  if (!drag) $("tonearm").style.transform = `rotate(${playing ? trackAngle(track) : 0}deg)`;
  $("tonearm").setAttribute("aria-label", playing ? "Tonearm: lift the needle" : "Tonearm: drop the needle");
  $("lamp").setAttribute("fill", playing ? "#ffb347" : "#3a2416");
  $("label-artist").textContent = (shown()[track]?.song.artist || "").slice(0, 24);
  // A changed setting means the next press should fetch, not just lift.
  if (view.playing && state.resultFor !== JSON.stringify(requestBody())) view.playing = false;
  $("needle").textContent = view.playing ? "LIFT THE NEEDLE" : "DROP THE NEEDLE";
  $("needle").disabled = view.busy;
  $("status").textContent = statusText();
  if (!drag) syncPreview(view.playing ? shown()[track]?.song : null);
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
  $("needle").addEventListener("click", toggleNeedle);
  setUpTonearm();
  player.addEventListener("ended", liftNeedle);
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
