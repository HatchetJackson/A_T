/* 管理頁面：所有權限都由後端 /api/admin/* 驗證，這裡只負責畫面。 */
"use strict";

const loginPanel = document.getElementById("loginPanel");
const adminPanel = document.getElementById("adminPanel");
const codeDialog = document.getElementById("codeDialog");
let state = null;
let lastCodesText = "";
let session = null;
let fullAdmin = false;  // true：管理員模式；false：住宿負責人（只有住宿相關功能）

async function init() {
    const params = new URLSearchParams(location.search);
    const err = params.get("error");
    if (err) {
        document.getElementById("loginMsg").textContent =
            err === "forbidden" ? "這個 Google 帳號沒有管理員權限。" : "Google 登入失敗，請再試一次。";
        history.replaceState(null, "", location.pathname);
    }
    try {
        session = await Api.loadSession();
        fullAdmin = session.is_admin;
        const lodgingManager = !fullAdmin && session.member && session.member.perms.includes("lodging");
        if (!fullAdmin && !lodgingManager) {
            loginPanel.hidden = false;
            // 已用 Google 登入管理員、但目前在成員模式：由使用者自己切換
            if (session.can_admin) {
                const btn = document.getElementById("toAdminBtn");
                btn.hidden = false;
                btn.addEventListener("click", () => switchMode("admin"));
            }
            if (session.member) mountNav(session, "admin");
            return;
        }
        document.getElementById("adminTitle").textContent = fullAdmin ? "管理頁" : "住宿管理";
        document.title = fullAdmin ? "管理頁" : "住宿管理";
        for (const node of document.querySelectorAll("[data-admin-only]")) node.hidden = !fullAdmin;
        document.getElementById("lodgingNote").hidden = fullAdmin;
        await refresh();
    } catch (error) {
        if (error.status === 403) { loginPanel.hidden = false; return; }
        showToast(error.message);
    }
}

async function refresh() {
    try {
        state = await Api.get("api/admin/overview");
    } catch (error) {
        if (error.status === 403) { adminPanel.hidden = true; loginPanel.hidden = false; return; }
        throw error;
    }
    loginPanel.hidden = true;
    adminPanel.hidden = false;
    if (!document.getElementById("sidebar")) mountNav(session, fullAdmin ? "admin" : "lodgingManage");
    document.getElementById("adminLogoutBtn").hidden = !fullAdmin;
    renderSettings();
    renderTypes();
    renderRoomLabels();
    renderDayPanels();
    if (fullAdmin) {
        renderDates();
        renderMembers();
        loadPayments(document.getElementById("paymentsBody"));
    }
}

/* 包裝所有寫入動作：成功提示 + 重新載入，失敗顯示後端訊息 */
async function act(fn, okMessage) {
    try {
        const result = await fn();
        if (okMessage) showToast(okMessage);
        await refresh();
        return result;
    } catch (error) {
        showToast(error.message);
        return null;
    }
}

/* ---------- 階段與旅館 ---------- */
function renderSettings() {
    const s = state.settings;
    for (const r of document.querySelectorAll("input[name=phase]")) r.checked = r.value === s.phase;
    document.getElementById("hotelName").value = s.hotel_name;
    document.getElementById("hotelAddress").value = s.hotel_address;
    document.getElementById("hotelPhone").value = s.hotel_phone;
    document.getElementById("hotelMapUrl").value = s.hotel_map_url || "";
    const payer = document.getElementById("lodgingPayer");
    payer.replaceChildren(el("option", { value: "", text: "尚未指定" }));
    for (const m of state.members.filter((x) => x.uses_lodging)) {
        payer.append(el("option", { value: String(m.id), text: m.name, selected: m.id === s.lodging_payer_id }));
    }
}

document.getElementById("settingsForm").addEventListener("submit", (event) => {
    event.preventDefault();
    const phase = document.querySelector("input[name=phase]:checked")?.value;
    act(() => Api.put("api/admin/settings", {
        phase,
        hotel_name: document.getElementById("hotelName").value.trim(),
        hotel_address: document.getElementById("hotelAddress").value.trim(),
        hotel_phone: document.getElementById("hotelPhone").value.trim(),
        hotel_map_url: document.getElementById("hotelMapUrl").value.trim(),
        lodging_payer_id: Number(document.getElementById("lodgingPayer").value) || null
    }), "設定已儲存");
});

/* ---------- 日期 ---------- */
function renderDates() {
    const list = document.getElementById("dateList");
    list.replaceChildren();
    for (const d of state.dates) {
        list.append(el("li", null, [formatDay(d.day) + (d.lodging ? "・住" : ""),
            el("button", { type: "button", className: "chip-x", title: "刪除", text: "×", "aria-label": "刪除 " + formatDay(d.day),
                onclick: () => openDateDelete(d) })]));
    }
}

document.getElementById("dateForm").addEventListener("submit", (event) => {
    event.preventDefault();
    const start = document.getElementById("dateStart").value;
    const end = document.getElementById("dateEnd").value || start;
    if (!start) { showToast("請選擇開始日期"); return; }
    if (end < start) { showToast("結束日期不可早於開始日期"); return; }
    // 18.1：新增比賽日會重新開放住宿與交通，先讓管理員確認
    const span = start === end ? formatDay(start) : formatDay(start) + "～" + formatDay(end);
    if (!confirm("新增比賽日 " + span + "？\n\n新增後：\n・所有人都要重新確認出席\n・住宿若是「鎖定名單」會改回「開放選房」\n"
        + "・交通若是「安排完畢」會重新開放選擇\n・已分好的房間與已排好的車都會保留\n・所有人會收到賽程變更公告")) return;
    act(() => Api.post("api/admin/dates", { start, end }), "").then((r) => {
        if (!r) return;
        document.getElementById("dateStart").value = ""; document.getElementById("dateEnd").value = "";
        const notes = [r.reopened_lodging ? "住宿已改回開放選房" : "", r.reopened_transport ? "交通已重新開放" : ""].filter(Boolean);
        showToast("已新增 " + r.added + " 天" + (notes.length ? "；" + notes.join("、") : "") + "；已公告所有人");
    });
});

/* ---------- 刪除比賽日：先看影響再決定（18.1） ---------- */
const dateDialog = document.getElementById("dateDeleteDialog");
let dateDeleteTarget = null;

async function openDateDelete(d) {
    dateDeleteTarget = { date: d, keep: false, busFee: 0 };
    document.getElementById("dateDeleteTitle").textContent = "刪除 " + formatDay(d.day) + "？";
    document.getElementById("dateDeleteBody").replaceChildren(el("p", { className: "muted", text: "正在計算影響…" }));
    dateDialog.showModal();
    await renderDateImpact();
}

async function renderDateImpact() {
    const t = dateDeleteTarget;
    const body = document.getElementById("dateDeleteBody");
    let r;
    try {
        r = await Api.get("api/admin/dates/" + t.date.id + "/impact?keep_lodging=" + (t.keep ? "true" : "false"));
    } catch (error) {
        body.replaceChildren(el("p", { className: "notice", text: error.message }));
        return;
    }
    const sec = (title, kids) => el("section", { className: "impact-sec" }, [el("h3", { text: title }), ...kids]);
    const li = (text) => el("li", { text });
    const parts = [];

    // 住宿
    const lodging = [];
    if (r.nights.length) {
        lodging.push(el("p", null, [el("strong", { text: r.nights.map((n) => formatDay(n) + " 晚").join("、") }),
            " 不再需要住宿：" + r.rooms + " 間房、" + r.assignments + " 人已分房" + (r.placeholders ? "、" + r.placeholders + " 個假人" : "") + "會被刪除。"]));
        const keep = el("input", { type: "checkbox", checked: t.keep });
        keep.addEventListener("change", () => { t.keep = keep.checked; renderDateImpact(); });
        lodging.push(el("label", { className: "toggle impact-keep" }, [keep,
            el("span", null, [el("strong", { text: "保留住宿費（旅館不退費）" }),
                el("span", { className: "small muted", text: "勾選後，取消的那幾晚照原本的分攤收，金額也仍算進住宿費總額；之後可在「住宿費」頁調整或整筆取消。" })])]));
        lodging.push(el("p", { className: "small" }, ["住宿費總額：" + money(r.hotel_before) + " → ", el("strong", { text: money(r.hotel_after) })]));
        if (r.dues.length) {
            const tb = el("tbody");
            for (const x of r.dues) tb.append(el("tr", null, [el("td", { text: x.name }), el("td", { className: "num", text: money(x.before) }),
                el("td", { className: "num", text: money(x.after) }), el("td", { text: x.paid ? "已付 " + money(x.paid_amount) + "，需退差額" : "" })]));
            lodging.push(el("div", { className: "table-wrap" }, [el("table", { className: "data-table" }, [
                el("thead", null, [el("tr", null, ["名字", "原本", "之後", "付款"].map((h) => el("th", { text: h })))]), tb])]));
        } else {
            lodging.push(el("p", { className: "small muted", text: "沒有人的應付金額會改變。" }));
        }
    } else {
        lodging.push(el("p", { className: "small muted", text: "不影響任何住宿的晚上。" }));
    }
    parts.push(sec("🏨 住宿", lodging));

    // 交通
    const trans = [el("p", { className: "small", text: "會刪除 " + r.transport_removed + " 筆交通選擇（含這天所有人的選擇）。" })];
    if (r.car_legs_removed.length) {
        trans.push(el("p", { className: "small", text: "因此不再有人需要、會從車上移除的路段（駕駛會收到通知）：" }),
            el("ul", { className: "impact-list" }, r.car_legs_removed.map((x) => li(x.driver + "：" + formatDay(x.day) + " " + x.leg))));
    }
    if (r.new_undecided.length) {
        trans.push(el("p", { className: "small", text: "需要新的交通、會被通知重新選擇的人（" + r.new_undecided.length + " 段）：" }),
            el("ul", { className: "impact-list" }, r.new_undecided.map((x) => li(x.name + "：" + formatDay(x.day) + " " + x.leg))));
        if (r.transport_locked) trans.push(el("p", { className: "notice small", text: "交通目前是「安排完畢」，刪除後會自動取消，讓這些人可以選擇。" }));
    }
    parts.push(sec("🚗 交通", trans));

    // 小巴
    if (r.bus) {
        const fee = el("input", { type: "number", min: "0", max: "200000", step: "1", value: String(t.busFee || 0), className: "impact-fee",
            "aria-label": "小巴取消費" });
        const per = el("span", { className: "small muted" });
        const upd = () => {
            const n = Number(fee.value) || 0;
            t.busFee = n;
            per.textContent = n > 0 && r.bus.riders.length ? "每人約 " + money(Math.round(n / r.bus.riders.length)) : "";
        };
        fee.addEventListener("input", upd);
        upd();
        parts.push(sec("🚌 小巴", [
            el("p", { className: "small", text: "這天的小巴（" + money(r.bus.price) + "）與所有搭乘登記會刪除。登記搭乘：" +
                (r.bus.riders.length ? r.bus.riders.join("、") : "沒有人") }),
            el("label", { className: "field" }, [el("span", { text: "小巴取消費（沒有就填 0）：由上面登記搭乘的人平均分攤，付給小巴費代墊人" }),
                el("div", { className: "inline-form" }, [fee, per])])]));
    }

    parts.push(sec("其他", [el("ul", { className: "impact-list" }, [
        li("這天有 " + r.attending + " 人登記出席，出席資料會刪除" + (r.has_match_info ? "；這天的比賽資訊也會刪除" : "")),
        li("所有人會收到賽程變更公告；住宿、交通負責人會收到摘要"),
        li("受影響的出席、房間、交通都會寫入變更紀錄")])]));
    body.replaceChildren(...parts);
}

document.getElementById("dateDeleteCancel").addEventListener("click", () => dateDialog.close());
document.getElementById("dateDeleteConfirm").addEventListener("click", async () => {
    const t = dateDeleteTarget;
    if (!t) return;
    const btn = document.getElementById("dateDeleteConfirm");
    btn.disabled = true;
    const r = await act(() => Api.post("api/admin/dates/" + t.date.id + "/delete", { keep_lodging: t.keep, bus_fee: t.busFee || 0 }), "");
    btn.disabled = false;
    if (!r) return;
    dateDialog.close();
    showToast("已刪除 " + formatDay(r.day) + (r.kept_total ? "；保留住宿費 " + money(r.kept_total) : "")
        + (r.transport_unlocked ? "；交通已重新開放" : "") + "；已通知所有人");
});

/* ---------- 成員 ---------- */
function renderMembers() {
    const tbody = document.querySelector("#memberTable tbody");
    tbody.replaceChildren();
    for (const m of state.members) {
        tbody.append(el("tr", null, [
            nameCell(m),
            el("td", null, [roleSelect(m)]),
            el("td", { text: m.submitted ? "✓" : "—" }),
            el("td", null, [positionControls(m)]),
            el("td", { className: "actions" }, [
                el("button", { type: "button", className: "btn btn-ghost btn-sm", text: "重設個人碼",
                    onclick: async () => {
                        if (!confirm("重設 " + m.name + " 的個人碼？舊的碼會立即失效。")) return;
                        const r = await act(() => Api.post("api/admin/members/" + m.id + "/reset-code"));
                        if (r) showCodes(r.created, []);
                    } }),
                el("button", { type: "button", className: "btn btn-danger btn-sm", text: "刪除",
                    onclick: () => {
                        if (confirm("刪除 " + m.name + "？他的出席與房間資料會一併刪除。"))
                            act(() => Api.del("api/admin/members/" + m.id), "已刪除成員");
                    } })
            ])
        ]));
    }
}

document.getElementById("memberForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    const box = document.getElementById("memberNames");
    const names = box.value.split(/\r?\n/).map((s) => s.trim()).filter(Boolean);
    if (names.length === 0) { showToast("請輸入至少一個名字"); return; }
    if (names.some((n) => n.length > 30)) { showToast("名字最多 30 個字"); return; }
    const r = await act(() => Api.post("api/admin/members/bulk", { names }));
    if (r) { box.value = ""; showCodes(r.created, r.skipped); }
});

/* 18.2.1：修改名字。權限、出席、住宿、交通都以成員 id 關聯，改名後全部沿用 */
function nameCell(m) {
    const td = el("td", { className: "name-cell" });
    const show = () => {
        const edit = el("button", { type: "button", className: "chip-x", text: "✎", title: "修改名字", "aria-label": "修改 " + m.name + " 的名字" });
        edit.addEventListener("click", editing);
        td.replaceChildren(m.name + " ", edit);
    };
    const editing = () => {
        const input = el("input", { value: m.name, maxLength: 30, className: "name-input", "aria-label": "新的名字" });
        const save = el("button", { type: "button", className: "btn btn-primary btn-sm", text: "儲存" });
        const cancel = el("button", { type: "button", className: "btn btn-ghost btn-sm", text: "取消" });
        const submit = async () => {
            const name = input.value.trim();
            if (!name) { showToast("名字不可空白"); return; }
            if (name === m.name) { show(); return; }
            if (!confirm("把「" + m.name + "」改名為「" + name + "」？\n他的權限、出席、住宿、交通與個人碼都不變，登入時改選新名字。")) return;
            await act(() => Api.put("api/admin/members/" + m.id + "/name", { name }), "已改名為 " + name);
        };
        save.addEventListener("click", submit);
        cancel.addEventListener("click", show);
        input.addEventListener("keydown", (e) => {
            if (e.key === "Enter") { e.preventDefault(); submit(); }
            if (e.key === "Escape") { e.stopPropagation(); show(); }
        });
        td.replaceChildren(el("div", { className: "name-edit" }, [input, save, cancel]));
        input.focus();
        input.select();
    };
    show();
    return td;
}

const ROLE_LABELS = { player: "球員", coach: "教練", leader: "領隊", companion: "隨行人員", helper: "接送駕駛" };

/* 職位：社長／副社長（只有管理員能設定），以及住宿負責人、交通負責人 */
function positionControls(m) {
    const officer = el("select", { className: "role-select", "aria-label": m.name + " 的職位" }, [
        el("option", { value: "", text: "無職位", selected: !m.officer }),
        el("option", { value: "president", text: "社長", selected: m.officer === "president" }),
        el("option", { value: "vice_president", text: "副社長", selected: m.officer === "vice_president" })
    ]);
    const lodging = el("input", { type: "checkbox", checked: m.lodging_manager, "aria-label": m.name + " 住宿負責人" });
    const transport = el("input", { type: "checkbox", checked: m.transport_manager, "aria-label": m.name + " 交通負責人" });
    const save = () => act(() => Api.post("api/admin/members/" + m.id + "/positions", {
        officer: officer.value, lodging_manager: lodging.checked, transport_manager: transport.checked
    }), "已更新 " + m.name + " 的職位");
    for (const x of [officer, lodging, transport]) x.addEventListener("change", save);
    const helper = m.role === "helper";
    if (helper) for (const x of [officer, lodging, transport]) x.disabled = true;
    return el("div", { className: "position-controls" }, [officer,
        el("label", { className: "toggle" }, [lodging, " 住宿"]), el("label", { className: "toggle" }, [transport, " 交通"])]);
}

/* 身分：教練與領隊權限同一般成員，但不計入出賽球員人數 */
function roleSelect(m) {
    const select = el("select", { className: "role-select", "aria-label": m.name + " 的身分" });
    for (const [value, label] of Object.entries(ROLE_LABELS)) {
        select.append(el("option", { value, text: label, selected: m.role === value }));
    }
    select.addEventListener("change", () => act(() => Api.post("api/admin/members/" + m.id + "/role", { role: select.value }),
        m.name + " 已設為" + ROLE_LABELS[select.value]));
    return select;
}

function showCodes(created, skipped) {
    const rows = document.getElementById("codeRows");
    rows.replaceChildren();
    for (const c of created) rows.append(el("tr", null, [el("td", { text: c.name }), el("td", { className: "code-cell", text: c.code })]));
    document.getElementById("codeSkipped").textContent = skipped.length ? "已存在而略過：" + skipped.join("、") : "";
    lastCodesText = created.map((c) => c.name + "：" + c.code).join("\n");
    codeDialog.showModal();
}

document.getElementById("copyCodesBtn").addEventListener("click", async () => {
    try { await navigator.clipboard.writeText(lastCodesText); showToast("已複製"); }
    catch { showToast("無法自動複製，請手動選取"); }
});
document.getElementById("closeCodeBtn").addEventListener("click", () => {
    lastCodesText = "";
    document.getElementById("codeRows").replaceChildren();
    codeDialog.close();
});

/* ---------- 房型 ---------- */
function renderTypes() {
    const tbody = document.querySelector("#typeTable tbody");
    tbody.replaceChildren();
    for (const t of state.room_types) {
        const price = el("input", { type: "number", min: 0, max: 100000, step: 1, value: String(t.price), className: "price-input",
            "aria-label": t.name + " 每晚房價" });
        tbody.append(el("tr", null, [
            el("td", null, [typeDot(t.color), t.name]),
            el("td", { text: t.capacity + " 人" }),
            el("td", null, [price]),
            el("td", { className: "actions" }, [
                el("button", { type: "button", className: "btn btn-ghost btn-sm", text: "儲存房價",
                    onclick: () => {
                        const v = Number(price.value);
                        if (!Number.isInteger(v) || v < 0 || v > 100000) { showToast("房價請輸入 0–100000 的整數"); return; }
                        act(() => Api.put("api/admin/room-types/" + t.id, { price: v }), "已更新 " + t.name + " 房價");
                    } }),
                el("button", { type: "button", className: "btn btn-danger btn-sm", text: "刪除",
                    onclick: () => act(() => Api.del("api/admin/room-types/" + t.id), "已刪除房型") })
            ])
        ]));
    }
}

document.getElementById("typeForm").addEventListener("submit", (event) => {
    event.preventDefault();
    const name = document.getElementById("typeName").value.trim();
    const capacity = Number(document.getElementById("typeCap").value);
    const price = Number(document.getElementById("typePrice").value || 0);
    if (!name || !Number.isInteger(capacity) || capacity < 1 || capacity > 12) {
        showToast("請輸入房型名稱與 1–12 的人數"); return;
    }
    if (!Number.isInteger(price) || price < 0 || price > 100000) { showToast("房價請輸入 0–100000 的整數"); return; }
    act(() => Api.post("api/admin/room-types", { name, capacity, price }), "已新增房型").then((r) => {
        if (!r) return;
        for (const id of ["typeName", "typeCap", "typePrice"]) document.getElementById(id).value = "";
    });
});

/* ---------- 房間名稱（18.2.1）：每個名稱的所有晚上一起改，例如「雙人房 1」→「201」 ---------- */
function renderRoomLabels() {
    const box = document.getElementById("roomLabels");
    box.replaceChildren();
    const labels = new Map();  // 名稱 → { color, shade, capacity, nights }
    for (const d of state.dates) {
        for (const r of d.rooms || []) {
            const x = labels.get(r.label) || { color: r.color, capacity: r.capacity, nights: [] };
            x.nights.push(d.day);
            labels.set(r.label, x);
        }
    }
    if (!labels.size) { box.append(el("p", { className: "muted small", text: "還沒有房間。先在下方每天的面板新增房間。" })); return; }
    const inputs = [];
    const tbody = el("tbody");
    for (const [label, x] of labels) {
        const input = el("input", { maxLength: 50, placeholder: label, className: "label-input", "aria-label": label + " 的新名稱" });
        inputs.push([label, input]);
        tbody.append(el("tr", null, [
            el("td", null, [typeDot(x.color), label]),
            el("td", { text: x.capacity + " 人" }),
            el("td", { className: "small", text: x.nights.map(formatDay).join("、") }),
            el("td", null, [input])]));
    }
    const save = el("button", { type: "button", className: "btn btn-primary", text: "儲存房間名稱" });
    save.addEventListener("click", async () => {
        const renames = inputs.map(([old, input]) => ({ old, new: input.value.trim() })).filter((r) => r.new && r.new !== r.old);
        if (!renames.length) { showToast("請在「新名稱」欄填入要改的名稱"); return; }
        const r = await act(() => Api.put("api/admin/room-labels", { renames }), "");
        if (r) showToast("已改名 " + renames.length + " 個房間名稱（共 " + r.changed + " 晚）");
    });
    box.append(el("div", { className: "table-wrap" }, [el("table", { className: "data-table" }, [
        el("thead", null, [el("tr", null, ["房間", "人數", "有這間的晚上", "新名稱"].map((h) => el("th", { text: h })))]), tbody])]),
        el("div", { className: "form-actions" }, [save]));
}

/* ---------- 每日面板 ---------- */
function renderDayPanels() {
    const wrap = document.getElementById("dayPanels");
    wrap.replaceChildren();
    if (state.dates.length === 0) { wrap.append(el("p", { className: "muted", text: "請先新增比賽日期。" })); return; }

    wrap.append(dayPager(state.dates, renderDayPanel, {
        key: "admin.selectedDate",
        label: (d) => d.lodging ? "住" : ""
    }));
}

function renderDayPanel(d) {
    {
        const panel = el("div", { className: "day-panel" });
        const c = d.counts;
        panel.append(el("h3", null, [formatDay(d.day), " ",
            el("span", { className: d.lodging ? "night-tag" : "date-sub", text: d.lodging ? "當晚住宿" : "不需住宿" })]));
        // 接送駕駛不填住宿出席，不算未填寫
        const unfilledList = state.members.filter((m) => m.uses_lodging && !(String(d.id) in m.attendance));
        // 出賽球員人數：去掉教練與領隊
        const going = state.members.filter((m) => ["group", "self", "day_trip"].includes(m.attendance[String(d.id)])
            && !m.not_playing.includes(d.id));  // 只住宿、不去比賽的人不算
        const staffGoing = going.filter((m) => m.role !== "player");
        const restNames = state.members.filter((m) => m.not_playing.includes(d.id)).map((m) => m.name);
        // 球員出席名單（不含教練、領隊）
        const players = state.members.filter((m) => m.role === "player");
        const modeOf = (m) => m.attendance[String(d.id)];
        const pGoing = players.filter((m) => ["group", "self", "day_trip"].includes(modeOf(m)) && !m.not_playing.includes(d.id));
        const pAbsent = players.filter((m) => modeOf(m) === "absent");
        const pRest = players.filter((m) => m.not_playing.includes(d.id));
        const pUnfilled = players.filter((m) => modeOf(m) === undefined);
        const names = (list) => list.length ? list.map((m) => m.name).join("、") : "—";
        const roster = el("details", { className: "roster" }, [
            el("summary", null, ["球員出席名單：去 " + pGoing.length + " · 不去 " + (pAbsent.length + pRest.length + pUnfilled.length)]),
            el("p", { className: "small" }, [el("strong", { text: "會去比賽：" }), names(pGoing)]),
            el("p", { className: "small" }, [el("strong", { text: "沒有去：" }), names(pAbsent)]),
            el("p", { className: "small" }, [el("strong", { text: "只住宿、不比賽：" }), names(pRest)]),
            el("p", { className: "small" }, [el("strong", { text: "未填寫：" }), names(pUnfilled)])
        ]);
        panel.append(el("p", { className: "player-count" }, [
            "出賽球員 ", el("strong", { text: String(going.length - staffGoing.length) }), " 人",
            el("span", { className: "muted", text: (staffGoing.length ? " · " + roleBreakdown(staffGoing.map((m) => m.role)) + " 人" +
                "（" + staffGoing.map((m) => m.name).join("、") + "）" : "") +
                (restNames.length ? " · 只住宿不比賽：" + restNames.join("、") : "") })]));
        panel.append(roster);
        if (!d.lodging) {
            panel.append(statPanel(d, [["going", "會去"], ["absent", "沒有去"], ["unfilled", "未填寫"]]));
            return panel;
        }
        panel.append(statPanel(d, [["group", "一起訂"], ["self", "自己訂"], ["day_trip", "當日返回"], ["absent", "沒有去"], ["unfilled", "未填寫"]]));
        const groupMembers = state.members.filter((m) => m.attendance[String(d.id)] === "group");
        const assigned = new Set(d.rooms.flatMap((r) => r.occupants.map((o) => o.member_id)));
        const notAssigned = groupMembers.filter((m) => !assigned.has(m.id));
        const needBeds = groupMembers.length;
        const beds = d.rooms.reduce((sum, r) => sum + r.capacity, 0);
        panel.append(el("p", { className: "small muted",
            text: "需要床位 " + needBeds + "，目前房間共 " + beds + " 床" + (notAssigned.length ? "；尚未選房：" + notAssigned.map((m) => m.name).join("、") : "") }));

        // 新增房間
        if (state.room_types.length) {
            const select = el("select", { "aria-label": "房型" });
            for (const t of state.room_types) select.append(el("option", { value: String(t.id), text: t.name + "（" + t.capacity + "人，" + money(t.price) + "）" }));
            const count = el("input", { type: "number", min: 1, max: 30, value: "1", "aria-label": "間數" });
            const form = el("form", { className: "inline-form", noValidate: true }, [select, count,
                el("button", { type: "submit", className: "btn btn-primary", text: "新增房間" })]);
            form.addEventListener("submit", (e) => {
                e.preventDefault();
                act(() => Api.post("api/admin/rooms", { date_id: d.id, room_type_id: Number(select.value), count: Number(count.value) }), "已新增房間");
            });
            panel.append(form);
        } else {
            panel.append(el("p", { className: "small muted", text: "先在上方新增房型，才能建立房間。" }));
        }

        const grid = el("div", { className: "rooms" });
        for (const room of d.rooms) {
            const list = el("ul", { className: "beds" });
            for (const o of room.occupants) {
                if (o.placeholder) {
                    // 假人：顯示由誰付這個床位、付多少（17.7.1：可指定金額，可修改）
                    const who = o.payer ? "（" + o.payer + " 付" + (o.amount ? " " + money(o.amount) : "") + "）" : "";
                    const li = el("li", { className: "is-placeholder", title: o.payer ? "由 " + o.payer + " 付" : "沒有指定誰付（由代墊人吸收）" }, [
                        "👤 " + o.name + who + " ",
                        el("button", { type: "button", className: "chip-x", title: "修改假人", text: "✎", "aria-label": "修改假人" }),
                        el("button", { type: "button", className: "chip-x", title: "移除假人", text: "×", "aria-label": "移除假人",
                            onclick: () => act(() => Api.del("api/admin/placeholders/" + o.placeholder_id), "已移除假人") })]);
                    li.querySelector("[aria-label=修改假人]").addEventListener("click", () => {
                        const open = li.nextElementSibling && li.nextElementSibling.classList.contains("ph-edit");
                        if (open) { li.nextElementSibling.remove(); return; }
                        li.after(el("li", { className: "ph-edit" }, [placeholderFields(o, (body) =>
                            act(() => Api.put("api/admin/placeholders/" + o.placeholder_id, body), "已更新假人"), "儲存")]));
                    });
                    list.append(li);
                    continue;
                }
                list.append(el("li", null, [o.name + " ",
                    el("button", { type: "button", className: "chip-x", title: "移出", text: "×",
                        onclick: () => act(() => Api.del("api/admin/assignments/" + o.assignment_id), "已移出") })]));
            }
            for (let i = room.occupants.length; i < room.capacity; i++) list.append(el("li", { className: "is-empty", text: "空床位" }));
            grid.append(renderAdminRoom(room, d, list, groupMembers));
        }
        panel.append(grid);
        return panel;
    }
}

/* 單一房間卡片：保留開關、指定入住、刪除 */
function renderAdminRoom(room, d, list, groupMembers) {
    const inRoom = new Set(room.occupants.map((o) => o.member_id));
    const full = room.occupants.length >= room.capacity;

    // 保留開關
    const reserveBox = el("input", { type: "checkbox", checked: room.reserved, "aria-label": room.label + " 保留" });
    reserveBox.addEventListener("change", () => {
        const others = confirm("要同時套用到其他晚上的「" + room.label + "」嗎？\n按「確定」套用到所有晚上，按「取消」只改這一晚。");
        act(() => Api.put("api/admin/rooms/" + room.id + "/reserve", { reserved: reserveBox.checked, apply_all: others }),
            reserveBox.checked ? "已保留 " + room.label : "已取消保留 " + room.label);
    });

    // 指定入住：只列出當晚「一起訂」且不在這間房的人
    const pick = el("select", { "aria-label": "選擇要放入 " + room.label + " 的人" });
    pick.append(el("option", { value: "", text: "選擇成員…" }));
    for (const m of groupMembers) {
        if (!inRoom.has(m.id)) pick.append(el("option", { value: String(m.id), text: m.name }));
    }
    const allNights = el("input", { type: "checkbox", checked: true });
    const assignBtn = el("button", { type: "button", className: "btn btn-primary btn-sm", text: "放入", disabled: full });
    assignBtn.addEventListener("click", async () => {
        const memberId = Number(pick.value);
        if (!memberId) { showToast("請先選擇成員"); return; }
        const r = await act(() => Api.post("api/admin/rooms/" + room.id + "/assign", { member_id: memberId, apply_all: allNights.checked }));
        if (r) {
            let msg = "已放入：" + r.assigned.map(formatDay).join("、");
            if (r.skipped_full.length) msg += "；已滿略過：" + r.skipped_full.map(formatDay).join("、");
            showToast(msg);
        }
    });

    const renameBtn = el("button", { type: "button", className: "chip-x", text: "✎", title: "修改房間名稱", "aria-label": "修改 " + room.label + " 的名稱" });
    const head = el("div", { className: "room-head" }, [
        el("span", { className: "room-label" }, [typeDot(room.color), room.label, " ", renameBtn, room.reserved ? el("span", { className: "lock-tag", text: "保留" }) : null]),
        el("span", { className: "room-cap", text: room.occupants.length + " / " + room.capacity })]);
    renameBtn.addEventListener("click", () => {
        const open = head.nextElementSibling && head.nextElementSibling.classList.contains("room-rename");
        if (open) { head.nextElementSibling.remove(); return; }
        const input = el("input", { value: room.label, maxLength: 50, className: "label-input", "aria-label": "新的房間名稱" });
        const all = el("input", { type: "checkbox", checked: true });
        const save = el("button", { type: "button", className: "btn btn-primary btn-sm", text: "儲存" });
        save.addEventListener("click", () => {
            const label = input.value.trim();
            if (!label) { showToast("房間名稱不可空白"); return; }
            act(() => Api.put("api/admin/rooms/" + room.id + "/label", { label, apply_all: all.checked }), "已改名為 " + label);
        });
        input.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); save.click(); } });
        head.after(el("div", { className: "room-rename" }, [el("div", { className: "assign-row" }, [input, save]),
            el("label", { className: "toggle small" }, [all, " 其他晚上的「" + room.label + "」一起改"])]));
        input.focus();
        input.select();
    });

    const box = el("div", { className: "room" + (room.reserved ? " is-reserved" : "") }, [
        head,
        list,
        el("label", { className: "toggle" }, [reserveBox, " 保留（其他人不能自行選入或離開）"]),
        el("div", { className: "assign-row" }, [pick, assignBtn]),
        el("label", { className: "toggle small" }, [allNights, " 同時放入此人其他晚上的「" + room.label + "」"]),
        full ? null : placeholderForm(room),
        el("button", { type: "button", className: "btn btn-danger btn-sm", text: "刪除房間",
            onclick: () => {
                if (confirm("刪除 " + room.label + "？房內的人會被移出。"))
                    act(() => Api.del("api/admin/rooms/" + room.id), "已刪除房間");
            } })
    ]);
    applyRoomColor(box, room.color, room.shade);
    if (full) box.querySelector(".assign-row").append(el("span", { className: "muted small", text: "已滿" }));
    return box;
}

/* 加入假人：有人臨時不去但已經付了錢，用假人占住床位，房內其他人分攤不變 */
function placeholderForm(room) {
    const fields = placeholderFields(null, (body) =>
        act(() => Api.post("api/admin/placeholders", { room_id: room.id, ...body }), "已加入假人"), "加入假人");
    return collapsible("👤 加入假人（占床位）", "", el("div", { className: "stack" }, [
        el("p", { className: "small muted", text: "有人臨時不去、但已付了原本的住宿費時使用：假人占一個床位，房內其他人每人分攤的金額不變。選「誰付」會把這個床位的費用算在他身上。" }),
        el("p", { className: "small muted", text: "「指定金額」：不照這晚這間房的平均分攤，改成由他付這個金額（例如他實際交來的錢）；和平均分攤的差額由住宿代墊人吸收，代墊人實付會跟著變。" }),
        fields]), "placeholder-fold");
}

/* 假人的欄位：名稱、由誰付、指定金額（選填）。新增與修改共用 */
function placeholderFields(current, submit, buttonText) {
    const label = el("input", { maxLength: 30, value: current ? current.name : "假人", "aria-label": "假人名稱" });
    const payer = el("select", { "aria-label": "這個床位由誰付" }, [el("option", { value: "", text: "不指定誰付" })]);
    for (const m of state.members.filter((x) => x.uses_lodging)) payer.append(el("option", { value: String(m.id), text: m.name + " 付" }));
    if (current && current.payer_id) payer.value = String(current.payer_id);
    const amount = el("input", { type: "number", min: "1", max: "200000", step: "1", inputMode: "numeric", className: "ph-amount",
        placeholder: "指定金額（選填）", "aria-label": "指定金額（選填）", value: current && current.amount ? String(current.amount) : "" });
    const syncAmount = () => {
        amount.disabled = !payer.value;  // 要先選誰付，才能指定金額
        if (!payer.value) amount.value = "";
    };
    payer.addEventListener("change", syncAmount);
    syncAmount();
    const btn = el("button", { type: "button", className: "btn btn-ghost btn-sm", text: buttonText });
    btn.addEventListener("click", () => {
        const name = label.value.trim() || "假人";
        if (name.length > 30) { showToast("名稱最多 30 字"); return; }
        let value = null;
        if (amount.value.trim()) {
            value = Number(amount.value);
            if (!Number.isInteger(value) || value < 1 || value > 200000) { showToast("金額請輸入 1～200000 的整數"); return; }
        }
        submit({ label: name, payer_id: Number(payer.value) || null, amount: value });
    });
    return el("div", { className: "assign-row" }, [label, payer, amount, btn]);
}

/* 可點的統計方塊：點了顯示名單（和成員的住宿頁一樣）；一起訂名單標出已選房／未選房 */
const openAdminLists = {};

function statPanel(d, defs) {
    const key = String(d.id);
    const people = state.members.filter((m) => m.uses_lodging);
    const modeOf = (m) => m.attendance[key];
    const lists = {
        group: people.filter((m) => modeOf(m) === "group"),
        self: people.filter((m) => modeOf(m) === "self"),
        day_trip: people.filter((m) => modeOf(m) === "day_trip"),
        absent: people.filter((m) => modeOf(m) === "absent"),
        unfilled: people.filter((m) => modeOf(m) === undefined)
    };
    lists.going = [...lists.group, ...lists.self, ...lists.day_trip];
    const roomed = new Set(d.rooms.flatMap((r) => r.occupants.map((o) => o.member_id)));
    const grid = el("div", { className: "stats" + (defs.length === 3 ? " cols-3" : " cols-5") });
    const panel = el("div", { className: "list-panel", hidden: true });

    function show(which) {
        for (const b of grid.querySelectorAll("button")) {
            const active = b.dataset.key === which;
            b.classList.toggle("is-active", active);
            b.setAttribute("aria-expanded", String(active));
        }
        panel.replaceChildren();
        panel.hidden = !which;
        if (!which) return;
        const label = defs.find((x) => x[0] === which)[1];
        const list = lists[which];
        panel.append(el("p", { className: "list-title", text: label + "（" + list.length + "）" }));
        if (!list.length) { panel.append(el("p", { className: "muted small", text: "沒有人" })); return; }
        const markRooms = which === "group" && state.settings.phase !== "planning";
        if (markRooms) {
            const waiting = list.filter((m) => !roomed.has(m.id)).length;
            panel.append(el("p", { className: "room-legend" }, [
                el("span", { className: "legend-dot is-roomed" }), "已選房 " + (list.length - waiting),
                el("span", { className: "legend-dot is-unroomed" }), "未選房 " + waiting]));
        }
        const ul = el("ul", { className: "name-list" });
        for (const m of list) {
            const cls = markRooms ? (roomed.has(m.id) ? "is-roomed" : "is-unroomed") : "";
            ul.append(el("li", { className: cls }, [m.name,
                m.role !== "player" ? el("span", { className: "staff-tag", text: ROLE_TAG[m.role] || m.role }) : null,
                m.not_playing.includes(d.id) ? el("span", { className: "staff-tag rest-tag", text: "只住宿" }) : null,
                markRooms && !roomed.has(m.id) ? el("span", { className: "unroomed-tag", text: "未選房" }) : null]));
        }
        panel.append(ul);
    }

    defs.forEach(([k, label], i) => {
        const btn = el("button", { type: "button", className: "stat" + (i === 0 ? " is-main" : ""), dataset: { key: k } },
            [el("span", { className: "stat-num", text: String(lists[k].length) }), el("span", { className: "stat-label", text: label })]);
        btn.setAttribute("aria-expanded", "false");
        btn.addEventListener("click", () => {
            openAdminLists[key] = openAdminLists[key] === k ? null : k;
            show(openAdminLists[key]);
        });
        grid.append(btn);
    });
    show(openAdminLists[key] || null);
    return el("div", null, [grid, panel]);
}

const ROLE_TAG = { coach: "教練", leader: "領隊", companion: "隨行", helper: "接送駕駛" };

function stat(num, label, isMain) {
    return el("div", { className: "stat" + (isMain ? " is-main" : "") },
        [el("span", { className: "stat-num", text: String(num) }), el("span", { className: "stat-label", text: label })]);
}

document.getElementById("adminLogoutBtn").addEventListener("click", async () => {
    try { await Api.post("auth/admin-logout"); } catch { /* 忽略 */ }
    location.reload();
});

init();
