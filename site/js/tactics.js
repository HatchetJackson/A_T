/* 戰術板（18.3）
 * - 管理員、社長、副社長、教練可以編輯；領隊與所有球員只能看（後端 /api/tactics 再檢查一次）。
 * - 直向球場，上方是對方球門、下方是我方球門；位置存成 0～1 的比例，手機、平板、電腦看到的位置一樣。
 * - 我方：當天出賽球員，圓圈裡是名字最後兩個字，旁邊藍色小字是位置縮寫；場上最多 11 人，其餘在場邊替補。
 * - 拖曳用 Pointer Events（滑鼠、手指、觸控筆都可以）；改完按「儲存」才送出。
 * - 所有文字用 textContent／createElement 產生，不使用 innerHTML。
 */
"use strict";

const POS_ZH = { GK: "守門員", CB: "中後衛", LB: "左後衛", RB: "右後衛", DM: "後腰", AM: "前腰", LW: "左邊鋒", RW: "右邊鋒", CF: "中鋒" };
const SVG_NS = "http://www.w3.org/2000/svg";
const FIELD_RATIO = 68 / 105;  // 標準球場 68 × 105 公尺

let tac = null;          // GET api/tactics 的回應
let currentId = null;    // 目前顯示的比賽日
const work = new Map();  // 日期 id → { ours, opp, version }（畫面上正在編輯的版本）
const dirty = new Set(); // 有未儲存變更的日期 id
let present = false;     // 演示模式（全螢幕）
let drag = null;
let picker = null;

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
        ? bi("把名字拖進球場（位置會自動判斷），點場上的球員可改位置，拖出球場回到替補；改完按「儲存」。",
            "Drag names onto the pitch; tap to change position; Save when done.")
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

/* 依站的位置判斷位置縮寫（上方是對方球門）。門將只能有一位，已有門將時改判中後衛 */
function inferPos(x, y, gkTaken) {
    const side = x < 0.3 ? "L" : x > 0.7 ? "R" : "C";
    if (y > 0.86 && side === "C" && !gkTaken) return "GK";
    if (y > 0.62) return { L: "LB", R: "RB", C: "CB" }[side];
    if (y > 0.48) return side === "C" ? "DM" : (y > 0.55 ? { L: "LB", R: "RB" }[side] : { L: "LW", R: "RW" }[side]);
    if (y > 0.28) return { L: "LW", R: "RW", C: "AM" }[side];
    return { L: "LW", R: "RW", C: "CF" }[side];
}

function gkTaken(w, exceptId) {
    return w.ours.some((p) => p.pos === "GK" && p.member_id !== exceptId);
}

function changed(id) {
    dirty.add(id);
    renderStage();
}

/* ---------- 每天的畫面 ---------- */
function renderDay(d) {
    const wrap = el("div", { className: "tac-day" });
    const stage = el("div", { className: "tac-stage" + (present ? " is-present" : ""), id: "tacStage", "data-no-swipe": "1" });
    wrap.append(stage);
    // dayPager 先產生內容再放進頁面，等放進去之後再量尺寸
    requestAnimationFrame(() => renderStage());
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

    const bar = stageBar(d, w);
    const field = el("div", { className: "tac-field", id: "tacField" }, [pitchSvg()]);
    for (const p of w.opp) field.append(oppPiece(p, "field"));
    for (const p of w.ours) {
        const pl = players.get(p.member_id);
        if (pl) field.append(ourPiece(pl, p, "field"));
    }

    const parts = [bar];
    if (tac.can_edit && w.opp.length < 11) {  // 對方都上場了就不顯示對方區（拖出球場一樣會回來）
        const placed = new Set(w.opp.map((p) => p.n));
        const tray = el("div", { className: "tac-tray is-opp", dataset: { tray: "opp" } }, [
            el("span", { className: "tac-tray-k", text: "對方 " + (11 - placed.size) })]);
        for (let n = 1; n <= 11; n++) if (!placed.has(n)) tray.append(oppPiece({ n }, "tray"));
        parts.push(tray);
    }
    parts.push(field);
    const bench = el("div", { className: "tac-tray is-bench", dataset: { tray: "bench" } }, [
        el("span", { className: "tac-tray-k" }, ["替補 " + (d.players.length - onField.size), el("span", { className: "en-inline", text: "Subs" })])]);
    for (const pl of d.players) if (!onField.has(pl.id)) bench.append(ourPiece(pl, null, "bench"));
    if (!d.players.length) bench.append(el("span", { className: "muted small", text: "這天還沒有出賽球員（依出席紀錄）" }));
    parts.push(bench);
    if (w.ours.length === 0 && !tac.can_edit) {
        parts.splice(1, 0, el("p", { className: "tac-empty", text: "教練還沒有排這一天的戰術。" }));
    }
    stage.replaceChildren(...parts);
    fit();
}

function stageBar(d, w) {
    const vs = d.matches.filter((m) => m.opponent).map((m) => (m.kickoff ? m.kickoff + " " : "") + "vs " + m.opponent).join("、");
    const info = el("div", { className: "tac-bar-info" }, [
        el("strong", { text: formatDay(d.day) + (vs ? " " + vs : "") }),
        el("span", { className: "tac-bar-meta", text: dirty.has(d.id) ? "● 有變更還沒儲存"
            : (d.board.updated_at ? "最後更新：" + d.board.updated_by + " " + timeText(d.board.updated_at) : "") }),
        el("span", { className: "tac-bar-meta", text: "場上 " + w.ours.length + "/11" + (tac.can_edit ? " · 對方 " + w.opp.length + "/11" : "") })
    ]);
    const btns = el("div", { className: "tac-bar-btns" });
    if (tac.can_edit) {
        const opp = button("對方 4-4-2", "btn-ghost", () => { w.opp = defaultOpp(); changed(d.id); });
        opp.title = "把對方 11 人排成 4-4-2";
        const clear = button("清空", "btn-ghost", () => {
            if (!w.ours.length && !w.opp.length) return;
            if (!confirm("把場上所有球員移回場邊？（按儲存才會生效）")) return;
            w.ours = []; w.opp = []; changed(d.id);
        });
        const undo = button("還原", "btn-ghost", () => { work.set(d.id, clone(d.board)); dirty.delete(d.id); renderStage(); });
        undo.disabled = !dirty.has(d.id);
        const save = button("儲存 Save", "btn-primary", () => saveBoard(d.id, save));
        save.disabled = !dirty.has(d.id);
        btns.append(opp, clear, undo, save);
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

function defaultOpp() {
    const rows = [[0.5], [0.15, 0.38, 0.62, 0.85], [0.15, 0.38, 0.62, 0.85], [0.4, 0.6]];
    const ys = [0.05, 0.17, 0.3, 0.42];
    const out = [];
    rows.forEach((xs, r) => xs.forEach((x) => out.push({ n: out.length + 1, x, y: ys[r] })));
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

function ourPiece(pl, p, where) {
    const node = el("div", { className: "tac-piece is-ours" + (where === "bench" ? " in-tray" : ""),
        title: pl.name + (p ? " · " + POS_ZH[p.pos] + " " + p.pos : ""),
        dataset: { kind: "ours", id: String(pl.id), where } }, [
        el("span", { className: "tac-dot", text: pl.short }),
        p ? el("span", { className: "tac-pos", text: p.pos }) : null]);
    if (p) place(node, p);
    if (tac.can_edit) {
        node.tabIndex = 0;
        node.setAttribute("role", "button");
        node.setAttribute("aria-label", pl.name + (p ? "，" + POS_ZH[p.pos] : "，替補") + "（拖曳移動）");
        node.addEventListener("pointerdown", startDrag);
        node.addEventListener("keydown", (e) => { if ((e.key === "Enter" || e.key === " ") && p) { e.preventDefault(); openPicker(node, pl.id); } });
    }
    return node;
}

function oppPiece(p, where) {
    const node = el("div", { className: "tac-piece is-opp" + (where === "tray" ? " in-tray" : ""), title: "對方 " + p.n + " 號",
        dataset: { kind: "opp", id: String(p.n), where } }, [el("span", { className: "tac-dot", text: String(p.n) })]);
    if (where === "field") place(node, p);
    if (tac.can_edit) node.addEventListener("pointerdown", startDrag);
    return node;
}

/* ---------- 大小：讓整個球場與場邊都在畫面內（平板直拿也看得到全部） ---------- */
function fit() {
    const stage = document.getElementById("tacStage");
    const field = document.getElementById("tacField");
    if (!stage || !field) return;
    const others = [...stage.children].filter((c) => c !== field && !c.classList.contains("tac-picker"))
        .reduce((s, c) => s + c.offsetHeight, 0);
    const gaps = 8 * (stage.children.length - 1) + 16;
    // 一般模式：從戰術板目前在頁面上的位置算到畫面底部，不用捲動就看得到整個球場與場邊；
    // 但至少用畫面高度的 60%（太矮時往下捲一點）。演示模式：整個畫面。
    const top = present ? 0 : stage.getBoundingClientRect().top + window.scrollY;
    const availH = Math.max(window.innerHeight - top - others - gaps, present ? 0 : window.innerHeight * 0.6 - others);
    const width = Math.max(200, Math.min(stage.clientWidth - (present ? 16 : 0), availH * FIELD_RATIO));
    field.style.width = width + "px";
    stage.style.setProperty("--chip", Math.max(24, Math.min(62, width * 0.105)) + "px");
}

window.addEventListener("resize", () => fit());

function togglePresent() {
    present = !present;
    closePicker();
    const stage = document.getElementById("tacStage");
    if (present && stage && stage.requestFullscreen && !document.fullscreenElement) {
        stage.requestFullscreen().catch(() => { /* iPhone 等不支援：用整頁覆蓋代替 */ });
    } else if (!present && document.fullscreenElement) {
        document.exitFullscreen().catch(() => {});
    }
    document.body.classList.toggle("tac-presenting", present);
    renderStage();
}

document.addEventListener("fullscreenchange", () => {
    if (!document.fullscreenElement && present) {
        present = false;
        document.body.classList.remove("tac-presenting");
        renderStage();
    } else {
        fit();
    }
});

/* ---------- 位置選單：點一下場上的我方球員 ---------- */
function openPicker(node, memberId) {
    closePicker();
    const w = work.get(currentId);
    const p = w.ours.find((x) => x.member_id === memberId);
    if (!p) return;
    const stage = document.getElementById("tacStage");
    const box = el("div", { className: "tac-picker", role: "dialog", "aria-label": "選擇位置" });
    for (const pos of tac.positions) {
        const b = button(pos + " " + POS_ZH[pos], pos === p.pos ? "btn-primary" : "btn-ghost", () => {
            p.pos = pos;
            closePicker();
            changed(currentId);
        });
        if (pos === "GK" && gkTaken(w, memberId)) { b.disabled = true; b.title = "已經有守門員"; }
        box.append(b);
    }
    box.append(button("移到替補", "btn-ghost tac-picker-out", () => {
        w.ours = w.ours.filter((x) => x.member_id !== memberId);
        closePicker();
        changed(currentId);
    }));
    stage.append(box);
    const r = node.getBoundingClientRect(), sr = stage.getBoundingClientRect();
    const left = Math.min(Math.max(8, r.left - sr.left + r.width / 2 - box.offsetWidth / 2), sr.width - box.offsetWidth - 8);
    const below = r.bottom - sr.top + 6;
    box.style.left = left + "px";
    box.style.top = (below + box.offsetHeight > sr.height ? r.top - sr.top - box.offsetHeight - 6 : below) + "px";
    picker = box;
    box.querySelector("button:not(:disabled)").focus();
}

function closePicker() {
    if (picker) picker.remove();
    picker = null;
}

document.addEventListener("pointerdown", (e) => {
    if (picker && !picker.contains(e.target) && !e.target.closest(".tac-piece")) closePicker();
});
document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
        if (picker) closePicker();
        else if (present) togglePresent();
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
        if (drag.where !== "field") {
            // 從場邊拖出來：複製一個跟著手指移動的圓圈
            drag.ghost = drag.node.cloneNode(true);
            drag.ghost.classList.add("tac-ghost");
            drag.ghost.classList.remove("in-tray");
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
        drag.node.classList.toggle("is-leaving", !pt.inside);
        if (drag.kind === "ours" && pt.inside) {
            const label = drag.node.querySelector(".tac-pos");
            const w = work.get(currentId);
            const me = w.ours.find((p) => p.member_id === drag.key);
            if (label && me) label.textContent = inferPos(pt.x, pt.y, gkTaken(w, drag.key));
        }
    }
});

function endDrag(e, drop) {
    if (!drag || e.pointerId !== drag.id) return;
    const d = drag;
    drag = null;
    if (d.ghost) d.ghost.remove();
    d.node.classList.remove("is-dragging", "is-leaving");
    const w = work.get(currentId);
    if (!d.moved) {
        if (drop && d.kind === "ours" && d.where === "field") openPicker(d.node, d.key);
        return;
    }
    if (!drop) { renderStage(); return; }
    const pt = fieldPoint(e.clientX, e.clientY);
    const list = d.kind === "ours" ? w.ours : w.opp;
    const idKey = d.kind === "ours" ? "member_id" : "n";
    const existing = list.find((p) => p[idKey] === d.key);
    if (pt.inside) {
        if (existing) {
            existing.x = pt.x;
            existing.y = pt.y;
            if (d.kind === "ours") existing.pos = inferPos(pt.x, pt.y, gkTaken(w, d.key));
        } else if (list.length >= 11) {
            showToast(d.kind === "ours" ? "場上已經有 11 位我方球員，先把一位拖回替補" : "對方已經有 11 人在場上");
            renderStage();
            return;
        } else if (d.kind === "ours") {
            list.push({ member_id: d.key, x: pt.x, y: pt.y, pos: inferPos(pt.x, pt.y, gkTaken(w, d.key)) });
        } else {
            list.push({ n: d.key, x: pt.x, y: pt.y });
        }
    } else if (existing) {
        // 拖出球場：回到替補（對方回到對方區）
        list.splice(list.indexOf(existing), 1);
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
            ours: w.ours.map(({ member_id, x, y, pos }) => ({ member_id, x: round(x), y: round(y), pos })),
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

// 觀看的人回到這個分頁時，自動拿最新的戰術板（編輯中、有未儲存變更時不重新整理）
document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible" && tac && !dirty.size && !drag) load();
});

document.getElementById("logoutBtn").addEventListener("click", async () => {
    try { await Api.post("api/logout"); } catch { /* 忽略 */ }
    location.replace("./");
});

init();
