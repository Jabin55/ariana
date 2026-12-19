{
const CASES = window.CASES || [];
const MODES = {
  sc: { name: "판사", court: "대법원", full: "대법원 전원합의체", seats: 13, who: "대법관",
        blurb: "대법원 사건의 주심이 되어 하급심 판결을 확정할지 뒤집을지 결정합니다." },
  cc: { name: "헌법재판관", court: "헌법재판소", full: "헌법재판소 전원재판부", seats: 9, who: "재판관",
        blurb: "법률이 헌법에 맞는지, 대통령을 파면할지 — 헌법의 마지막 판단을 내립니다." }
};
const STEPS = ["사건 기록", "변론", "평의", "선고"];
const KEY = "beopdae-v1";
const PTS = { verdict: 10, maj: 5, dis: 2, off: 0 };
const TERMS = {
  "헌법불합치": "위헌이지만 법의 공백을 막으려고 국회가 고칠 때까지 효력을 유지",
  "단순위헌": "결정 즉시 조항의 효력이 사라짐",
  "기각": "심판할 수는 있지만 청구에 이유가 없음",
  "각하": "심판 요건을 갖추지 못해 본안 판단 없이 끝냄"
};

let saved = { rec: {} };
try { saved = JSON.parse(localStorage.getItem(KEY)) || saved; } catch (e) {}
const persist = () => { try { localStorage.setItem(KEY, JSON.stringify(saved)); } catch (e) {} };

let S = { view: "home", mode: null, form: null, kind: null, id: null, step: 0, rp: 0, maxStep: 0, v: null, r: null, order: null };

const app = document.getElementById("app");
const $ = (s, el = document) => el.querySelector(s);
const esc = s => String(s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const byMode = m => CASES.filter(c => c.mode === m);
const getCase = id => CASES.find(c => c.id === id);
// 대법원: 판결에 대한 상고(j)와 결정·명령에 대한 재항고(d)
const FORMS = [
  { f: "j", name: "판결", sub: "상고 사건", desc: "변론을 거쳐 소송의 결론(원고 승소·패소, 유죄·무죄 등)을 정하는 재판입니다. 판결에 불복하면 항소, 다시 상고해 대법원에 옵니다." },
  { f: "d", name: "결정·명령", sub: "재항고 사건", desc: "절차 문제나 신청(가압류, 성별 정정, 보호처분, 회생·파산 등)에 대해 법원이 내리는 재판입니다. 불복하면 항고, 다시 재항고해 대법원에 옵니다." }
];
// 헌법재판소 심판 종류: 사건번호의 부호(헌가·헌바·헌마·헌나·헌다·헌라)로 나눈다
const KINDS = {
  cc: [
    { k: "law", name: "위헌법률심판", codes: ["헌가"], desc: "재판 중인 법원이 그 재판에 적용할 법률이 헌법에 맞는지 헌법재판소에 묻습니다(위헌법률심판 제청). 사건번호 부호는 '헌가'입니다." },
    { k: "impeach", name: "탄핵심판", codes: ["헌나"], desc: "국회가 소추한 대통령·장관·법관 등 고위 공직자를 파면할지 결정합니다. 사건번호 부호는 '헌나'입니다." },
    { k: "party", name: "정당해산심판", codes: ["헌다"], desc: "정부가 청구하면, 정당의 목적이나 활동이 민주적 기본질서에 위배되는지 판단해 해산 여부를 결정합니다. 사건번호 부호는 '헌다'입니다." },
    { k: "dispute", name: "권한쟁의심판", codes: ["헌라"], desc: "국가기관이나 지방자치단체끼리 권한이 누구에게 있는지, 권한을 침해했는지 다툴 때 판단합니다. 사건번호 부호는 '헌라'입니다." },
    { k: "remedy", name: "헌법소원심판 (권리구제형)", codes: ["헌마"], desc: "공권력의 행사나 불행사로 기본권을 침해받은 국민이 직접 구제를 청구합니다(헌법재판소법 제68조 제1항). 사건번호 부호는 '헌마'입니다." },
    { k: "review", name: "헌법소원심판 (위헌심사형)", codes: ["헌바"], desc: "재판 중 법률의 위헌 여부 심판 제청을 신청했지만 법원이 받아들이지 않았을 때, 당사자가 직접 법률의 위헌 여부를 묻습니다(헌법재판소법 제68조 제2항). 사건번호 부호는 '헌바'입니다." }
],
  sc: [
    { k: "civil", form: "j", name: "민사", codes: ["다"], desc: "개인이나 기업 사이의 재산·계약·손해배상 등의 다툼입니다. 손해를 입었다며 배상을 청구하거나, 계약대로 이행하라고 요구하는 사건이 여기에 속합니다." },
    { k: "criminal", form: "j", name: "형사", codes: ["도"], desc: "검사가 기소한 피고인이 죄를 지었는지, 어떤 형벌을 내릴지 판단합니다. 증거를 어떻게 다룰지 같은 형사 절차도 여기서 다툽니다." },
    { k: "family", form: "j", name: "가사", codes: ["므"], desc: "이혼, 친자관계, 재산분할 등 가족과 신분에 관한 소송입니다. 가정법원이 1심을 맡습니다." },
    { k: "admin", form: "j", name: "행정", codes: ["두"], desc: "국민이 국가나 지방자치단체, 공공기관의 처분이 위법하다며 취소 등을 구하는 사건입니다. 행정법원이 1심을 맡습니다." },
    { k: "patent", form: "j", name: "특허", codes: ["후"], desc: "특허·실용신안·디자인·상표의 등록과 효력을 둘러싼 다툼입니다. 특허심판원의 심결에 불복하면 특허법원을 거쳐 대법원으로 갑니다." },
    { k: "election", form: "j", name: "선거", codes: ["수", "우"], desc: "선거나 당선의 효력을 다투는 소송입니다. 대통령·국회의원 선거 소송은 대법원이 처음이자 마지막으로 재판합니다." },
    { k: "civil-d", form: "d", name: "민사", codes: ["마"], desc: "가압류·가처분, 강제집행, 소송 절차 등에 관한 법원의 결정·명령에 불복한 사건입니다. 민사 판결에 대한 상고(다)와 부호가 다릅니다." },
    { k: "criminal-d", form: "d", name: "형사", codes: ["모"], desc: "구속, 압수·수색, 재심 청구 등 형사 절차에서 법원이 내린 결정에 불복한 사건입니다." },
    { k: "family-d", form: "d", name: "가사", codes: ["스"], desc: "가족관계등록부 정정, 성·본 변경, 후견, 친권 등에 관해 가정법원이 내린 결정에 불복한 사건입니다." },
    { k: "admin-d", form: "d", name: "행정", codes: ["무"], desc: "행정처분의 집행정지 신청 등에 관해 법원이 내린 결정에 불복한 사건입니다." },
    { k: "protect-d", form: "d", name: "보호 (소년·가정·아동)", codes: ["트"], desc: "죄를 지은 소년, 가정폭력·아동학대 행위자에게 형벌 대신 보호처분을 내리는 사건입니다. 소년법 등에 따르며 가사사건과는 근거 법률이 다릅니다." },
    { k: "insolvency-d", form: "d", name: "도산 (회생·파산)", codes: [], desc: "빚을 갚기 어려운 개인이나 기업의 회생·파산·면책에 관한 결정에 불복한 사건입니다." }
  ]
};
// 사건번호의 부호(헌가·다·도·므 등)로 심판·사건 종류를 나눈다
const kindOf = c => { if (c.cat) return c.cat; const m = String(c.no).match(c.mode === "cc" ? /(헌[가-힣])/ : /\d+([가-힣]+)\d/); return m ? (KINDS[c.mode].find(K => K.codes.includes(m[1])) || {}).k : null; };
const kindObj = c => KINDS[c.mode].find(K => K.k === kindOf(c)) || {};
const inScope = c => c.mode === S.mode && (S.kind ? kindOf(c) === S.kind : !S.form || kindObj(c).form === S.form);

function stats(m) {
  const list = byMode(m);
  let done = 0, hit = 0, pts = 0;
  list.forEach(c => { const r = saved.rec[c.id]; if (r) { done++; pts += r.pts; if (r.hit) hit++; } });
  const max = list.length * (PTS.verdict + PTS.maj);
  return { total: list.length, done, hit, pts, max };
}
function rank(m) {
  const s = stats(m);
  if (!s.done) return "수습";
  const p = s.pts / (s.done * (PTS.verdict + PTS.maj));
  const title = m === "cc" ? ["수습 연구관", "헌법연구관", "헌법재판관", "헌법의 수호자"] : ["사법연수생", "판사", "부장판사", "대법관"];
  return title[p >= .9 ? 3 : p >= .7 ? 2 : p >= .45 ? 1 : 0];
}

/* ── 그림: 법대(재판관 의자와 책상) ── */
function benchSVG(n) {
  const W = 640, gap = W / (n + 1), cw = Math.min(46, gap * .72);
  let chairs = "", plates = "";
  for (let i = 1; i <= n; i++) {
    const x = gap * i, mid = i === Math.ceil(n / 2);
    const h = mid ? 150 : 132;
    chairs += `<g><rect x="${x - cw / 2}" y="${236 - h}" width="${cw}" height="${h}" rx="${cw / 2.6}" fill="#1a0716"/>` +
      `<rect x="${x - cw / 2 + 5}" y="${244 - h}" width="${cw - 10}" height="${h - 40}" rx="${cw / 3.4}" fill="#2a0c23"/></g>`;
    plates += `<rect x="${x - cw / 2 + 2}" y="214" width="${cw - 4}" height="10" rx="2" fill="#f3e6ee" opacity=".85"/>`;
  }
  return `<svg class="bench" viewBox="0 0 ${W} 330" role="img" aria-label="재판관 ${n}명이 앉는 법대">
    <circle cx="320" cy="58" r="40" fill="none" stroke="#f3e6ee" stroke-opacity=".35" stroke-width="2"/>
    <circle cx="320" cy="58" r="28" fill="none" stroke="#d0312d" stroke-width="3"/>
    <path d="M304 52h32M320 40v36M306 66h28" stroke="#f3e6ee" stroke-width="3" stroke-linecap="round"/>
    ${chairs}
    <rect x="10" y="226" width="620" height="16" rx="3" fill="#f3e6ee"/>
    <rect x="22" y="242" width="596" height="78" fill="#54203f"/>
    <path d="M22 262h596M22 300h596" stroke="#3a1430" stroke-width="2"/>
    ${plates}
    <g transform="translate(470 180) rotate(-6)"><rect width="70" height="44" rx="2" fill="#fff"/>
      <path d="M8 10h40M8 18h46M8 26h30" stroke="#b9adb5" stroke-width="2.5"/>
      <circle cx="54" cy="32" r="9" fill="none" stroke="#d0312d" stroke-width="3"/></g>
  </svg>`;
}
const ICON = {
  sc: `<svg viewBox="0 0 32 32" aria-hidden="true"><path d="M16 5v22M8 27h16M6 11h20" stroke="#fff" stroke-width="2.2" stroke-linecap="round"/><path d="M6 11l-4 8h8zM26 11l-4 8h8z" fill="none" stroke="#fff" stroke-width="2" stroke-linejoin="round"/></svg>`,
  cc: `<svg viewBox="0 0 32 32" aria-hidden="true"><path d="M4 12L16 5l12 7z" fill="#fff"/><path d="M8 14v10M13 14v10M19 14v10M24 14v10" stroke="#fff" stroke-width="2.4"/><path d="M4 27h24" stroke="#fff" stroke-width="2.6" stroke-linecap="round"/></svg>`
};

/* ── 화면 ── */
function viewHome() {
  const roles = ["sc", "cc"].map(m => {
    const s = stats(m), M = MODES[m];
    return `<button class="role" data-mode="${m}">
      <span class="ic">${ICON[m]}</span>
      <b>${M.name}로 앉기</b>
      <small>${m === "sc" ? "대법원 전원합의체·소부" : M.full} · 실제 사건 ${s.total}건${s.done ? ` · ${s.done}건 선고 완료` : ""}</small>
      <div class="bar" aria-hidden="true"><i style="width:${s.total ? s.done / s.total * 100 : 0}%"></i></div>
    </button>`;
  }).join("");
  return `<section class="hero"><div class="wrap">
      <div>
        <h1><img class="mark" src="logo.svg" alt="">법대에 앉다</h1>
        <p class="lead">실제 대법원 판결과 헌법재판소 결정 ${CASES.length}건. 사건 기록을 읽고, 양측의 변론을 듣고, 당신의 결론을 선고하세요. 그다음 실제 법정이 어떻게 판단했는지 확인합니다.</p>
        <div class="roles">${roles}</div>
      </div>
      <div class="art">${benchSVG(9)}</div>
    </div></section>
    <section class="wrap how">
      <h2>한 사건은 네 단계로 진행됩니다</h2>
      <div class="steps">
        <div><b>사건 기록</b><span>관련 법조문을 먼저 읽고, 다음 화면에서 사건 개요와 쟁점을 검토합니다.</span></div>
        <div><b>변론</b><span>청구인·원고와 상대방의 주장을 비교합니다.</span></div>
        <div><b>평의</b><span>결론(주문)과 그 핵심 이유를 고릅니다.</span></div>
        <div><b>선고</b><span>실제 주문, 의견 분포, 다수·반대의견을 확인합니다.</span></div>
      </div>
      <p class="hint" style="margin-top:18px">채점: 결론이 실제와 같으면 ${PTS.verdict}점, 이유가 다수의견 논리면 ${PTS.maj}점, 반대·소수 측 논리면 ${PTS.dis}점.</p>
      <p class="note">사건 내용은 수업용으로 요약·단순화했으며, 일부 표현은 판결문을 쉽게 풀어 쓴 것입니다. 사건번호, 선고일, 주문, 의견 분포는 2026년 12월 국가법령정보센터의 판결·결정 원문이나 판례 요약과 대조했고, 원문으로 확인되지 않은 인원수는 싣지 않았습니다. 정확한 내용은 <a href="https://www.law.go.kr" target="_blank" rel="noopener">국가법령정보센터</a>에서 사건번호로 판결·결정 원문을 확인하세요. 기록은 이 브라우저에만 저장됩니다.</p>
    </section>`;
}

function viewDocket() {
  const m = S.mode, M = MODES[m], s = stats(m);
  const K = KINDS[m].find(x => x.k === S.kind);
  const cards = byMode(m).filter(inScope).map((c, i) => {
    const r = saved.rec[c.id];
    const badge = r ? (r.hit ? `<span class="badge ok">결론 일치 · ${r.pts}점</span>` : `<span class="badge no">결론 불일치 · ${r.pts}점</span>`) : `<span class="badge">미심리</span>`;
    return `<button class="card" data-case="${c.id}">
      <span class="n">제${i + 1}호 · ${esc(c.kind)}</span>
      <h3>${esc(c.title)}</h3>
      <span class="t">${esc(c.topic)}</span>
      ${badge}
    </button>`;
  }).join("");
  return `<section class="dhead"><div class="wrap">
      <div>${K ? `<button class="back" id="tokinds">← ${m === "cc" ? "심판" : "사건"} 종류 고르기</button>` : ""}<h1>${K ? (m === "sc" ? K.name + (K.form === "d" ? " 재항고 사건" : " 상고 사건") : K.name) : M.court + " 사건 목록"}</h1><p>${K ? esc(K.desc) : M.blurb}</p></div>
      <div class="stats">
        <div><b>${s.done}/${s.total}</b><span>선고한 사건</span></div>
        <div><b>${s.hit}</b><span>결론 일치</span></div>
        <div><b>${s.pts}</b><span>점수 (최대 ${s.max})</span></div>
        <div><b>${rank(m)}</b><span>현재 칭호</span></div>
      </div>
    </div></section>
    <section class="wrap"><div class="docket">${cards}</div>
    ${byMode(m).filter(inScope).some(c => saved.rec[c.id]) ? `<p class="hint" style="margin:-20px 0 30px"><button class="btn alt" id="reset">${K ? K.name : M.court} 기록 지우기</button></p>` : ""}
    </section>`;
}

function viewKinds() {
  const m = S.mode, s = stats(m), cc = m === "cc";
  const F = cc ? null : FORMS.find(x => x.f === S.form);
  const kinds = KINDS[m].filter(K => cc || K.form === S.form);
  const cards = kinds.map(K => {
    const list = byMode(m).filter(c => kindOf(c) === K.k);
    const done = list.filter(c => saved.rec[c.id]).length;
    const code = K.codes.length ? `사건번호 ${K.codes.join("·")}` : "";
    if (!list.length) return `<div class="card kind empty" aria-disabled="true">
      <span class="n">${code}</span><h3>${K.name}</h3><span class="t">${esc(K.desc)}</span>
      <span class="badge">아직 실린 사건이 없습니다</span></div>`;
    return `<button class="card kind" data-kind="${K.k}">
      <span class="n">${code}</span>
      <h3>${K.name}</h3>
      <span class="t">${esc(K.desc)}</span>
      <span class="badge">${list.length}건${done ? ` · ${done}건 선고` : ""}</span>
    </button>`;
  }).join("");
  return `<section class="dhead"><div class="wrap">
      <div>${F ? `<button class="back" id="toforms">← 판결·결정 고르기</button>` : ""}<h1>${cc ? "어떤 심판을 맡을까요?" : F.name + " — 어떤 사건을 맡을까요?"}</h1><p>${cc
        ? "헌법재판소는 심판 종류마다 청구하는 사람과 판단하는 내용이 다릅니다. 심판 종류를 고르면 그 사건 목록이 나옵니다."
        : `${F.desc} 사건 종류를 고르면 대법원이 판단한 그 종류의 ${F.sub} 목록이 나옵니다.`}</p></div>
      <div class="stats">
        <div><b>${s.done}/${s.total}</b><span>선고한 사건</span></div>
        <div><b>${s.pts}</b><span>점수 (최대 ${s.max})</span></div>
        <div><b>${rank(m)}</b><span>현재 칭호</span></div>
      </div>
    </div></section>
    <section class="wrap"><div class="docket kinds k${kinds.length}">${cards}</div></section>`;
}

function viewForms() {
  const s = stats("sc");
  const cards = FORMS.map(F => {
    const list = byMode("sc").filter(c => kindObj(c).form === F.f);
    const done = list.filter(c => saved.rec[c.id]).length;
    return `<button class="card kind" data-form="${F.f}">
      <span class="n">${F.sub}</span>
      <h3>${F.name}</h3>
      <span class="t">${esc(F.desc)}</span>
      <span class="badge">${list.length}건${done ? ` · ${done}건 선고` : ""}</span>
    </button>`;
  }).join("");
  return `<section class="dhead"><div class="wrap">
      <div><h1>판결인가, 결정인가?</h1><p>법원의 재판은 형식에 따라 판결과 결정·명령으로 나뉘고, 대법원에 올라오는 길(상고·재항고)도 다릅니다. 먼저 재판의 형식을 고르세요.</p></div>
      <div class="stats">
        <div><b>${s.done}/${s.total}</b><span>선고한 사건</span></div>
        <div><b>${s.pts}</b><span>점수 (최대 ${s.max})</span></div>
        <div><b>${rank("sc")}</b><span>현재 칭호</span></div>
      </div>
    </div></section>
    <section class="wrap"><div class="docket kinds k2">${cards}</div></section>`;
}

function tabs() {
  return `<nav class="tabs" aria-label="진행 단계">${STEPS.map((t, i) =>
    `<button class="tab${i === S.step ? " on" : ""}" data-step="${i}" ${i > S.maxStep ? "disabled" : ""} ${i === S.step ? 'aria-current="step"' : ""}><b>${i + 1}</b>${t}</button>`).join("")}</nav>`;
}

function stepRecord(c) {
  const head = `<span class="kind">${esc(MODES[c.mode].court)} · ${esc(c.kind)} · 사건번호는 선고 때 공개</span>
    <h1>${esc(c.title)}</h1><p class="topic">${esc(c.topic)}</p>
    <p class="pager" aria-label="사건 기록 ${S.rp + 1}/2쪽"><span${S.rp === 0 ? ' class="on"' : ""}>① 관련 법조문</span><span${S.rp === 1 ? ' class="on"' : ""}>② 사건 개요와 쟁점</span></p>`;
  if (!S.rp) return head + `<h2>관련 법조문</h2><div class="law">${esc(c.law)}</div>
    <p class="hint">이 사건에 적용되는 조문입니다. 먼저 읽어 두고 다음 화면에서 사건 내용을 확인하세요.</p>
    <div class="next"><button class="btn" data-rp="1">사건 개요 보기</button></div>`;
  return head + `<h2>사건 개요</h2><ol>${c.facts.map(f => `<li>${esc(f)}</li>`).join("")}</ol>
    <h2>쟁점</h2><p class="issue">${esc(c.issue)}</p>
    <div class="next"><button class="btn alt" data-rp="0">법조문 다시 보기</button><button class="btn" data-go="1">변론 듣기</button></div>`;
}
function stepArgs(c) {
  return `<span class="kind">${esc(c.title)}</span>
    <h1>양측의 변론</h1><p class="topic">어느 쪽 주장이 헌법과 법률에 더 맞는지 따져 보세요.</p>
    <div class="sides">${c.sides.map(s => `<div class="side"><h3><i></i>${esc(s.who)}</h3><ul>${s.say.map(x => `<li>${esc(x)}</li>`).join("")}</ul></div>`).join("")}</div>
    <div class="next"><button class="btn alt" data-go="0" data-rp="1">기록 다시 보기</button><button class="btn" data-go="2">평의실로</button></div>`;
}
function stepDeliberate(c) {
  const note = { ...TERMS, ...(c.verdictNote || {}) };
  const opts = S.vorder.map(i => c.verdicts[i]).map(v => `<button class="opt" data-v="${esc(v)}" aria-pressed="${S.v === v}">${esc(v)}${note[v] ? `<small>${esc(note[v])}</small>` : ""}</button>`).join("");
  const rs = S.order.map(i => `<button class="r" data-r="${i}" aria-pressed="${S.r === i}">${esc(c.reasons[i].t)}</button>`).join("");
  return `<span class="kind">평의 · ${esc(c.bench || MODES[c.mode].full)}</span>
    <p class="q">${esc(c.question)}</p>
    <h2>1. 결론(주문)</h2><div class="opts">${opts}</div>
    <h2>2. 핵심 이유</h2><div class="rs">${rs}</div>
    <p class="hint">결론과 이유를 모두 고르면 선고할 수 있습니다. 선고 뒤에는 바꿀 수 없습니다.</p>
    <div class="next"><button class="btn alt" data-go="1">변론 다시 보기</button><button class="btn" id="decide" ${S.v && S.r !== null ? "" : "disabled"}>선고하기</button></div>`;
}

function seatsHTML(c) {
  const R = c.result, M = MODES[c.mode];
  if (!R.votes) return `<p class="hint">${esc(R.voteNote || "대법관·재판관별 인원수는 확인된 자료가 없어 표시하지 않았습니다. 판결문 원문에서 확인하세요.")}</p>`;
  const colors = ["var(--seal)", "#7a3a66", "#9a8f96"];
  const total = R.seats || M.seats;
  let seats = "", n = 0;
  R.votes.forEach(([, k], gi) => { for (let j = 0; j < k; j++, n++) seats += `<span class="seat" style="background:${colors[gi] || colors[2]}"></span>`; });
  for (; n < total; n++) seats += `<span class="seat v" title="공석"></span>`;
  const vt = R.votes.map(([l, k], gi) => `<span><i style="background:${colors[gi] || colors[2]}"></i>${esc(l)} ${k}명</span>`).join("") +
    (R.vacant ? `<span><i style="border:2px dashed var(--line)"></i>공석 ${R.vacant}</span>` : "");
  return `<div class="seats" role="img" aria-label="${M.who} 의견 분포">${seats}</div><div class="vt">${vt}</div>` +
    (R.voteNote ? `<p class="hint">${esc(R.voteNote)}</p>` : "");
}

function stepVerdict(c) {
  const rec = saved.rec[c.id], R = c.result;
  const pick = c.reasons[rec.r];
  const lab = { maj: ["다수의견의 논리입니다", "실제 법정의견이 채택한 핵심 이유와 같습니다."],
    dis: ["반대·소수 측의 논리입니다", pick.note || "실제로 법정에서 제시되었지만 다수의견이 되지는 못한 논리입니다."],
    off: ["법리상 맞지 않는 이유입니다", pick.why || ""] }[pick.type];
  return `<div class="verdict">
      <div class="seal${rec.hit ? "" : " miss"}">${rec.hit ? "일치" : "불일치"}<small>${rec.pts}점</small></div>
      <div><span class="kind">${esc(MODES[c.mode].court)} ${esc(c.date)} ${kindObj(c).form === "d" ? "결정" : "선고"} · ${esc(c.no)}</span>
        <h1>${esc(c.title)}</h1></div>
    </div>
    <div class="order"><span>주문 (요지)</span>${esc(R.order)}</div>
    <div class="cmp"><div><span>나의 결론</span><b>${esc(rec.v)}</b></div><div><span>실제 결론</span><b>${esc(c.answer)}</b></div></div>
    <h2>${esc(MODES[c.mode].who)} 의견 분포</h2>${seatsHTML(c)}
    <div class="fb ${pick.type}"><b>내가 고른 이유 — ${lab[0]}</b>${esc(lab[1])}</div>
    <div class="op">
      <div><h3>다수(법정)의견</h3><p>${esc(R.majority)}</p></div>
      <div><h3>반대·소수 측</h3><p>${esc(R.dissent || "반대의견 없이 관여 " + MODES[c.mode].who + " 전원의 의견이 일치했다.")}</p></div>
    </div>
    <h2>이 판단의 의미</h2><p>${esc(R.meaning)}</p>
    <p class="meta">${sourceHTML(c)}</p>
    <div class="next"><button class="btn alt" id="again">다시 심리하기</button><button class="btn alt" id="tolist">사건 목록</button>${nextCase(c) ? `<button class="btn" id="nextcase">다음 사건</button>` : ""}</div>`;
}
const primaryNo = c => String(c.no).split(/\s|·|\(/)[0];
const sourceURL = c => c.srcNo ? "https://www.law.go.kr/" + encodeURIComponent(c.mode === "cc" ? "헌재결정례" : "판례") + "/" + encodeURIComponent("(" + c.srcNo + ")")
  : c.mode === "cc"
  ? "https://www.law.go.kr/" + encodeURIComponent("헌재결정례") + "/" + encodeURIComponent("(" + primaryNo(c) + ")")
  : "https://www.law.go.kr/LSW/precInfoP.do?evtNo=" + encodeURIComponent(primaryNo(c));
function sourceHTML(c) {
  const d = c.mode === "sc" && kindObj(c).form === "d";
  const cite = c.mode === "cc"
    ? `헌법재판소 ${c.date} 선고 ${c.no} ${c.bench || "전원재판부"} 결정`
    : `대법원 ${c.date} ${d ? "자" : "선고"} ${c.no} ${c.bench ? "" : "전원합의체 "}${d ? "결정" : "판결"}`;
  const multi = primaryNo(c) !== String(c.no) ? ` (병합 사건이라 대표 사건번호 ${primaryNo(c)}의 원문으로 연결됩니다)` : "";
  return `<b>출처</b> ${esc(cite)} · <a href="${sourceURL(c)}" target="_blank" rel="noopener">국가법령정보센터 원문 보기</a>${esc(multi)}<br>이 화면의 내용은 원문을 수업용으로 요약한 것입니다.`;
}
const nextCase = c => { const l = byMode(c.mode).filter(inScope); const i = l.indexOf(c); return l.slice(i + 1).find(x => !saved.rec[x.id]) || l.find(x => !saved.rec[x.id] && x !== c) || null; };

function viewCase() {
  const c = getCase(S.id);
  const body = [stepRecord, stepArgs, stepDeliberate, stepVerdict][S.step](c);
  return `<section class="wrap case">${tabs()}<article class="doc">${body}</article></section>`;
}

/* ── 진행 ── */
function shuffle(n) { const a = [...Array(n).keys()]; for (let i = n - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [a[i], a[j]] = [a[j], a[i]]; } return a; }
function openCase(id) {
  const c = getCase(id); if (!c) return;
  const rec = saved.rec[id];
  S = { view: "case", mode: c.mode, kind: kindOf(c), form: kindObj(c).form || null, id, step: rec ? 3 : 0, rp: 0, maxStep: rec ? 3 : 0, v: rec ? rec.v : null, r: rec ? rec.r : null, order: shuffle(c.reasons.length),
    vorder: c.mode === "sc" ? shuffle(c.verdicts.length) : c.verdicts.map((_, i) => i) };
  render(true);
}
function decide() {
  const c = getCase(S.id), hit = S.v === c.answer, type = c.reasons[S.r].type;
  const pts = (hit ? PTS.verdict : 0) + PTS[type];
  saved.rec[c.id] = { v: S.v, r: S.r, hit, pts, at: Date.now() };
  persist();
  S.step = S.maxStep = 3;
  render(true);
}

function render(top) {
  const v = S.view;
  app.innerHTML = v === "home" ? viewHome() : v === "forms" ? viewForms() : v === "kinds" ? viewKinds() : v === "docket" ? viewDocket() : viewCase();
  $("#list").hidden = v === "home";
  const sc = S.mode ? stats(S.mode) : null;
  $("#score").textContent = sc && v !== "home" ? `${MODES[S.mode].name} · ${sc.pts}점 · ${rank(S.mode)}` : "";
  document.title = v === "case" ? `${getCase(S.id).title} — 법대에 앉다` : "법대에 앉다";
  if (top) window.scrollTo({ top: 0 });
  window.claude?.hot?.snapshot?.(() => S);
}

app.addEventListener("click", e => {
  const t = e.target.closest("button"); if (!t) return;
  if (t.dataset.mode) { S = { ...S, view: t.dataset.mode === "sc" ? "forms" : "kinds", mode: t.dataset.mode, form: null, kind: null }; render(true); }
  else if (t.dataset.kind) { S.kind = t.dataset.kind; S.view = "docket"; render(true); }
  else if (t.dataset.form) { S.form = t.dataset.form; S.kind = null; S.view = "kinds"; render(true); }
  else if (t.id === "tokinds") { S.kind = null; S.view = "kinds"; render(true); }
  else if (t.id === "toforms") { S.form = null; S.kind = null; S.view = "forms"; render(true); }
  else if (t.dataset.case) openCase(t.dataset.case);
  else if (t.dataset.rp !== undefined && t.dataset.go === undefined) { S.rp = +t.dataset.rp; render(true); }
  else if (t.dataset.step !== undefined) { S.step = +t.dataset.step; render(true); }
  else if (t.dataset.go !== undefined) { if (t.dataset.rp !== undefined) S.rp = +t.dataset.rp; S.step = +t.dataset.go; S.maxStep = Math.max(S.maxStep, S.step); render(true); }
  else if (t.dataset.v !== undefined) { S.v = t.dataset.v; render(); }
  else if (t.dataset.r !== undefined) { S.r = +t.dataset.r; render(); }
  else if (t.id === "decide") decide();
  else if (t.id === "again") { delete saved.rec[S.id]; persist(); openCase(S.id); }
  else if (t.id === "tolist") { S.view = "docket"; render(true); }
  else if (t.id === "nextcase") { const n = nextCase(getCase(S.id)); if (n) openCase(n.id); }
  else if (t.id === "reset") {
    if (t.dataset.sure) { byMode(S.mode).filter(inScope).forEach(c => delete saved.rec[c.id]); persist(); render(); }
    else { t.dataset.sure = "1"; t.textContent = "정말 지울까요? 한 번 더 누르세요"; }
  }
});
$("#home").addEventListener("click", () => { S.view = "home"; render(true); });
$("#list").addEventListener("click", () => { if (S.mode) { S.view = S.kind ? "docket" : S.mode === "sc" && !S.form ? "forms" : "kinds"; render(true); } });

function start(d) {
  if (d && d.view && (d.view !== "case" || (getCase(d.id) && d.vorder))) S = { ...S, ...d };
  render();
}
window.claude?.hot?.ready ? window.claude.hot.ready(start) : start(window.claude?.hot?.data ?? {});
}
