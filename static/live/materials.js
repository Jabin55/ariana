/* 지난 수업 자료: 목록(/live/materials)과 보기(/live/materials?class=번호) */
const qs = new URLSearchParams(location.search);
const classId = Number(qs.get("class")) || null;
if (qs.get("from") === "courses") {
  $("#m-back").href = "/live?classroom=1&tab=courses";
  $("#m-back").textContent = "← 내 강좌";
}

async function showList() {
  const box = $("#m-list");
  try {
    const { classes } = await api("/api/materials");
    if (!classes.length) {
      box.replaceChildren(h("p", { class: "muted" }, "아직 볼 수 있는 수업 자료가 없어요."));
      return;
    }
    // 강좌별 필터: 목록에 있는 강좌만 고른다 (강좌가 없는 수업은 '기타 수업')
    const courses = [];
    for (const c of classes) {
      const key = c.course_id ? String(c.course_id) : "none";
      if (!courses.some((x) => x.key === key)) courses.push({ key, title: c.course_id ? c.course_title || "강좌" : "기타 수업" });
    }
    let pick = qs.get("course") || "all";
    if (pick !== "all" && !courses.some((x) => x.key === pick)) pick = "all";
    const draw = () => {
      const shown = classes.filter((c) => pick === "all" || (c.course_id ? String(c.course_id) : "none") === pick);
      box.replaceChildren(...shown.map(card));
    };
    if (courses.length > 1) {
      const sel = h("select", { "aria-label": "강좌 선택", onchange: (e) => { pick = e.target.value; draw(); } },
        h("option", { value: "all" }, `전체 강좌 (${classes.length})`),
        ...courses.map((x) => h("option", { value: x.key },
          `${x.title} (${classes.filter((c) => (c.course_id ? String(c.course_id) : "none") === x.key).length})`)));
      sel.value = pick;
      $("#m-filter").replaceChildren(h("label", { class: "muted" }, "강좌"), sel);
      $("#m-filter").hidden = false;
    }
    draw();
    return;
    function card(c) { return h("a", { class: "card material-item", href: `/live/materials?class=${c.id}` },
      h("div", { class: "muted", style: "font-size:0.85rem" }, `${c.date.replaceAll("-", ".")}${c.course_title ? ` · ${c.course_title}` : ""}${c.live ? " · 진행 중" : ""}`),
      h("strong", {}, c.title),
      h("div", { class: "muted", style: "font-size:0.85rem" },
        [c.files ? `📄 자료 ${c.files}개` : "", c.whiteboard ? "🖊️ 화이트보드" : "", c.removed ? `🗑 파기된 자료 ${c.removed}개` : ""].filter(Boolean).join(" · "))); }
  } catch (err) {
    if (err.status === 401) location.replace("/live?login=1");
    $("#m-error").textContent = err.message;
  }
}

async function showViewer() {
  let data;
  try {
    data = await api(`/api/materials/class/${classId}`);
  } catch (err) {
    if (err.status === 401) return location.replace("/live?login=1");
    $("#m-error").textContent = err.message;
    return;
  }
  $("#m-title").textContent = data.class.title;
  $("#m-sub").textContent = `${data.class.date.replaceAll("-", ".")}${data.class.course_title ? ` · ${data.class.course_title}` : ""} · 선생님이 띄운 자료와 판서예요.`;
  $("#m-viewer").hidden = false;
  const presenter = new Presenter($("#m-present"), { canDraw: false, send: () => {}, fileUrl: (fid) => `/api/materials/file/${fid}` });
  for (const [key, list] of Object.entries(data.boards)) presenter.setStrokes(key, list);

  // 볼 것: PDF 자료들 + 화이트보드
  const items = data.files.map((f) => ({ mode: "slides", file: f.id, name: f.name, pages: f.pages }));
  // 파기된 PDF 위 판서: 자료 없이 흰 바탕에 판서만 다시 본다 (복습용)
  for (const f of data.removed || []) {
    const inkPages = Object.keys(data.boards).filter((k) => k.startsWith(`${f.id}:`)).map((k) => Number(k.split(":")[1]));
    if (inkPages.length) items.push({ mode: "ink", file: f.id, name: `${f.name} 판서`, ratio: f.ratio, pages: Math.max(f.pages || 0, ...inkPages) });
  }
  if (data.board_pages) items.push({ mode: "board", name: "화이트보드", pages: data.board_pages });
  // 공유했지만 파기한 자료는 이름만 남는다
  const removedNote = (data.removed || []).length ? h("div", { class: "muted", style: "font-size:0.85rem;margin-top:8px" },
    "🗑 파기된 자료(내용은 볼 수 없어요): ", data.removed.map((x) => x.name).join(", ")) : null;
  if (removedNote) $("#m-viewer").after(removedNote);
  if (!items.length) {
    $("#m-viewer").replaceChildren(h("p", { class: "muted" }, "남아 있는 자료가 없어요."));
    return;
  }
  let cur = 0;
  let page = 1;

  async function open(i, p = 1) {
    cur = i;
    const it = items[i];
    if (it.mode === "slides" && !it.pages) it.pages = await presenter.pageCount(it.file).catch(() => 1);
    page = Math.min(Math.max(1, p), it.pages || 1);
    const key = it.mode === "board" ? `wb:${page}` : `${it.file}:${page}`;
    // 'ink'(파기된 자료의 판서)는 흰 바탕(화이트보드 모양)에 판서만 그린다
    await presenter.setView({ mode: it.mode === "ink" ? "board" : it.mode, file: it.file, page, pages: it.pages, key, ratio: it.ratio });
    presenter.redrawInk();
    render();
  }

  function render() {
    const it = items[cur];
    $("#m-items").replaceChildren(...items.map((x, i) => h("button", {
      class: `small ${i === cur ? "primary" : ""}`, onclick: () => open(i),
    }, x.mode === "board" ? "🖊️ 화이트보드" : x.mode === "ink" ? `🖊️ ${x.name}` : `📄 ${x.name}`)));
    const inked = (k) => (data.boards[k] || []).length > 0;
    $("#m-bar").replaceChildren(...[
      h("button", { class: "small", disabled: page <= 1, onclick: () => open(cur, page - 1), title: "이전 쪽 (←)" }, "◀"),
      h("span", { class: "pageno" }, `${page} / ${it.pages || "?"}`),
      h("button", { class: "small", disabled: page >= it.pages, onclick: () => open(cur, page + 1), title: "다음 쪽 (→)" }, "▶"),
      h("span", { class: "muted", style: "font-size:0.85rem" },
        it.mode === "slides" && inked(`${it.file}:${page}`) ? "🖊️ 이 쪽에 선생님 판서가 있어요" : ""),
      h("span", { class: "grow" }),
      it.mode === "slides" ? h("a", { class: "button small", href: `/api/materials/file/${it.file}`, target: "_blank" }, "PDF 열기") : null,
      data.can_delete && it.mode === "slides" ? h("button", { class: "small danger", onclick: async () => {
        if (!await appConfirm(`'${it.name}' 자료를 지울까요? 학생들도 더 이상 볼 수 없어요. (그 위 판서도 함께 지워져요)`)) return;
        try { await api(`/api/materials/file/${it.file}/delete`, {}); location.reload(); } catch (err) { toast(err.message); }
      } }, "지우기") : null].filter(Boolean));
  }

  document.addEventListener("keydown", (e) => {
    if (e.key === "ArrowRight") open(cur, page + 1);
    if (e.key === "ArrowLeft") open(cur, page - 1);
  });
  open(0);
}

if (classId) showViewer();
else showList();
