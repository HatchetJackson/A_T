/* 成員頁面
 * 啟動流程：init() → 取得 session → 未登入顯示登入視窗 → 出席視窗 → loadBoard() → renderBoard()
 */
"use strict";

const loginDialog = document.getElementById("loginDialog");
const loginForm = document.getElementById("loginForm");
const memberSelect = document.getElementById("memberSelect");
const codeInput = document.getElementById("codeInput");
const loginError = document.getElementById("loginError");
const attendDialog = document.getElementById("attendDialog");
const attendForm = document.getElementById("attendForm");
const attendList = document.getElementById("attendList");
const attendError = document.getElementById("attendError");
const attendHint = document.getElementById("attendHint");
const skipBtn = document.getElementById("skipBtn");
const main = document.getElementById("main");
const meBox = document.getElementById("meBox");
const meName = document.getElementById("meName");

let me = null;
let attendRequired = true;

/* ---------- 啟動 ---------- */
async function init() {
    try {
        const info = await Api.loadSession();
        if (info.member) {
            me = info.member;
            await afterLogin();
        } else {
            await openLogin();
        }
    } catch (error) {
        showToast(error.message);
    }
}

/* ---------- 登入 ---------- */
async function openLogin() {
    const members = await Api.get("api/members");
    memberSelect.replaceChildren(el("option", { value: "", text: "請選擇" }));
    for (const m of members) {
        memberSelect.append(el("option", { value: String(m.id), text: m.name }));
    }
    loginError.textContent = "";
    codeInput.value = "";
    if (!loginDialog.open) loginDialog.showModal();
}

async function handleLogin(event) {
    event.preventDefault();
    const memberId = Number(memberSelect.value);
    const code = codeInput.value.trim().toUpperCase();
    // 前端檢查只是提示，後端會再驗證一次
    if (!memberId) { loginError.textContent = "請選擇你的名字"; return; }
    if (code.length < 4) { loginError.textContent = "請輸入個人碼"; return; }
    setBusy(loginForm, true);
    try {
        me = await Api.post("api/login", { member_id: memberId, code });
        loginDialog.close();
        await afterLogin();
    } catch (error) {
        loginError.textContent = error.message;
    } finally {
        setBusy(loginForm, false);
    }
}

async function afterLogin() {
    meName.textContent = me.name;
    meBox.hidden = false;
    await openAttendance(!me.submitted, true);
}

async function handleLogout() {
    try { await Api.post("api/logout"); } catch { /* 忽略 */ }
    me = null;
    meBox.hidden = true;
    main.hidden = true;
    await openLogin();
}

/* ---------- 出席視窗 ---------- */
async function openAttendance(required, auto) {
    const data = await Api.get("api/attendance");
    if (auto && data.phase === "locked" && data.submitted) {
        // 已鎖定且填過：登入後直接進看板，不再跳出席視窗
        await loadBoard();
        return;
    }
    attendRequired = required || !data.submitted;
    skipBtn.hidden = attendRequired;
    attendHint.textContent = data.phase === "locked"
        ? "名單已鎖定，無法修改出席；如需調整請聯絡負責人。"
        : "每一天都要選一個選項。";
    attendError.textContent = "";
    renderAttendanceForm(data.dates, data.phase === "locked");
    if (data.dates.length === 0) {
        attendList.replaceChildren(el("p", { className: "notice", text: "負責人還沒有設定比賽日期。" }));
    }
    if (!attendDialog.open) attendDialog.showModal();
}

function renderAttendanceForm(dates, locked) {
    attendList.replaceChildren();
    for (const d of dates) {
        // 需要住宿的晚上有四個選項；不需住宿的日期只有「會去／沒去」
        const modes = d.lodging ? ["group", "self", "day_trip", "absent"] : ["day_trip", "absent"];
        const labels = d.lodging ? MODE_LABELS : DAY_ONLY_LABELS;
        const options = el("div", { className: "mode-options" });
        for (const mode of modes) {
            const input = el("input", { type: "radio", name: "d" + d.id, value: mode, checked: d.mode === mode, disabled: locked });
            options.append(el("label", null, [input, labels[mode]]));
        }
        const note = d.lodging ? "當晚需住宿" : "不需住宿";
        attendList.append(el("fieldset", { className: "attend-day", dataset: { dateId: String(d.id) } },
            [el("legend", null, [formatDay(d.day), el("span", { className: "date-sub", text: note })]), options]));
    }
    document.getElementById("attendSubmit").disabled = locked || dates.length === 0;
}

async function handleAttendance(event) {
    event.preventDefault();
    const entries = [];
    for (const fs of attendList.querySelectorAll(".attend-day")) {
        const picked = fs.querySelector("input:checked");
        if (!picked) {
            attendError.textContent = "還有日期沒有選擇：" + fs.querySelector("legend").firstChild.textContent;
            return;
        }
        entries.push({ date_id: Number(fs.dataset.dateId), mode: picked.value });
    }
    setBusy(attendForm, true);
    try {
        await Api.put("api/attendance", { entries });
        me.submitted = true;
        attendDialog.close();
        showToast("已儲存出席資料");
        await loadBoard();
    } catch (error) {
        attendError.textContent = error.message;
    } finally {
        setBusy(attendForm, false);
    }
}

async function handleSkip() {
    attendDialog.close();
    await loadBoard();
}

/* ---------- 看板 ---------- */
async function loadBoard() {
    try {
        const board = await Api.get("api/board");
        renderBoard(board);
        main.hidden = false;
    } catch (error) {
        if (error.status === 401) { await openLogin(); return; }
        showToast(error.message);
    }
}

function renderBoard(board) {
    renderHotel(board.hotel);
    renderPhase(board.phase);
    const container = document.getElementById("dates");
    container.replaceChildren();
    if (board.dates.length === 0) {
        container.append(el("p", { className: "card muted", text: "還沒有設定比賽日期。" }));
    }
    for (const d of board.dates) container.append(renderDateCard(d, board.phase));
}

function renderHotel(hotel) {
    const body = document.getElementById("hotelBody");
    body.replaceChildren();
    if (!hotel) {
        body.append(el("span", { className: "pending-tag", text: "旅館尚未確定" }),
            el("p", { className: "muted small", text: "負責人確定旅館後會顯示在這裡。" }));
        return;
    }
    const meta = el("div", { className: "hotel-meta" });
    if (hotel.address) meta.append(el("span", { text: "地址：" + hotel.address }));
    if (hotel.phone) {
        // tel: 連結只放經後端驗證過字元的電話
        const tel = el("a", { href: "tel:" + hotel.phone.replace(/[^\d+]/g, ""), text: hotel.phone });
        meta.append(el("span", null, ["電話：", tel]));
    }
    body.append(el("div", { className: "hotel-name", text: hotel.name }), meta);
}

function renderPhase(phase) {
    const banner = document.getElementById("phaseBanner");
    const text = {
        planning: ["目前階段：統計人數中", "負責人開放選房後就可以選房間。請先確認自己的出席資料正確。"],
        open: ["目前階段：開放選房", "在你「和大家一起訂」的晚上，點選想住的房間即可加入，可隨時換房。"],
        locked: ["目前階段：名單已鎖定", "負責人已送出訂房名單，出席與房間都不能再修改。"]
    }[phase];
    banner.className = "phase-banner" + (phase === "locked" ? " is-locked" : "");
    banner.replaceChildren(el("strong", { text: text[0] }), el("span", { className: "small", text: text[1] }));
}

function renderDateCard(d, phase) {
    const isGroup = d.my_mode === "group";
    const card = el("article", { className: "card date-card" });
    const c = d.counts;
    card.append(el("div", { className: "date-head" }, [
        el("h2", { className: "date-title" }, [formatDay(d.day),
            d.lodging ? el("span", { className: "night-tag", text: "當晚住宿" }) : null]),
        el("span", { className: "my-mode" + (isGroup ? "" : " is-other"), text: "我：" + modeLabel(d.my_mode, d.lodging) })
    ]));

    if (!d.lodging) {
        // 單日比賽或最後一天：只統計出席，不安排住宿
        card.append(el("div", { className: "stats cols-3" }, [
            stat(c.group + c.self + c.day_trip, "會去", true), stat(c.absent, "沒有去"), stat(c.unfilled, "未填寫")
        ]));
        card.append(el("p", { className: "notice", text: "隔天沒有比賽，這天不需安排住宿。" }));
        return card;
    }

    card.append(el("div", { className: "stats" }, [
        stat(c.group, "一起訂", true), stat(c.self, "自己訂"), stat(c.day_trip, "當日返回"), stat(c.unfilled, "未填寫")
    ]));

    if (!isGroup) {
        card.append(el("p", { className: "notice", text: "只有當天「和大家一起訂」的人可以看到名單與分房。" }));
        return card;
    }

    if (phase === "planning" || !d.rooms) {
        const list = el("ul", { className: "name-list" });
        for (const n of d.group_names) list.append(el("li", { className: n === me.name ? "is-me" : "", text: n }));
        card.append(el("h3", { text: "一起訂的人" }), list);
        if (phase === "planning") card.append(el("p", { className: "notice", text: "負責人開放選房後，就可以在這裡選房間。" }));
        return card;
    }

    if (d.rooms.length === 0) {
        card.append(el("p", { className: "notice", text: "這一晚還沒有設定房間。" }));
        return card;
    }
    const grid = el("div", { className: "rooms" });
    for (const room of d.rooms) grid.append(renderRoom(room, d, phase));
    card.append(grid);
    if (phase === "open" && !d.my_room_id) {
        card.append(el("p", { className: "notice", text: "你這晚還沒選房間。" }));
    }
    return card;
}

function stat(num, label, isMain) {
    return el("div", { className: "stat" + (isMain ? " is-main" : "") },
        [el("span", { className: "stat-num", text: String(num) }), el("span", { className: "stat-label", text: label })]);
}

function renderRoom(room, d, phase) {
    const mine = d.my_room_id === room.id;
    const full = room.occupants.length >= room.capacity;
    const box = el("div", { className: "room" + (mine ? " is-mine" : "") + (full ? " is-full" : "") });
    box.append(el("div", { className: "room-head" }, [
        el("span", { className: "room-label", text: room.label }),
        el("span", { className: "room-cap", text: room.occupants.length + " / " + room.capacity })
    ]));
    const beds = el("ul", { className: "beds" });
    for (const o of room.occupants) beds.append(el("li", { className: o.member_id === me.id ? "is-me" : "", text: o.name }));
    for (let i = room.occupants.length; i < room.capacity; i++) beds.append(el("li", { className: "is-empty", text: "空床位" }));
    box.append(beds);

    if (phase === "open") {
        if (mine) {
            box.append(el("button", { type: "button", className: "btn btn-ghost btn-sm", text: "離開這間",
                onclick: () => leaveRoom(d.id) }));
        } else {
            box.append(el("button", { type: "button", className: "btn btn-primary btn-sm",
                text: d.my_room_id ? "換到這間" : "住這間", disabled: full, onclick: () => joinRoom(room.id) }));
        }
    }
    return box;
}

async function joinRoom(roomId) {
    try {
        await Api.post("api/rooms/" + roomId + "/join");
        showToast("已加入房間");
    } catch (error) {
        showToast(error.message);
    }
    await loadBoard();
}

async function leaveRoom(dateId) {
    try {
        await Api.post("api/rooms/leave", { date_id: dateId });
        showToast("已離開房間");
    } catch (error) {
        showToast(error.message);
    }
    await loadBoard();
}

function setBusy(form, busy) {
    for (const b of form.querySelectorAll("button")) b.disabled = busy;
}

/* ---------- Event binding ---------- */
loginForm.addEventListener("submit", handleLogin);
attendForm.addEventListener("submit", handleAttendance);
skipBtn.addEventListener("click", handleSkip);
document.getElementById("logoutBtn").addEventListener("click", handleLogout);
document.getElementById("editAttendBtn").addEventListener("click", () => openAttendance(false));
// 登入視窗不可用 Esc 關閉；出席視窗在必填時也不可關閉
loginDialog.addEventListener("cancel", (e) => e.preventDefault());
attendDialog.addEventListener("cancel", (e) => { if (attendRequired) e.preventDefault(); });

init();
