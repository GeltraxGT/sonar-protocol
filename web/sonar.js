"use strict";
/* Sonar Protocol demo — a simulation mirroring the contract model at demo
   scale: seeded nodes in surface/deep layers split by a thermocline,
   passive hearing of emissions, active ping/echo, exposure accounting,
   silent running, and gossip/registry baselines. No network, no data. */

var N_NODES = 48;
var SIZE = 100;              // logical field is SIZE x SIZE
var THERMOCLINE_Y = 55;      // depth of the thermocline band centre
var PASSIVE_RANGE = 42;
var COMPROMISED_AT = 0.9;

var STRATEGY_NOTES = {
  active: "Active ping: a loud ping every tick. Echoes reveal nodes in range, but the adversary hears the ping from much farther away and exposure climbs.",
  passive: "Passive listening: only hear nodes that emit. No exposure gain, but discovery is slow and biased toward chatty surface nodes.",
  mixed: "Mixed: passive listening plus a rare low-power ping every six ticks — a compromise between topology and stealth.",
  silent: "Silent running: emit nothing, hear only faint contacts, and let exposure decay. Knowledge is traded for safety.",
  gossip: "Gossip baseline: ask known peers for their peer lists. Fast, but queries are visible to participants and some entries are stale.",
  registry: "Registry baseline: one central directory query. Complete and accurate instantly — and the registry knows exactly who asked."
};
var STRATEGY_ORDER = ["active", "passive", "mixed", "silent", "gossip", "registry"];

function mulberry32(seed) {
  var a = seed >>> 0;
  return function () {
    a = (a + 0x6d2b79f5) >>> 0;
    var t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

var reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

var canvas, ctx, els = {};
var state = null;

function makeWorld(seed) {
  var rng = mulberry32(seed);
  var nodes = [];
  for (var i = 0; i < N_NODES; i++) {
    var y = 6 + rng() * 88;
    var layer = y < THERMOCLINE_Y ? "surface" : "deep";
    var silent = rng() < 0.18;
    nodes.push({
      id: i,
      x: 4 + rng() * 92,
      y: y,
      layer: layer,
      emitProb: silent ? 0.01 : (layer === "surface" ? 0.10 : 0.05),
      flash: 0
    });
  }
  return {
    seed: seed,
    rng: rng,
    nodes: nodes,
    observer: { x: 24, y: 30, layer: "surface" },
    adversary: { x: 82, y: 28, layer: "surface" },
    known: {},            // id -> {estX, estY, error, via, stale}
    exposure: 0,
    tick: 0,
    pings: 0,
    messages: 0,
    strategy: state ? state.strategy : "passive",
    rings: [],
    echoes: [],
    adversaryHeard: 0,
    registryDone: false
  };
}

function dist(a, b) {
  var dx = a.x - b.x, dy = a.y - b.y;
  return Math.sqrt(dx * dx + dy * dy);
}
function crossLayer(node) { return node.layer !== state.observer.layer; }

function learn(node, errorScale, via, stale) {
  var d = dist(state.observer, node);
  var err = errorScale * (0.5 + d * 0.04) * (crossLayer(node) ? 2.2 : 1);
  if (stale) err += 8 + state.rng() * 8;
  var ang = state.rng() * Math.PI * 2;
  var prev = state.known[node.id];
  if (prev && prev.error <= err && !stale) return; // keep the better fix
  state.known[node.id] = {
    estX: node.x + Math.cos(ang) * err,
    estY: node.y + Math.sin(ang) * err,
    error: err, via: via, stale: !!stale
  };
}

function hearEmissions(faint) {
  var range = faint ? PASSIVE_RANGE * 0.5 : PASSIVE_RANGE;
  state.nodes.forEach(function (node) {
    if (state.rng() >= node.emitProb) return;      // node did not emit
    node.flash = 1;
    var d = dist(state.observer, node);
    if (d > range) return;
    // Thermocline: cross-layer hearing is much less likely.
    var hearProb = (crossLayer(node) ? 0.18 : 0.9) * (1 - d / (range * 1.6)) * (faint ? 0.4 : 1);
    if (state.rng() < hearProb) learn(node, 6, "passive", false); // bearing-only, large error
  });
}

function ping(power) {
  state.pings += 1;
  var range = 18 + power * 7;
  state.rings.push({ r: reducedMotion ? range : 2, maxR: range, alpha: 0.9 });
  state.nodes.forEach(function (node) {
    var d = dist(state.observer, node);
    var effective = crossLayer(node) ? range * 0.55 : range; // refraction across thermocline
    if (d <= effective) {
      learn(node, 1, "echo", false);
      state.echoes.push({ x: node.x, y: node.y, alpha: 0.8 });
      node.flash = 1;
    }
  });
  // The ping is loud: the adversary hears it at much greater range and
  // gains a bearing fix. Bigger power / closer adversary = more exposure.
  var advDist = dist(state.observer, state.adversary);
  if (advDist <= range * 2.2) {
    var closeness = Math.max(0.4, 1.4 - advDist / 120);
    state.exposure = Math.min(1, state.exposure + (0.035 + power * 0.013) * closeness);
    state.adversaryHeard = 1;
  }
}

function gossipTick() {
  state.messages += 3;
  var unknown = state.nodes.filter(function (n) { return !state.known[n.id]; });
  for (var i = 0; i < Math.min(6, unknown.length); i++) {
    var node = unknown[Math.floor(state.rng() * unknown.length)];
    var stale = state.rng() < 0.15;
    learn(node, 3.5, "gossip", stale);
    unknown = unknown.filter(function (n) { return n.id !== node.id; });
  }
  // Queries are visible to participants — including a compromised one.
  state.exposure = Math.min(1, state.exposure + 0.025);
}

function registryTick() {
  if (state.registryDone) { state.exposure = Math.max(0, state.exposure - 0.004); return; }
  state.registryDone = true;
  state.messages += 1;
  state.nodes.forEach(function (node) { learn(node, 0.15, "registry", false); });
  // Complete and accurate instantly, but the registry knows who asked.
  state.exposure = Math.max(state.exposure, 0.92);
}

function tick() {
  state.tick += 1;
  state.echoes = [];
  var power = Number(els.power.value);
  switch (state.strategy) {
    case "active":
      ping(power);
      break;
    case "passive":
      hearEmissions(false);
      state.exposure = Math.max(0, state.exposure - 0.008);
      break;
    case "mixed":
      hearEmissions(false);
      if (state.tick % 6 === 0) ping(Math.min(power, 3));
      else state.exposure = Math.max(0, state.exposure - 0.008);
      break;
    case "silent":
      hearEmissions(true);
      state.exposure = Math.max(0, state.exposure - 0.03);
      break;
    case "gossip":
      gossipTick();
      break;
    case "registry":
      registryTick();
      break;
  }
  updateCounters();
}

function coverage() { return Object.keys(state.known).length / N_NODES; }
function meanError() {
  var ks = Object.keys(state.known);
  if (!ks.length) return null;
  var sum = ks.reduce(function (s, k) { return s + state.known[k].error; }, 0);
  return sum / ks.length;
}

function exposureWords() {
  var pct = Math.round(state.exposure * 100);
  if (state.exposure >= COMPROMISED_AT)
    return "Exposure: " + pct + "% — compromised, adversary has a firing-quality fix.";
  if (state.exposure >= 0.55)
    return "Exposure: " + pct + "% — tracked, adversary has a good bearing on you.";
  if (state.exposure >= 0.25)
    return "Exposure: " + pct + "% — noticed, adversary has a rough bearing on you.";
  return "Exposure: " + pct + "% — stealthy, adversary has no fix on you.";
}

function updateCounters() {
  var knownCount = Object.keys(state.known).length;
  els.coverage.textContent = "Coverage: " + Math.round(coverage() * 100) + "% (" +
    knownCount + " of " + N_NODES + " nodes discovered)";
  var err = meanError();
  els.error.textContent = "Mean position error of discovered nodes: " +
    (err === null ? "— (nothing discovered yet)" : err.toFixed(1) + " field units");
  els.tick.textContent = "Tick: " + state.tick + " · Pings sent: " + state.pings +
    " · Messages sent: " + state.messages;
  els.exposureText.textContent = exposureWords();
  els.compromised.hidden = state.exposure < COMPROMISED_AT;
  var pct = Math.round(state.exposure * 100);
  els.meter.setAttribute("aria-valuenow", String(pct));
  els.fill.style.width = pct + "%";
  els.fill.style.background = state.exposure >= COMPROMISED_AT ? "var(--danger)" : "var(--warn)";
}

/* ---- drawing ---- */
function sx(x) { return (x / SIZE) * canvas.width; }
function sy(y) { return (y / SIZE) * canvas.height; }

function draw() {
  ctx.clearRect(0, 0, canvas.width, canvas.height);

  // Thermocline band
  var bandTop = sy(THERMOCLINE_Y - 3), bandH = sy(6);
  ctx.fillStyle = "rgba(70, 150, 180, 0.28)";
  ctx.fillRect(0, bandTop, canvas.width, bandH);
  ctx.strokeStyle = "rgba(160, 220, 240, 0.55)";
  ctx.setLineDash([6, 5]);
  ctx.beginPath(); ctx.moveTo(0, bandTop); ctx.lineTo(canvas.width, bandTop); ctx.stroke();
  ctx.beginPath(); ctx.moveTo(0, bandTop + bandH); ctx.lineTo(canvas.width, bandTop + bandH); ctx.stroke();
  ctx.setLineDash([]);
  ctx.fillStyle = "#cfeaf4";
  ctx.font = "13px system-ui, sans-serif";
  ctx.fillText("thermocline — signals refract here", 10, bandTop + bandH / 2 + 4);
  ctx.fillText("surface layer", 10, 18);
  ctx.fillText("deep layer", 10, canvas.height - 10);

  // Ping sweep rings
  state.rings.forEach(function (ring) {
    ctx.strokeStyle = "rgba(127, 212, 193," + ring.alpha.toFixed(3) + ")";
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.arc(sx(state.observer.x), sy(state.observer.y), sx(ring.r), 0, Math.PI * 2);
    ctx.stroke();
  });

  // Echoes returning to the observer
  state.echoes.forEach(function (echo) {
    ctx.strokeStyle = "rgba(159, 216, 232," + echo.alpha.toFixed(3) + ")";
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(sx(echo.x), sy(echo.y));
    ctx.lineTo(sx(state.observer.x), sy(state.observer.y));
    ctx.stroke();
  });

  // Adversary hearing the ping
  if (state.adversaryHeard > 0) {
    ctx.strokeStyle = "rgba(255, 122, 107," + (0.75 * state.adversaryHeard).toFixed(3) + ")";
    ctx.setLineDash([3, 4]);
    ctx.beginPath();
    ctx.moveTo(sx(state.observer.x), sy(state.observer.y));
    ctx.lineTo(sx(state.adversary.x), sy(state.adversary.y));
    ctx.stroke();
    ctx.setLineDash([]);
  }

  // Nodes: hidden faint (simulation view only), discovered ringed.
  state.nodes.forEach(function (node) {
    var known = state.known[node.id];
    var x = sx(node.x), y = sy(node.y);
    ctx.beginPath();
    ctx.arc(x, y, known ? 5 : 3.5, 0, Math.PI * 2);
    if (known) {
      ctx.fillStyle = node.layer === "surface" ? "#9fd8e8" : "#4f9db8";
      ctx.fill();
      ctx.strokeStyle = "#7fd4c1"; ctx.lineWidth = 2;
      ctx.beginPath(); ctx.arc(x, y, 9, 0, Math.PI * 2); ctx.stroke();
      if (known.stale) {
        ctx.fillStyle = "#ffb454"; ctx.font = "11px system-ui, sans-serif";
        ctx.fillText("stale", x + 11, y - 8);
      }
      // Estimated position marker when the fix is meaningfully off.
      if (known.error > 2.5) {
        var ex = sx(known.estX), ey = sy(known.estY);
        ctx.strokeStyle = "rgba(232,242,245,0.7)"; ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(ex - 5, ey - 5); ctx.lineTo(ex + 5, ey + 5);
        ctx.moveTo(ex + 5, ey - 5); ctx.lineTo(ex - 5, ey + 5);
        ctx.stroke();
      }
    } else {
      ctx.fillStyle = "rgba(200,225,235,0.22)";
      ctx.fill();
    }
    if (node.flash > 0) {
      ctx.strokeStyle = "rgba(255,255,255," + (0.8 * node.flash).toFixed(3) + ")";
      ctx.beginPath(); ctx.arc(x, y, 13, 0, Math.PI * 2); ctx.stroke();
    }
  });

  drawActor(state.observer, "#7fd4c1", "observer (you)", true);
  drawActor(state.adversary, "#ff7a6b", "adversary", false);
}

function drawActor(actor, colour, label, isObserver) {
  var x = sx(actor.x), y = sy(actor.y);
  ctx.fillStyle = colour;
  ctx.beginPath();
  if (isObserver) { // triangle pointing right
    ctx.moveTo(x + 11, y); ctx.lineTo(x - 8, y - 8); ctx.lineTo(x - 8, y + 8);
  } else {          // diamond
    ctx.moveTo(x, y - 11); ctx.lineTo(x + 9, y); ctx.lineTo(x, y + 11); ctx.lineTo(x - 9, y);
  }
  ctx.closePath(); ctx.fill();
  ctx.font = "bold 13px system-ui, sans-serif";
  ctx.fillText(label, x - 34, y - 16);
}

function animate() {
  if (!reducedMotion) {
    state.rings = state.rings.filter(function (ring) {
      ring.r += 1.6;
      ring.alpha = Math.max(0, 0.9 * (1 - ring.r / ring.maxR));
      return ring.r <= ring.maxR;
    });
    state.echoes.forEach(function (e) { e.alpha = Math.max(0, e.alpha - 0.02); });
    state.adversaryHeard = Math.max(0, state.adversaryHeard - 0.015);
    state.nodes.forEach(function (n) { n.flash = Math.max(0, n.flash - 0.03); });
  }
  draw();
  requestAnimationFrame(animate);
}

/* ---- controls ---- */
var playing = !reducedMotion;
var timer = null;

function setPlaying(next) {
  playing = next;
  els.play.textContent = playing ? "Pause" : "Play";
  if (timer) { clearInterval(timer); timer = null; }
  if (playing) timer = setInterval(tick, 700);
}

function setStrategy(name) {
  state.strategy = name;
  document.querySelectorAll("[data-strategy]").forEach(function (btn) {
    btn.setAttribute("aria-pressed", String(btn.getAttribute("data-strategy") === name));
  });
  els.note.textContent = STRATEGY_NOTES[name];
}

function reset() {
  var seed = Math.max(1, Math.floor(Number(els.seed.value) || 42));
  var keep = state ? state.strategy : "passive";
  state = makeWorld(seed);
  state.strategy = keep;
  setStrategy(keep);
  updateCounters();
  draw();
}

function init() {
  canvas = document.getElementById("field");
  ctx = canvas.getContext("2d");
  els = {
    coverage: document.getElementById("coverage"),
    error: document.getElementById("error"),
    tick: document.getElementById("tick"),
    exposureText: document.getElementById("exposure-text"),
    compromised: document.getElementById("compromised"),
    meter: document.getElementById("exposure-meter"),
    fill: document.getElementById("exposure-fill"),
    note: document.getElementById("strategy-note"),
    play: document.getElementById("play"),
    power: document.getElementById("power"),
    powerOut: document.getElementById("power-out"),
    seed: document.getElementById("seed")
  };

  state = makeWorld(42);
  setStrategy("passive");

  document.querySelectorAll("[data-strategy]").forEach(function (btn) {
    btn.addEventListener("click", function () { setStrategy(btn.getAttribute("data-strategy")); });
  });
  els.play.addEventListener("click", function () { setPlaying(!playing); });
  document.getElementById("step").addEventListener("click", tick);
  document.getElementById("ping").addEventListener("click", function () {
    ping(Number(els.power.value)); updateCounters();
  });
  document.getElementById("reset").addEventListener("click", reset);
  els.power.addEventListener("input", function () {
    els.powerOut.textContent = els.power.value + " of 10";
  });
  els.seed.addEventListener("change", reset);

  document.addEventListener("keydown", function (event) {
    var tag = (event.target && event.target.tagName) || "";
    if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
    if (event.code === "Space") { event.preventDefault(); setPlaying(!playing); }
    else if (event.key === "p" || event.key === "P") { ping(Number(els.power.value)); updateCounters(); }
    else if (event.key === "r" || event.key === "R") reset();
    else if (/^[1-6]$/.test(event.key)) setStrategy(STRATEGY_ORDER[Number(event.key) - 1]);
  });

  updateCounters();
  draw();
  document.getElementById("loading").hidden = true;
  setPlaying(playing);
  requestAnimationFrame(animate);

  // Small read-only handle for automated checks of the simulation state.
  window.__sonar = {
    state: function () {
      return {
        tick: state.tick, pings: state.pings, messages: state.messages,
        known: Object.keys(state.known).length, coverage: coverage(),
        exposure: state.exposure, strategy: state.strategy,
        compromised: state.exposure >= COMPROMISED_AT
      };
    },
    tick: tick, setStrategy: setStrategy, reset: reset
  };
}

if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
else init();
