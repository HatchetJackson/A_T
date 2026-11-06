/* 交通頁面
 * 成員：依出席資料顯示每天需要的交通段，選擇小巴／搭車／自行前往／自己開車，查看交通費。
 * 管理員、社長、副社長、交通負責人：設定出發地、車資、小巴、車輛，代改成員交通，管理小巴費付款，查看汽車費。
 * 權限一律由後端檢查；這裡只負責畫面。所有資料都用 textContent 輸出。
 */
"use strict";

const KIND_LABEL = {
    minibus: ["小巴", "Minibus"], car: ["搭車", "Ride"], self: ["自行前往", "On my own"], drive: ["自己開車", "I'm driving"]
};
let session = null;
let manageData = null;

/* ---------- 啟動 ---------- */
async function init() {
    try {
        session = await Api.loadSession();
    } catch (error) {
        showToast(error.message);
        return;
    }
    // 尚未以成員或管理員登入 → 回住宿頁登入
    if (!session.member && !session.is_admin) {
        location.replace("./");
        return;
    }
    const page = document.body.dataset.page;
    const canManage = session.is_admin || Boolean(session.member && session.member.perms.includes("transport"));
    if (page === "transport" && !session.member) { location.replace("transport-manage.html"); return; }
    if (page === "transport-manage" && !canManage) { location.replace("transport.html"); return; }
    mountNav(session, page === "transport" ? "transport" : "transportManage");
    document.getElementById("main").hidden = false;
    if (session.member) {
        document.getElementById("meName").textContent = session.member.name;
        document.getElementById("meBox").hidden = false;
    }
    if (page === "transport") {
        await loadPersonal();
        // 從側邊欄「我的開車行程」進來時捲到該區塊
        if (location.hash === "#myDrives") document.getElementById("myDrives")?.scrollIntoView();
    } else {
        await loadManage();
    }
}

/* ---------- 成員：個人交通 ---------- */
async function loadPersonal() {
    try {
        const view = await Api.get("api/transport");
        document.getElementById("personal").hidden = false;
        renderPersonal(view, {
            banner: document.getElementById("transportBanner"),
            cost: document.getElementById("tCostBody"),
            dates: document.getElementById("tDates"),
            drives: document.getElementById("myDrivesBody"),
            drivesCard: document.getElementById("myDrives"),
            save: (body) => Api.put("api/transport/choice", body),
            reload: loadPersonal,
            managed: false
        });
        return view;
    } catch (error) {
        if (error.status === 401) { location.replace("./"); return null; }
        showToast(error.message);
        return null;
    }
}

function renderPersonal(view, ctx) {
    ctx.banner.className = "phase-banner" + (view.locked ? " is-locked" : "");
    ctx.banner.replaceChildren(view.locked
        ? el("strong", null, ["交通已鎖定", el("span", { className: "en", text: "Transport is locked. Contact the organizer to change." })])
        : el("strong", null, ["請選擇每一段的交通方式", el("span", { className: "en", text: "Please choose how you get there for each leg." })]),
    view.member.role === "helper"
        ? el("span", { className: "small" }, ["你是接送駕駛，請在「我的開車行程」設定可以接送的路段。",
            el("span", { className: "en", text: "As a helper driver, set the legs you can drive under “My driving schedule”." })])
        : el("span", { className: "small" }, [
            "需要哪幾段是依你的出席與住宿自動判斷；修改出席請到住宿頁。",
            el("span", { className: "en", text: "Legs are based on your attendance. Edit attendance on the Lodging page." })]));
    if (ctx.managed) ctx.banner.append(el("span", { className: "small", text: "你正在代 " + view.member.name + " 修改（不受鎖定限制）。" }));

    renderCosts(view, ctx.cost);
    if (ctx.drives) renderDrives(view, ctx);
    ctx.dates.replaceChildren();
    if (view.dates.length === 0) {
        ctx.dates.append(el("p", { className: "card muted" }, [bi("還沒有設定比賽日期。", "No dates yet.")]));
    }
    const locked = view.locked && !ctx.managed;
    // 一次顯示一天；代改別人時不記住日期，避免影響自己的頁面
    ctx.dates.append(dayPager(view.dates, (d) => renderDay(view, d, ctx, locked), {
        key: ctx.managed ? null : undefined,
        current: ctx.managed ? ctx.currentDate : undefined,
        onChange: ctx.managed ? (d) => { ctx.currentDate = d.id; } : undefined,
        label: (d) => {
            const open = d.legs.filter((l) => l.needed && !l.choice).length;
            return open ? open + " 段未選" : (d.needs_transport ? "已選好" : "");
        }
    }));
}

/* 駕駛的開車行程：列出每一段要載的人（駕駛本人當天沒去比賽也會列出） */
function renderDrives(view, ctx) {
    ctx.drivesCard.hidden = !view.my_car;
    ctx.drives.replaceChildren();
    if (!view.my_car) return;
    if (!view.my_drives.length) {
        ctx.drives.append(el("p", { className: "muted small" }, [bi("你的車還沒有開放任何路段，請在下方設定。", "No legs set yet. Set them below.")]));
        ctx.drives.append(renderMyCarEditor(view, ctx));
        return;
    }
    const ul = el("ul", { className: "cost-list" });
    for (const t of view.my_drives) {
        const label = view.labels[t.leg];
        ul.append(el("li", { className: "drive-row" }, [
            el("span", null, [formatDay(t.day) + " " + label.zh, el("span", { className: "en", text: label.en })]),
            el("span", { className: "drive-pax", text: t.passengers.length ? t.passengers.join("、") + "（" + t.passengers.length + "/" + view.my_car.seats + "）" : "尚無乘客 None" })
        ]));
    }
    ctx.drives.append(ul);
    ctx.drives.append(renderMyCarEditor(view, ctx));
}

/* 駕駛自己設定可載人數與可搭乘的路段；車資由交通負責人統一設定，這裡只顯示。
 * 已有乘客的路段不能取消（後端也會檢查）。 */
function renderMyCarEditor(view, ctx) {
    const legs = Object.keys(view.labels);
    const onMap = new Map(view.my_drives.map((t) => [t.date_id + "|" + t.leg, t.passengers.length]));
    const maxRiders = Math.max(0, ...view.my_drives.map((t) => t.passengers.length));
    const seats = el("input", { type: "number", min: Math.max(1, maxRiders), max: 12, value: String(view.my_car.seats),
        className: "price-input", "aria-label": "可載乘客數 Seats" });
    const checks = [];
    const tbody = el("tbody");
    for (const d of view.dates) {
        const cells = legs.map((leg) => {
            const k = d.id + "|" + leg;
            const riders = onMap.get(k) || 0;
            const cb = el("input", { type: "checkbox", checked: onMap.has(k), disabled: view.locked || riders > 0,
                dataset: { date: String(d.id), leg }, "aria-label": formatDay(d.day) + " " + view.labels[leg].zh });
            if (riders > 0) cb.title = "已有 " + riders + " 位乘客，不能取消";
            checks.push(cb);
            return el("td", { className: "center" }, [cb, riders > 0 ? el("span", { className: "t-meta", text: riders + " 人" }) : null]);
        });
        tbody.append(el("tr", null, [el("td", { text: formatDay(d.day) }), ...cells]));
    }
    const save = el("button", { type: "button", className: "btn btn-primary btn-sm", text: "儲存 Save", disabled: view.locked });
    save.addEventListener("click", async () => {
        const n = Number(seats.value);
        if (!Number.isInteger(n) || n < 1 || n > 12) { showToast("可載人數請填 1–12 / Seats must be 1–12"); return; }
        if (n < maxRiders) { showToast("人數不能少於目前乘客數 " + maxRiders + " / Seats cannot be fewer than passengers"); return; }
        try {
            await Api.put("api/transport/my-car", {
                seats: n,
                legs: checks.filter((x) => x.checked).map((x) => ({ date_id: Number(x.dataset.date), leg: x.dataset.leg }))
            });
            showToast("已更新 Updated");
        } catch (error) {
            showToast(error.message);
        }
        await ctx.reload();
    });
    return el("details", { className: "t-more my-car-edit" }, [
        el("summary", null, ["設定我的車", el("span", { className: "en-inline", text: "Set up my car" })]),
        el("p", { className: "small" }, [bi("勾選你可以載人的日期與路段（就算你當天沒去比賽也可以）。已有乘客的路段不能取消，需要調整請和乘客協調或聯絡交通負責人。",
            "Tick the legs you can drive, even on days you are not competing. Legs with passengers cannot be removed.")]),
        el("div", { className: "inline-form" }, [
            el("label", { className: "field" }, [el("span", { text: "可載乘客數 Seats" }), seats]),
            el("div", { className: "field" }, [el("span", { text: "每人每趟車資 Fares（由交通負責人設定）" }),
                el("strong", { className: "my-fare", text: "遠程 Long " + money(view.fares.long) + " · 近程 Short " + money(view.fares.short) })])
        ]),
        el("div", { className: "table-wrap" }, [el("table", { className: "data-table t-grid" }, [
            el("thead", null, [el("tr", null, [el("th", { text: "日期 Date" }), ...legs.map((leg) => el("th", null, [view.labels[leg].zh, el("span", { className: "en", text: view.labels[leg].en })]))])]),
            tbody])]),
        view.locked ? el("p", { className: "notice small" }, [bi("交通已鎖定，無法修改。", "Transport is locked.")]) : null,
        el("div", { className: "modal-actions" }, [save])
    ]);
}

function renderCosts(view, box) {
    const c = view.costs;
    box.replaceChildren();
    // 小巴費（付給代墊人）
    const bus = el("div", { className: "t-cost-block" }, [
        el("div", { className: "cost-head" }, [
            bi("小巴費", "Minibus", "t-cost-k"),
            el("span", { className: "cost-total", text: money(c.bus.total) }),
            c.bus.total > 0 ? (c.bus.paid && !c.bus.changed
                ? el("span", { className: "tag-paid", text: "已付款 Paid" })
                : el("span", { className: "tag-due", text: "未付款 Unpaid" })) : null
        ])
    ]);
    if (c.bus.total > 0) {
        bus.append(el("p", { className: "small" }, [bi("請付給代墊人：" + (c.bus.payer || "尚未指定"),
            "Pay to: " + (c.bus.payer || "not set yet"))]));
        const ul = el("ul", { className: "cost-list" });
        for (const d of c.bus.days) {
            ul.append(el("li", null, [el("span", { text: formatDay(d.day) + "（" + d.riders + " 人分攤 / " + d.riders + " riders）" }),
                el("span", { text: money(d.share) })]));
        }
        bus.append(collapsible("明細（" + c.bus.days.length + " 天）", "Details", ul));
        if (c.bus.paid && c.bus.changed) {
            bus.append(el("p", { className: "notice" }, [bi("付款後金額有變動（已付 " + money(c.bus.paid_amount) + "），請和代墊人確認。",
                "Amount changed after payment (paid " + money(c.bus.paid_amount) + ").")]));
        }
    }
    // 這次沒有訂小巴時就不顯示小巴費（除非之前已有金額）
    if (view.bus_enabled || c.bus.total > 0) box.append(bus);
    if (!view.bus_enabled && !c.car_owe.length && !view.my_car) {
        box.append(el("p", { className: "muted small" }, [bi("目前沒有交通費用。", "No transport costs yet.")]));
    }

    // 汽車費：我要付給哪位駕駛
    if (c.car_owe.length) {
        const oweTotal = c.car_owe.reduce((s, e) => s + e.total, 0);
        const owe = el("div", { className: "t-cost-block" }, [el("div", { className: "cost-head" }, [
            bi("搭車費（付給駕駛）", "Car fares (pay the driver)", "t-cost-k"), el("span", { className: "cost-total", text: money(oweTotal) })])]);
        const ul = el("ul", { className: "cost-list" });
        for (const e of c.car_owe) {
            ul.append(el("li", null, [el("span", { text: e.driver + "（" + e.rides.length + " 趟 rides）" }), el("span", { text: money(e.total) })]));
        }
        owe.append(collapsible("明細（" + c.car_owe.length + " 位駕駛）", "Details", ul));
        box.append(owe);
    }
    // 我是駕駛：可以收多少
    if (view.my_car) {
        const rec = el("div", { className: "t-cost-block" }, [
            el("div", { className: "cost-head" }, [bi("我可以收到的車資", "Fares I receive", "t-cost-k"),
                el("span", { className: "cost-total", text: money(c.receive_total) })])
        ]);
        const ul = el("ul", { className: "cost-list" });
        for (const e of c.car_receive) {
            ul.append(el("li", null, [el("span", { text: e.debtor + "（" + e.rides.length + " 趟 rides）" }), el("span", { text: money(e.total) })]));
        }
        if (!c.car_receive.length) ul.append(el("li", null, [el("span", { className: "muted", text: "目前沒有乘客 No passengers yet" })]));
        rec.append(c.car_receive.length ? collapsible("明細（" + c.car_receive.length + " 位乘客）", "Details", ul) : ul);
        box.append(rec);
    }
}

function renderDay(view, d, ctx, locked) {
    const card = el("article", { className: "card date-card" });
    card.append(el("div", { className: "date-head" }, [
        el("h2", { className: "date-title", text: formatDay(d.day) }),
        el("span", { className: "my-mode is-other" }, ["出賽球員 " + d.players + " 人",
            el("span", { className: "en", text: d.players + " players" })])
    ]));

    const mine = d.legs.filter((l) => l.needed);
    if (!d.attending && !d.needs_transport) {
        card.append(el("p", { className: "notice" }, [bi("你當天沒有去比賽，不需要交通。", "You are not attending this day.")]));
    } else if (!d.attending) {
        card.append(el("p", { className: "notice" }, [bi("你當天沒有比賽，但需要以下交通。", "You are not competing, but you need this transport.")]));
    }
    for (const leg of mine) card.append(renderLeg(view, d, leg, ctx, locked));

    // 其他人的交通與沒去的名單（折疊）
    const others = d.legs.filter((l) => !l.needed);
    const more = el("details", { className: "t-more" }, [el("summary", null, ["其他路段與沒去的人", el("span", { className: "en-inline", text: "Other legs" })])]);
    for (const leg of others) {
        more.append(el("h3", { className: "t-leg-title", text: view.labels[leg.leg].zh }), renderSummary(leg.summary));
    }
    more.append(el("p", { className: "small" }, ["當天沒有去 Not going：", d.not_going.length ? d.not_going.join("、") : "—"]));
    card.append(more);
    return card;
}

function renderLeg(view, d, leg, ctx, locked) {
    const label = view.labels[leg.leg];
    const box = el("div", { className: "t-leg" + (leg.choice ? "" : " is-undecided") });
    box.append(el("div", { className: "t-leg-head" }, [
        el("h3", { className: "t-leg-title" }, [label.zh, el("span", { className: "en", text: label.en })]),
        leg.choice ? null : el("span", { className: "tag-due", text: "未選擇 Not chosen" })
    ]));

    const group = el("div", { className: "t-options", role: "radiogroup", "aria-label": label.zh });
    const name = "leg-" + d.id + "-" + leg.leg + (ctx.managed ? "-m" : "");
    for (const opt of leg.options) {
        const selected = leg.choice && leg.choice.kind === opt.kind && (opt.car_id == null || leg.choice.car_id === opt.car_id);
        const full = (opt.kind === "car" && opt.used >= opt.seats) ||
            (opt.kind === "minibus" && opt.capacity > 0 && opt.used >= opt.capacity);
        const input = el("input", { type: "radio", name, checked: Boolean(selected), disabled: locked || (full && !selected) });
        input.addEventListener("change", async () => {
            try {
                await ctx.save({ date_id: d.id, leg: leg.leg, kind: opt.kind, car_id: opt.car_id ?? null });
                showToast("已儲存 Saved");
            } catch (error) {
                showToast(error.message);
            }
            await ctx.reload();
        });
        group.append(el("label", { className: "t-option" + (selected ? " is-selected" : "") }, [input, optionText(opt, full)]));
    }
    box.append(group, renderSummary(leg.summary));
    return box;
}

function optionText(opt, full) {
    const [zh, en] = KIND_LABEL[opt.kind];
    if (opt.kind === "minibus") {
        const cap = opt.capacity > 0 ? " · " + opt.used + "/" + opt.capacity + " 人" : "";
        return el("span", null, [zh + " " + en,
            el("span", { className: "t-meta", text: "一天 " + money(opt.price_day) + "，約每人 " + money(opt.share_est) + " / day" + cap }),
            full ? el("span", { className: "t-meta t-full", text: "已滿 Full" }) : null]);
    }
    if (opt.kind === "car") {
        return el("span", null, ["搭 " + opt.driver + " 的車 Ride with " + opt.driver,
            el("span", { className: "t-meta", text: money(opt.fare) + " / 趟 ride · 已搭 " + opt.used + "/" + opt.seats }),
            full ? el("span", { className: "t-meta t-full", text: "已滿 Full" }) : null]);
    }
    if (opt.kind === "drive") {
        return el("span", null, [zh + " " + en, el("span", { className: "t-meta", text: "可載 " + opt.seats + " 人 seats" })]);
    }
    return el("span", { text: zh + " " + en });
}

function renderSummary(s) {
    const rows = [];
    const add = (zh, en, names) => {
        if (!names.length) return;
        rows.push(el("li", null, [el("strong", { text: zh + " " + en + "（" + names.length + "）：" }), names.join("、")]));
    };
    add("小巴", "Minibus", s.minibus);
    for (const c of s.cars) add(c.driver + " 的車", "car " + c.passengers.length + "/" + c.seats, c.passengers);
    add("自己開車", "Driving", s.drive);
    add("自行前往", "On own", s.self);
    add("未選擇", "Not chosen", s.undecided);
    if (!rows.length) return el("p", { className: "muted small", text: "還沒有人選擇 No one yet" });
    return el("ul", { className: "t-summary" }, rows);
}

/* ---------- 交通管理（管理員、社長、副社長、交通負責人） ---------- */
async function loadManage() {
    try {
        manageData = await Api.get("api/transport/manage/overview");
    } catch (error) {
        if (error.status !== 403) showToast(error.message);
        return;
    }
    document.getElementById("managePanel").hidden = false;
    renderManageSettings();
    renderBusTable();
    renderCars();
    renderUndecided();
    renderActAs();
    renderBusPayments();
    renderCarDebts();
}

async function manageAct(fn, okMessage) {
    try {
        const r = await fn();
        if (okMessage) showToast(okMessage);
        await loadManage();
        return r;
    } catch (error) {
        showToast(error.message);
        return null;
    }
}

function renderManageSettings() {
    const s = manageData.settings;
    document.getElementById("originName").value = s.origin_name;
    document.getElementById("tLocked").checked = s.transport_locked;
    document.getElementById("busEnabled").checked = s.bus_enabled;
    // 沒有訂小巴時，小巴相關區塊都隱藏
    for (const id of ["busSection", "busPaySection", "busPayerField"]) document.getElementById(id).hidden = !s.bus_enabled;
    const payer = document.getElementById("busPayer");
    payer.replaceChildren(el("option", { value: "", text: "尚未指定" }));
    document.getElementById("fareLong").value = String(s.fare_long);
    document.getElementById("fareShort").value = String(s.fare_short);
    // 小巴代墊人：交通負責人或社長、副社長
    for (const m of manageData.members.filter((x) => x.can_pay_bus)) {
        payer.append(el("option", { value: String(m.id), text: m.name, selected: m.id === s.bus_payer_id }));
    }
}

document.getElementById("tSettingsForm")?.addEventListener("submit", (event) => {
    event.preventDefault();
    const origin = document.getElementById("originName").value.trim();
    if (!origin) { showToast("請輸入出發地名稱"); return; }
    const payer = document.getElementById("busPayer").value;
    const fareLong = Number(document.getElementById("fareLong").value || 0);
    const fareShort = Number(document.getElementById("fareShort").value || 0);
    if (![fareLong, fareShort].every((n) => Number.isInteger(n) && n >= 0 && n <= 10000)) { showToast("車資請填 0–10000 的整數"); return; }
    manageAct(() => Api.put("api/transport/manage/settings", {
        origin_name: origin,
        fare_long: fareLong,
        fare_short: fareShort,
        transport_locked: document.getElementById("tLocked").checked,
        bus_enabled: document.getElementById("busEnabled").checked,
        bus_payer_id: payer ? Number(payer) : null
    }), "已儲存設定");
});

function legHeaderCells() {
    return manageData.legs.map((leg) => el("th", { text: manageData.labels[leg].zh }));
}

function renderBusTable() {
    const wrap = document.getElementById("busTable");
    const tbody = el("tbody");
    for (const d of manageData.dates) {
        const price = el("input", { type: "number", min: 0, max: 200000, value: String(d.minibus.price), className: "price-input", "aria-label": formatDay(d.day) + " 小巴價格" });
        const cap = el("input", { type: "number", min: 0, max: 100, value: String(d.minibus.capacity), className: "price-input", "aria-label": formatDay(d.day) + " 人數上限" });
        const checks = manageData.legs.map((leg) => el("input", { type: "checkbox", checked: d.minibus.legs.includes(leg), dataset: { leg }, "aria-label": formatDay(d.day) + " " + manageData.labels[leg].zh }));
        const save = el("button", { type: "button", className: "btn btn-ghost btn-sm", text: "儲存" });
        save.addEventListener("click", () => {
            const p = Number(price.value), c = Number(cap.value);
            if (!Number.isInteger(p) || p < 0 || !Number.isInteger(c) || c < 0) { showToast("請輸入正確的數字"); return; }
            manageAct(() => Api.put("api/transport/manage/minibus/" + d.id, {
                price: p, capacity: c, legs: checks.filter((x) => x.checked).map((x) => x.dataset.leg)
            }), "已更新 " + formatDay(d.day) + " 小巴");
        });
        tbody.append(el("tr", null, [el("td", { text: formatDay(d.day) }), el("td", null, [price]), el("td", null, [cap]),
            ...checks.map((x) => el("td", { className: "center" }, [x])), el("td", null, [save])]));
    }
    wrap.replaceChildren(el("div", { className: "table-wrap" }, [el("table", { className: "data-table t-grid" }, [
        el("thead", null, [el("tr", null, [el("th", { text: "日期" }), el("th", { text: "一天價格" }), el("th", { text: "人數上限" }), ...legHeaderCells(), el("th")])]),
        tbody])]));
}

function renderCars() {
    const driver = document.getElementById("carDriver");
    const hasCar = new Set(manageData.cars.map((c) => c.driver_id));
    driver.replaceChildren(el("option", { value: "", text: "選擇駕駛…" }));
    for (const m of manageData.members) if (!hasCar.has(m.id)) driver.append(el("option", { value: String(m.id), text: m.name }));

    const list = document.getElementById("carList");
    list.replaceChildren();
    for (const car of manageData.cars) {
        const seats = el("input", { type: "number", min: 1, max: 12, value: String(car.seats), className: "price-input", "aria-label": "可載乘客數" });
        const on = new Set(car.legs.map((x) => x.date_id + "|" + x.leg));
        const checks = [];
        const tbody = el("tbody");
        for (const d of manageData.dates) {
            const cells = manageData.legs.map((leg) => {
                const cb = el("input", { type: "checkbox", checked: on.has(d.id + "|" + leg), dataset: { date: String(d.id), leg },
                    "aria-label": formatDay(d.day) + " " + manageData.labels[leg].zh });
                checks.push(cb);
                return el("td", { className: "center" }, [cb]);
            });
            tbody.append(el("tr", null, [el("td", { text: formatDay(d.day) }), ...cells]));
        }
        const save = el("button", { type: "button", className: "btn btn-primary btn-sm", text: "儲存這台車" });
        save.addEventListener("click", () => {
            const s = Number(seats.value);
            if (!Number.isInteger(s) || s < 1 || s > 12) { showToast("可載乘客數請填 1–12"); return; }
            manageAct(() => Api.put("api/transport/manage/cars/" + car.id, {
                seats: s,
                legs: checks.filter((x) => x.checked).map((x) => ({ date_id: Number(x.dataset.date), leg: x.dataset.leg }))
            }), "已更新 " + car.driver + " 的車");
        });
        const del = el("button", { type: "button", className: "btn btn-danger btn-sm", text: "移除駕駛" });
        del.addEventListener("click", () => {
            if (confirm("移除 " + car.driver + " 的車？搭這台車的人會變回未選擇。"))
                manageAct(() => Api.del("api/transport/manage/cars/" + car.id), "已移除");
        });
        list.append(el("div", { className: "car-card" }, [
            el("h3", { text: car.driver + " 的車" }),
            el("div", { className: "inline-form" }, [el("label", { className: "field" }, [el("span", { text: "可載乘客數" }), seats])]),
            el("p", { className: "small muted", text: "勾選可搭乘的日期與路段：" }),
            el("div", { className: "table-wrap" }, [el("table", { className: "data-table t-grid" }, [
                el("thead", null, [el("tr", null, [el("th", { text: "日期" }), ...legHeaderCells()])]), tbody])]),
            el("div", { className: "modal-actions" }, [del, save])
        ]));
    }
    if (!manageData.cars.length) list.append(el("p", { className: "muted small", text: "目前沒有駕駛。" }));
}

document.getElementById("carForm")?.addEventListener("submit", (event) => {
    event.preventDefault();
    const driverId = Number(document.getElementById("carDriver").value);
    const seats = Number(document.getElementById("carSeats").value);
    if (!driverId) { showToast("請選擇駕駛"); return; }
    if (!Number.isInteger(seats) || seats < 1 || seats > 12) { showToast("可載乘客數請填 1–12"); return; }
    manageAct(() => Api.post("api/transport/manage/cars", { driver_id: driverId, seats }), "已新增駕駛").then((r) => {
        if (r) document.getElementById("carSeats").value = "";
    });
});

function renderUndecided() {
    const box = document.getElementById("undecided");
    box.replaceChildren();
    let any = false;
    for (const d of manageData.dates) {
        if (!d.undecided.length) continue;
        any = true;
        box.append(el("p", { className: "small" }, [el("strong", { text: formatDay(d.day) + "（出賽球員 " + d.players + " 人）：" }), d.undecided.join("、")]));
    }
    if (!any) box.append(el("p", { className: "muted small", text: "所有人都選好了。" }));
}

function renderActAs() {
    const select = document.getElementById("actAs");
    const prev = select.value;
    select.replaceChildren(el("option", { value: "", text: "選擇成員…" }));
    for (const m of manageData.members) select.append(el("option", { value: String(m.id), text: m.name, selected: String(m.id) === prev }));
    if (prev) loadActAs(Number(prev));
}

document.getElementById("actAs")?.addEventListener("change", (e) => {
    const id = Number(e.target.value);
    if (id) loadActAs(id); else document.getElementById("actAsBody").replaceChildren();
});

let actAsDate = null;  // 代改時目前看的日期

async function loadActAs(memberId) {
    const body = document.getElementById("actAsBody");
    let view;
    try {
        view = await Api.get("api/transport/manage/member/" + memberId);
    } catch (error) {
        showToast(error.message);
        return;
    }
    const banner = el("div", { className: "phase-banner" });
    const cost = el("div");
    const dates = el("div", { className: "dates" });
    body.replaceChildren(banner, el("div", { className: "card cost-card" }, [cost]), dates);
    renderPersonal(view, {
        banner, cost, dates, managed: true,
        save: (b) => Api.put("api/transport/manage/choice", { member_id: memberId, ...b }),
        reload: async () => { await loadManage(); },
        set currentDate(v) { actAsDate = v; },
        get currentDate() { return actAsDate; }
    });
}

function renderBusPayments() {
    const box = document.getElementById("busPayments");
    const data = manageData.bus_payments;
    const unpaid = data.rows.filter((r) => r.total > 0 && !(r.paid && !r.changed)).length;
    const now = new Date();
    const stamp = now.getFullYear() + "/" + (now.getMonth() + 1) + "/" + now.getDate() + " "
        + String(now.getHours()).padStart(2, "0") + ":" + String(now.getMinutes()).padStart(2, "0");
    const pdf = el("button", { type: "button", className: "btn btn-ghost btn-sm no-print", text: "下載 PDF Download PDF" });
    pdf.addEventListener("click", () => printSection(box));
    const tbody = el("tbody");
    for (const r of data.rows) {
        if (r.total === 0 && !r.paid) continue;
        const status = el("div", { className: "pay-status" });
        if (r.paid) {
            status.append(el("span", { className: "tag-paid", text: "已付 Paid " + money(r.paid_amount) }));
            if (r.changed) status.append(el("span", { className: "tag-warn", text: "金額已變動" }));
        } else {
            status.append(el("span", { className: "print-only", text: "未付 Unpaid" }));
        }
        const btn = el("button", { type: "button", className: "no-print btn btn-sm " + (r.paid && !r.changed ? "btn-ghost" : "btn-primary"),
            text: r.paid ? (r.changed ? "以新金額標記" : "取消") : "標記已付" });
        btn.addEventListener("click", () => manageAct(() => Api.post("api/transport/manage/bus-payments/" + r.member_id,
            { paid: !r.paid || r.changed })));
        status.append(btn);
        tbody.append(el("tr", { className: r.paid && !r.changed ? "is-paid" : "" }, [
            el("td", { text: r.name }),
            el("td", null, [r.days.length ? collapsible(r.days.length + " 天", "", el("div", { className: "pay-nights" },
                r.days.map((d) => el("span", { text: formatDay(d.day) + "：" + money(d.share) })))) : el("span", { className: "muted", text: "—" })]),
            el("td", { className: "num", text: money(r.total) }),
            el("td", null, [status])
        ]));
    }
    if (!tbody.children.length) tbody.append(el("tr", null, [el("td", { text: "目前沒有人搭小巴", colSpan: 4, className: "muted" })]));
    box.replaceChildren(
        el("div", { className: "print-only print-head" }, [el("h2", { text: "小巴費付款明細 Minibus payments" }),
            el("p", { text: "產生時間 Generated: " + stamp + " · 代墊人 Payer: " + (data.payer || "—") })]),
        el("div", { className: "pay-tools no-print" }, [el("span", { className: "small", text: "代墊人：" + (data.payer || "尚未指定（請在基本設定選擇）") }), pdf]),
        el("div", { className: "pay-summary" }, [
            el("div", null, [bi("應收總額", "Total due", "pay-k"), el("strong", { text: money(data.grand_total) })]),
            el("div", null, [bi("已收", "Received", "pay-k"), el("strong", { text: money(data.paid_total) })]),
            el("div", null, [bi("未付人數", "Unpaid", "pay-k"), el("strong", { text: String(unpaid) })])
        ]),
        el("div", { className: "table-wrap" }, [el("table", { className: "data-table pay-table" }, [
            el("thead", null, [el("tr", null, [el("th", { text: "名字" }), el("th", { text: "明細" }), el("th", { text: "應付" }), el("th", { text: "狀態" })])]),
            tbody])]));
}

function renderCarDebts() {
    const box = document.getElementById("carDebts");
    box.replaceChildren();
    if (!manageData.car_debts.length) { box.append(el("p", { className: "muted small", text: "目前沒有人搭成員的車。" })); return; }
    for (const dv of manageData.car_debts) {
        const ul = el("ul", { className: "cost-list" });
        for (const e of dv.debtors) ul.append(el("li", null, [el("span", { text: e.debtor + "（" + e.rides.length + " 趟）" }), el("span", { text: money(e.total) })]));
        box.append(el("div", { className: "t-cost-block" }, [
            el("div", { className: "cost-head" }, [el("strong", { text: dv.driver + " 可收" }), el("span", { className: "cost-total", text: money(dv.total) })]),
            collapsible("明細（" + dv.debtors.length + " 位乘客）", "", ul)]));
    }
}

/* ---------- Event binding ---------- */
document.getElementById("logoutBtn").addEventListener("click", async () => {
    try { await Api.post("api/logout"); } catch { /* 忽略 */ }
    location.replace("./");
});

init();
