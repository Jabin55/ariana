"use strict";
/* 월급쟁이 탈출 — 화면. 서버가 보내 주는 상태를 그대로 그리고, 버튼을 누르면 행동을 서버로 보낸다. */

const $app = document.getElementById("app");
const SESSION_KEY = "salary-escape-session";
const ROOM_ENTRY_KEY = "salary-escape-room-entry";
const modeTitle = (mode) => mode === "escape" ? "먼저 탈출하면 승리" : "패스트트랙까지";
const calcTitle = (calc) => calc === "manual" ? "직접 계산" : "자동 계산";
const manualCalc = () => S?.settings?.calc === "manual";
// 직접 계산 모드에서 학생이 계산해야 할 숫자는 화면에 보여 주지 않는다.
//  - 월급날 받는 돈: 월급날에 맞게 계산하면 그 값이 바뀌기 전까지 보여 주고, 바뀌면 다시 감춤
//  - 그 밖의 숫자: 계산 문제를 푸는 동안 그 문제에 쓰이는 숫자를 감춤 (예: 자산 구입 뒤 불로소득·총수입, 소비 뒤 현금)
function calcHidden(m, key) {
  if (!manualCalc() || !m || m.isNpc) return false;
  if (key === "cashflow" && m.knownCashflow !== m.calc?.cashflow) return true;
  return (S.calcChecks?.[m.id]?.hide || []).includes(key);
}

let META = null;
let session = loadSession();     // {code, token, playerId}
let pendingRoom = loadRoomEntry();
let S = null;                    // 서버 상태
let ME = null;                   // 내 player id
let ws = null;
let wsTries = 0;
let connected = false;
let lastDiceKey = "";
let endHidden = false;             // 끝난 뒤 보드를 보려고 순위 창을 닫았는지
const JOB_PREVIEW_MS = 1000;
const JOB_SHUFFLE_MS = 2900;
let jobDrawStage = "choose";
let jobShuffleStartedAt = 0;
let jobDrawTimer;
let stockSaleEndsAt = 0;
const inputs = {};               // 다시 그려도 입력값이 남도록

// ── 공통 도구 ──────────────────────────────────────────
function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k === "class") el.className = v;
    else if (k === "style" && typeof v === "object") {
      for (const [sk, sv] of Object.entries(v)) {
        if (sk.startsWith("--")) el.style.setProperty(sk, sv); else el.style[sk] = sv;
      }
    }
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "value") el.value = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat(Infinity)) {
    if (kid == null || kid === false) continue;
    el.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
  }
  return el;
}

function won(n) {
  n = Math.round((n || 0) * 10_000);
  const sign = n < 0 ? "-" : "";
  n = Math.abs(n);
  const whole = Math.floor(n / 10_000), remainder = n % 10_000;
  const eok = Math.floor(whole / 10_000), man = whole % 10_000;
  if (remainder) {
    const prefix = (eok ? `${eok.toLocaleString()}억 ` : "") + (man ? `${man.toLocaleString()}만 ` : "");
    return `${sign}${prefix}${remainder.toLocaleString()}원`;
  }
  if (eok && man) return `${sign}${eok.toLocaleString()}억 ${man.toLocaleString()}만원`;
  if (eok) return `${sign}${eok.toLocaleString()}억원`;
  return `${sign}${man.toLocaleString()}만원`;
}
const signed = (n) => (n > 0 ? "+" : "") + won(n);
const cls = (n) => (n > 0 ? "pos" : n < 0 ? "neg" : "");

let toastTimer;
function toast(msg, err) {
  const t = document.getElementById("toast");
  t.textContent = msg;
  t.className = "show" + (err ? " err" : "");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (t.className = ""), err ? 3500 : 2200);
}

function loadSession() {
  try { return JSON.parse(localStorage.getItem(SESSION_KEY)) || null; } catch { return null; }
}
function saveSession(s) {
  session = s;
  if (s) localStorage.setItem(SESSION_KEY, JSON.stringify(s));
  else localStorage.removeItem(SESSION_KEY);
}

function loadRoomEntry() {
  try { return JSON.parse(sessionStorage.getItem(ROOM_ENTRY_KEY)) || null; } catch { return null; }
}

function saveRoomEntry(room) {
  pendingRoom = room;
  try {
    if (room) sessionStorage.setItem(ROOM_ENTRY_KEY, JSON.stringify(room));
    else sessionStorage.removeItem(ROOM_ENTRY_KEY);
  } catch { /* The current tab can still finish entering the room. */ }
}

function input(id, attrs = {}) {
  return h("input", {
    class: "input", id, value: inputs[id] ?? attrs.value ?? "", ...attrs,
    oninput: (e) => { inputs[id] = e.target.value; if (attrs.oninput) attrs.oninput(e); },
  });
}

async function api(path, body) {
  const res = await fetch(path, {
    method: body ? "POST" : "GET",
    headers: { "Content-Type": "application/json" },
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const error = new Error(typeof data.detail === "string" ? data.detail : "입력 내용을 확인해 주세요.");
    error.status = res.status;
    throw error;
  }
  return data;
}

function send(type, extra = {}) {
  if (!ws || ws.readyState !== 1) return toast("서버와 연결이 끊겼어요. 다시 연결하는 중…", true);
  ws.send(JSON.stringify({ type, ...extra }));
}

// ── 연결 ──────────────────────────────────────────────
function connect() {
  if (!session) return;
  const proto = location.protocol === "https:" ? "wss" : "ws";
  ws = new WebSocket(`${proto}://${location.host}/ws/${session.code}?token=${encodeURIComponent(session.token)}`);
  ws.onopen = () => { wsTries = 0; connected = true; render(); };
  ws.onmessage = (e) => {
    const m = JSON.parse(e.data);
    if (m.type === "state") {
      if (S?.code === m.state.code && ME === m.you && S.version > m.state.version) return;
      if (!S || S.status !== m.state.status) endHidden = false;
      if (m.state.status === "drawing" && (S?.status !== "drawing" || S?.code !== m.state.code)) {
        previewJobCards(m.state.code);
      }
      const revealJob = m.state.status === "drawing" &&
        !S?.players.find((p) => p.id === m.you)?.jobName &&
        m.state.players.find((p) => p.id === m.you)?.jobName;
      if (S?.code !== m.state.code || S?.stockTrade?.id !== m.state.stockTrade?.id) {
        delete inputs.buyQty;
        delete inputs.sellQty;
      }
      stockSaleEndsAt = performance.now() + (m.state.stockTrade?.remainingMs || 0);
      noteLedger(m.state, m.you);
      playGameSound(S, m.state);
      S = m.state; ME = m.you; syncMoves(); render();
      if (revealJob) document.getElementById("confirm-job")?.focus();
    }
    else if (m.type === "error") toast(m.message, true);
    else if (m.type === "gone") {
      toast(m.message, true);
      saveSession(null); S = null; ws.onclose = null; ws.close(); render();
    }
  };
  ws.onclose = () => {
    connected = false;
    if (!session) return;
    render();
    const wait = Math.min(10000, 500 * 2 ** wsTries++);
    setTimeout(connect, wait);
  };
}
function previewJobCards(code) {
  clearTimeout(jobDrawTimer);
  jobDrawStage = "preview";
  jobDrawTimer = setTimeout(() => {
    if (S?.code !== code || S.status !== "drawing") return;
    jobDrawStage = "shuffle";
    const startedAt = performance.now();
    jobShuffleStartedAt = startedAt;
    // 카드를 뒤집고, 모으고, 다시 펼치는 시점에 소리를 낸다.
    for (const offset of [0, 0.23, 0.43, 0.76]) {
      const delay = JOB_SHUFFLE_MS * offset;
      setTimeout(() => {
        if (S?.code === code && S.status === "drawing" && jobDrawStage === "shuffle" &&
            jobShuffleStartedAt === startedAt && performance.now() - startedAt < delay + 180 &&
            !me()?.jobName) playSound("shuffle");
      }, delay);
    }
    render();
    jobDrawTimer = setTimeout(() => {
      jobDrawStage = "choose";
      render();
    }, JOB_SHUFFLE_MS);
  }, JOB_PREVIEW_MS);
}
setInterval(() => { if (ws && ws.readyState === 1) ws.send('{"type":"ping"}'); }, 25000);
const stockSaleCountdown = () => `${Math.max(0, Math.ceil((stockSaleEndsAt - performance.now()) / 1000))}초`;
setInterval(() => {
  $app.querySelectorAll("[data-stock-sale-clock]").forEach((clock) => {
    const remaining = stockSaleCountdown();
    if (clock.textContent !== remaining) clock.textContent = remaining;
  });
}, 250);

// ── 효과음 ─────────────────────────────────────────────
const SOUND_KEY = "salary-escape-sound";
let soundOn = localStorage.getItem(SOUND_KEY) !== "off";
let audioCtx = null;
let audioResume = null;
let diceSoundEnd = 0;
let stepSoundEnd = 0;
let landingSoundEnd = 0;

function audioIsRunning() {
  return soundOn && audioCtx?.state === "running";
}

function updateSoundToggle(button = document.getElementById("sound-toggle")) {
  if (!button) return;
  const playing = audioIsRunning();
  button.textContent = playing ? "🔊 소리 켜짐" : "🔇 소리 켜기";
  button.title = playing ? "효과음 끄기" : "효과음 켜기";
  button.setAttribute("aria-pressed", String(playing));
}

function unlockSound() {
  if (!soundOn) return;
  const Audio = window.AudioContext || window.webkitAudioContext;
  if (!Audio) return;
  try {
    audioCtx ||= new Audio();
    if (audioCtx.state === "running") {
      updateSoundToggle();
    } else if (!audioResume) {
      audioResume = audioCtx.resume()
        .catch(() => { /* 브라우저가 허용하는 다음 입력에서 다시 시도한다. */ })
        .finally(() => { audioResume = null; updateSoundToggle(); });
    }
  } catch { /* 오디오를 사용할 수 없는 기기에서도 게임을 진행한다. */ }
}

function tone(freq, start, dur, vol = 0.12, type = "sine", startAt = audioCtx.currentTime, pitchRatio = 0.8) {
  const t = startAt + start;
  const end = t + dur + 0.02;
  const osc = audioCtx.createOscillator(), gain = audioCtx.createGain();
  osc.type = type; osc.frequency.setValueAtTime(freq, t);
  osc.frequency.exponentialRampToValueAtTime(freq * pitchRatio, t + dur);
  gain.gain.setValueAtTime(vol, t);
  gain.gain.exponentialRampToValueAtTime(0.0001, t + dur);
  osc.connect(gain).connect(audioCtx.destination);
  osc.start(t); osc.stop(end);
  return end;
}
function noiseBuffer(duration) {
  const buffer = audioCtx.createBuffer(1, Math.ceil(audioCtx.sampleRate * duration), audioCtx.sampleRate);
  const samples = buffer.getChannelData(0);
  for (let i = 0; i < samples.length; i++) samples[i] = Math.random() * 2 - 1;
  return buffer;
}

function playCardShuffle() {
  const duration = 0.07;
  const rustle = noiseBuffer(duration);
  const startAt = audioCtx.currentTime;
  for (const [offset, frequency, volume] of [[0, 1600, 0.22], [0.034, 2250, 0.29], [0.07, 1850, 0.17]]) {
    const t = startAt + offset;
    const source = audioCtx.createBufferSource();
    const filter = audioCtx.createBiquadFilter();
    const gain = audioCtx.createGain();
    source.buffer = rustle;
    filter.type = "bandpass";
    filter.frequency.setValueAtTime(frequency, t);
    gain.gain.setValueAtTime(0.0001, t);
    gain.gain.linearRampToValueAtTime(volume, t + 0.005);
    gain.gain.exponentialRampToValueAtTime(0.0001, t + duration);
    source.connect(filter).connect(gain).connect(audioCtx.destination);
    source.start(t);
  }
}

function playFireworks(startAt) {
  const duration = 0.24;
  const burst = noiseBuffer(duration);
  for (const [offset, volume, cutoff] of [[0, 0.46, 1400], [0.12, 0.32, 2100], [0.28, 0.38, 2800]]) {
    const t = startAt + offset;
    const source = audioCtx.createBufferSource();
    const filter = audioCtx.createBiquadFilter();
    const gain = audioCtx.createGain();
    source.buffer = burst;
    filter.type = "lowpass";
    filter.frequency.setValueAtTime(cutoff, t);
    gain.gain.setValueAtTime(0.0001, t);
    gain.gain.linearRampToValueAtTime(volume, t + 0.003);
    gain.gain.exponentialRampToValueAtTime(volume * 0.12, t + 0.045);
    gain.gain.exponentialRampToValueAtTime(0.0001, t + duration);
    source.connect(filter).connect(gain).connect(audioCtx.destination);
    source.start(t);
  }

  tone(784, 0.12, 0.12, 0.08, "sine", startAt);
  tone(988, 0.24, 0.13, 0.08, "sine", startAt);
  return tone(1319, 0.36, 0.18, 0.09, "sine", startAt);
}

function playJobLoss(startAt) {
  // 라단조 느낌의 내림 선율 (미 → 도 → 라).
  tone(329.63, 0, 0.19, 0.14, "triangle", startAt, 1);
  tone(261.63, 0.16, 0.2, 0.14, "triangle", startAt, 1);
  tone(110, 0.33, 0.36, 0.1, "sine", startAt, 1);
  return tone(220, 0.33, 0.36, 0.15, "triangle", startAt, 1);
}

function playSound(kind) {
  if (!soundOn) return;
  if (!audioIsRunning()) {
    // 애니메이션에 맞춘 소리는 나중에 재생하지 않는다.
    if (!["dice", "step", "fireworks", "jobloss", "shuffle"].includes(kind)) {
      audioResume?.then(() => { if (audioIsRunning()) playSound(kind); });
    }
    return;
  }
  try {
    if (kind === "dice") {
      const startAt = Math.max(audioCtx.currentTime, diceSoundEnd, stepSoundEnd, landingSoundEnd);
      [0, 0.06, 0.13, 0.21].forEach((offset, index) => {
        diceSoundEnd = tone(300 + index * 60, offset, 0.06, 0.18, "triangle", startAt);
      });
    } else if (kind === "step") stepSoundEnd = tone(760, 0, 0.035, 0.14, "triangle");
    else if (kind === "fireworks" || kind === "jobloss") {
      const startAt = Math.max(audioCtx.currentTime, stepSoundEnd, landingSoundEnd);
      landingSoundEnd = kind === "fireworks" ? playFireworks(startAt) : playJobLoss(startAt);
    } else if (kind === "shuffle") playCardShuffle();
    else if (kind === "card") tone(620, 0, 0.12, 0.16, "triangle");
    else if (kind === "finish") [523, 659, 784].forEach((freq, i) => tone(freq, i * 0.12, 0.16, 0.17));
    else tone(880, 0, 0.07, 0.09);
  } catch { /* 소리를 낼 수 없는 브라우저는 조용히 넘어간다 */ }
}

function playGameSound(previous, next) {
  if (!previous || previous.code !== next.code || previous.status !== "playing") return;
  if (next.status === "ended") playSound("finish");
  else if (next.rollId > previous.rollId && next.dice.length) playSound("dice");
  else if (next.card && (!previous.card || next.turn !== previous.turn)) playSound("card");
}

document.addEventListener("click", (e) => {
  if (!e.isTrusted) return;
  const btn = e.target.closest?.("button");
  if (btn?.id === "sound-toggle") return;
  unlockSound();
  if (btn && !btn.disabled && !btn.closest(".board-dice-slot, .track-decks")) playSound("click");
}, true);
function soundToggle() {
  const button = h("button", {
    id: "sound-toggle", type: "button", class: "btn tiny",
    onclick: () => {
      soundOn = !audioIsRunning();
      localStorage.setItem(SOUND_KEY, soundOn ? "on" : "off");
      unlockSound();
      playSound("click");
      updateSoundToggle();
    },
  });
  updateSoundToggle(button);
  return button;
}

// ── 그리기 ────────────────────────────────────────────
function render() {
  const focus = document.activeElement && document.activeElement.id;
  const sel = focus ? [document.activeElement.selectionStart, document.activeElement.selectionEnd] : null;
  const previousActivity = document.getElementById("board-activity");
  const activityScroll = previousActivity?.scrollTop;
  $app.replaceChildren(!session ? (pendingRoom ? roomEntryView() : homeView()) : !S ? h("div", { class: "home" }, h("p", { class: "muted" }, "연결하는 중…"))
    : S.status === "lobby" ? lobbyView() : S.status === "drawing" ? jobDrawView() : gameView());
  const activity = document.getElementById("board-activity");
  if (activity && previousActivity?.dataset.activityKey === activity.dataset.activityKey) {
    activity.scrollTop = activityScroll;
  }
  positionJobShuffle();
  if (focus) {
    const el = document.getElementById(focus);
    if (el) { el.focus({ preventScroll: true }); try { el.setSelectionRange(...sel); } catch { /* number input */ } }
  }
}

function positionJobShuffle() {
  // 카드가 한가운데로 모였다가 제자리로 퍼지는 움직임. 카드 위치를 잰 뒤 실제 픽셀 값으로 움직임을 시작해야
  // 어느 브라우저에서나 화면에 그대로 보인다. 화면을 다시 그려도 시작 시각에 맞춰 이어서 움직인다.
  const deck = $app.querySelector(".job-deck.shuffle");
  if (!deck) return;
  const cards = Array.from(deck.children);
  const centerX = (deck.clientWidth - cards[0].offsetWidth) / 2;
  const centerY = (deck.clientHeight - cards[0].offsetHeight) / 2;
  const elapsed = performance.now() - jobShuffleStartedAt;
  cards.forEach((card, index) => {
    card.getAnimations().filter((a) => a.id === "job-shuffle").forEach((a) => a.cancel());
    const dx = centerX - card.offsetLeft + (index % 4 - 1.5) * 7;
    const dy = centerY - card.offsetTop + (index % 3 - 1) * 6;
    const turn = (index - (cards.length - 1) / 2) * 4;
    const stacked = `translate(${dx}px, ${dy}px) rotate(${turn}deg) scale(.88)`;
    const move = card.animate([
      { offset: 0, transform: "none" },
      { offset: 0.2, transform: "none", easing: "ease-in-out" },
      { offset: 0.43, transform: stacked },
      { offset: 0.71, transform: stacked, easing: "ease-in-out" },
      { offset: 0.96, transform: "none" },
      { offset: 1, transform: "none" },
    ], { duration: JOB_SHUFFLE_MS, fill: "both", id: "job-shuffle" });
    move.currentTime = Math.min(Math.max(elapsed, 0), JOB_SHUFFLE_MS);
  });
}
window.addEventListener("resize", positionJobShuffle);

// 처음 화면
async function submitRoomForm(event, action) {
  event.preventDefault();
  const buttons = [...event.currentTarget.querySelectorAll("button")];
  if (buttons.some((button) => button.disabled)) return;
  buttons.forEach((button) => { button.disabled = true; });
  try { await action(); } catch (error) { toast(error.message, true); }
  finally { buttons.forEach((button) => { button.disabled = false; }); }
}

function openRoomEntry(room) {
  inputs.entryName = "";
  inputs.entryDream = null;
  saveRoomEntry(room);
  render();
  document.getElementById("entryName")?.focus();
}

async function refreshOpenRooms() {
  const list = document.getElementById("open-room-list");
  if (!list || list.dataset.loading || document.hidden) return;
  list.dataset.loading = "true";
  let rooms;
  try {
    ({ rooms } = await api("/api/rooms"));
  } catch {
    // 코드 입력으로 방을 찾는 기능은 별도로 동작한다.
  } finally {
    delete list.dataset.loading;
  }
  if (!list.isConnected) return;
  const snapshot = JSON.stringify(rooms ?? null);
  if (snapshot === list.dataset.snapshot) return;
  list.dataset.snapshot = snapshot;
  const focusedId = list.contains(document.activeElement) ? document.activeElement.id : null;
  if (rooms?.length) {
    const entries = rooms.map((room) => {
      const button = h("button", {
        id: `open-room-${room.code}`, class: "btn open-room", type: "button",
        onclick: () => openRoomEntry(room),
      },
      h("span", { class: "open-room-title" }, h("strong", {}, room.roomName),
        h("span", { class: "muted small" }, modeTitle(room.mode))),
      h("span", { class: "open-room-code" }, room.code));
      return h("li", {}, button);
    });
    list.replaceChildren(h("ul", { class: "open-rooms" }, entries));
  } else {
    list.replaceChildren(h("p", { class: "muted" },
      rooms ? "지금 참가할 수 있는 방이 없어요." : "방 목록을 불러오지 못했어요. 새로고침하거나 방 코드를 입력해 주세요."));
  }
  if (focusedId) (document.getElementById(focusedId) || document.getElementById("refresh-open-rooms")).focus();
}

setInterval(refreshOpenRooms, 10_000);
document.addEventListener("visibilitychange", refreshOpenRooms);

function homeView() {
  const params = new URLSearchParams(location.search);
  if (params.get("room") && inputs.joinCode == null) inputs.joinCode = params.get("room").toUpperCase();
  const mode = inputs.roomMode || "full";
  const create = (event) => submitRoomForm(event, async () => {
    const roomName = (inputs.roomName || "").trim();
    if (!roomName) throw new Error("방 이름을 입력하세요.");
    const password = META.needPassword ? (inputs.teacherPassword || "") : undefined;
    if (META.needPassword && !password.trim()) throw new Error("교사 비밀번호를 입력하세요.");
    openRoomEntry(await api("/api/rooms/setup", { roomName, mode: inputs.roomMode || "full", calc: inputs.roomCalc || "auto", password }));
    delete inputs.teacherPassword;
  });
  const findRoom = (event) => submitRoomForm(event, async () => {
    const form = event.currentTarget;
    const code = (inputs.joinCode || "").trim().toUpperCase();
    if (!/^[A-Z]{4}$/.test(code)) throw new Error("4글자 방 코드를 입력하세요.");
    const room = await api(`/api/rooms/${encodeURIComponent(code)}`);
    if (form.isConnected) openRoomEntry(room);
  });
  queueMicrotask(refreshOpenRooms);
  return h("div", { class: "home" },
    h("header", {},
      h("h1", {}, "월급쟁이 ", h("span", {}, "탈출")),
    ),
    h("div", { class: "cards" },
      h("form", { class: "panel", onsubmit: create },
        h("h2", {}, "방 만들기"),
        h("label", { for: "roomName" }, "방 이름"),
        input("roomName", { placeholder: "예: 친구들과 월급쟁이 탈출", maxlength: 40, required: true }),
        h("fieldset", { class: "mode" }, h("legend", {}, "게임 방식"),
          [["full", `꿈을 사거나 초기 현금흐름보다 ${won(META.fastGoal)} 이상 늘리면 승리해요.`],
           ["escape", "불로소득이 총지출을 넘으면 승리해요."]]
            .map(([value, detail]) => h("label", {},
              h("input", { type: "radio", name: "room-mode", value, checked: mode === value,
                onchange: () => { inputs.roomMode = value; } }),
              h("span", {}, h("b", {}, modeTitle(value)), h("span", { class: "muted small mode-detail" }, detail))))),
        h("fieldset", { class: "mode" }, h("legend", {}, "계산 방식"),
          ["auto", "manual"].map((value) => h("label", {},
            h("input", { type: "radio", name: "room-calc", value, checked: (inputs.roomCalc || "auto") === value,
              onchange: () => { inputs.roomCalc = value; } }),
            h("span", {}, h("b", {}, calcTitle(value)))))),
        // 방 개설은 교사만: 서버에 비밀번호가 정해져 있으면 입력해야 한다
        META.needPassword && [
          h("label", { for: "teacherPassword" }, "교사 비밀번호"),
          input("teacherPassword", { type: "password", autocomplete: "current-password", maxlength: 200, required: true,
            placeholder: "방을 만들려면 교사 비밀번호를 입력하세요" })],
        h("button", { class: "btn primary big", type: "submit" }, "방 개설"),
      ),
      h("section", { class: "panel", "aria-labelledby": "join-room-title" },
        h("h2", { id: "join-room-title" }, "방 들어가기"),
        h("section", { class: "open-room-section", "aria-labelledby": "open-rooms-title" },
          h("div", { class: "open-room-heading" },
            h("h3", { id: "open-rooms-title" }, "개설 목록"),
            h("button", {
              id: "refresh-open-rooms", class: "btn", type: "button",
              onclick: refreshOpenRooms,
            }, "새로고침")),
          h("div", { id: "open-room-list", "aria-live": "polite" },
            h("p", { class: "muted" }, "개설된 방을 확인하고 있어요."))),
        h("form", { class: "join-code-form", onsubmit: findRoom },
          h("label", { for: "joinCode" }, "방 코드"),
          input("joinCode", { class: "input code-input", placeholder: "ABCD", maxlength: 4, autocomplete: "off", required: true }),
          h("button", { class: "btn good big", type: "submit" }, "방 찾기")),
      ),
    ),
    h("footer", { class: "row", style: { justifyContent: "center" } },
      h("button", { class: "btn", onclick: () => document.getElementById("rules").showModal() }, "게임 방법 보기"),
      // 탈출하지 않고도 패스트트랙을 바로 둘러볼 수 있는 연습 방 (컴퓨터 상대와 둘이서)
      h("button", { id: "fast-preview", class: "btn", onclick: async (event) => {
        event.currentTarget.disabled = true;
        try {
          const result = await api("/api/rooms/fast-preview", {});
          saveSession({ code: result.code, token: result.token, playerId: result.playerId });
          render(); connect();
        } catch (error) { toast(error.message, true); render(); }
      } }, "패스트트랙 미리 보기")),
  );
}

function roomEntryView() {
  const room = pendingRoom;
  const join = (event) => submitRoomForm(event, async () => {
    const name = (inputs.entryName || "").trim();
    if (!name) throw new Error("참가자 이름을 입력하세요.");
    if (!inputs.entryDream) throw new Error("내 꿈을 선택하세요.");
    const body = { name, dream: inputs.entryDream };
    if (room.hostSetupToken) body.hostSetupToken = room.hostSetupToken;
    let result;
    try { result = await api(`/api/rooms/${encodeURIComponent(room.code)}/join`, body); }
    catch (error) {
      if ([403, 404, 409].includes(error.status)) { saveRoomEntry(null); render(); }
      throw error;
    }
    saveSession({ code: result.code, token: result.token, playerId: result.playerId });
    saveRoomEntry(null);
    render(); connect();
  });
  return h("div", { class: "lobby" },
    h("form", { class: "room-entry", onsubmit: join },
      dreamPicker(inputs.entryDream, (id) => { inputs.entryDream = id; render(); },
        // 꿈 고르다 막혔을 때 언제든 처음 화면으로 돌아갈 수 있게 위쪽에 둔다
        h("button", { id: "entry-leave", class: "btn tiny warn", type: "button",
          onclick: () => { saveRoomEntry(null); inputs.entryName = ""; inputs.entryDream = null; render(); } }, "나가기")),
      h("div", { class: "panel entry-controls" },
        h("div", { class: "entry-field" },
          h("label", { for: "entryName" }, "참가자 이름"),
          input("entryName", { placeholder: "게임에서 사용할 이름", maxlength: 12, required: true })),
        h("div", { class: "entry-actions" },
          h("button", { class: "btn primary", type: "submit" }, "접속"),
          room.hostSetupToken && h("button", {
            id: "spectate", class: "btn", type: "button", title: "플레이하지 않고 교실 화면에 게임을 보여 줘요",
            onclick: (event) => submitRoomForm(event, async () => {
              const result = await api(`/api/rooms/${encodeURIComponent(room.code)}/join`,
                { name: "관전", spectate: true, hostSetupToken: room.hostSetupToken });
              saveSession({ code: result.code, token: result.token, playerId: result.playerId });
              saveRoomEntry(null);
              render(); connect();
            }),
          }, "관전 모드")),
      ),
    ),
  );
}

const me = () => S.players.find((p) => p.id === ME);
// 관전 모드: 플레이하지 않고 교실 화면에 게임을 보여 주는 방장
const spectating = () => Boolean(S) && !S.players.some((p) => p.id === ME);
// 관전 화면이 지금 보여 줄 사람: 차례인 사람(쳇바퀴든 패스트트랙이든 그 사람의 보드가 보인다)
function viewedPlayer(state = S) {
  return state.players.find((p) => p.id === state.turn) || state.players.find((p) => p.id === state.winnerId) || state.players[0];
}
const isHost = () => S.hostId === ME;
const pname = (id) => (S.players.find((p) => p.id === id) || {}).name || "?";
const dreamOf = (id) => META.dreams.find((d) => d.id === id);

function leaveButton(className = "btn tiny") {
  return h("button", {
    class: className, onclick: () => {
      if (!confirm("이 방에서 나갈까요? 같은 브라우저로 다시 들어오려면 방 코드로 새로 참가해야 해요.")) return;
      // 대기실·직업 뽑기 중에는 서버에서도 빠져서 다른 사람이 나를 기다리지 않게 한다
      if (S && ["lobby", "drawing"].includes(S.status) && ws?.readyState === 1) ws.send(JSON.stringify({ type: "leave" }));
      saveSession(null); S = null; if (ws) { ws.onclose = null; ws.close(); } render();
    },
  }, "나가기");
}

function hostClaim() {
  const host = S.players.find((p) => p.id === S.hostId);
  if (isHost() || (host && host.connected)) return null;
  return h("button", { class: "btn tiny warn", onclick: () => send("claimHost") }, "방장 넘겨받기");
}

function dreamPicker(selectedId, selectDream, headerAction = null) {
  const selected = dreamOf(selectedId);
  const previewName = h("strong", {});
  const previewText = h("p", {});
  const preview = h("div", { class: "dream-preview", role: "status", "aria-atomic": "true" }, previewName, previewText);
  const show = (dream = selected) => {
    const name = dream?.name || "꿈 설명";
    if (previewName.textContent !== name) previewName.textContent = name;
    const description = dream?.description || "꿈 버튼에 마우스를 올리거나 눌러 설명을 확인하세요.";
    if (previewText.textContent !== description) previewText.textContent = description;
  };
  show();

  return h("div", { class: "panel dream-panel" },
    headerAction && h("div", { class: "panel-corner" }, headerAction),
    h("div", { class: "dream-heading" },
      h("h3", {}, "내 꿈 고르기"),
      h("p", { class: "muted small" }, "패스트트랙에서 내 꿈 칸에 도착해 꿈을 사면 승리해요.")),
    preview,
    h("div", { id: "dream-picker", class: "dreams", role: "group", "aria-label": "선택할 수 있는 꿈" },
      META.dreams.map((dream) => h("button", {
        id: `select-dream-${dream.id}`, type: "button", "data-dream-id": dream.id,
        class: "btn" + (selected === dream ? " on" : ""), "aria-pressed": String(selected === dream),
        onpointerenter: () => show(dream),
        onpointerleave: () => show(dreamOf(document.activeElement?.getAttribute("data-dream-id"))),
        onfocus: () => show(dream),
        onblur: (event) => show(event.currentTarget.matches(":hover") ? dream : selected),
          onclick: () => { show(dream); selectDream(dream.id); },
      }, h("span", {}, dream.name), h("span", { class: "muted small" }, won(dream.cost)))),
    ),
  );
}

// 대기실
function lobbyView() {
  const link = `${location.origin}/?room=${S.code}`;
  const host = isHost();
  const canAddNpc = host && (spectating() ? S.players.length < 4 : S.players.length === 1);
  return h("div", { class: "lobby room-lobby" },
    h("header", { class: "panel lobby-header" },
      h("h2", { class: "room-title" }, S.roomName),
      h("div", { class: "lobby-detail" },
        h("span", { class: "muted small" }, "게임 방식"),
        h("strong", {}, modeTitle(S.settings.mode))),
      h("div", { class: "lobby-detail" },
        h("span", { class: "muted small" }, "계산 방식"),
        h("strong", {}, calcTitle(S.settings.calc))),
      h("div", { class: "lobby-detail" },
        h("span", { class: "muted small" }, "초대 코드"),
        h("strong", { class: "room-code" }, S.code)),
      h("div", { class: "lobby-actions" },
        h("button", { class: "btn", onclick: () => navigator.clipboard.writeText(link).then(() => toast("초대 주소를 복사했어요.")) }, "초대 주소 복사"),
        host && h("button", { class: "btn primary", onclick: () => send("start") }, "게임 시작"),
        leaveButton("btn warn")),
      h("p", { class: "muted small lobby-note" }, "게임 시작 전까지 친구가 들어올 수 있어요.",
        spectating() && h("b", {}, " 지금 이 화면은 관전 모드예요. 게임에 참가하지 않고 진행 화면을 보여 줘요.")),
    ),
    h("div", { class: "panel" },
      h("div", { class: "lobby-roster-heading" },
        h("h3", {}, `접속자 목록 (${S.players.length}명)`),
        h("div", { class: "row" }, soundToggle(),
          canAddNpc && h("button", { class: "btn", onclick: () => send("addNpc") }, "NPC 추가"))),
      h("ul", { class: "plist" }, S.players.map((p) => h("li", {},
        h("span", { class: "dot", style: { background: p.color } }),
        h("b", {}, p.name), p.id === ME && h("span", { class: "muted small" }, "(나)"),
        p.id === S.hostId && h("span", { class: "badge" }, "방장"),
        p.isNpc && h("span", { class: "badge" }, "NPC"),
        !p.connected && h("span", { class: "badge off" }, "연결 안 됨"),
        h("span", { class: "muted small", style: { marginLeft: "auto" } }, p.dream ? `꿈: ${dreamOf(p.dream).name}` : "꿈: (시작할 때 무작위)"),
        host && p.id !== ME && h("button", { class: "btn tiny", onclick: () => send("kick", { player: p.id }) }, p.isNpc ? "NPC 빼기" : "내보내기"),
      ))),
      h("div", { class: "row", style: { marginTop: "8px" } }, hostClaim()),
      !host && h("p", { class: "muted" }, "방장이 게임을 시작하기를 기다리는 중…"),
    ),
  );
}

function jobDrawView() {
  const player = me();
  if (!player) return spectatorJobDrawView();
  const previewing = jobDrawStage === "preview";
  const shuffling = jobDrawStage === "shuffle";
  const choosing = jobDrawStage === "choose";
  const pickedSlots = new Set(S.players.filter((p) => p.jobGroup === player.jobGroup).map((p) => p.jobSlot));
  const ready = S.players.filter((p) => p.jobReady).length;
  return h("main", { class: "lobby job-draw" },
    h("div", { class: "panel job-panel" },
      h("div", { class: "panel-corner" }, leaveButton("btn tiny warn")),
      h("h2", { class: "room-title" }, S.roomName),
      h("h3", {}, "직업 카드 뽑기"),
      player.jobName
        ? h("div", { id: "job-result", class: "job-result", "aria-live": "polite" },
          h("span", { class: "small" }, "내 직업"),
          h("strong", {}, player.jobName),
          player.jobReady
            ? h("p", { class: "muted" }, "다른 참가자가 직업을 확인하기를 기다리고 있어요.")
            : h("button", { id: "confirm-job", class: "btn primary big", onclick: () => send("confirmJob") }, "직업 확인"),
        )
        : [
          h("p", { class: "muted", role: "status" }, {
            preview: "게임에 나오는 직업을 확인하세요.",
            shuffle: "직업 카드를 뒤집어 섞고 있어요.",
            choose: "뒷면을 보고 직업 카드 한 장을 골라 주세요.",
          }[jobDrawStage]),
          h("div", {
            class: `job-deck ${jobDrawStage}`, role: "group", "aria-label": "직업 카드",
            style: shuffling ? {
              "--job-shuffle-offset": `${jobShuffleStartedAt - performance.now()}ms`,
              "--job-shuffle-duration": `${JOB_SHUFFLE_MS}ms`,
            } : null,
          }, META.jobNames.map((name, slot) => {
            const taken = pickedSlots.has(slot);
            return h("button", {
              id: `job-slot-${slot}`, class: "job-card", disabled: !choosing || taken,
              "aria-label": previewing ? name : `직업 카드 ${slot + 1}${taken ? " (배정됨)" : ""}`,
              onclick: () => send("pickJob", { slot }),
            }, h("span", { class: "job-card-inner", "aria-hidden": "true" },
              !choosing && h("span", { class: "job-face job-front" }, name),
              h("span", { class: "job-face job-back" }, !choosing ? "◆" : taken ? "배정됨" : slot + 1),
            ));
          })),
        ],
    ),
    h("section", { class: "panel job-roster", "aria-labelledby": "job-roster-heading" },
      h("div", { class: "lobby-roster-heading" },
        h("h3", { id: "job-roster-heading" }, `직업 확인 (${ready}/${S.players.length}명)`), soundToggle()),
      h("ul", { class: "plist" }, S.players.map((p) => h("li", {},
        h("span", { class: "dot", style: { background: p.color } }),
        h("b", {}, p.name),
        p.isNpc && h("span", { class: "badge" }, "NPC"),
        !p.connected && h("span", { class: "badge off" }, "연결 안 됨"),
        h("span", { class: "job-participant-status" + (p.jobReady ? " confirmed" : " muted") },
          p.jobReady ? p.jobName : p.jobName ? "직업 확인 중" : "카드 고르는 중"),
      ))),
      hostClaim(),
    ),
  );
}

function spectatorJobDrawView() {
  const ready = S.players.filter((p) => p.jobReady).length;
  return h("main", { class: "lobby job-draw" },
    h("div", { class: "panel job-panel" },
      h("div", { class: "panel-corner" }, leaveButton("btn tiny warn")),
      h("h2", { class: "room-title" }, S.roomName),
      h("h3", {}, "직업 카드 뽑기"),
      h("p", { class: "muted" }, "관전 모드: 참가자들이 각자 화면에서 직업 카드를 고르고 있어요."),
      h("p", { class: "job-result" }, h("strong", {}, `${ready} / ${S.players.length}명 확인`))),
    h("section", { class: "panel job-roster" },
      h("div", { class: "lobby-roster-heading" }, h("h3", {}, "참가자"), soundToggle()),
      h("ul", { class: "plist" }, S.players.map((p) => h("li", {},
        h("span", { class: "dot", style: { background: p.color } }), h("b", {}, p.name),
        p.isNpc && h("span", { class: "badge" }, "NPC"),
        h("span", { class: "job-participant-status" + (p.jobReady ? " confirmed" : " muted") },
          p.jobReady ? p.jobName : p.jobName ? "직업 확인 중" : "카드 고르는 중"))))),
  );
}

// 게임 화면
function gameView() {
  const watching = spectating();
  const m = watching ? viewedPlayer() : me();
  const myTurn = S.turn === ME && S.status === "playing";
  const waitingSellers = S.stockTrade?.waiting || [];
  return h("div", {},
    h("div", { class: "topbar" },
      h("span", { class: "title room-title" }, S.roomName),
      h("span", { class: "badge" }, `방 ${S.code}`),
      watching
        ? h("span", { class: "row" }, h("span", { class: "badge fast" }, "관전 모드"),
          h("span", { class: "muted" }, "지금 보는 사람:"), h("span", { class: "dot", style: { background: m.color } }), h("b", {}, m.name), h("span", { class: "muted" }, m.jobName))
        : h("span", { class: "row" }, h("span", { class: "dot", style: { background: m.color } }), h("b", {}, m.name), h("span", { class: "muted" }, m.jobName)),
      h("span", { class: "conn" + (connected ? "" : " bad") }, connected ? "● 연결됨" : "● 연결 끊김, 다시 연결하는 중"),
      h("span", { class: "spacer" }),
      waitingSellers.includes(ME) && h("button", {
        class: "btn primary tiny",
        onclick: () => {
          const trade = document.getElementById("stock-sale");
          trade?.focus({ preventScroll: true });
          trade?.scrollIntoView({ block: "center" });
        },
      }, "주식 팔기 · ", h("span", { "data-stock-sale-clock": true }, stockSaleCountdown())),
      hostClaim(),
      // 교사가 설명할 때 잠시 멈추기 (방장만)
      isHost() && S.status === "playing" && h("button", {
        id: "pause-game", class: "btn tiny" + (S.paused ? " primary" : ""),
        onclick: () => send(S.paused ? "resume" : "pause"),
      }, S.paused ? "정지해제" : "일시정지"),
      soundToggle(),
      h("button", { class: "btn tiny", onclick: () => document.getElementById("rules").showModal() }, "게임 방법"),
      isHost() && S.status === "playing" && h("button", { class: "btn tiny", disabled: waitingSellers.length > 0 || S.paused, onclick: () => confirm(`${pname(S.turn)} 님 차례를 넘길까요? (자리를 비웠을 때)`) && send("forceSkip") }, "차례 넘기기"),
      isHost() && S.status === "playing" && h("button", { class: "btn tiny", onclick: () => confirm("게임을 지금 끝낼까요? 현재 상태로 순위를 매겨요.") && send("endGame") }, "게임 끝내기"),
      S.status === "ended" && endHidden && h("button", { class: "btn tiny", onclick: () => { endHidden = false; render(); } }, "순위 보기"),
      leaveButton("btn tiny warn"),
    ),
    // 패스트트랙: 넓은 화면에서는 오른쪽 재무 칸을 빼고, 그 정보를 보드 안 주사위 아래로 옮겨 보드를 넓게 쓴다.
    h("div", { class: "game" + (m.track === "fast" ? " game-fast" : "") + (S.paused && !isHost() ? " is-paused" : "") },
      playerCardsView(),
      // 은행은 재무제표와 따로 된 공간이라 쳇바퀴 보드판 바로 아래에 가로로 길게 둔다.
      h("div", { class: "board-col" },
        boardView(m, myTurn),
        !watching && m.track !== "fast" && S.status === "playing" && bankView(m),
      ),
      h("div", { class: "side" },
        m.track === "fast" ? fastStatement(m) : statement(m),
      ),
    ),
    S.paused && S.status === "playing" && h("div", { class: "pause-banner", role: "status" },
      "⏸ 일시정지 중이에요", h("span", {}, isHost() ? "설명이 끝나면 위의 「정지해제」를 누르세요." : "선생님 설명을 들어 주세요. 정지가 풀리면 계속할 수 있어요.")),
    S.status === "ended" && !endHidden && endOverlay(),
  );
}

// 이 너비 이상이면 패스트트랙 재무 칸을 보드 안에 넣고 보드를 가로로 넓게 펼친다 (style.css의 같은 숫자와 맞출 것).
const WIDE_FAST = matchMedia("(min-width: 891px)");
const WIDER_FAST = matchMedia("(min-width: 1280px)");  // 이보다 넓으면 가로 12칸, 아니면 10칸
for (const query of [WIDE_FAST, WIDER_FAST]) query.addEventListener("change", () => { if (S && S.status !== "lobby") render(); });

function perimeter(w, hgt) {
  const cells = [];
  for (let c = 1; c <= w; c++) cells.push([1, c]);
  for (let r = 2; r <= hgt; r++) cells.push([r, w]);
  for (let c = w - 1; c >= 1; c--) cells.push([hgt, c]);
  for (let r = hgt - 1; r >= 2; r--) cells.push([r, 1]);
  return cells;
}

function boardSpace(sp, fast) {
  if (!fast) return { type: sp, label: META.spaceNames[sp] };
  const { type, name, cost, cf, need } = sp;
  switch (type) {
    case "payday": return { type, label: "자유 월급날" };
    case "invest": return { type, label: name, sub: `${won(cost)} · 월 +${won(cf)}` };
    case "venture": return { type, label: name, sub: `${won(cost)} · 주사위 ${need} 이상이면 월 +${won(cf)}` };
    case "dream": {
      const d = dreamOf(sp.dream);
      return { type, label: d.name, sub: won(d.cost) };
    }
    case "crisis": return { type, label: `위기: ${name}`, sub: "현금 절반 잃음" };
  }
}

// ── 말 이동: 순간 이동하지 않고 한 칸씩 빠르게 지나가도록 보여 준다 ──
const shownPos = {};               // 플레이어 id → {code, track, pos}: 화면에 그리는 말 위치
let moveTimer = null;
const MOVE_STEP_MS = 140;
const trackLength = (track) => (track === "fast" ? META.fastBoard : META.ratBoard).length;
function shownSpot(p) { return shownPos[p.id]?.pos ?? p.pos; }
function syncMoves() {
  if (!S?.players || !META) return;
  let moving = false;
  for (const p of S.players) {
    const track = p.track || "rat";
    const prev = shownPos[p.id];
    if (!Number.isInteger(p.pos)) { delete shownPos[p.id]; continue; }   // 직업 뽑기 중에는 위치가 없다
    const len = trackLength(track);
    // 처음 보거나, 트랙이 바뀌었거나, 너무 멀리(한 바퀴 이상) 건너뛴 경우는 그냥 그 자리에 둔다
    if (!prev || !Number.isInteger(prev.pos) || prev.code !== S.code || prev.track !== track || (p.pos - prev.pos + len) % len > 24) {
      shownPos[p.id] = { code: S.code, track, pos: p.pos };
    } else if (prev.pos !== p.pos) moving = true;
  }
  if (moving && !moveTimer) moveTimer = setTimeout(stepMoves, MOVE_STEP_MS);
}
function stepMoves() {
  moveTimer = null;
  if (!S?.players) return;
  if (audioCtx?.state === "running" && audioCtx.currentTime < diceSoundEnd) {
    moveTimer = setTimeout(stepMoves, Math.ceil((diceSoundEnd - audioCtx.currentTime) * 1000));
    return;
  }
  const visibleTrack = (spectating() ? viewedPlayer() : me())?.track || "rat";
  let more = false;
  for (const p of S.players) {
    const s = shownPos[p.id];
    if (!s || s.track !== (p.track || "rat") || s.pos === p.pos) continue;
    s.pos = (s.pos + 1) % trackLength(s.track);
    if (S.status === "playing" && s.track === visibleTrack) {
      playSound("step");
      if (s.pos === p.pos && s.track === "rat") {
        const space = META.ratBoard[s.pos];
        if (space === "child") playSound("fireworks");
        else if (space === "jobloss") playSound("jobloss");
      }
    }
    if (s.pos !== p.pos) more = true;
  }
  render();
  if (more) moveTimer = setTimeout(stepMoves, MOVE_STEP_MS);
}

function boardTokens(players) {
  if (!players.length) return null;
  const priority = (p) => p.id === ME ? 0 : p.id === S.turn ? 1 : 2;
  const ordered = [...players].sort((a, b) => priority(a) - priority(b));
  const shown = ordered.slice(0, players.length > 3 ? 2 : 3);
  const hidden = ordered.slice(shown.length);
  const otherNames = hidden.map((p) => p.name).join(", ");
  return h("div", { class: "tokens" },
    shown.map((p) => h("span", {
      class: "board-token" + (p.id === ME ? " mine" : "") + (p.id === S.turn ? " turn-token" : ""),
      style: { "--token-color": p.color }, role: "img",
      "aria-label": `${p.name}${p.id === ME ? " (내 말)" : ""}${p.id === S.turn ? " (현재 차례)" : ""}`, title: p.name,
    }, p.id === ME && "나")),
    hidden.length > 0 && h("span", { class: "token-count", title: otherNames, role: "img",
      "aria-label": `외 ${hidden.length}명 ${otherNames}` }, `+${hidden.length}`),
  );
}

function boardDecks() {
  const rollId = S.rollId;
  const decks = [["market", "시장"], ["spend", "소비"], ["small", "작은 기회"], ["big", "큰 기회"]];
  return h("div", { class: "track-decks", role: "group", "aria-label": "카드 더미" },
    decks.map(([deck, label]) => h("button", {
      id: `deck-${deck}`, type: "button", class: "btn deck-button", disabled: S.status !== "playing",
      onclick: () => send("drawCard", { deck, rollId }),
    }, label)));
}

function isRealEstateOffer(card) {
  return card?.type === "asset" && META.realEstateKinds.includes(card.kind);
}

function boardView(m, myTurn) {
  const track = m.track || "rat";
  const fast = track === "fast";
  const spaces = fast ? META.fastBoard : META.ratBoard;
  const tiles = spaces.map((sp) => boardSpace(sp, fast));
  const players = S.players.filter((p) => (p.track || "rat") === track);
  const slots = spaces.length + (spaces.length % 2);
  const compactRows = slots / 2 - 2;
  const compactCells = perimeter(4, compactRows);
  // 패스트트랙을 넓게 펼칠 때(오른쪽 재무 칸이 보드 안으로 들어간 화면)는 가로 칸을 더 많이 둔다.
  const wideColumns = fast && WIDE_FAST.matches ? Math.min(WIDER_FAST.matches ? 12 : 10, Math.floor(slots / 2) - 2)
    : Math.min(8, Math.floor(slots / 4) + 1);
  const wideRows = slots / 2 + 2 - wideColumns;
  const fastCells = fast ? perimeter(wideColumns, wideRows) : null;
  const heading = fast ? "패스트트랙" : "쳇바퀴";
  const card = S.card;
  const canEndTurn = ["end", "dealDone", "market", "fastAction"].includes(S.phase)
    || (S.phase === "deal" && (card?.type === "stock" || isRealEstateOffer(card)));
  return h("section", { class: `track-panel track-${track}`, "aria-labelledby": "track-heading" },
    h("header", { class: "track-header" },
      h("div", { class: "track-title" },
        h("h2", { id: "track-heading" }, heading),
        !fast && S.status === "playing" && !spectating() &&
          h("button", { id: "claim-payday", type: "button", class: "btn good", onclick: () => {
            // 직접 계산 모드에서는 월급 계산 창을 띄운다
            if (manualCalc()) { paydayModal = { had: S.paydayCount > 0 && S.turn === ME }; render();
              const box = document.getElementById("calcAnswer");
              box?.focus({ preventScroll: true }); document.getElementById("calc-box")?.scrollIntoView({ block: "nearest" }); }
            else send("claimPayday");
          } }, "월급 수령"),
      ),
      h("button", {
        type: "button", class: "track-location", title: "보드에서 내 말 찾기",
        onclick: () => {
          const tile = document.getElementById("my-board-space");
          tile?.focus({ preventScroll: true });
          tile?.scrollIntoView({ block: "center", inline: "nearest" });
        },
      },
        h("span", {}, spectating() ? `${m.name} 위치` : "내 위치"), h("span", {}, ": "), h("strong", {}, tiles[m.pos].label),
        h("span", {}, spectating() ? `${m.name} 칸` : "내 칸"), h("span", {}, ": "), h("strong", {}, `${m.pos + 1}/${spaces.length}칸`)),
    ),
    h("div", { class: "track-board", style: { "--compact-rows": compactRows, "--wide-columns": wideColumns, "--wide-rows": wideRows } },
      h("div", { class: "track-hub" },
        h("div", { class: "board-roll" },
          h("div", { class: "board-dice-slot" }, boardDice(m, myTurn)),
          h("button", {
            id: "end-turn", type: "button", class: "btn primary",
            disabled: !myTurn || !canEndTurn || Boolean(S.stockTrade?.waiting.length) || Boolean(S.calcChecks?.[S.turn]),
            onclick: () => send("endTurn"),
          }, "차례 끝내기")),
        !fast && boardDecks(),
        h("section", {
          id: "board-activity", class: "center", tabindex: 0, "aria-label": "카드와 차례 진행",
          "data-activity-key": [S.code, S.turn, S.rollId, S.phase].join(":"),
        }, centerView(myTurn)),
        fast && h("div", { class: "hub-statement" }, fastStatement(m)),
        // 패스트트랙 거래 기록: 넓은 화면에서는 주사위·진행 칸 바로 아래(CSS 격자로 배치),
        // 세로로 쌓이는 좁은 화면에서는 맨 아래
        fast && h("section", { class: "panel fs hub-ledger", "aria-labelledby": "fast-ledger-heading" },
          h("h3", { id: "fast-ledger-heading" }, "거래 기록"), ledgerList(m, 6)),
      ),
      h("ol", { class: "track-spaces", role: "list", "aria-label": `${heading} 칸 순서` },
        tiles.map(({ type, label, sub }, i) => {
          const angle = 2 * Math.PI * i / spaces.length;
          const [compactRow, compactCol] = compactCells[i];
          const [row, col] = fast ? fastCells[i] : [null, null];
          const tokens = players.filter((p) => shownSpot(p) === i);
          const owner = fast && S.fastOwned[String(i)];
          const myDream = fast && type === "dream" && spaces[i].dream === m.dream;
          const myPosition = i === m.pos;
          return h("li", {
            id: myPosition ? "my-board-space" : null, tabindex: myPosition ? -1 : null,
            "aria-current": myPosition ? "location" : null,
            class: `space sp-${type}` + (tokens.some((p) => p.id === S.turn) ? " here" : "")
              + (myPosition ? " my-position" : "") + (myDream ? " mydream" : ""),
            style: {
              "--tile-x": `${50 + 43.5 * Math.sin(angle)}%`, "--tile-y": `${50 - 43.5 * Math.cos(angle)}%`,
              "--tile-row": row, "--tile-col": col, "--compact-row": compactRow, "--compact-col": compactCol,
            },
            title: `${i + 1}번 칸 · ${label}`,
          },
          h("div", { class: "space-details" },
            h("span", { class: "label" }, label),
            sub && h("span", { class: "sub" }, sub),
            myDream && h("span", { class: "tile-note" }, "내 꿈"),
            owner && h("span", { class: "tile-note" }, `${pname(owner)} 소유`)),
          h("div", { class: "space-pawns" }, boardTokens(tokens)));
        }),
      ),
    ),
  );
}

function diceView() {
  if (!S.dice || !S.dice.length) return null;
  const key = S.code + ":" + S.rollId;
  const animate = key !== lastDiceKey;
  lastDiceKey = key;
  return h("div", { class: "dice" }, S.dice.map((d) => h("div", { class: "die" + (animate ? " roll" : "") }, d)));
}

function boardDice(m, myTurn) {
  if (!myTurn || S.phase !== "roll") return diceView();
  if (m.track === "fast") {
    return h("button", { class: "btn primary", "aria-label": "주사위 굴리기 (2개)", onclick: () => send("roll") },
      "🎲 주사위 굴리기", h("span", { class: "roll-full-label" }, " (2개)"));
  }
  if (m.charityTurns > 0) {
    return h("div", { class: "board-roll-options", role: "group", "aria-label": "주사위 개수 선택" },
      [1, 2].map((count) => h("button", {
        class: "btn primary", "aria-label": `주사위 ${count}개 굴리기`,
        onclick: () => send("roll", { dice: count }),
      }, `${count}개`, h("span", { class: "roll-full-label" }, " 굴리기"))));
  }
  return h("button", { class: "btn primary", onclick: () => send("roll", { dice: 1 }) }, "🎲 주사위 굴리기");
}

function priceRange([low, high]) {
  return low === high ? won(low) : `${won(low)} ~ ${won(high)}`;
}

function cardView(c) {
  if (!c) return null;
  const kindLabel = { small: "작은 기회", big: "큰 기회", market: "시장 소식", spend: "소비", fast: "패스트트랙" }[c.deck];
  let title = "", summary = null, body = null, rows = [], note = null;
  if (c.type === "stock") {
    title = `${META.stocks[c.symbol]} 주식`;
    summary = h("p", { class: "card-summary" },
      h("strong", {}, `주당 ${won(c.price)}`),
      c.sellOnly && h("span", { class: "badge" }, "매도 전용"));
    body = c.text;
    rows = [["종목 코드", c.symbol], ["배당 수익률", "0%"]];
    const range = c.referenceRange || META.stockPriceRanges?.[c.symbol];
    if (range) rows.push([c.referenceRange ? "통상 거래 범위" : "게임 내 거래 범위", priceRange(range)]);
    note = c.sellOnly ? "쳇바퀴에서 이 종목을 가진 참가자는 카드에 나온 가격으로 팔 수 있어요."
      : "카드를 뽑은 사람은 살 수 있고, 쳇바퀴에서 이 종목을 가진 사람은 누구나 같은 1주 가격에 팔 수 있어요.";
  } else if (c.type === "asset") {
    title = c.name; body = c.text;
    rows = [["가격", won(c.cost)], ["계약금", won(c.down)], ["대출", won(c.cost - c.down)], ["월 현금흐름", signed(c.cf)]];
    if (c.deck === "big" || c.deck === "small") {
      const annualReturn = c.down > 0
        ? (12 * c.cf / c.down).toLocaleString("ko-KR", { style: "percent", maximumFractionDigits: 1 })
        : "계약금 0원으로 계산 불가";
      rows.push(["계약금 기준 연 수익률", annualReturn]);
      const range = META.marketOfferRanges?.[c.kind];
      if (range) rows.push(["시장 카드 매각 제안가", priceRange(range)]);
    }
  } else if (c.type === "split" || c.type === "capitalReduction" || c.type === "delist") {
    const event = { split: "주식 분할", capitalReduction: "감자", delist: "상장 폐지" }[c.type];
    const holdings = { split: "2배", capitalReduction: "절반", delist: "0주" }[c.type];
    title = `${META.stocks[c.symbol]} ${c.name || event}`;
    summary = h("p", { class: "card-summary" }, h("strong", {}, `보유 주식 ${holdings}`));
    body = c.text;
    rows = [["거래 조건", "보유 수량에 자동 반영"]];
    if (c.type === "capitalReduction") note = "1주 미만으로 남는 수량은 버려요.";
  } else if (c.deck === "market") {
    body = c.text;
    const kind = META.kindNames[c.kind];
    const event = { offer: "매수 제안", boost: "수익 증가", repair: "수리비", none: "조용한 시장" }[c.type];
    title = kind ? `${kind} ${event}` : event;
    if (c.type === "offer") {
      rows = [["매각 대상", kind], ["제안가 (자산당)", won(c.price)]];
      note = "쳇바퀴에서 이 자산을 가진 참가자는 누구나 팔 수 있어요. 매각 대금에서 남은 대출 원금을 정산해요.";
    } else if (c.type === "boost") {
      rows = [["월 수입 증가 (자산당)", signed(c.amount)], ["적용 대상", "쳇바퀴의 모든 보유자"]];
    } else if (c.type === "repair") {
      rows = [["수리비 (자산당)", won(c.amount)], ["부담하는 사람", "카드를 뽑은 보유자"]];
    }
  } else if (c.deck === "spend") {
    title = c.name; rows = [["낸 돈", won(c.paid)]];
  } else if (c.deck === "fast") {
    if (c.type === "payday") title = "자유 월급날";
    else if (c.type === "invest") { title = c.name; rows = [["투자금", won(c.cost)], ["자유 현금흐름", "+" + won(c.cf)]]; }
    else if (c.type === "venture") {
      title = c.name; rows = [["투자금", won(c.cost)], ["성공 조건", `주사위 ${c.need} 이상`], ["성공하면", "+" + won(c.cf)]];
      if (c.roll) rows.push(["결과", `주사위 ${c.roll} → ${c.roll >= c.need ? "성공" : "실패"}`]);
    } else if (c.type === "dream") { title = "꿈: " + c.name; rows = [["가격", won(c.cost)]]; }
    else if (c.type === "crisis") title = "위기: " + c.name;
  }
  return h("div", { class: "card " + c.deck },
    h("div", { class: "kind" }, kindLabel), h("h3", {}, title), summary, body && h("div", {}, body),
    rows.length > 0 && h("dl", {}, rows.map(([k, v]) => [h("dt", {}, k), h("dd", {}, v)])),
    note && h("p", { class: "card-note muted small" }, note));
}

function automaticLoanAmount(cost, cash) {
  const unit = META.bankUnit;
  return Math.max(0, Math.ceil((cost - cash) / unit) * unit);
}

function loanNote(cost) {
  const loan = automaticLoanAmount(cost, me().cash);
  return loan > 0 ? ` · 대출 ${won(loan)} 자동` : "";
}

// 직접 계산 모드: 월급날 받을 돈, 자산을 산 뒤의 불로소득을 학생이 계산해 입력한다.
function calcBox(cur, myTurn) {
  if (!manualCalc()) return null;
  // 월급날은 따로 알려 주지 않는다: 학생이 스스로 「월급 수령」을 눌러 계산한다.
  // 여기서는 자산 구입 뒤 불로소득, 소비 뒤 현금, 빚 갚은 뒤 총지출을 묻는다.
  // 내 문제(빚 갚기는 내 차례가 아니어도 생긴다)가 먼저, 아니면 지금 차례인 사람의 문제를 보여 준다
  const mineCheck = S.calcChecks?.[ME];
  const who = mineCheck ? me() : cur;
  const check = mineCheck || (cur && S.calcChecks?.[cur.id]);
  if (!check) return null;
  myTurn = Boolean(mineCheck);
  const fbRaw = S.calcFeedback?.[who.id];
  const fb = fbRaw && fbRaw.kind === check.key ? fbRaw : null;
  const submit = () => {
    const answer = (inputs.calcAnswer || "").trim();
    if (!answer) return toast("계산한 금액을 입력하세요.", true);
    send("answerCalc", { answer });
    delete inputs.calcAnswer;
  };
  return h("div", { class: "calcbox", id: "calc-box" },
    h("h4", {}, myTurn ? check.question : `${who.name} 님이 계산하고 있어요: ${check.label}`),
    fb ? h("p", { class: "calc-feedback" }, fb.text) : h("p", {}, check.how),
    myTurn && h("form", { class: "row", onsubmit: (e) => { e.preventDefault(); submit(); } },
      input("calcAnswer", { inputmode: "decimal", placeholder: "금액 입력 (만원 단위)", "aria-label": "계산한 금액(만원)", autocomplete: "off" }),
      h("span", { class: "small" }, "만원"),
      h("button", { class: "btn primary", type: "submit" }, "확인")),
  );
}

// 직접 계산 모드: 「월급 수령」을 누르면 쳇바퀴 가운데 칸 안에 월급 계산 칸을 연다
let paydayModal = null;  // { had: 누른 순간 받을 월급이 있었는지 }
function paydayCalcBox(myTurn) {
  if (!paydayModal) return null;
  if (!manualCalc() || !myTurn || S.paused || (paydayModal.had && !S.paydayCount)) {
    paydayModal = null;  // 받았거나 차례가 끝나면 닫는다
    return null;
  }
  const close = () => { paydayModal = null; delete inputs.calcAnswer; render(); };
  const count = S.paydayCount;
  const fb = S.calcFeedback?.[ME]?.kind === "payday" ? S.calcFeedback[ME] : null;
  const submit = (e) => {
    e.preventDefault();
    const answer = (inputs.calcAnswer || "").trim();
    if (!answer) return toast("계산한 금액을 입력하세요.", true);
    send("claimPayday", { answer });
    delete inputs.calcAnswer;
  };
  if (!paydayModal.had) {
    return h("div", { class: "calcbox", id: "calc-box" },
      h("p", {}, "지금은 받을 월급이 없어요. 월급날 칸을 지나거나 도착한 차례에 눌러 주세요."),
      h("button", { class: "btn tiny", type: "button", onclick: close }, "닫기"));
  }
  return h("div", { class: "calcbox", id: "calc-box" },
    h("h4", {}, "💰 이번에 받을 돈은 얼마일까요?"),
    fb ? h("p", { class: "calc-feedback" }, fb.text)
      : h("p", {}, `손익계산서를 보고 총수입 − 총지출을 계산하세요.${count > 1 ? ` 월급날을 ${count}번 지났으니 × ${count}번 해요.` : ""}`),
    h("form", { class: "row", onsubmit: submit },
      input("calcAnswer", { inputmode: "decimal", placeholder: "금액 입력 (만원 단위)", "aria-label": "받을 돈(만원)", autocomplete: "off" }),
      h("span", { class: "small" }, "만원"),
      h("button", { class: "btn primary", type: "submit" }, "받기"),
      h("button", { class: "btn", type: "button", onclick: close }, "닫기")),
  );
}

function centerView(myTurn) {
  const m = me() || {};  // 관전 화면은 팔기 등 내 행동이 없다
  const cur = S.players.find((p) => p.id === S.turn);
  const c = S.card;
  const out = [];
  if (cur) {
    const turnLabel = myTurn ? "내 차례예요!" : `${cur.name} 님 차례`;
    out.push(h("div", { class: "turnline" },
      h("span", { class: "dot", style: { background: cur.color } }),
      h("span", { class: "turnline-name", title: turnLabel }, turnLabel),
      cur.isNpc && h("span", { class: "badge" }, "NPC"),
      cur.track === "fast" && h("span", { class: "badge fast" }, "패스트트랙")));
  }
  out.push(paydayCalcBox(myTurn), calcBox(cur, myTurn));
  out.push(cardView(c));

  // 쳇바퀴에서 자기 차례가 아니어도 할 수 있는 팔기
  if (m.track === "rat" && c && c.type === "stock" && ["deal", "dealDone"].includes(S.phase)) {
    const have = (m.stocks || {})[c.symbol] || 0;
    if (have > 0) {
      const qty = Number(inputs.sellQty || have);
      const validQty = Number.isInteger(qty) && qty > 0 && qty <= have;
      const tradeId = S.stockTrade?.id;
      const waitingOnMe = S.stockTrade?.waiting.includes(ME);
      out.push(h("div", { class: "sellbox", id: "stock-sale", tabindex: -1 },
        h("h4", {}, `내 ${META.stocks[c.symbol]} ${have.toLocaleString()}주 팔기`),
        waitingOnMe && h("p", { class: "small" },
          "상대는 내가 응답할 때까지 기다려요. ", h("b", { "data-stock-sale-clock": true }, stockSaleCountdown())),
        h("div", { class: "row" },
          input("sellQty", { type: "number", min: 1, max: have, placeholder: String(have), "aria-label": "팔 주식 수", style: { width: "110px" }, oninput: render }),
          h("button", {
            class: "btn good", disabled: !validQty,
            onclick: () => { send("sellStock", { qty, tradeId }); delete inputs.sellQty; },
          }, validQty ? `${won(qty * c.price)}에 팔기` : "팔기"),
          waitingOnMe && h("button", { class: "btn", onclick: () => send("skipStockSale", { tradeId }) }, "이번엔 안 팔기"),
        )));
    }
  }
  if (m.track === "rat" && c && c.deck === "market" && c.type === "offer" && S.phase === "market") {
    const mine = (m.assets || []).filter((a) => a.kind === c.kind);
    if (mine.length) {
      out.push(h("div", { class: "sellbox" }, h("h4", {}, "내 자산 팔기"),
        mine.map((a) => h("div", { class: "row", style: { marginBottom: "4px" } },
          h("span", {}, a.name, h("span", { class: "muted small" }, ` (상환할 원금 ${won(a.mortgage)} · 매각 후 월 현금흐름 변화 ${signed(-a.cf)})`)),
          h("button", { class: "btn tiny", onclick: () => send("sellAsset", { asset: a.id }) },
            `팔기 · 정산액 ${signed(c.price - a.mortgage)}`)))));
    }
  }

  if (S.status !== "playing") return out;
  if (!myTurn) return out;
  const A = [];
  switch (S.phase) {
    case "roll":
      if (m.charityTurns > 0) out.push(h("div", { class: "muted small" }, `기부 혜택이 ${m.charityTurns}번 남았어요.`));
      return out;
    case "drawCard":
      return out;
    case "deal":
      if (c.type === "stock") {
        const qty = Number(inputs.buyQty);
        const validQty = Number.isInteger(qty) && qty >= 1 && qty <= 100_000;
        const cost = validQty ? qty * c.price : 0;
        const loan = automaticLoanAmount(cost, m.cash);
        A.push(h("div", { class: "stock-buy" },
          input("buyQty", { type: "number", min: 1, max: 100_000, step: 1, placeholder: "주식 수", "aria-label": "살 주식 수", oninput: render }),
          h("button", { id: "buy-stock", class: "btn good", disabled: !validQty, onclick: () => send("buy", { qty }) }, "사기")),
          validQty && h("div", { class: "small" }, `매수 금액 ${won(cost)}${loan > 0 ? ` · 대출 ${won(loan)}` : ""}`),
          h("div", { class: "muted small" }, `현금으로 살 수 있는 최대: ${Math.max(0, Math.floor(Math.round(m.cash * 10_000) / Math.round(c.price * 10_000))).toLocaleString()}주`));
      } else if (isRealEstateOffer(c)) {
        const loan = automaticLoanAmount(c.down, m.cash);
        const label = loan > 0 ? `사기 (예상 자동 대출 ${won(loan)})` : "사기";
        A.push(h("div", { class: "row" },
          h("button", { class: "btn good big", onclick: () => send("buy") }, label)));
      } else {
        A.push(h("div", { class: "row" },
          h("button", { class: "btn good big", onclick: () => send("buy") }, `사기 (계약금 ${won(c.down)}${loanNote(c.down)})`),
          h("button", { class: "btn big", onclick: () => send("pass") }, "안 사기")));
      }
      break;
    case "charity": {
      const amt = Math.round(m.calc.income * 0.1);
      A.push(h("p", {}, `총수입의 10%(${won(amt)})를 기부하면 다음 3번은 주사위를 2개까지 굴릴 수 있어요.`),
        h("div", { class: "row" },
          h("button", { class: "btn good big", onclick: () => send("donate") }, `기부하기 (${won(amt)}${loanNote(amt)})`),
          h("button", { class: "btn big", onclick: () => send("skipCharity") }, "하지 않기")));
      break;
    }
    case "fastAction": {
      const label = c.type === "invest" ? "투자하기" : c.type === "venture" ? "투자하고 주사위 굴리기" : "🏆 꿈 이루기";
      A.push(h("button", { class: "btn good big", disabled: m.cash < c.cost, onclick: () => send("fastBuy") }, `${label} (${won(c.cost)})`),
        m.cash < c.cost && h("div", { class: "neg small" }, `현금이 ${won(c.cost - m.cash)} 부족해요.`));
      break;
    }
  }
  const waiting = S.stockTrade?.waiting.length || 0;
  if (waiting && c?.type === "stock" && ["deal", "dealDone"].includes(S.phase)) {
    A.push(h("div", { class: "muted small", role: "status" },
      `주식을 가진 참가자 ${waiting}명의 응답을 기다리는 중이에요. `,
      h("b", { "data-stock-sale-clock": true }, stockSaleCountdown())));
  }
  if (A.length) out.push(h("div", { class: "actions" }, A));
  return out;
}

// ── 계산 과정 보여 주기 ─────────────────────────────────
// 내 재무제표 숫자가 바뀌면 바뀐 줄을 잠깐 노랗게 표시하고 옆에 바뀐 양(+300만원 등)을 붙인다.
let flash = { key: null, changes: {}, until: 0 };
function noteLedger(state, you) {
  const watching = !state.players?.some((p) => p.id === you);
  const mine = watching && state.status === "playing" ? viewedPlayer(state) : state.players?.find((p) => p.id === you);
  const last = mine?.ledger?.at(-1);
  const key = `${state.code}:${mine?.id}`;
  if (!last) { flash = { key, seen: 0, changes: {}, until: 0 }; return; }
  if (flash.key !== key) { flash = { key, seen: last.n, changes: {}, until: 0 }; return; }  // 새로고침 직후에는 표시 안 함
  if (last.n <= flash.seen) return;
  const changes = {};
  for (const entry of mine.ledger.filter((e) => e.n > flash.seen)) {
    for (const c of entry.changes) changes[c.key] = (changes[c.key] || 0) + c.delta;
  }
  flash = { key, seen: last.n, changes, until: performance.now() + FLASH_MS };
  setTimeout(render, FLASH_MS + 50);
}
const FLASH_MS = 4000;
function flashOf(key) {
  if (performance.now() > flash.until || !(key in flash.changes)) return null;
  return flash.changes[key];
}
// 바뀐 숫자 칸: 노란 표시 + 바뀐 양
function figure(key, text, className = "", hidden = false) {
  if (hidden) return h("td", { class: "calc-hidden" }, "?");
  const delta = flashOf(key);
  // 바뀐 양은 원래 숫자 왼쪽에 붙여, 원래 숫자는 늘 같은 자리에 있게 한다.
  return h("td", { class: className + (delta != null ? " flash" : "") },
    delta != null && delta !== 0 && h("span", { class: "delta " + cls(delta) }, signed(delta)), text);
}
// 요약 칸(현금 등): 바뀐 양은 원래 숫자 왼쪽에
function summaryItem(key, label, text, ddClass = "", hidden = false) {
  if (hidden) return h("div", {}, h("dt", {}, label), h("dd", { class: "calc-hidden" }, "직접 계산"));
  const delta = flashOf(key);
  return h("div", { class: delta != null ? "flash" : "" }, h("dt", {}, label),
    h("dd", { class: "num " + ddClass }, delta ? h("span", { class: "delta" }, signed(delta)) : null, text));
}
function stackItem(key, label, text, ddClass = "") {
  const delta = flashOf(key);
  return h("div", { class: delta != null ? "flash" : "" },
    h("dt", {}, label, delta ? h("span", { class: "delta" }, signed(delta)) : null),
    h("dd", { class: "num " + ddClass }, text));
}
function ledgerPanel(m) {
  return h("section", { class: "panel fs ledger", "aria-labelledby": "ledger-heading" },
    h("h3", { id: "ledger-heading" }, "거래 기록", h("span", { class: "muted small" }, "최근 것이 위")),
    ledgerList(m));
}
function ledgerList(m, limit = LEDGER_SHOW) {
  const entries = (m.ledger || []).slice(-limit).reverse();
  return entries.length ? h("ol", { class: "ledger-list" }, entries.map((e) => h("li", {},
      h("div", { class: "ledger-title" }, h("b", {}, `${e.n}. `), e.title),
      h("div", { class: "ledger-changes" }, e.changes.filter((c) => !calcHidden(m, c.key)).map((c) =>
        h("span", { class: "chip " + (c.key === "expenses" || c.key === "debt" ? cls(-c.delta) : cls(c.delta)) },
          `${c.label} ${signed(c.delta)} → ${won(c.after)}`))),
    ))) : h("p", { class: "muted small" }, "아직 돈이 오간 기록이 없어요.");
}
const LEDGER_SHOW = 40;

function statement(m) {
  const k = m.calc;
  const pct = k.expenses ? Math.min(100, (k.passive / k.expenses) * 100) : 0;
  const assetRows = (m.assets || []).map((a) => h("tr", { class: "sub" }, h("td", {}, a.name), h("td", { class: cls(a.cf) }, signed(a.cf))));
  const loanRows = Object.entries(m.loans || {}).map(([key, l]) => h("tr", { class: "sub" }, h("td", {}, META.loanNames[key]), h("td", {}, won(l.pay))));
  const summaryPanel = h("div", { class: "panel fs" },
    h("h3", {}, spectating() ? `${m.name} 님 재무제표` : "내 재무제표", h("span", { class: "muted small" }, m.jobName)),
    // 현금과 월급날 받는 돈을 표의 한 행에 나란히 보여 준다. 가운데 세로선이 정확히 반(50:50)에 온다.
    h("dl", { class: "fs-summary" },
      calcHidden(m, "cash") ? h("div", {}, h("dt", {}, "현금"), h("dd", { class: "calc-hidden" }, "?"))
        : summaryItem("cash", "현금", won(m.cash)),
      summaryItem("cashflow", "월급날 받는 돈", signed(k.cashflow), cls(k.cashflow), calcHidden(m, "cashflow"))),
    h("div", { class: "section" }, `탈출까지: 불로소득 ${calcHidden(m, "passive") ? "?" : won(k.passive)} / 총지출 ${calcHidden(m, "expenses") ? "?" : won(k.expenses)}`),
    h("div", { class: "progress" }, h("div", { style: { width: pct + "%" } })),
  );
  // 손익계산서와 대차대조표는 '은행'처럼 각각 따로 된 칸으로 보여 준다.
  const incomePanel = h("section", { class: "panel fs", "aria-labelledby": "income-heading" },
    h("h3", { id: "income-heading" }, "손익계산서 (한 달)"),
    h("div", { class: "fs-cols" },
      // 총수입·총지출을 맨 위에 두고, 그 아래에 항목을 보여 준다.
      h("table", { class: "fs-col", "aria-label": "수입" },
        h("tr", { class: "total" }, h("td", {}, "총수입"), figure("income", won(k.income), "", calcHidden(m, "income"))),
        h("tr", {}, h("td", {}, "월급"), h("td", {}, won(m.salary))),
        h("tr", {}, h("td", {}, "불로소득"), figure("passive", won(k.passive), cls(k.passive), calcHidden(m, "passive"))),
        assetRows,
      ),
      h("table", { class: "fs-col", "aria-label": "지출" },
        h("tr", { class: "total" }, h("td", {}, "총지출"), figure("expenses", won(k.expenses), "", calcHidden(m, "expenses"))),
        h("tr", {}, h("td", {}, "세금"), h("td", {}, won(m.tax))),
        h("tr", {}, h("td", {}, "생활비"), h("td", {}, won(m.living))),
        m.children > 0 && h("tr", {}, h("td", {}, `양육비 (자녀 ${m.children}명 × ${won(m.childCost)})`), h("td", {}, won(m.children * m.childCost))),
        loanRows.length > 0 && h("tr", {}, h("td", {}, "대출 상환"), h("td", {}, won(Object.values(m.loans).reduce((s, l) => s + l.pay, 0)))),
        loanRows,
        m.bankLoan > 0 && h("tr", {}, h("td", {}, "은행 대출 이자"), h("td", {}, won(k.bankInterest))),
      ),
    ),
  );
  const balancePanel = h("section", { class: "panel fs", "aria-labelledby": "balance-heading" },
    h("h3", { id: "balance-heading" }, "대차대조표"),
    h("div", { class: "fs-cols balance-cols" },
      h("table", { class: "fs-col", "aria-label": "자산" },
        h("tr", {}, h("td", { colspan: 2 }, h("b", {}, "자산"))),
        Object.entries(m.stocks || {}).map(([sym, n]) => h("tr", { class: "sub" }, h("td", {}, META.stocks[sym]), h("td", {}, `${n.toLocaleString()}주`))),
        (m.assets || []).map((a) => h("tr", { class: "sub" }, h("td", {}, a.name), h("td", {}, `산 값 ${won(a.cost)}`))),
        !Object.keys(m.stocks || {}).length && !(m.assets || []).length && h("tr", { class: "sub" }, h("td", { colspan: 2 }, "아직 자산이 없어요")),
      ),
      h("table", { class: "fs-col", "aria-label": "부채" },
        h("tr", {}, h("td", { colspan: 2 }, h("b", {}, "부채"))),
        Object.entries(m.loans || {}).map(([key, l]) => h("tr", { class: "sub" },
          h("td", {}, META.loanNames[key], " ",
            !spectating() && h("button", { class: "btn tiny", disabled: m.cash < l.debt || S.status !== "playing", title: m.cash < l.debt ? "현금이 부족해요" : "", onclick: () => confirm(`${META.loanNames[key]} ${won(l.debt)}을 모두 갚을까요? 월 지출이 ${won(l.pay)} 줄어요.`) && send("repay", { loan: key }) }, "갚기")),
          h("td", {}, won(l.debt)))),
        (m.assets || []).filter((a) => a.mortgage > 0).map((a) => h("tr", { class: "sub" }, h("td", {}, `${a.name} 대출`), h("td", {}, won(a.mortgage)))),
        h("tr", { class: "sub" }, h("td", {}, "은행 대출"), h("td", {}, won(m.bankLoan))),
      ),
    ),
  );
  return [summaryPanel, incomePanel, balancePanel, ledgerPanel(m)];
}

function bankView(m) {
  const unit = META.bankUnit;
  return h("section", { class: "panel bank", "aria-labelledby": "bank-heading" },
    h("h3", { id: "bank-heading", class: "bank-head" }, "🏦 은행",
      h("span", { class: "muted small" }, `${won(unit)} 단위. 월 이자 ${Math.round(META.bankRate / unit * 100)}%`)),
    h("div", { class: "bank-controls" },
      input("bankAmt", { type: "number", min: unit, step: unit, placeholder: String(unit), "aria-label": "대출·상환 금액 (만원)", style: { width: "120px" } }),
      h("button", { class: "btn", onclick: () => send("borrow", { amount: Number(inputs.bankAmt || unit) }) }, "빌리기"),
      h("button", { class: "btn", disabled: !m.bankLoan, onclick: () => send("repay", { loan: "bank", amount: Number(inputs.bankAmt || unit) }) }, "갚기")),
  );
}

function fastStatement(m) {
  const f = m.fast;
  const gain = f.cf - f.start;
  const goal = f.start + META.fastGoal;
  const d = dreamOf(m.dream);
  const summary = h("div", { class: "panel fs" },
    h("h3", {}, "패스트트랙", h("span", { class: "badge fast" }, "탈출 성공")),
    // 쳇바퀴 재무제표와 같이 현금과 자유 현금흐름을 표의 한 행에 50:50으로 나란히 보여 준다.
    // 패스트트랙은 처음부터 두 줄: 윗줄에 이름(바뀌면 그 오른쪽에 바뀐 양), 아랫줄에 금액
    h("dl", { class: "fs-summary fs-stack" },
      stackItem("cash", "현금", won(m.cash)),
      stackItem("fastcf", "자유 현금흐름", won(f.cf), "pos")),
    h("div", { class: "section" }, `현금흐름 승리: 초기 수입에서 ${won(META.fastGoal)} 이상 늘리기`),
    h("table", {}, h("tbody", {},
      h("tr", {}, h("td", {}, "초기 패스트트랙 수입"), h("td", {}, won(f.start))),
      h("tr", {}, h("td", {}, "투자로 늘어난 수입"), h("td", {}, signed(gain))),
      h("tr", {}, h("td", {}, "승리에 필요한 수입"), h("td", {}, won(goal))),
      h("tr", { class: "total" }, h("td", {}, "목표까지 남은 금액"), h("td", {}, won(Math.max(0, goal - f.cf)))),
    )),
    h("div", { class: "progress gold" }, h("div", { style: { width: Math.min(100, (gain / META.fastGoal) * 100) + "%" } })),
    h("div", { class: "section" }, `꿈 승리: '${d.name}' 칸에 도착해 ${won(d.cost)} 내기`),
    h("div", { class: "progress gold" }, h("div", { style: { width: Math.min(100, (m.cash / d.cost) * 100) + "%" } })),
  );
  // 투자 기록은 따로 된 칸으로 보여 준다
  const investPanel = h("section", { class: "panel fs fast-invests", "aria-labelledby": "fast-invest-heading" },
    h("h3", { id: "fast-invest-heading" }, "패스트트랙 투자 기록"),
    f.invests.length ? h("table", { class: "investments", "aria-label": "패스트트랙 투자 기록" },
      h("thead", {}, h("tr", {}, h("th", { scope: "col" }, "투자"), h("th", { scope: "col" }, "수입 증가"), h("th", { scope: "col" }, "투자 후 수입"))),
      h("tbody", {}, f.invests.map(({ name, gain, total }) =>
        h("tr", {}, h("td", {}, name), h("td", {}, signed(gain)), h("td", {}, won(total))))),
    ) : h("p", { class: "muted small" }, "아직 없어요"),
  );
  return [summary, investPanel];
}

function playerCardsView() {
  const stat = (label, value, tone) => h("div", {}, h("dt", {}, label), h("dd", { class: tone }, value));
  return h("section", { class: "player-rail", "aria-labelledby": "players-heading" },
    h("h2", { id: "players-heading" }, "플레이어"),
    h("ul", { class: "player-cards" }, S.players.map((p) => {
      const k = p.calc;
      const fast = p.track === "fast";
      const progress = fast ? (p.fast.cf - p.fast.start) / META.fastGoal : k.expenses ? k.passive / k.expenses : 0;
      const current = p.id === S.turn;
      return h("li", { class: "panel player-card" + (current ? " current" : "") },
        h("div", { class: "row player-card-name" },
          h("span", { class: "dot", style: { background: p.color } }), h("b", {}, p.name),
          p.id === ME && h("span", { class: "muted small" }, "(나)"),
          current && h("span", { class: "badge" }, "현재 차례")),
        h("div", { class: "row player-card-meta" },
          h("span", { class: "muted" }, p.jobName),
          p.id === S.hostId && h("span", { class: "badge" }, "방장"),
          p.isNpc && h("span", { class: "badge" }, "NPC"),
          fast && h("span", { class: "badge fast" }, "패스트트랙"),
          p.skipTurns > 0 && h("span", { class: "badge off" }, `쉼 ${p.skipTurns}`),
          !p.connected && h("span", { class: "badge off" }, "연결 안 됨")),
        h("dl", { class: "player-card-stats num" },
          stat("현금", calcHidden(p, "cash") ? "?" : won(p.cash)),
          fast ? stat("패스트트랙 수입", won(p.fast.cf), "pos")
            : [calcHidden(p, "cashflow") ? stat("월급날 받는 돈", "직접 계산", "calc-hidden")
                 : stat("월급날 받는 돈", signed(k.cashflow), cls(k.cashflow)),
               stat("불로소득 / 총지출", `${calcHidden(p, "passive") ? "?" : won(k.passive)} / ${calcHidden(p, "expenses") ? "?" : won(k.expenses)}`)]),
        h("div", { class: "progress" + (fast ? " gold" : "") },
          h("div", { style: { width: Math.max(0, Math.min(100, progress * 100)) + "%" } })),
        // 방장(교사): 아무것도 하지 않는 참가자의 차례를 넘기거나 게임에서 내보낸다
        isHost() && S.status === "playing" && p.id !== S.hostId && h("div", { class: "row player-card-admin" },
          current && h("button", {
            class: "btn tiny", disabled: S.paused,
            onclick: () => confirm(`${p.name} 님 차례를 넘길까요?`) && send("forceSkip"),
          }, "차례 넘기기"),
          h("button", {
            class: "btn tiny warn",
            onclick: () => confirm(`${p.name} 님을 게임에서 내보낼까요? 내보내면 다시 들어올 수 없어요.`) && send("kick", { player: p.id }),
          }, "내보내기")));
    })));
}

function endOverlay() {
  const why = { escape: "쳇바퀴를 가장 먼저 탈출했어요!", dream: "꿈을 이뤘어요!", cashflow: "자유 현금흐름 목표를 달성했어요!", host: "방장이 게임을 끝냈어요." }[S.endReason];
  return h("div", { class: "overlay" }, h("div", { class: "panel" },
    h("h2", {}, S.winnerId ? `🏆 ${pname(S.winnerId)} 님 승리!` : "게임 끝"),
    h("p", {}, why),
    h("ol", { class: "rank" }, S.ranking.map((id, i) => {
      const p = S.players.find((x) => x.id === id);
      const k = p.calc || {};
      return h("li", { class: id === S.winnerId ? "win" : "" },
        h("span", { class: "n" }, i + 1), h("span", { class: "dot", style: { background: p.color } }),
        h("b", {}, p.name), h("span", { class: "muted small" }, p.jobName),
        h("span", { class: "small num", style: { marginLeft: "auto" } },
          p.track === "fast" ? `자유 현금흐름 ${won(p.fast.cf)}`
            : [h("span", { class: "rank-line" }, `불로소득 ${won(k.passive)} / 지출 ${won(k.expenses)}`),
               h("span", { class: "rank-line" }, `부채 ${won(k.debt)} · 순자산 ${won(k.netWorth)}`)]));
    })),
    h("p", { class: "muted small" }, "순위: 우승자 → 패스트트랙에 간 사람 → 쳇바퀴에 남은 사람. 쳇바퀴에서는 불로소득 ÷ 총지출(탈출에 가까운 정도)이 높은 순서이고, 같으면 순자산(현금 + 자산 + 주식 − 부채)이 많은 순서예요."),
    h("p", { class: "muted small" }, "돌아보기: 누가 어떤 자산을 샀나요? 월급이 많은 직업이 꼭 유리했나요? 지출과 빚은 탈출에 어떤 영향을 줬나요?"),
    h("div", { class: "row" },
      isHost() ? h("button", { class: "btn primary", onclick: () => send("backToLobby") }, "대기실로 (다시 하기)")
        : h("span", { class: "muted" }, "방장이 다시 시작할 수 있어요."),
      h("button", { class: "btn", onclick: () => { endHidden = true; render(); } }, "보드 보기")),
  ));
}

// ── 시작 ──────────────────────────────────────────────
(async function main() {
  try { META = await api("/api/meta"); } catch (e) { $app.textContent = "서버에 연결할 수 없어요."; return; }
  const params = new URLSearchParams(location.search);
  const want = params.get("room");
  if (session && want && want.toUpperCase() !== session.code) saveSession(null);  // 다른 방 초대 주소로 들어온 경우
  if (pendingRoom && (session || (want && want.toUpperCase() !== pendingRoom.code))) saveRoomEntry(null);
  render();
  connect();
})();
