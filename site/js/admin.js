/* 管理頁面：所有權限都由後端 /api/admin/* 驗證，這裡只負責畫面。 */
"use strict";

const loginPanel = document.getElementById("loginPanel");
const adminPanel = document.getElementById("adminPanel");
const codeDialog = document.getElementById("codeDialog");
let state = null;
let lastCodesText = "";

async function init() {
    const params = new URLSearchParams(location.search);
    const err = params.get("error");
    if (err) {
        document.getElementById("loginMsg").textContent =
            err === "forbidden" ? "這個 Google 帳號沒有管理員權限。" : "Google 登入失敗，請再試一次。";
        history.replaceState(null, "", location.pathname);
    }
    try {
        const info = await Api.loadSession();
        if (!info.is_admin) { loginPanel.hidden = false; return; }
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
    document.getElementById("adminLogoutBtn").hidden = false;
    renderSettings();
    renderDates();
    renderMembers();
    renderTypes();
    renderDayPanels();
    loadPayments(document.getElementById("paymentsBody"));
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
}

document.getElementById("settingsForm").addEventListener("submit", (event) => {
    event.preventDefault();
    const phase = document.querySelector("input[name=phase]:checked")?.value;
    act(() => Api.put("api/admin/settings", {
        phase,
        hotel_name: document.getElementById("hotelName").value.trim(),
        hotel_address: document.getElementById("hotelAddress").value.trim(),
        hotel_phone: document.getElementById("hotelPhone").value.trim()
    }), "設定已儲存");
});

/* ---------- 日期 ---------- */
function renderDates() {
    const list = document.getElementById("dateList");
    list.replaceChildren();
    for (const d of state.dates) {
        list.append(el("li", null, [formatDay(d.day) + (d.lodging ? "・住" : ""),
            el("button", { type: "button", className: "chip-x", title: "刪除", text: "×",
                onclick: () => {
                    if (confirm("刪除 " + formatDay(d.day) + "？這天的出席與房間資料會一併刪除。"))
                        act(() => Api.del("api/admin/dates/" + d.id), "已刪除日期");
                } })]));
    }
}

document.getElementById("dateForm").addEventListener("submit", (event) => {
    event.preventDefault();
    const start = document.getElementById("dateStart").value;
    const end = document.getElementById("dateEnd").value || start;
    if (!start) { showToast("請選擇開始日期"); return; }
    if (end < start) { showToast("結束日期不可早於開始日期"); return; }
    act(() => Api.post("api/admin/dates", { start, end }), "已新增日期").then((r) => {
        if (r) { document.getElementById("dateStart").value = ""; document.getElementById("dateEnd").value = ""; }
    });
});

/* ---------- 成員 ---------- */
function renderMembers() {
    const tbody = document.querySelector("#memberTable tbody");
    tbody.replaceChildren();
    for (const m of state.members) {
        tbody.append(el("tr", null, [
            el("td", { text: m.name }),
            el("td", { text: m.submitted ? "✓" : "—" }),
            el("td", null, [el("label", { className: "toggle" }, [
                el("input", { type: "checkbox", checked: m.is_viewer, "aria-label": m.name + " 是否為檢視者",
                    onchange: (e) => act(() => Api.post("api/admin/members/" + m.id + "/viewer", { is_viewer: e.target.checked }),
                        e.target.checked ? m.name + " 已設為檢視者" : m.name + " 已取消檢視者") }),
                " 檢視者"])]),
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
            el("td", { text: t.name }),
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

/* ---------- 每日面板 ---------- */
function renderDayPanels() {
    const wrap = document.getElementById("dayPanels");
    wrap.replaceChildren();
    if (state.dates.length === 0) { wrap.append(el("p", { className: "muted", text: "請先新增比賽日期。" })); return; }

    for (const d of state.dates) {
        const panel = el("div", { className: "day-panel" });
        const c = d.counts;
        panel.append(el("h3", null, [formatDay(d.day), " ",
            el("span", { className: d.lodging ? "night-tag" : "date-sub", text: d.lodging ? "當晚住宿" : "不需住宿" })]));
        const unfilledList = state.members.filter((m) => !(String(d.id) in m.attendance));
        if (!d.lodging) {
            panel.append(el("div", { className: "stats cols-3" }, [
                stat(c.group + c.self + c.day_trip, "會去", true), stat(c.absent, "沒有去"), stat(c.unfilled, "未填寫")
            ]));
            if (unfilledList.length) panel.append(el("p", { className: "small" }, ["未填寫：", unfilledList.map((m) => m.name).join("、")]));
            wrap.append(panel);
            continue;
        }
        panel.append(el("div", { className: "stats" }, [
            stat(c.group, "一起訂", true), stat(c.self, "自己訂"), stat(c.day_trip, "當日返回"), stat(c.unfilled, "未填寫")
        ]));

        // 未填寫名單：只有管理員看得到，方便催人
        if (unfilledList.length) {
            panel.append(el("p", { className: "small" }, ["未填寫：", unfilledList.map((m) => m.name).join("、")]));
        }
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
                list.append(el("li", null, [o.name + " ",
                    el("button", { type: "button", className: "chip-x", title: "移出", text: "×",
                        onclick: () => act(() => Api.del("api/admin/assignments/" + o.assignment_id), "已移出") })]));
            }
            for (let i = room.occupants.length; i < room.capacity; i++) list.append(el("li", { className: "is-empty", text: "空床位" }));
            grid.append(el("div", { className: "room" }, [
                el("div", { className: "room-head" }, [el("span", { className: "room-label", text: room.label }),
                    el("span", { className: "room-cap", text: room.occupants.length + " / " + room.capacity })]),
                list,
                el("button", { type: "button", className: "btn btn-danger btn-sm", text: "刪除房間",
                    onclick: () => {
                        if (confirm("刪除 " + room.label + "？房內的人會被移出。"))
                            act(() => Api.del("api/admin/rooms/" + room.id), "已刪除房間");
                    } })
            ]));
        }
        panel.append(grid);
        wrap.append(panel);
    }
}

function stat(num, label, isMain) {
    return el("div", { className: "stat" + (isMain ? " is-main" : "") },
        [el("span", { className: "stat-num", text: String(num) }), el("span", { className: "stat-label", text: label })]);
}

document.getElementById("adminLogoutBtn").addEventListener("click", async () => {
    try { await Api.post("auth/admin-logout"); } catch { /* 忽略 */ }
    location.reload();
});

init();
