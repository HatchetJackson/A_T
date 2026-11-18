/* 戰術板（18.3；18.3.1 改版）
 * - 管理員、社長、副社長、教練可以編輯；領隊與所有球員只能看（後端 /api/tactics 再檢查一次）。
 * - 直向球場，上方是對方球門、下方是我方球門；位置存成 0～1 的比例，手機、平板、電腦看到的位置一樣。
 * - 我方：當天出賽球員，圓圈裡是名字最後兩個字；場上最多 11 人，其餘在球場右側的替補欄。
 * - 18.3.1：位置（GK、CB…）不再依站的地方判斷，由編輯者按圓圈旁的 ▾ 選擇，這樣才能自由示範跑位；
 *   對方 11 人一開始就以 4-3-3 擺在場上；球場大小只跟著畫面大小改變，放球員、移動球員都不會變。
 * - 拖曳用 Pointer Events（滑鼠、手指、觸控筆都可以）；改完按「儲存」才送出。
 * - 所有文字用 textContent／createElement 產生，不使用 innerHTML。
 */
"use strict";

const POS_ZH = { GK: "守門員", CB: "中後衛", LB: "左後衛", RB: "右後衛", DM: "後腰", AM: "前腰", LW: "左邊鋒", RW: "右邊鋒", CF: "中鋒" };
const SVG_NS = "http://www.w3.org/2000/svg";
const FIELD_RATIO = 68 / 105;  // 標準球場 68 × 105 公尺（寬 ÷ 高）

let tac = null;          // GET api/tactics 的回應
let currentId = null;    // 目前顯示的比賽日
const work = new Map();  // 日期 id → { ours, opp, version }（畫面上正在編輯的版本）
const dirty = new Set(); // 有未儲存變更的日期 id
let present = false;     // 演示模式（全螢幕）
let drag = null;
let picker = null;
let sizer = null;        // 量球場可用空間的 ResizeObserver

async function init() {
    let session;
    try {
        session = await Api.loadSession();
    } catch (error) {
        showToast(error.message);
        return;
    }
    if (!session.member && !session.is_admin) { location.replace("./"); return; }
    if (!session.is_admin && !session.member.tactics) { location.replace("./"); return; }
    mountNav(session, "tactics");
    if (session.member) {
        document.getElementById("meName").textContent = session.member.name;
        document.getElementById("meBox").hidden = false;
    }
    document.getElementById("main").hidden = false;
    await load();
}

async function load() {
    try {
        tac = await Api.get("api/tactics");
    } catch (error) {
        if (error.status === 401) { location.replace("./"); return; }
        document.getElementById("tacBody").replaceChildren(el("p", { className: "form-error", text: error.message }));
        return;
    }
    for (const d of tac.days) {
        if (!dirty.has(d.id)) work.set(d.id, clone(d.board));
    }
    document.getElementById("tacIntro").replaceChildren(tac.can_edit
        ? bi("把右側替補的名字拖進球場；按圓圈旁的 ▾ 選位置；拖出球場回到替補。改完按「儲存」。",
            "Drag subs onto the pitch, tap ▾ to set a position, Save when done.")
        : bi("教練與幹部安排的戰術板。平板直拿按「全螢幕」可以看到整個球場。", "Tactics board set by coaches. Use Full screen on a tablet."));
    render();
}

function clone(board) {
    return { ours: board.ours.map((p) => ({ ...p })), opp: board.opp.map((p) => ({ ...p })), version: board.version };
}

function day(id) {
    return tac.days.find((d) => d.id === id);
}

function render() {
    const body = document.getElementById("tacBody");
    if (!tac.days.length) { body.replaceChildren(el("p", { className: "card muted", text: "還沒有設定比賽日期。" })); return; }
    body.replaceChildren(dayPager(tac.days, renderDay, {
        key: "tactics", current: currentId,
        onChange: (d) => { currentId = d.id; closePicker(); },
        label: (d) => (dirty.has(d.id) ? "未儲存" : (d.board.ours.length ? d.board.ours.length + " 人上場" : ""))
    }));
}

function gkTaken(w, exceptId) {
    return w.ours.some((p) => p.pos === "GK" && p.member_id !== exceptId);
}

function changed(id) {
    dirty.add(id);
    renderStage();
}

/* ---------- 每天的畫面：上方工具列；下方左邊球場、右邊替補 ---------- */
function renderDay() {
    const stage = el("div", { className: "tac-stage" + (present ? " is-present" : ""), id: "tacStage", "data-no-swipe": "1" });
    const wrap = el("div", { className: "tac-day" }, [stage]);
    // dayPager 先產生內容再放進頁面，等放進去之後再畫與量尺寸
    requestAnimationFrame(() => { renderStage(); layout(); });
    return wrap;
}

function renderStage() {
    const stage = document.getElementById("tacStage");
    if (!stage) return;
    const d = day(currentId) || tac.days[0];
    currentId = d.id;
    const w = work.get(d.id);
    const players = new Map(d.players.map((p) => [p.id, p]));
    const onField = new Set(w.ours.map((p) => p.member_id));

    const field = el("div", { className: "tac-field", id: "tacField" }, [pitchSvg()]);
    for (const p of w.opp) field.append(oppPiece(p));
    for (const p of w.ours) {
        const pl = players.get(p.member_id);
        if (pl) field.append(ourPiece(pl, p));
    }
    if (w.ours.length === 0 && !tac.can_edit) field.append(el("p", { className: "tac-empty", text: "教練還沒有排這一天的我方陣容" }));

    const subs = d.players.filter((pl) => !onField.has(pl.id));
    const bench = el("div", { className: "tac-bench", id: "tacBench", dataset: { tray: "bench" } }, [
        el("p", { className: "tac-bench-k" }, ["替補", el("span", { text: String(subs.length) })])]);
    for (const pl of subs) bench.append(ourPiece(pl, null));
    if (!d.players.length) bench.append(el("p", { className: "tac-bench-none", text: "這天還沒有出賽球員" }));

    const area = el("div", { className: "tac-area", id: "tacArea" }, [field, bench]);
    stage.replaceChildren(stageBar(d, w), area);
    applySize();
    watchSize(area);
}

function stageBar(d, w) {
    const vs = d.matches.filter((m) => m.opponent).map((m) => (m.kickoff ? m.kickoff + " " : "") + "vs " + m.opponent).join("、");
    const meta = dirty.has(d.id) ? "● 有變更還沒儲存"
        : (d.board.updated_at ? "最後更新：" + d.board.updated_by + " " + timeText(d.board.updated_at) : "尚未儲存過");
    const info = el("p", { className: "tac-bar-info" }, [
        el("strong", { text: formatDay(d.day) + (vs ? " " + vs : "") }),
        el("span", { className: "tac-bar-meta" + (dirty.has(d.id) ? " is-dirty" : ""), text: meta + " · 場上 " + w.ours.length + "/11" })
    ]);
    const btns = el("div", { className: "tac-bar-btns" });
    if (tac.can_edit) {
        const reset = button("對方回 4-3-3", "btn-ghost", () => { w.opp = defaultOpp(); changed(d.id); });
        const clear = button("我方全部回替補", "btn-ghost", () => {
            if (!w.ours.length) return;
            if (!confirm("把場上我方球員全部移回替補？（按儲存才會生效）")) return;
            w.ours = [];
            changed(d.id);
        });
        const undo = button("還原", "btn-ghost", () => { work.set(d.id, clone(d.board)); dirty.delete(d.id); renderStage(); });
        undo.disabled = !dirty.has(d.id);
        const save = button("儲存 Save", "btn-primary", () => saveBoard(d.id, save));
        save.disabled = !dirty.has(d.id);
        btns.append(reset, clear, undo, save);
    }
    btns.append(button(present ? "結束演示" : "⛶ 全螢幕", present ? "btn-primary" : "btn-ghost", togglePresent));
    return el("div", { className: "tac-bar" }, [info, btns]);
}

function button(text, cls, onClick) {
    const b = el("button", { type: "button", className: "btn btn-sm " + cls, text });
    b.addEventListener("click", onClick);
    return b;
}

function timeText(iso) {
    const t = new Date(iso);
    return (t.getMonth() + 1) + "/" + t.getDate() + " " + String(t.getHours()).padStart(2, "0") + ":" + String(t.getMinutes()).padStart(2, "0");
}

/* 對方預設 4-3-3（和後端 routes_tactics.default_opp 相同） */
function defaultOpp() {
    const rows = [[0.05, [0.5]], [0.17, [0.15, 0.38, 0.62, 0.85]], [0.3, [0.3, 0.5, 0.7]], [0.42, [0.2, 0.5, 0.8]]];
    const out = [];
    for (const [y, xs] of rows) for (const x of xs) out.push({ n: out.length + 1, x, y });
    return out;
}

/* ---------- 球場（SVG 線條，68 × 105） ---------- */
function svg(tag, attrs) {
    const node = document.createElementNS(SVG_NS, tag);
    for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, String(v));
    return node;
}

function pitchSvg() {
    const s = svg("svg", { viewBox: "0 0 68 105", preserveAspectRatio: "none", class: "tac-lines", "aria-hidden": "true" });
    const line = { fill: "none", stroke: "rgba(255,255,255,.85)", "stroke-width": 0.35 };
    s.append(
        svg("rect", { x: 0.4, y: 0.4, width: 67.2, height: 104.2, ...line }),
        svg("line", { x1: 0, y1: 52.5, x2: 68, y2: 52.5, ...line }),
        svg("circle", { cx: 34, cy: 52.5, r: 9.15, ...line }),
        svg("circle", { cx: 34, cy: 52.5, r: 0.5, fill: "rgba(255,255,255,.85)" }));
    for (const top of [true, false]) {
        const y = (v) => (top ? v : 105 - v);
        s.append(
            svg("rect", { x: 13.84, y: top ? 0.4 : 88.5, width: 40.32, height: 16.1, ...line }),
            svg("rect", { x: 24.84, y: top ? 0.4 : 99.5, width: 18.32, height: 5.1, ...line }),
            svg("circle", { cx: 34, cy: y(11), r: 0.45, fill: "rgba(255,255,255,.85)" }),
            svg("path", { d: `M 26.69 ${y(16.5)} A 9.15 9.15 0 0 ${top ? 0 : 1} 41.31 ${y(16.5)}`, ...line }),
            svg("line", { x1: 30.34, y1: y(0.5), x2: 37.66, y2: y(0.5), stroke: "#fff", "stroke-width": 1.4 }));
    }
    return s;
}

/* ---------- 球員圓圈 ---------- */
function place(node, p) {
    node.style.left = (p.x * 100) + "%";
    node.style.top = (p.y * 100) + "%";
}

function ourPiece(pl, p) {
    const where = p ? "field" : "bench";
    const node = el("div", { className: "tac-piece is-ours" + (p ? "" : " in-bench"),
        title: pl.name + (p && p.pos ? " · " + POS_ZH[p.pos] + " " + p.pos : ""),
        dataset: { kind: "ours", id: String(pl.id), where } }, [el("span", { className: "tac-dot", text: pl.short })]);
    if (p) {
        place(node, p);
        // 圓圈右側：藍色位置縮寫＋（編輯者）▾ 選位置
        const side = el("span", { className: "tac-side" });
        if (p.pos) side.append(el("span", { className: "tac-pos", text: p.pos }));
        if (tac.can_edit) {
            const tri = el("button", { type: "button", className: "tac-tri", text: "▾",
                "aria-label": "選擇 " + pl.name + " 的位置", title: "選擇位置" });
            tri.addEventListener("pointerdown", (e) => e.stopPropagation());  // 按 ▾ 不會開始拖曳
            tri.addEventListener("click", (e) => { e.stopPropagation(); openPicker(tri, pl.id); });
            side.append(tri);
        }
        node.append(side);
    }
    if (tac.can_edit) {
        node.setAttribute("aria-label", pl.name + (p ? (p.pos ? "，" + POS_ZH[p.pos] : "，未指定位置") : "，替補") + "（拖曳移動）");
        node.addEventListener("pointerdown", startDrag);
    }
    return node;
}

function oppPiece(p) {
    const node = el("div", { className: "tac-piece is-opp", title: "對方 " + p.n + " 號",
        dataset: { kind: "opp", id: String(p.n), where: "field" } }, [el("span", { className: "tac-dot", text: String(p.n) })]);
    place(node, p);
    if (tac.can_edit) node.addEventListener("pointerdown", startDrag);
    return node;
}

/* ---------- 大小：只跟著畫面（視窗、全螢幕）改變，球員放上、移動都不會改變球場大小 ----------
 * 一般模式：從戰術板在頁面上的位置算到畫面底部（平板直拿不用捲動就看得到整個球場）；
 * 演示模式：整個畫面，由 CSS 決定可用空間（100dvh），再用 ResizeObserver 量實際大小，不依賴 innerHeight。 */
let fieldWidth = 0;

function layout() {
    const stage = document.getElementById("tacStage");
    if (!stage) return;
    if (present) {
        stage.style.removeProperty("--tac-h");
    } else {
        const top = stage.getBoundingClientRect().top + window.scrollY;
        const h = Math.max(window.innerHeight - top - 16, window.innerHeight * 0.6);
        stage.style.setProperty("--tac-h", h + "px");
    }
    measure();
}

function measure() {
    const area = document.getElementById("tacArea");
    if (!area) return;
    const h = area.clientHeight, w = area.clientWidth;
    if (!h || !w) return;
    // 替補欄寬度約為圓圈大小（球場寬 × 0.11）＋ 留白；球場寬 + 替補欄 + 間距 ≤ 可用寬度
    const byWidth = (w - 40) / 1.11;
    const next = Math.floor(Math.max(180, Math.min(byWidth, h * FIELD_RATIO)));
    if (Math.abs(next - fieldWidth) >= 1) {
        fieldWidth = next;
        applySize();
    }
}

function applySize() {
    const stage = document.getElementById("tacStage");
    if (!stage || !fieldWidth) return;
    stage.style.setProperty("--fw", fieldWidth + "px");
    stage.style.setProperty("--chip", Math.max(24, Math.min(60, fieldWidth * 0.1)) + "px");
}

function watchSize(area) {
    if (!("ResizeObserver" in window)) return;
    if (sizer) sizer.disconnect();
    sizer = new ResizeObserver(() => measure());
    sizer.observe(area);
}

window.addEventListener("resize", () => layout());

function togglePresent() {
    present = !present;
    closePicker();
    const stage = document.getElementById("tacStage");
    if (present && stage && stage.requestFullscreen && !document.fullscreenElement) {
        stage.requestFullscreen().catch(() => { /* 不支援時用整頁覆蓋代替 */ });
    } else if (!present && document.fullscreenElement) {
        document.exitFullscreen().catch(() => {});
    }
    document.body.classList.toggle("tac-presenting", present);
    if (stage) stage.classList.toggle("is-present", present);
    window.scrollTo(0, 0);
    renderStage();
    layout();
}

document.addEventListener("fullscreenchange", () => {
    if (!document.fullscreenElement && present) togglePresent();
    else layout();
});

/* ---------- 位置選單：按圓圈旁的 ▾ ---------- */
function openPicker(anchor, memberId) {
    const reopen = picker && picker.dataset.mid === String(memberId);
    closePicker();
    if (reopen) return;
    const w = work.get(currentId);
    const p = w.ours.find((x) => x.member_id === memberId);
    if (!p) return;
    const stage = document.getElementById("tacStage");
    const box = el("div", { className: "tac-picker", role: "dialog", "aria-label": "選擇位置", dataset: { mid: String(memberId) } });
    const setPos = (pos) => { p.pos = pos; closePicker(); changed(currentId); };
    for (const pos of tac.positions) {
        const b = button(pos + " " + POS_ZH[pos], pos === p.pos ? "btn-primary" : "btn-ghost", () => setPos(pos));
        if (pos === "GK" && gkTaken(w, memberId)) { b.disabled = true; b.title = "已經有守門員"; }
        box.append(b);
    }
    box.append(button("不指定", p.pos ? "btn-ghost" : "btn-primary", () => setPos(null)),
        button("移到替補", "btn-ghost tac-picker-out", () => {
            w.ours = w.ours.filter((x) => x.member_id !== memberId);
            closePicker();
            changed(currentId);
        }));
    stage.append(box);
    const r = anchor.getBoundingClientRect(), sr = stage.getBoundingClientRect();
    const left = Math.min(Math.max(8, r.left - sr.left + r.width / 2 - box.offsetWidth / 2), sr.width - box.offsetWidth - 8);
    const below = r.bottom - sr.top + 6;
    box.style.left = left + "px";
    box.style.top = (below + box.offsetHeight > sr.height ? Math.max(8, r.top - sr.top - box.offsetHeight - 6) : below) + "px";
    picker = box;
    box.querySelector("button:not(:disabled)").focus();
}

function closePicker() {
    if (picker) picker.remove();
    picker = null;
}

document.addEventListener("pointerdown", (e) => {
    if (picker && !picker.contains(e.target) && !e.target.closest(".tac-tri")) closePicker();
});
document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
        if (picker) closePicker();
        else if (present && !document.fullscreenElement) togglePresent();
    }
});

/* ---------- 拖曳 ---------- */
function startDrag(e) {
    if (e.button !== 0) return;
    const node = e.currentTarget;
    e.preventDefault();
    drag = { node, id: e.pointerId, x0: e.clientX, y0: e.clientY, moved: false, ghost: null,
        kind: node.dataset.kind, key: Number(node.dataset.id), where: node.dataset.where };
    try { node.setPointerCapture(e.pointerId); } catch { /* 忽略 */ }
}

function fieldPoint(x, y) {
    const field = document.getElementById("tacField");
    const r = field.getBoundingClientRect();
    const inside = x >= r.left && x <= r.right && y >= r.top && y <= r.bottom;
    const clamp = (v) => Math.min(0.97, Math.max(0.03, v));
    return { inside, x: clamp((x - r.left) / r.width), y: clamp((y - r.top) / r.height) };
}

document.addEventListener("pointermove", (e) => {
    if (!drag || e.pointerId !== drag.id) return;
    if (!drag.moved) {
        if (Math.hypot(e.clientX - drag.x0, e.clientY - drag.y0) < 5) return;
        drag.moved = true;
        closePicker();
        drag.node.classList.add("is-dragging");
        if (drag.where === "bench") {
            // 從替補拖出來：複製一個跟著手指移動的圓圈
            drag.ghost = drag.node.cloneNode(true);
            drag.ghost.classList.add("tac-ghost");
            drag.ghost.classList.remove("in-bench");
            document.getElementById("tacStage").append(drag.ghost);
        }
    }
    const pt = fieldPoint(e.clientX, e.clientY);
    if (drag.ghost) {
        const sr = document.getElementById("tacStage").getBoundingClientRect();
        drag.ghost.style.left = (e.clientX - sr.left) + "px";
        drag.ghost.style.top = (e.clientY - sr.top) + "px";
    } else {
        place(drag.node, pt);
        // 我方拖出球場＝回到替補（變淡提示）；對方一直留在場上
        drag.node.classList.toggle("is-leaving", drag.kind === "ours" && !pt.inside);
    }
});

function endDrag(e, drop) {
    if (!drag || e.pointerId !== drag.id) return;
    const d = drag;
    drag = null;
    if (d.ghost) d.ghost.remove();
    d.node.classList.remove("is-dragging", "is-leaving");
    if (!d.moved) return;
    if (!drop) { renderStage(); return; }
    const w = work.get(currentId);
    const pt = fieldPoint(e.clientX, e.clientY);
    if (d.kind === "opp") {
        const o = w.opp.find((p) => p.n === d.key);
        if (o) { o.x = pt.x; o.y = pt.y; }
        changed(currentId);
        return;
    }
    const existing = w.ours.find((p) => p.member_id === d.key);
    if (pt.inside) {
        if (existing) {
            existing.x = pt.x;
            existing.y = pt.y;
        } else if (w.ours.length >= 11) {
            showToast("場上已經有 11 位我方球員，先把一位拖回替補");
            renderStage();
            return;
        } else {
            w.ours.push({ member_id: d.key, x: pt.x, y: pt.y, pos: null });
        }
    } else if (existing) {
        w.ours.splice(w.ours.indexOf(existing), 1);  // 拖出球場：回到替補
    } else {
        renderStage();
        return;
    }
    changed(currentId);
}

document.addEventListener("pointerup", (e) => endDrag(e, true));
document.addEventListener("pointercancel", (e) => endDrag(e, false));

/* ---------- 儲存 ---------- */
async function saveBoard(dateId, btn) {
    const w = work.get(dateId);
    btn.disabled = true;
    try {
        const r = await Api.put("api/tactics/" + dateId, {
            version: w.version,
            ours: w.ours.map(({ member_id, x, y, pos }) => ({ member_id, x: round(x), y: round(y), pos: pos || null })),
            opp: w.opp.map(({ n, x, y }) => ({ n, x: round(x), y: round(y) }))
        });
        dirty.delete(dateId);
        showToast("已儲存戰術板 Saved");
        w.version = r.version;
    } catch (error) {
        if (error.status === 409) {
            // 別人剛改過：自己的變更留在畫面上；再按一次儲存才會覆蓋對方，按「還原」就看對方的版本
            await load();
            const d = day(dateId);
            if (d) w.version = d.board.version;
            showToast(error.message.split(" / ")[0] + "。你的變更還在畫面上：再按一次儲存會覆蓋，按「還原」改看對方的版本。");
            renderStage();
        } else {
            showToast(error.message);
            btn.disabled = false;
        }
        return;
    }
    await load();
}

function round(v) {
    return Math.round(v * 1000) / 1000;
}

window.addEventListener("beforeunload", (e) => {
    if (dirty.size) { e.preventDefault(); e.returnValue = ""; }
});

// 觀看的人回到這個分頁時，自動拿最新的戰術板（有未儲存變更或正在拖曳時不重新整理）
document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible" && tac && !dirty.size && !drag && !present) load();
});

document.getElementById("logoutBtn").addEventListener("click", async () => {
    try { await Api.post("api/logout"); } catch { /* 忽略 */ }
    location.replace("./");
});

init();
