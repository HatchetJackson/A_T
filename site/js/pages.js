/* 依身分使用的功能頁：住宿付款管理、球員出席名單、變更紀錄。
 * 每頁的資料都由後端檢查權限；沒有權限時 API 會回 403，這裡只負責導向與顯示。
 */
"use strict";

const PAGE = document.body.dataset.page;
const PHASE_ZH = { planning: "規劃中", open: "開放選房", locked: "鎖定" };
const HKIND_ZH = { attendance: "出席", room: "房間", transport: "交通" };

async function initPage() {
    let session;
    try {
        session = await Api.loadSession();
    } catch (error) {
        showToast(error.message);
        return;
    }
    if (!session.member && !session.is_admin) { location.replace("./"); return; }
    const m = session.member;
    const isManager = session.is_admin || Boolean(m && m.is_viewer);
    const canRoster = isManager || Boolean(m && (m.role === "coach" || m.role === "leader"));
    // 沒有權限就回到一般頁面
    if ((PAGE === "payments" || PAGE === "history") && !isManager) { location.replace("./"); return; }
    if (PAGE === "roster" && !canRoster) { location.replace("./"); return; }

    mountNav(session, PAGE);
    if (m) {
        document.getElementById("meName").textContent = m.name;
        document.getElementById("meBox").hidden = false;
    }
    document.getElementById("main").hidden = false;
    if (PAGE === "payments") await loadPayments(document.getElementById("paymentsBody"));
    if (PAGE === "roster") await loadRoster();
    if (PAGE === "history") await loadHistory(true);
}

/* ---------- 球員出席名單 ---------- */
async function loadRoster() {
    const body = document.getElementById("rosterBody");
    let data;
    try {
        data = await Api.get("api/roster");
    } catch (error) {
        body.replaceChildren(el("p", { className: "form-error", text: error.message }));
        return;
    }
    if (!data.dates.length) { body.replaceChildren(el("p", { className: "card muted", text: "還沒有設定比賽日期。" })); return; }

    // 總覽表：每天去、不去、未填的人數
    const tbody = el("tbody");
    for (const d of data.dates) {
        tbody.append(el("tr", null, [
            el("td", { text: formatDay(d.day) }),
            el("td", { className: "num is-going", text: String(d.going.length) }),
            el("td", { className: "num", text: String(d.absent.length + d.stay_only.length) }),
            el("td", { className: "num", text: String(d.unfilled.length) })
        ]));
    }
    const summary = el("section", { className: "card" }, [
        el("h2", null, ["總覽 ", el("span", { className: "en-inline", text: "Summary" })]),
        el("div", { className: "table-wrap" }, [el("table", { className: "data-table roster-table" }, [
            el("thead", null, [el("tr", null, [el("th", { text: "日期 Date" }), el("th", { text: "會去比賽 Playing" }),
                el("th", { text: "不去 Not playing" }), el("th", { text: "未填寫 Pending" })])]), tbody])])
    ]);

    const row = (zh, en, names, cls) => el("div", { className: "roster-row " + cls }, [
        el("p", { className: "roster-k", text: zh + " " + en + "（" + names.length + "）" }),
        names.length ? el("ul", { className: "name-list" }, names.map((n) => el("li", { text: n })))
            : el("p", { className: "muted small", text: "—" })
    ]);
    const pager = dayPager(data.dates, (d) => el("article", { className: "card date-card" }, [
        el("h2", { className: "date-title", text: formatDay(d.day) }),
        row("會去比賽", "Playing", d.going, "is-going"),
        row("沒有去", "Not attending", d.absent, "is-not"),
        row("只住宿、不比賽", "Stay only", d.stay_only, "is-not"),
        row("未填寫", "Pending", d.unfilled, "is-pending")
    ]), { label: (d) => "去 " + d.going.length + " 人" });
    body.replaceChildren(summary, pager);
}

/* ---------- 變更紀錄 ---------- */
let historyFiltersReady = false;

async function loadHistory(first) {
    const params = new URLSearchParams();
    const member = document.getElementById("hMember").value;
    const kind = document.getElementById("hKind").value;
    const day = document.getElementById("hDay").value;
    if (member) params.set("member_id", member);
    if (kind) params.set("kind", kind);
    if (day) params.set("day", day);
    let data;
    try {
        data = await Api.get("api/history" + (params.toString() ? "?" + params : ""));
    } catch (error) {
        showToast(error.message);
        return;
    }
    if (!historyFiltersReady) {
        const ms = document.getElementById("hMember");
        ms.replaceChildren(el("option", { value: "", text: "全部成員" }));
        for (const m of data.members) ms.append(el("option", { value: String(m.id), text: m.name }));
        const ds = document.getElementById("hDay");
        ds.replaceChildren(el("option", { value: "", text: "全部日期" }));
        for (const d of data.days) ds.append(el("option", { value: d, text: formatDay(d) }));
        historyFiltersReady = true;
    }
    renderHistory(data.rows);
}

function renderHistory(rows) {
    const body = document.getElementById("historyBody");
    const onlyAfter = document.getElementById("hAfterBooking").checked;
    const shown = onlyAfter ? rows.filter((r) => r.phase === "open" || r.phase === "locked") : rows;
    if (!shown.length) { body.replaceChildren(el("p", { className: "card muted", text: "沒有符合的紀錄。（紀錄從這個功能上線後才開始保存）" })); return; }
    const tbody = el("tbody");
    for (const r of shown) {
        const t = new Date(r.at);
        const when = (t.getMonth() + 1) + "/" + t.getDate() + " " + String(t.getHours()).padStart(2, "0") + ":" + String(t.getMinutes()).padStart(2, "0");
        // 從「一起訂」改成別的、或在選房／鎖定後的變更特別標示，方便找出需要負責費用的人
        const leftGroup = r.kind === "attendance" && r.before.startsWith("和大家一起訂") && !r.after.startsWith("和大家一起訂");
        const late = r.phase === "open" || r.phase === "locked";
        tbody.append(el("tr", { className: leftGroup ? "is-alert" : "" }, [
            el("td", { className: "nowrap", text: when }),
            el("td", { text: r.member }),
            el("td", null, [el("span", { className: "mode-tag", text: HKIND_ZH[r.kind] || r.kind }),
                " " + (r.day ? formatDay(r.day) : "") + (r.item ? " " + r.item : "")]),
            el("td", null, [el("span", { className: "h-before", text: r.before }), " → ", el("strong", { text: r.after })]),
            el("td", { text: r.actor }),
            el("td", null, [el("span", { className: "phase-tag" + (late ? " is-late" : ""), text: PHASE_ZH[r.phase] || r.phase })])
        ]));
    }
    body.replaceChildren(el("section", { className: "card" }, [
        el("p", { className: "small muted", text: "共 " + shown.length + " 筆（最新的在最上面）。紅底：從「和大家一起訂」改成其他選項。" }),
        el("div", { className: "table-wrap" }, [el("table", { className: "data-table history-table" }, [
            el("thead", null, [el("tr", null, ["時間", "成員", "項目", "變更", "修改者", "當時階段"].map((h) => el("th", { text: h })))]),
            tbody])])
    ]));
}

if (PAGE === "history") {
    for (const id of ["hMember", "hKind", "hDay"]) document.getElementById(id).addEventListener("change", () => loadHistory(false));
    document.getElementById("hAfterBooking").addEventListener("change", () => loadHistory(false));
}

document.getElementById("logoutBtn").addEventListener("click", async () => {
    try { await Api.post("api/logout"); } catch { /* 忽略 */ }
    location.replace("./");
});

initPage();
