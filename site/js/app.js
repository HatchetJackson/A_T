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
let sessionInfo = null;
let staffNames = new Set();  // 教練、領隊、隨行人員：不計入出賽球員人數
let staffRoles = {};
const STAFF_TAG = { coach: "教練 Coach", leader: "領隊 Leader", companion: "隨行 Companion", helper: "接送駕駛 Helper" };
let attendRequired = true;
const openLists = {};  // 記住每個日期目前展開哪一份名單：{ dateId: "group" }

/* ---------- 啟動 ---------- */
async function init() {
    try {
        const info = await Api.loadSession();
        sessionInfo = info;
        if (info.is_admin) {
            // 管理員模式：不自動切換成成員，只顯示提示與切換按鈕
            showAdminMode(info);
            return;
        }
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

function showAdminMode(info) {
    mountNav(info, "lodging");
    document.getElementById("adminModeCard").hidden = false;
    document.getElementById("toMemberBtn").onclick = () => switchMode("member");
}

/* ---------- 登入 ---------- */
async function openLogin() {
    const members = await Api.get("api/members");
    memberSelect.replaceChildren(el("option", { value: "", text: "請選擇 Select" }));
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
    if (!memberId) { loginError.textContent = "請選擇你的名字 / Please select your name"; return; }
    if (code.length < 4) { loginError.textContent = "請輸入個人碼 / Please enter your code"; return; }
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
    // 接送駕駛預設不使用住宿功能，直接到交通頁（管理員、社長、副社長可以幫他開放）
    if (!me.uses_lodging) { location.replace("transport.html"); return; }
    mountNav({ ...sessionInfo, member: me, is_admin: false }, "lodging");
    meName.textContent = me.name;
    meBox.hidden = false;
    await openAttendance(!me.submitted, true);
}

async function handleLogout() {
    try { await Api.post("api/logout"); } catch { /* 忽略 */ }
    me = null;
    meBox.hidden = true;
    main.hidden = true;
    document.getElementById("sidebar")?.remove();
    document.body.classList.remove("has-sidebar");
    await init();  // 同時有管理員登入時會回到管理員模式
}

/* ---------- 出席視窗 ---------- */
async function openAttendance(required, auto) {
    const data = await Api.get("api/attendance");
    if (auto && data.phase === "locked" && data.submitted) {
        // 已鎖定且填過：登入後直接進看板，不再跳出席視窗
        await loadBoard();
        return;
    }
    // 名單鎖定時不能修改，就不能強制填寫（18.1 修正：鎖定後新增日期，成員會被卡在出席視窗）
    attendRequired = (required || !data.submitted) && data.phase !== "locked";
    skipBtn.hidden = attendRequired;
    attendHint.replaceChildren(data.phase === "locked"
        ? bi("名單已鎖定，無法修改出席；如需調整請聯絡負責人。", "The list is locked. Please contact the organizer to make changes.")
        : bi("每一天都要選一個選項。", "Please choose one option for every day."));
    attendError.textContent = "";
    renderAttendanceForm(data.dates, data.phase === "locked");
    if (data.dates.length === 0) {
        attendList.replaceChildren(el("p", { className: "notice" }, [bi("負責人還沒有設定比賽日期。", "No dates have been set yet.")]));
    }
    if (!attendDialog.open) attendDialog.showModal();
}

function renderAttendanceForm(dates, locked) {
    attendList.replaceChildren();
    for (const d of dates) {
        // 需要住宿的晚上有四個選項；不需住宿的日期只有「會去／沒去」
        const modes = d.lodging ? ["group", "self", "day_trip", "absent"] : ["day_trip", "absent"];
        const zh = d.lodging ? MODE_LABELS : DAY_ONLY_LABELS;
        const en = d.lodging ? MODE_EN : DAY_ONLY_EN;
        const options = el("div", { className: "mode-options" });
        for (const mode of modes) {
            const input = el("input", { type: "radio", name: "d" + d.id, value: mode, checked: d.mode === mode, disabled: locked });
            options.append(el("label", null, [input, bi(zh[mode], en[mode])]));
        }
        const note = d.lodging ? "當晚需住宿 Overnight stay" : "不需住宿 No stay";
        const fs = el("fieldset", { className: "attend-day", dataset: { dateId: String(d.id), day: formatDay(d.day) } },
            [el("legend", null, [formatDay(d.day), el("span", { className: "date-sub", text: note })]), options]);
        if (d.lodging) {
            // 只住宿、不去比賽：僅在選了一起訂或自己訂時可以勾選
            const rest = el("input", { type: "checkbox", className: "rest-box", checked: d.plays === false, disabled: locked });
            const sync = () => {
                const picked = options.querySelector("input:checked");
                const ok = picked && (picked.value === "group" || picked.value === "self");
                rest.disabled = locked || !ok;
                if (!ok) rest.checked = false;
            };
            options.addEventListener("change", sync);
            sync();
            fs.append(el("label", { className: "rest-option" }, [rest,
                bi("這天只住宿，不去比賽", "Staying only, not competing this day")]));
        }
        attendList.append(fs);
    }
    document.getElementById("attendSubmit").disabled = locked || dates.length === 0;
}

async function handleAttendance(event) {
    event.preventDefault();
    const entries = [];
    for (const fs of attendList.querySelectorAll(".attend-day")) {
        const picked = fs.querySelector("input:checked");
        if (!picked) {
            attendError.textContent = "還有日期沒有選擇 / Missing: " + fs.dataset.day;
            return;
        }
        const rest = fs.querySelector(".rest-box");
        entries.push({ date_id: Number(fs.dataset.dateId), mode: picked.value, plays: !(rest && rest.checked) });
    }
    setBusy(attendForm, true);
    try {
        await Api.put("api/attendance", { entries });
        me.submitted = true;
        attendDialog.close();
        showToast("已儲存 Saved");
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
    staffRoles = board.staff || {};
    staffNames = new Set(Object.keys(staffRoles));
    renderHotel(board.hotel);
    renderPhase(board.phase);
    renderMyCost(board.my_cost, board.phase);
    const container = document.getElementById("dates");
    container.replaceChildren();
    if (board.dates.length === 0) {
        container.append(el("p", { className: "card muted" }, [bi("還沒有設定比賽日期。", "No dates have been set yet.")]));
    }
    // 一次顯示一天，可以左右切換或直接選日期
    container.append(dayPager(board.dates, (d) => renderDateCard(d, board.phase), {
        label: (d) => (d.lodging ? "當晚住宿" : "")
    }));

}

function renderHotel(hotel) {
    const body = document.getElementById("hotelBody");
    body.replaceChildren();
    if (!hotel) {
        body.append(el("span", { className: "pending-tag", text: "旅館尚未確定 Hotel TBD" }),
            el("p", { className: "muted small" }, [bi("負責人確定旅館後會顯示在這裡。", "Hotel details will appear here once confirmed.")]));
        return;
    }
    const meta = el("div", { className: "hotel-meta" });
    if (hotel.address) meta.append(el("span", { text: "地址 Address：" + hotel.address }));
    if (hotel.phone) {
        // tel: 連結只放經後端驗證過字元的電話
        const tel = el("a", { href: "tel:" + hotel.phone.replace(/[^\d+]/g, ""), text: hotel.phone });
        meta.append(el("span", null, ["電話 Phone：", tel]));
    }
    body.append(el("div", { className: "hotel-name", text: hotel.name }), meta);
    const map = mapLink(hotel.map_url, "📍 用 Google 地圖導航 Navigate");
    if (map) body.append(el("p", { className: "hotel-map" }, [map]));
}

function renderPhase(phase) {
    const banner = document.getElementById("phaseBanner");
    const text = {
        planning: ["目前階段：統計人數中", "Now: collecting headcount",
            "負責人開放選房後就可以選房間。請先確認自己的出席資料正確。", "Room selection opens later. Please make sure your attendance is correct."],
        open: ["目前階段：開放選房", "Now: room selection is open",
            "在你「和大家一起訂」的晚上，點選想住的房間即可加入，可隨時換房。", "On nights you book with the team, tap a room to join. You can switch anytime."],
        locked: ["目前階段：名單已鎖定", "Now: list locked",
            "負責人已送出訂房名單，出席與房間都不能再修改。", "The booking has been sent. Attendance and rooms can no longer be changed."]
    }[phase];
    banner.className = "phase-banner" + (phase === "locked" ? " is-locked" : "");
    banner.replaceChildren(
        el("strong", null, [text[0], el("span", { className: "en", text: text[1] })]),
        el("span", { className: "small" }, [text[2], el("span", { className: "en", text: text[3] })]));
}

function renderMyCost(cost, phase) {
    const card = document.getElementById("myCost");
    const body = document.getElementById("myCostBody");
    // 還沒有任何分房時不顯示
    card.hidden = phase === "planning" && cost.nights.length === 0 && !cost.payer;
    body.replaceChildren();
    if (cost.payer) {
        // 代墊人：先付旅館全額，實付 = 住宿費總額 − 已從其他人收到的錢
        const p = cost.payer;
        body.append(el("div", { className: "payer-box" }, [
            el("p", { className: "payer-title" }, [bi("你是住宿費代墊人", "You are the lodging payer")]),
            el("p", { className: "payer-calc" }, ["住宿費總額 " + money(p.hotel_total) + " − 已收 " + money(p.received) + " = ",
                el("strong", { text: "你目前實付 " + money(p.net) })]),
            el("p", { className: "small muted", text: "還沒收到 Still to collect：" + money(p.outstanding) })]));
        return;
    }
    const covered = cost.covered || [];
    const covers = cost.covers || [];
    if (cost.nights.length === 0 && !covers.length) {
        body.append(el("p", { className: "muted small" }, [bi("你目前沒有和大家一起住的房間，所以不需付團體住宿費。",
            "You have no team-booked room, so there is no team lodging fee.")]));
        return;
    }
    const head = el("div", { className: "cost-head" }, [
        el("span", { className: "cost-total", text: money(cost.total) }),
        cost.paid && !cost.changed
            ? el("span", { className: "tag-paid", text: "已付款 Paid" })
            : el("span", { className: "tag-due", text: "未付款 Unpaid" })
    ]);
    const list = el("ul", { className: "cost-list" });
    for (const n of cost.nights) {
        list.append(el("li", null, [el("span", { text: formatDay(n.day) + " " + n.room }), el("span", { text: money(n.share) })]));
    }
    body.append(head);
    if (cost.nights.length) body.append(collapsible("明細（" + cost.nights.length + " 晚）", "Details", list));
    // 代付（17.7）：誰幫你付、你幫誰付
    if (covered.length || covers.length) {
        const adj = el("ul", { className: "cost-list cost-adj" }, [
            el("li", null, [el("span", { text: "自己的房費 Your rooms" }), el("span", { text: money(cost.base) })])]);
        for (const c of covered) adj.append(el("li", { className: "adj-minus" }, [
            el("span", { text: c.name + " 幫你付" + (c.note ? "（" + c.note + "）" : "") }), el("span", { text: "−" + money(c.amount) })]));
        for (const c of covers) adj.append(el("li", { className: "adj-plus" }, [
            el("span", { text: "你幫 " + c.name + " 付" + (c.note ? "（" + c.note + "）" : "") }), el("span", { text: "+" + money(c.amount) })]));
        adj.append(el("li", { className: "cost-adj-total" }, [el("span", { text: "你要付 You pay" }), el("strong", { text: money(cost.total) })]));
        body.append(adj);
    }
    if (cost.paid && cost.changed) {
        body.append(el("p", { className: "notice" }, [bi("你付款後金額有變動（已付 " + money(cost.paid_amount) + "），請和負責人確認。",
            "Your amount changed after payment (paid " + money(cost.paid_amount) + "). Please check with the organizer.")]));
    }
    body.append(el("p", { className: "muted small" }, [bi("每人金額 = 房價 ÷ 實際入住人數，四捨五入到元；有人換房時會變動。",
        "Per person = room price ÷ current occupants, rounded. It changes when people switch rooms.")]));
}

/* 統計小方塊：點擊後展開該類別的名單 */
const STAT_DEFS_LODGING = [
    ["group", "一起訂", "Team"], ["self", "自己訂", "Self"], ["day_trip", "當日返回", "Day trip"], ["unfilled", "未填寫", "Pending"]
];
const STAT_DEFS_DAY = [["going", "會去", "Attending"], ["absent", "沒有去", "Not attending"], ["unfilled", "未填寫", "Pending"]];

function renderStats(d, phase) {
    const lists = d.lodging ? d.lists : {
        going: [...d.lists.group, ...d.lists.self, ...d.lists.day_trip], absent: d.lists.absent, unfilled: d.lists.unfilled
    };
    const defs = d.lodging ? STAT_DEFS_LODGING : STAT_DEFS_DAY;
    const wrap = el("div");
    const grid = el("div", { className: "stats" + (d.lodging ? "" : " cols-3") });
    const panel = el("div", { className: "list-panel" });

    function show(key) {
        for (const b of grid.querySelectorAll("button")) {
            const active = b.dataset.key === key;
            b.classList.toggle("is-active", active);
            b.setAttribute("aria-expanded", String(active));
        }
        panel.replaceChildren();
        panel.hidden = !key;
        if (!key) return;
        const def = defs.find((x) => x[0] === key);
        const names = lists[key];
        panel.append(el("p", { className: "list-title", text: def[1] + " " + def[2] + "（" + names.length + "）" }));
        if (names.length === 0) {
            panel.append(el("p", { className: "muted small", text: "沒有人 None" }));
            return;
        }
        // 一起訂名單：開放選房後，用顏色區分已選房／未選房
        const markRooms = key === "group" && d.lodging && phase !== "planning";
        const roomed = new Set(d.assigned || []);
        if (markRooms) {
            const waiting = names.filter((n) => !roomed.has(n)).length;
            panel.append(el("p", { className: "room-legend" }, [
                el("span", { className: "legend-dot is-roomed" }), "已選房 Room chosen " + (names.length - waiting),
                el("span", { className: "legend-dot is-unroomed" }), "未選房 No room yet " + waiting]));
        }
        const ul = el("ul", { className: "name-list" });
        for (const n of names) {
            let cls = n === me.name ? "is-me" : "";
            if (markRooms) cls += roomed.has(n) ? " is-roomed" : " is-unroomed";
            ul.append(el("li", { className: cls },
                [n, staffNames.has(n) ? el("span", { className: "staff-tag", text: STAFF_TAG[staffRoles[n]] || "Staff" }) : null,
                 d.lists.not_playing.includes(n) ? el("span", { className: "staff-tag rest-tag", text: "只住宿 Stay only" }) : null,
                 markRooms && !roomed.has(n) ? el("span", { className: "unroomed-tag", text: "未選房" }) : null]));
        }
        panel.append(ul);
    }

    defs.forEach(([key, zh, en], i) => {
        const btn = el("button", { type: "button", className: "stat" + (i === 0 ? " is-main" : ""), dataset: { key } },
            [el("span", { className: "stat-num", text: String(lists[key].length) }),
             el("span", { className: "stat-label" }, [zh, el("span", { className: "en", text: en })])]);
        btn.setAttribute("aria-expanded", "false");
        btn.addEventListener("click", () => {
            openLists[d.id] = openLists[d.id] === key ? null : key;
            show(openLists[d.id]);
        });
        grid.append(btn);
    });
    // 出賽球員人數：去掉教練與領隊
    const rest = new Set(d.lists.not_playing);
    const attending = [...d.lists.group, ...d.lists.self, ...d.lists.day_trip].filter((n) => !rest.has(n));
    const staffList = attending.filter((n) => staffNames.has(n));
    const staff = staffList.length;
    const players = el("p", { className: "player-count" }, [
        el("span", null, ["出賽球員 ", el("strong", { text: String(attending.length - staff) }), " 人"]),
        el("span", { className: "muted", text: (staff ? " · " + roleBreakdown(staffList.map((n) => staffRoles[n])) + " 人" : "") + (rest.size ? " · 只住宿 " + rest.size + " 人" : "") }),
        el("span", { className: "en", text: "Players " + (attending.length - staff) + " · Non-players " + staff + (rest.size ? " · Stay only " + rest.size : "") })
    ]);
    wrap.append(grid, players, panel);
    show(openLists[d.id] || null);
    return wrap;
}

/* 球員出席名單：只有教練、領隊、負責人、社長、副社長拿得到這份資料（後端過濾） */
function renderRoster(r) {
    const notGoing = r.absent.length + r.stay_only.length + r.unfilled.length;
    const box = el("details", { className: "roster" }, [
        el("summary", null, ["球員出席名單 Player roster：去 ", el("strong", { text: String(r.going.length) }),
            " · 不去 ", el("strong", { text: String(notGoing) })])
    ]);
    const row = (zh, en, names, cls) => el("div", { className: "roster-row " + cls }, [
        el("p", { className: "roster-k", text: zh + " " + en + "（" + names.length + "）" }),
        names.length ? el("ul", { className: "name-list" }, names.map((n) => el("li", { text: n })))
            : el("p", { className: "muted small", text: "—" })
    ]);
    box.append(row("會去比賽", "Playing", r.going, "is-going"),
        row("沒有去", "Not attending", r.absent, "is-not"),
        row("只住宿、不比賽", "Stay only", r.stay_only, "is-not"),
        row("未填寫", "Pending", r.unfilled, "is-pending"),
        el("p", { className: "muted small", text: "只列球員，不含教練、領隊與隨行人員。只有教練、領隊、負責人與社長、副社長看得到。" }));
    return box;
}

function renderDateCard(d, phase) {
    const isGroup = d.my_mode === "group";
    const card = el("article", { className: "card date-card" });
    card.append(el("div", { className: "date-head" }, [
        el("h2", { className: "date-title" }, [formatDay(d.day),
            d.lodging ? el("span", { className: "night-tag", text: "當晚住宿 Overnight" }) : null]),
        el("span", { className: "my-mode" + (isGroup ? "" : " is-other") },
            ["我 Me：" + modeLabel(d.my_mode, d.lodging) + (d.lists.not_playing.includes(me.name) ? "（只住宿）" : ""),
             el("span", { className: "en", text: modeLabelEn(d.my_mode, d.lodging) + (d.lists.not_playing.includes(me.name) ? " (stay only)" : "") })])
    ]));
    card.append(renderStats(d, phase));
    if (d.roster) card.append(renderRoster(d.roster));
    card.append(el("p", { className: "muted small hint" }, [bi("點數字可以看名單。", "Tap a number to see who.")]));

    if (!d.lodging) {
        card.append(el("p", { className: "notice" }, [bi("隔天沒有比賽，這天不需安排住宿。", "No game the next day, so no stay is needed.")]));
        return card;
    }
    if (!isGroup) {
        card.append(el("p", { className: "notice" }, [bi("只有當晚「和大家一起訂」的人可以選房。", "Only members booking with the team can choose rooms.")]));
        return card;
    }
    if (phase === "planning" || !d.rooms) {
        card.append(el("p", { className: "notice" }, [bi("負責人開放選房後，就可以在這裡選房間。", "You can pick a room here once selection opens.")]));
        return card;
    }
    if (d.rooms.length === 0) {
        card.append(el("p", { className: "notice" }, [bi("這一晚還沒有設定房間。", "No rooms have been set for this night yet.")]));
        return card;
    }
    const grid = el("div", { className: "rooms" });
    for (const room of d.rooms) grid.append(renderRoom(room, d, phase));
    card.append(grid);
    if (phase === "open" && !d.my_room_id) {
        card.append(el("p", { className: "notice" }, [bi("你這晚還沒選房間。", "You haven't picked a room for this night.")]));
    }
    return card;
}

function renderRoom(room, d, phase) {
    const mine = d.my_room_id === room.id;
    const full = room.occupants.length >= room.capacity;
    // 我目前的房間若被保留，就不能自行換房
    const myRoom = d.rooms.find((r) => r.id === d.my_room_id);
    const lockedIn = Boolean(myRoom && myRoom.reserved);
    const box = el("div", { className: "room" + (mine ? " is-mine" : "") + (full ? " is-full" : "") + (room.reserved ? " is-reserved" : "") });
    applyRoomColor(box, room.color, room.shade);
    box.append(el("div", { className: "room-head" }, [
        el("span", { className: "room-label" }, [typeDot(room.color), room.label,
            room.reserved ? el("span", { className: "lock-tag", text: "保留 Reserved" }) : null]),
        el("span", { className: "room-cap", text: room.occupants.length + " / " + room.capacity })
    ]));
    if (room.price > 0) {
        // 加入後每人金額：自己若還不在房內，人數 +1 來試算
        const n = mine ? room.occupants.length : room.occupants.length + 1;
        const ifJoin = Math.round(room.price / Math.min(Math.max(n, 1), room.capacity));
        box.append(el("div", { className: "room-price" }, [
            el("span", { text: "每晚 " + money(room.price) + " / night" }),
            // 保留房不開放選入，只顯示目前每人金額
            el("span", { className: "room-share", text: (mine || room.reserved ? "目前每人 Now " : "加入後每人 If you join ") + money(mine || room.reserved ? room.share_now : ifJoin) }),
            el("span", { className: "muted", text: "住滿每人 When full " + money(room.share_full) })
        ]));
    }
    const beds = el("ul", { className: "beds" });
    for (const o of room.occupants) {
        beds.append(o.placeholder
            ? el("li", { className: "is-placeholder", title: "占位床位（費用已有人負擔） Placeholder", text: "👤 " + o.name })
            : el("li", { className: o.member_id === me.id ? "is-me" : "", text: o.name }));
    }
    for (let i = room.occupants.length; i < room.capacity; i++) beds.append(el("li", { className: "is-empty", text: "空床位 Open" }));
    box.append(beds);

    if (phase === "open" && room.reserved) {
        box.append(el("p", { className: "muted small" }, [bi(mine ? "這間由負責人為你安排。" : "這間由負責人安排，無法自行選入。",
            mine ? "The organizer assigned you to this room." : "Assigned by the organizer; not open for selection.")]));
    } else if (phase === "open" && lockedIn) {
        // 已被安排在保留房，其他房間不顯示按鈕
    } else if (phase === "open") {
        if (mine) {
            box.append(el("button", { type: "button", className: "btn btn-ghost btn-sm", text: "離開這間 Leave",
                onclick: () => leaveRoom(d.id) }));
        } else {
            box.append(el("button", { type: "button", className: "btn btn-primary btn-sm",
                text: full ? "已滿 Full" : (d.my_room_id ? "換到這間 Move here" : "住這間 Join"), disabled: full,
                onclick: () => joinRoom(room.id) }));
        }
    }
    return box;
}

async function joinRoom(roomId) {
    try {
        await Api.post("api/rooms/" + roomId + "/join");
        showToast("已加入房間 Joined");
    } catch (error) {
        showToast(error.message);
    }
    await loadBoard();
}

async function leaveRoom(dateId) {
    try {
        await Api.post("api/rooms/leave", { date_id: dateId });
        showToast("已離開房間 Left the room");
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
