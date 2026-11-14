/* 交通相關頁面（依 <body data-page> 決定）：
 * - transport         成員：每天需要的交通段、選擇交通方式、我的交通費
 * - driving           駕駛：每天的開車行程、集合時間地點與一鍵通知、我的車、可收車資
 * - transport-manage  交通負責人、管理員：車輛安排看板、交通費、設定
 * - transport-fees    社長、副社長：交通費（唯讀）
 * 權限一律由後端檢查；這裡只負責畫面。所有資料都用 textContent 輸出。
 */
"use strict";

const KIND_LABEL = {
    minibus: ["小巴", "Minibus"], car: ["搭車", "Ride"], self: ["自行前往", "On my own"], drive: ["自己開車", "I'm driving"]
};
const PAGE = document.body.dataset.page;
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
    if (!session.member && !session.is_admin) { location.replace("./"); return; }
    const perms = session.is_admin ? ["transport"] : session.member.perms;
    // 管理員模式只用管理頁面；成員頁面不會自動切換模式
    if ((PAGE === "transport" || PAGE === "driving") && !session.member) { location.replace("transport-manage.html"); return; }
    if (PAGE === "transport-manage" && !perms.includes("transport")) { location.replace(session.member ? "transport.html" : "./"); return; }
    if (PAGE === "transport-fees" && !(perms.includes("transport") || perms.includes("officer"))) { location.replace("./"); return; }
    mountNav(session, { transport: "transport", driving: "driving", "transport-manage": "transportManage", "transport-fees": "transportFees" }[PAGE]);
    document.getElementById("main").hidden = false;
    if (session.member) {
        document.getElementById("meName").textContent = session.member.name;
        document.getElementById("meBox").hidden = false;
    }
    if (PAGE === "transport") await loadPersonal();
    else if (PAGE === "driving") await loadDriving();
    else if (PAGE === "transport-manage") { setupTabs(); await loadManage(); }
    else await loadFeesOnly();
}

async function getView() {
    try {
        return await Api.get("api/transport");
    } catch (error) {
        if (error.status === 401) { location.replace("./"); return null; }
        showToast(error.message);
        return null;
    }
}

/* ---------- 成員：個人交通 ---------- */
async function loadPersonal() {
    const view = await getView();
    if (!view) return;
    document.getElementById("personal").hidden = false;
    renderApply(view);
    renderPersonal(view, {
        banner: document.getElementById("transportBanner"),
        cost: document.getElementById("tCostBody"),
        dates: document.getElementById("tDates"),
        save: (body) => Api.put("api/transport/choice", body),
        reload: loadPersonal,
        managed: false
    });
}

function renderPersonal(view, ctx) {
    // 代改時不受「安排完畢」限制
    const arranged = view.locked && !ctx.managed;
    ctx.banner.className = "phase-banner" + (view.locked ? " is-locked" : "");
    ctx.banner.replaceChildren(view.locked
        ? el("strong", null, ["交通已安排完畢", el("span", { className: "en", text: "Transport is arranged. Contact the transport manager to change." })])
        : el("strong", null, ["請選擇每一段的交通方式", el("span", { className: "en", text: "Please choose how you get there for each leg." })]),
    view.member.role === "helper"
        ? el("span", { className: "small" }, ["你是接送駕駛，請到側邊欄「我的開車行程」設定可以接送的路段。",
            el("span", { className: "en", text: "As a helper driver, set your legs on the “My driving” page." })])
        : el("span", { className: "small" }, [
            view.locked ? "下面只列出你的交通方式與集合資訊。" : "需要哪幾段是依你的出席與住宿自動判斷；修改出席請到住宿頁。",
            el("span", { className: "en", text: view.locked ? "Below are your own arrangements and meeting info." : "Legs are based on your attendance. Edit attendance on the Lodging page." })]));
    if (ctx.managed) ctx.banner.append(el("span", { className: "small", text: "你正在代 " + view.member.name + " 修改（不受安排完畢限制）。" }));

    renderCosts(view, ctx.cost);
    ctx.dates.replaceChildren();
    if (view.dates.length === 0) {
        ctx.dates.append(el("p", { className: "card muted" }, [bi("還沒有設定比賽日期。", "No dates yet.")]));
        return;
    }
    // 一次顯示一天；代改別人時不記住日期，避免影響自己的頁面
    ctx.dates.append(dayPager(view.dates, (d) => renderDay(view, d, ctx, arranged), {
        key: ctx.managed ? null : undefined,
        current: ctx.managed ? ctx.currentDate : undefined,
        onChange: ctx.managed ? (d) => { ctx.currentDate = d.id; } : undefined,
        label: (d) => {
            const open = d.legs.filter((l) => l.needed && !l.choice).length;
            return open ? open + " 段未選" : (d.needs_transport ? "已選好" : "");
        }
    }));
}

/* 申請當駕駛：交通負責人核准後才成為駕駛 */
function renderApply(view) {
    const card = document.getElementById("applyCard");
    const body = document.getElementById("applyBody");
    body.replaceChildren();
    card.hidden = Boolean(view.my_car) || view.member.role === "helper";
    if (card.hidden) return;
    const a = view.application;
    if (a && a.status === "pending") {
        const cancel = el("button", { type: "button", className: "btn btn-ghost btn-sm", text: "撤回申請 Withdraw" });
        cancel.addEventListener("click", async () => {
            if (!confirm("撤回開車申請？")) return;
            try { await Api.del("api/transport/driver-apply"); showToast("已撤回 Withdrawn"); } catch (error) { showToast(error.message); }
            await loadPersonal();
        });
        body.append(el("p", { className: "notice" }, [bi("你的開車申請（可載 " + a.seats + " 人）正在等交通負責人核准。",
            "Your application (" + a.seats + " seats) is waiting for approval.")]), el("div", { className: "modal-actions" }, [cancel]));
        return;
    }
    if (view.locked) {
        body.append(el("p", { className: "muted small" }, [bi("交通已安排完畢；想幫忙開車請直接聯絡交通負責人。", "Transport is arranged. Contact the transport manager.")]));
        return;
    }
    if (a && a.status === "rejected") {
        body.append(el("p", { className: "notice small" }, [bi("上次的申請沒有被核准，有疑問請聯絡交通負責人；也可以重新申請。", "Your last application was not approved.")]));
    }
    const seats = el("input", { type: "number", min: 1, max: 12, value: "3", className: "price-input", "aria-label": "可載乘客數 Seats" });
    const note = el("input", { maxLength: 100, placeholder: "例如 車款、哪幾天可以開 e.g. car, days", "aria-label": "備註 Note" });
    const send = el("button", { type: "button", className: "btn btn-primary btn-sm", text: "送出申請 Apply" });
    send.addEventListener("click", async () => {
        const n = Number(seats.value);
        if (!Number.isInteger(n) || n < 1 || n > 12) { showToast("可載人數請填 1–12 / Seats must be 1–12"); return; }
        if (note.value.length > 100) { showToast("備註最多 100 字"); return; }
        try {
            await Api.post("api/transport/driver-apply", { seats: n, note: note.value.trim() });
            showToast("已送出，等交通負責人核准 Sent");
        } catch (error) {
            showToast(error.message);
        }
        await loadPersonal();
    });
    body.append(
        el("p", { className: "small" }, [bi("願意開車載隊友嗎？送出申請後，交通負責人核准你就會成為駕駛，可以設定載人的日期與路段。",
            "Willing to drive teammates? Once approved, you can set the legs you drive.")]),
        el("div", { className: "inline-form" }, [
            el("label", { className: "field" }, [el("span", { text: "可載乘客數 Seats" }), seats]),
            el("label", { className: "field grow" }, [el("span", { text: "備註 Note（選填）" }), note]), send]));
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
    if (view.bus_enabled || c.bus.total > 0) box.append(bus);

    // 搭車費：我要付給哪位駕駛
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
    // 其他費用（18.1）：要付的與自己先墊、可以收的
    const ex = c.extras || { owe: [], receive: [] };
    if (ex.owe.length) {
        const total = ex.owe.reduce((sum, e) => sum + e.amount, 0);
        const blk = el("div", { className: "t-cost-block" }, [el("div", { className: "cost-head" }, [
            bi("其他費用", "Other costs", "t-cost-k"), el("span", { className: "cost-total", text: money(total) })])]);
        const ul = el("ul", { className: "cost-list" });
        for (const e of ex.owe) {
            ul.append(el("li", null, [el("span", { text: (e.day ? formatDay(e.day) + " " : "") + e.title + "（付給 " + (e.pay_to || "交通負責人") + "）" }),
                el("span", { className: "pay-status" }, [el("span", { text: money(e.amount) }),
                    e.paid ? el("span", { className: "tag-paid", text: "已付" }) : el("span", { className: "tag-due", text: "未付" })])]));
        }
        blk.append(ul);
        box.append(blk);
    }
    if (ex.receive.length) {
        const blk = el("div", { className: "t-cost-block" }, [el("div", { className: "cost-head" }, [bi("你先墊的費用", "Costs you paid first", "t-cost-k")])]);
        const ul = el("ul", { className: "cost-list" });
        for (const e of ex.receive) {
            ul.append(el("li", null, [el("span", { text: (e.day ? formatDay(e.day) + " " : "") + e.title }),
                el("span", { text: e.club ? (e.club_settled ? "社費已撥還 " : "社費會撥還 ") + money(e.amount)
                    : "可收 " + money(e.due) + "（已收 " + money(e.collected) + "）" })]));
        }
        blk.append(ul);
        box.append(blk);
    }
    if (!box.children.length) box.append(el("p", { className: "muted small" }, [bi("目前沒有交通費用。", "No transport costs yet.")]));
    if (view.my_car) {
        box.append(el("p", { className: "small muted" }, [bi("你可以收到的車資在側邊欄「我的開車行程」。", "Fares you receive are on the “My driving” page.")]));
    }
}

function renderDay(view, d, ctx, arranged) {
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
    for (const leg of mine) card.append(arranged ? renderArrangedLeg(view, d, leg) : renderLeg(view, d, leg, ctx));

    return card;
}

/* 17.7.2：從學校出發的路段，集合在校內或校外 */
const CAMPUS = { in: ["校內", "On campus"], out: ["校外", "Off campus"] };

function campusTag(meet) {
    const c = meet && CAMPUS[meet.campus];
    return c ? el("span", { className: "campus-tag is-" + meet.campus, title: c[1], text: c[0] }) : null;
}

function choiceSentence(c) {
    if (c.kind === "car") return el("span", null, ["搭 " + c.driver + " 的車", el("span", { className: "en", text: "Ride with " + c.driver })]);
    const [zh, en] = KIND_LABEL[c.kind];
    return el("span", null, [zh, el("span", { className: "en", text: en })]);
}

/* 18.2：已選搭車或自己開車時，用小車子圖案顯示駕駛、乘客、集合時間與地點 */
function myCar(view, leg) {
    const c = leg.choice;
    if (!c || (c.kind !== "car" && c.kind !== "drive")) return null;
    const found = leg.summary.cars.find((x) => x.car_id === c.car_id);
    const opt = leg.options.find((o) => o.car_id === c.car_id);
    const seats = found ? found.seats : opt ? opt.seats : (c.kind === "drive" && view.my_car ? view.my_car.seats : 0);
    const showMeet = view.meet_legs.includes(leg.leg);
    return carShape({
        driver: c.kind === "drive" ? view.member.name : c.driver,
        passengers: found ? found.passengers : [], seats, driving: true, meet: c.meet
    }, showMeet, { me: view.member.name, emptyMeet: c.kind === "drive" ? "尚未設定（到「我的開車行程」設定）" : "駕駛尚未設定集合" });
}

/* 安排完畢：只顯示自己的選擇（搭車／開車用小車子圖案） */
function renderArrangedLeg(view, d, leg) {
    const label = view.labels[leg.leg];
    const box = el("div", { className: "t-leg is-arranged" + (leg.choice ? "" : " is-undecided") });
    box.append(el("div", { className: "t-leg-head" }, [
        el("h3", { className: "t-leg-title" }, [label.zh, el("span", { className: "en", text: label.en })])]));
    if (!leg.choice) {
        box.append(el("p", { className: "notice small" }, [bi("這一段還沒有安排，請聯絡交通負責人。", "Not arranged yet. Please contact the transport manager.")]));
        return box;
    }
    box.append(el("p", { className: "my-choice" }, [choiceSentence(leg.choice)]));
    const car = myCar(view, leg);
    if (car) box.append(el("div", { className: "my-car" }, [car]));
    return box;
}

/* 選擇交通方式。18.2：每台車的選項直接列出駕駛與乘客，不再列出整段的名單；
 * 已經選好搭車或開車時，上方用小車子圖案顯示，選項收進「更改」裡。 */
function renderLeg(view, d, leg, ctx) {
    const label = view.labels[leg.leg];
    const box = el("div", { className: "t-leg" + (leg.choice ? "" : " is-undecided") });
    box.append(el("div", { className: "t-leg-head" }, [
        el("h3", { className: "t-leg-title" }, [label.zh, el("span", { className: "en", text: label.en })]),
        leg.choice ? null : el("span", { className: "tag-due", text: "未選擇 Not chosen" })
    ]));

    const passengersOf = (carId) => (leg.summary.cars.find((x) => x.car_id === carId) || { passengers: [] }).passengers;
    const group = el("div", { className: "t-options", role: "radiogroup", "aria-label": label.zh });
    const name = "leg-" + d.id + "-" + leg.leg + (ctx.managed ? "-m" : "");
    for (const opt of leg.options) {
        const selected = leg.choice && leg.choice.kind === opt.kind && (opt.car_id == null || leg.choice.car_id === opt.car_id);
        const full = (opt.kind === "car" && opt.used >= opt.seats) ||
            (opt.kind === "minibus" && opt.capacity > 0 && opt.used >= opt.capacity);
        const input = el("input", { type: "radio", name, checked: Boolean(selected), disabled: full && !selected });
        input.addEventListener("change", async () => {
            try {
                await ctx.save({ date_id: d.id, leg: leg.leg, kind: opt.kind, car_id: opt.car_id ?? null });
                showToast("已儲存 Saved");
            } catch (error) {
                showToast(error.message);
            }
            await ctx.reload();
        });
        group.append(el("label", { className: "t-option" + (selected ? " is-selected" : "") },
            [input, optionText(opt, full, opt.kind === "car" ? passengersOf(opt.car_id) : null)]));
    }
    const car = myCar(view, leg);
    if (car) {
        box.append(el("p", { className: "my-choice" }, [choiceSentence(leg.choice)]), el("div", { className: "my-car" }, [car]));
        box.append(el("details", { className: "t-change" }, [
            el("summary", null, ["更改交通方式", el("span", { className: "en-inline", text: "Change" })]), group]));
    } else {
        box.append(group);
    }
    return box;
}

function optionText(opt, full, passengers) {
    const [zh, en] = KIND_LABEL[opt.kind];
    if (opt.kind === "minibus") {
        const cap = opt.capacity > 0 ? " · " + opt.used + "/" + opt.capacity + " 人" : "";
        return el("span", null, [zh + " " + en,
            el("span", { className: "t-meta", text: "一天 " + money(opt.price_day) + "，約每人 " + money(opt.share_est) + " / day" + cap }),
            full ? el("span", { className: "t-meta t-full", text: "已滿 Full" }) : null]);
    }
    if (opt.kind === "car") {
        // 17.7.2：選車時就看得到集合時間、校內／校外與地點；18.2：再列出這台車的乘客
        const m = opt.meet;
        const meet = m && (m.time || m.place || m.campus)
            ? el("span", { className: "t-meta t-meet" }, ["集合 " + (m.time || "時間未定") + " · ", campusTag(m), m.place || "地點未定"])
            : null;
        const pax = passengers || [];
        return el("span", null, [el("strong", { text: "駕駛：" + opt.driver }), el("span", { className: "en-inline", text: "Ride with " + opt.driver }),
            el("span", { className: "t-meta t-pax" }, ["乘客（" + opt.used + "/" + opt.seats + "）：", pax.length ? pax.join("、") : "尚無"]),
            el("span", { className: "t-meta", text: money(opt.fare) + " / 趟 ride" }),
            meet, full ? el("span", { className: "t-meta t-full", text: "已滿 Full" }) : null]);
    }
    if (opt.kind === "drive") {
        return el("span", null, [zh + " " + en, el("span", { className: "t-meta", text: "可載 " + opt.seats + " 人 seats" })]);
    }
    return el("span", { text: zh + " " + en });
}

/* ---------- 駕駛：我的開車行程 ---------- */
let drivingDate = null;

async function loadDriving() {
    const view = await getView();
    if (!view) return;
    const box = document.getElementById("drivingBody");
    box.replaceChildren();
    if (!view.my_car) {
        box.append(el("p", { className: "card muted" }, [bi("你目前不是駕駛。需要開車請聯絡交通負責人。", "You are not a driver. Contact the transport manager.")]));
        return;
    }
    if (view.locked) {
        box.append(el("p", { className: "phase-banner is-locked" }, [el("strong", null, ["交通已安排完畢", el("span", { className: "en", text: "Transport is arranged." })]),
            el("span", { className: "small", text: "路段不能再修改，但仍可設定集合時間地點並通知乘客。" })]));
    }
    // 依日期分頁，每頁列出那天的每一段
    const days = [];
    for (const t of view.my_drives) {
        let day = days.find((x) => x.id === t.date_id);
        if (!day) { day = { id: t.date_id, day: t.day, trips: [] }; days.push(day); }
        day.trips.push(t);
    }
    const trips = el("section", { className: "card", "aria-labelledby": "tripTitle" }, [
        el("h2", { className: "section-label", id: "tripTitle" }, ["每天的開車行程", el("span", { className: "en-inline", text: "Daily trips" })])]);
    if (!days.length) {
        trips.append(el("p", { className: "muted small" }, [bi("你的車還沒有開放任何路段，請在下方「設定我的車」勾選。", "No legs yet. Set them below.")]));
    } else {
        trips.append(dayPager(days, (d) => renderDriveDay(view, d), {
            key: null, current: drivingDate, onChange: (d) => { drivingDate = d.id; },
            label: (d) => d.trips.reduce((s, t) => s + t.passengers.length, 0) + " 位乘客"
        }));
    }
    box.append(trips);
    box.append(el("section", { className: "card cost-card" }, [
        el("h2", { className: "section-label" }, ["我可以收到的車資", el("span", { className: "en-inline", text: "Fares I receive" })]),
        renderReceive(view)]));
    box.append(el("section", { className: "card" }, [renderMyCarEditor(view)]));
}

function renderDriveDay(view, d) {
    const wrap = el("div", { className: "drive-day" });
    wrap.append(dayMatchInfo(view.matches?.[String(d.id)] || []));
    for (const t of d.trips) {
        const label = view.labels[t.leg];
        const card = el("article", { className: "trip" + (t.driving ? "" : " is-off") }, [
            el("div", { className: "trip-head" }, [
                el("h3", { className: "t-leg-title" }, [label.zh, el("span", { className: "en", text: label.en })]),
                t.driving ? el("span", { className: "tag-paid", text: "開車 Driving" })
                    : el("span", { className: "tag-warn", text: "你這段沒有選自己開車" })]),
            el("p", { className: "trip-pax" }, [el("strong", { text: "乘客 Passengers（" + t.passengers.length + "/" + view.my_car.seats + "）：" }),
                t.passengers.length ? t.passengers.join("、") : "尚無 None"])
        ]);
        if (t.can_meet) card.append(meetEditor(view, t));
        wrap.append(card);
    }
    return wrap;
}

/* 當天比賽（17.3）：所有人應抵達賽場的時間、比賽時間；資料取自注意事項的比賽資訊（不顯示對手） */
function dayMatchInfo(matches) {
    const box = el("div", { className: "day-match" }, [
        el("p", { className: "day-match-title" }, ["當天比賽", el("span", { className: "en", text: "Match day · 取自注意事項" })])]);
    if (!matches.length) {
        box.append(el("p", { className: "meet-chip is-empty", text: "比賽資訊尚未公布 Not announced yet" }));
        return box;
    }
    for (const m of matches) {
        box.append(el("div", { className: "day-match-row" }, [
            el("p", { className: "meet-chip is-arrive" }, [el("span", { className: "meet-chip-k", text: "所有人應抵達賽場的時間" }),
                el("strong", { text: m.assemble || "未定" })]),
            el("p", { className: "meet-chip is-time" }, [el("span", { className: "meet-chip-k", text: "比賽時間" }),
                el("strong", { text: m.kickoff || "未定" })])
        ]));
    }
    return box;
}

/* 集合時間與地點：儲存後可一鍵通知這一段的乘客 */
function meetEditor(view, t) {
    const time = el("input", { type: "time", value: t.meet?.time || "", "aria-label": "集合時間 Meeting time" });
    const place = el("input", { type: "text", maxLength: 80, value: t.meet?.place || "", placeholder: "例如 校門口 e.g. School gate",
        "aria-label": "集合地點 Meeting place" });
    // 17.7.2：從學校出發的路段可以標示集合在校內或校外
    const fromOrigin = (view.origin_legs || []).includes(t.leg);
    const campusName = "campus-" + t.date_id + "-" + t.leg;
    const campusOpts = [["", "不指定"], ["in", "校內 On campus"], ["out", "校外 Off campus"]].map(([v, text]) =>
        el("label", { className: "campus-opt" }, [el("input", { type: "radio", name: campusName, value: v,
            checked: (t.meet?.campus || "") === v }), text]));
    const campusValue = () => (campusOpts.map((l) => l.querySelector("input")).find((i) => i.checked)?.value) || "";
    const save = async (quiet) => {
        const body = { date_id: t.date_id, leg: t.leg, time: time.value, place: place.value.trim(), map_url: map.value.trim(),
            campus: fromOrigin ? campusValue() : "" };
        if (body.place.length > 80) { showToast("地點最多 80 字"); return false; }
        if (body.map_url && !body.map_url.startsWith("https://")) { showToast("地圖連結要用 https:// 開頭的 Google 地圖分享連結"); return false; }
        try {
            await Api.put("api/transport/my-car/meet", body);
            if (!quiet) showToast("已儲存集合資訊 Saved");
            t.meet = { time: body.time, place: body.place, map_url: body.map_url, campus: body.campus };
            return true;
        } catch (error) {
            showToast(error.message);
            return false;
        }
    };
    const map = el("input", { type: "url", maxLength: 300, value: t.meet?.map_url || "", placeholder: "https://maps.app.goo.gl/…（選填）",
        "aria-label": "集合地點 Google 地圖連結 Map link" });
    const saveBtn = el("button", { type: "button", className: "btn btn-ghost btn-sm", text: "儲存 Save" });
    saveBtn.addEventListener("click", () => save(false));
    const notify = el("button", { type: "button", className: "btn btn-primary btn-sm", text: "通知乘客 Notify",
        disabled: !t.passengers.length, title: t.passengers.length ? "" : "這一段還沒有乘客" });
    notify.addEventListener("click", async () => {
        if (!time.value && !place.value.trim() && !map.value.trim()) { showToast("請先填集合時間或地點"); return; }
        if (!(await save(true))) return;
        if (!confirm("把集合資訊發給這一段的 " + t.passengers.length + " 位乘客？")) return;
        try {
            const r = await Api.post("api/transport/my-car/meet/notify", { date_id: t.date_id, leg: t.leg });
            showToast("已通知 " + r.sent + " 位乘客 Sent");
        } catch (error) {
            showToast(error.message);
        }
    });
    return el("div", { className: "meet-editor" }, [
        el("label", { className: "field" }, [el("span", { text: "集合時間 Time" }), time]),
        fromOrigin ? el("fieldset", { className: "field campus-field" }, [
            el("legend", { text: "校內／校外 Campus" }), el("div", { className: "campus-opts" }, campusOpts)]) : null,
        el("label", { className: "field meet-place" }, [el("span", { text: "集合地點 Place" }), place]),
        el("label", { className: "field meet-map" }, [el("span", { text: "Google 地圖連結 Map link（選填）" }), map]),
        el("div", { className: "meet-actions" }, [saveBtn, notify])
    ]);
}

function renderReceive(view) {
    const c = view.costs;
    const box = el("div", { className: "t-cost-block" }, [
        el("div", { className: "cost-head" }, [bi("合計", "Total", "t-cost-k"), el("span", { className: "cost-total", text: money(c.receive_total) })]),
        el("p", { className: "small muted", text: "每人每趟：遠程 " + money(view.fares.long) + "、近程 " + money(view.fares.short) + "（由交通負責人設定）" })
    ]);
    const ul = el("ul", { className: "cost-list" });
    for (const e of c.car_receive) {
        const rides = el("ul", { className: "cost-list sub" }, e.rides.map((r) =>
            el("li", null, [el("span", { text: formatDay(r.day) + " " + view.labels[r.leg].zh }), el("span", { text: money(r.fare) })])));
        ul.append(el("li", { className: "debtor" }, [
            el("div", { className: "debtor-row" }, [el("span", { text: e.debtor + "（" + e.rides.length + " 趟 rides）" }), el("strong", { text: money(e.total) })]),
            collapsible("明細", "Details", rides)]));
    }
    if (!c.car_receive.length) ul.append(el("li", null, [el("span", { className: "muted", text: "目前沒有乘客 No passengers yet" })]));
    box.append(ul);
    return box;
}

/* ---------- 路段設定（駕駛自己、交通負責人共用） ----------
 * 每天分成去程／回程，每一段附上「給誰用」的說明與需要的人數；沒人需要的路段預設收起來。
 * 「依自己的行程勾選」一鍵勾好駕駛本人要走的路段；儲存前檢查可能誤勾的情況。 */
const DEPART_LEGS = ["to_venue", "lodging_to_venue", "origin_to_lodging"];
const RETURN_LEGS = ["to_lodging", "to_home", "lodging_to_origin"];

function legHints(labels) {
    const origin = labels.to_venue.zh.split(" → ")[0];
    return {
        to_venue: "當天從" + origin + "出發去比賽（前一晚沒住旅館的人）",
        lodging_to_venue: "前一晚住旅館，早上從旅館去比賽",
        origin_to_lodging: "只給「當天不比賽、直接去住宿處」的人（不經過比賽場地）",
        to_lodging: "比賽結束後一起去住宿處（當晚住旅館的人）",
        to_home: "比賽結束後直接回" + origin + "（當晚不住旅館的人）",
        lodging_to_origin: "前一晚住旅館、當天不比賽，直接從旅館回" + origin
    };
}

/* opts：dates、labels、selected（Set "dateId|leg"）、demand（{dateId:{leg:n}}）、riders（Map key→人數）、
 *       own（Set 駕駛本人需要的段）、who（"你" 或駕駛名字）、locked */
function legEditor(opts) {
    const { dates, labels, demand, riders, own, who, locked } = opts;
    const selected = new Set(opts.selected);
    const hints = legHints(labels);
    const box = el("div", { className: "leg-editor" });
    const need = (did, leg) => (demand[did] || demand[String(did)] || {})[leg] || 0;
    const origin = labels.to_venue.zh.split(" → ")[0];
    let current = null;  // 目前看的日期
    let pager = null;

    // 一次顯示一天（和其他頁面一樣用上一天／下一天切換），勾選狀態存在 selected，換頁不會遺失
    function render() {
        box.replaceChildren();
        if (!dates.length) { box.append(el("p", { className: "muted small", text: "還沒有比賽日期。" })); return; }
        pager = dayPager(dates, renderDay, {
            key: null, current, onChange: (d) => { current = d.id; },
            label: (d) => {
                const n = [...DEPART_LEGS, ...RETURN_LEGS].filter((l) => selected.has(d.id + "|" + l)).length;
                return (n ? "勾 " + n + " 段" : "未勾") + (dayWarnings(d).length ? " ⚠" : "");
            }
        });
        box.append(pager);
    }

    function renderDay(d) {
        const mine = [...DEPART_LEGS, ...RETURN_LEGS].filter((l) => own.has(d.id + "|" + l));
        const day = el("section", { className: "leg-day" }, [
            el("div", { className: "leg-day-head" }, [
                el("strong", { text: formatDay(d.day) }),
                el("span", { className: "muted small", text: mine.length
                    ? who + "這天的行程：" + mine.map((l) => labels[l].zh).join("、")
                    : who + "這天沒有需要的路段（沒去比賽）" })])
        ]);
        const warnBox = el("div", { className: "leg-warn", hidden: true });
        const refreshWarn = () => {
            const w = dayWarnings(d);
            warnBox.hidden = !w.length;
            warnBox.replaceChildren(...w.map((t) => el("p", { text: "⚠ " + t })));
            pager?.refreshLabels();
        };
        for (const [title, legs] of [["去程 Departure", DEPART_LEGS], ["回程 Return", RETURN_LEGS]]) {
            const rows = [];
            const idle = [];
            for (const leg of legs) {
                const key = d.id + "|" + leg;
                const n = need(d.id, leg);
                const r = riders.get(key) || 0;
                const row = legRow(d, leg, key, n, r, refreshWarn);
                (n > 0 || selected.has(key) || r > 0 ? rows : idle).push(row);
            }
            const group = el("div", { className: "leg-group" }, [el("p", { className: "leg-group-title", text: title }), ...rows]);
            if (!rows.length) group.append(el("p", { className: "muted small", text: "這天沒有人需要" + title.split(" ")[0] }));
            if (idle.length) group.append(collapsible("其他 " + idle.length + " 段（沒有人需要）", "", el("div", null, idle), "leg-idle"));
            day.append(group);
        }
        day.append(warnBox);
        refreshWarn();
        return day;
    }

    function legRow(d, leg, key, n, r, onToggle) {
        const cb = el("input", { type: "checkbox", checked: selected.has(key), disabled: locked || r > 0,
            "aria-label": formatDay(d.day) + " " + labels[leg].zh });
        cb.addEventListener("change", () => {
            if (cb.checked) selected.add(key); else selected.delete(key);
            onToggle();
        });
        return el("label", { className: "leg-row" + (n === 0 ? " is-idle" : "") + (own.has(key) ? " is-own" : "") }, [
            cb,
            el("span", { className: "leg-text" }, [
                el("span", { className: "leg-name", text: labels[leg].zh }),
                el("span", { className: "leg-hint", text: hints[leg] })]),
            el("span", { className: "leg-badges" }, [
                el("span", { className: "leg-need" + (n ? "" : " is-zero"), text: n ? "需要 " + n + " 人" : "沒人需要" }),
                own.has(key) ? el("span", { className: "leg-own", text: who === "你" ? "你的行程" : "駕駛行程" }) : null,
                r > 0 ? el("span", { className: "leg-riders", text: "已有 " + r + " 位乘客" }) : null])
        ]);
    }

    // 可能誤勾的情況（只提醒，不禁止）
    function dayWarnings(d) {
        const out = [];
        const on = (l) => selected.has(d.id + "|" + l);
        if (on("to_venue") && on("origin_to_lodging")) {
            out.push("同時勾了兩段都從" + origin + "出發的路段（去比賽場地、去住宿處），通常只會走其中一段。");
        }
        for (const legs of [DEPART_LEGS, RETURN_LEGS]) {
            const ownLeg = legs.find((l) => own.has(d.id + "|" + l));
            for (const l of legs) {
                if (ownLeg && on(l) && l !== ownLeg) {
                    out.push("「" + labels[l].zh + "」跟" + who + "自己當天的「" + labels[ownLeg].zh + "」不同路線，時間可能衝突。");
                }
            }
        }
        for (const l of [...DEPART_LEGS, ...RETURN_LEGS]) {
            if (on(l) && need(d.id, l) === 0 && !(riders.get(d.id + "|" + l) > 0)) {
                out.push("「" + labels[l].zh + "」目前沒有人需要。");
            }
        }
        return out;
    }

    render();
    return {
        node: box,
        keys: () => [...selected],
        useOwn() {
            selected.clear();
            for (const k of own) selected.add(k);
            for (const [k, r] of riders) if (r > 0) selected.add(k);  // 已有乘客的段保留
            render();
        },
        warnings() {
            return dates.flatMap((d) => dayWarnings(d).map((w) => formatDay(d.day) + "：" + w));
        }
    };
}

function confirmLegWarnings(editor) {
    const w = editor.warnings();
    return !w.length || confirm("請確認以下路段：\n\n・" + w.join("\n・") + "\n\n確定要這樣儲存嗎？");
}

/* 駕駛自己設定可載人數與可搭乘的路段。已有乘客的路段不能取消（後端也會檢查）。 */
function renderMyCarEditor(view) {
    const onMap = new Map(view.my_drives.map((t) => [t.date_id + "|" + t.leg, t.passengers.length]));
    const maxRiders = Math.max(0, ...view.my_drives.map((t) => t.passengers.length));
    const seats = el("input", { type: "number", min: Math.max(1, maxRiders), max: 12, value: String(view.my_car.seats),
        className: "price-input", "aria-label": "可載乘客數 Seats" });
    const own = new Set(view.dates.flatMap((d) => d.legs.filter((l) => l.needed).map((l) => d.id + "|" + l.leg)));
    // 新駕駛還沒設定任何路段：先依自己的行程勾好，確認後再儲存
    const fresh = onMap.size === 0;
    const editor = legEditor({ dates: view.dates, labels: view.labels, selected: fresh ? own : new Set(onMap.keys()),
        demand: view.leg_demand, riders: onMap, own, who: "你", locked: view.locked });
    const useOwn = el("button", { type: "button", className: "btn btn-ghost btn-sm", text: "依我自己的行程勾選", disabled: view.locked });
    useOwn.addEventListener("click", () => editor.useOwn());
    const save = el("button", { type: "button", className: "btn btn-primary btn-sm", text: "儲存 Save", disabled: view.locked });
    save.addEventListener("click", async () => {
        const n = Number(seats.value);
        if (!Number.isInteger(n) || n < 1 || n > 12) { showToast("可載人數請填 1–12 / Seats must be 1–12"); return; }
        if (n < maxRiders) { showToast("人數不能少於目前乘客數 " + maxRiders + " / Seats cannot be fewer than passengers"); return; }
        if (!confirmLegWarnings(editor)) return;
        try {
            await Api.put("api/transport/my-car", {
                seats: n,
                legs: editor.keys().map((k) => { const [did, leg] = k.split("|"); return { date_id: Number(did), leg }; })
            });
            showToast("已更新 Updated");
        } catch (error) {
            showToast(error.message);
        }
        await loadDriving();
    });
    return el("details", { className: "t-more my-car-edit", open: fresh && !view.locked }, [
        el("summary", null, ["設定我的車", el("span", { className: "en-inline", text: "Set up my car" })]),
        el("p", { className: "small" }, [bi("勾選你可以載人的路段（就算你當天沒去比賽也可以）。大部分駕駛載人的路線就是自己要走的路線，可以按「依我自己的行程勾選」。勾選後，你自己這一段的交通會自動設成「自己開車」；已有乘客的路段不能取消。",
            "Tick the legs you can drive — usually the same as your own trip. Legs with passengers cannot be removed.")]),
        fresh && !view.locked ? el("p", { className: "notice small", text: "已先依你自己的行程勾好，確認後按「儲存」。" }) : null,
        el("div", { className: "inline-form" }, [el("label", { className: "field" }, [el("span", { text: "可載乘客數 Seats" }), seats]), useOwn]),
        editor.node,
        view.locked ? el("p", { className: "notice small" }, [bi("交通已安排完畢，路段不能修改；需要調整請聯絡交通負責人。", "Transport is arranged. Contact the transport manager.")]) : null,
        el("div", { className: "modal-actions" }, [save])
    ]);
}

/* ---------- 交通管理：分頁 ---------- */
const TAB_KEY = "transport.manageTab";

function setupTabs() {
    const tabs = [...document.querySelectorAll(".tab-btn")];
    const show = (name) => {
        for (const t of tabs) {
            const on = t.dataset.tab === name;
            t.setAttribute("aria-selected", String(on));
            document.getElementById(t.getAttribute("aria-controls")).hidden = !on;
        }
        try { sessionStorage.setItem(TAB_KEY, name); } catch { /* 忽略 */ }
    };
    for (const t of tabs) t.addEventListener("click", () => show(t.dataset.tab));
    let saved = null;
    try { saved = sessionStorage.getItem(TAB_KEY); } catch { /* 忽略 */ }
    const fromHash = location.hash.replace("#", "");
    show(tabs.some((t) => t.dataset.tab === fromHash) ? fromHash : (tabs.some((t) => t.dataset.tab === saved) ? saved : tabs[0].dataset.tab));
}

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
    renderApplications();
    renderBoard();
    renderActAs();
    renderFees(manageData, true, loadManage);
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

/* ---------- 安排看板（18.2）：每台車一列「ABC 的車(2/4)：[乘客][乘客][空][空]」 ----------
 * 乘客的名字是小方塊，可以拖到別台車的空位、「未選擇」、「自行前往」或「小巴」；拖到滿車的乘客身上會互換位置。
 * 手機也可以「點一下名字 → 再點空位或區塊」移動。所有變更先暫存在畫面上，按「儲存」才一次送到後端
 * （PUT api/transport/manage/arrange），後端會再檢查座位、路段與權限。 */
let boardDate = null;
const pending = new Map();  // "日期id|路段|成員id" → 目的地（"car:車id"、"undecided"、"self"、"minibus"）
let picked = null;           // 點選模式：{ dateId, leg, mid }
let drag = null;
let suppressClick = false;

const POOLS = [["undecided", "未選擇", "is-undecided"], ["self", "自行前往", "is-self"], ["minibus", "小巴", "is-bus"]];

function zipPeople(names, ids) {
    return names.map((n, i) => ({ id: ids[i], name: n }));
}

function findLeg(dateId, legKey) {
    const d = manageData.board.find((x) => x.id === dateId);
    return d ? d.legs.find((l) => l.leg === legKey) : null;
}

/* 原本的安排套上尚未儲存的變更，得到畫面上目前的樣子 */
function workingLeg(dateId, leg) {
    const groups = new Map();
    for (const c of leg.cars) groups.set("car:" + c.car_id, zipPeople(c.passengers, c.passenger_ids));
    groups.set("undecided", zipPeople(leg.undecided, leg.undecided_ids));
    groups.set("self", zipPeople(leg.self, leg.self_ids));
    groups.set("minibus", zipPeople(leg.minibus, leg.minibus_ids));
    const orig = new Map();
    for (const [loc, arr] of groups) for (const p of arr) orig.set(p.id, loc);
    for (const [key, loc] of pending) {
        const [d, lg, mid] = key.split("|");
        if (Number(d) !== dateId || lg !== leg.leg) continue;
        const id = Number(mid);
        const from = orig.get(id);
        if (from === undefined || from === loc || !groups.has(loc)) { pending.delete(key); continue; }
        for (const arr of groups.values()) {
            const i = arr.findIndex((p) => p.id === id);
            if (i >= 0) { groups.get(loc).push(arr.splice(i, 1)[0]); break; }
        }
    }
    return { groups, orig };
}

function locOf(groups, mid) {
    for (const [loc, arr] of groups) if (arr.some((p) => p.id === mid)) return loc;
    return null;
}

function carOfLoc(leg, loc) {
    return loc && loc.startsWith("car:") ? leg.cars.find((c) => "car:" + c.car_id === loc) : null;
}

/* 移動一個人；target 是另一個人（拖到滿車的乘客身上）時兩人互換 */
function boardMove(dateId, legKey, mid, loc, swapWith = null) {
    const leg = findLeg(dateId, legKey);
    if (!leg) return;
    const { groups, orig } = workingLeg(dateId, leg);
    const from = locOf(groups, mid);
    if (!from || from === loc) return;
    const set = (id, to) => {
        const key = dateId + "|" + legKey + "|" + id;
        if (orig.get(id) === to) pending.delete(key); else pending.set(key, to);
    };
    const car = carOfLoc(leg, loc);
    if (car && car.driver_id === mid) { showToast("駕駛不能當自己車的乘客"); return; }
    if (swapWith !== null) {
        const back = carOfLoc(leg, from);
        if (back && back.driver_id === swapWith) { showToast("駕駛不能當自己車的乘客"); return; }
        set(mid, loc);
        set(swapWith, from);
    } else {
        if (car && groups.get(loc).length >= car.seats) { showToast(car.driver + " 的車已滿，可以拖到某位乘客身上互換"); return; }
        if (loc === "minibus" && !leg.minibus_open) { showToast("這一段沒有小巴"); return; }
        set(mid, loc);
    }
    picked = null;
    renderBoard();
}

function renderBoard() {
    const box = document.getElementById("board");
    box.replaceChildren();
    if (!manageData.board.length) { box.append(el("p", { className: "muted", text: "請先新增比賽日期。" })); return; }
    // 先算一次，把已經失效的暫存變更清掉
    for (const d of manageData.board) for (const leg of d.legs) workingLeg(d.id, leg);
    box.append(boardSaveBar());
    box.append(dayPager(manageData.board, renderBoardDay, {
        key: null, current: boardDate, onChange: (d) => { if (boardDate !== d.id) picked = null; boardDate = d.id; },
        label: (d) => {
            const changed = [...pending.keys()].filter((k) => Number(k.split("|")[0]) === d.id).length;
            const n = d.legs.reduce((s, l) => s + workingLeg(d.id, l).groups.get("undecided").length, 0);
            return [changed ? changed + " 筆未儲存" : "", n ? n + " 人次未選" : ""].filter(Boolean).join("・");
        }
    }));
}

function boardSaveBar() {
    const n = pending.size;
    const bar = el("div", { className: "arr-savebar" + (n ? " has-changes" : "") });
    if (!n) {
        bar.append(el("p", { className: "muted small" }, [bi("拖曳乘客的名字到別台車的空位或下方區塊；手機可以先點名字再點目的地。改完按「儲存」。",
            "Drag names to rearrange, then Save.")]));
        return bar;
    }
    const reset = el("button", { type: "button", className: "btn btn-ghost btn-sm", text: "還原 Undo all" });
    reset.addEventListener("click", () => { pending.clear(); picked = null; renderBoard(); });
    const save = el("button", { type: "button", className: "btn btn-primary btn-sm", text: "儲存 Save" });
    save.addEventListener("click", () => saveBoard(save));
    bar.append(el("p", { className: "arr-savebar-text" }, [el("strong", { text: "有 " + n + " 筆變更還沒儲存" }),
        el("span", { className: "en-inline", text: n + " unsaved" })]), el("div", { className: "arr-savebar-btns" }, [reset, save]));
    return bar;
}

async function saveBoard(btn) {
    const byDate = new Map();
    for (const [key, loc] of pending) {
        const [d, leg, mid] = key.split("|");
        const move = loc.startsWith("car:") ? { member_id: Number(mid), leg, kind: "car", car_id: Number(loc.slice(4)) }
            : { member_id: Number(mid), leg, kind: loc === "undecided" ? null : loc, car_id: null };
        if (!byDate.has(d)) byDate.set(d, []);
        byDate.get(d).push(move);
    }
    btn.disabled = true;
    let saved = 0;
    for (const [d, moves] of byDate) {
        try {
            const r = await Api.put("api/transport/manage/arrange", { date_id: Number(d), moves });
            saved += r.changed;
            for (const key of [...pending.keys()]) if (key.startsWith(d + "|")) pending.delete(key);
        } catch (error) {
            const day = manageData.board.find((x) => String(x.id) === d);
            showToast((day ? formatDay(day.day) + "：" : "") + error.message);
            await loadManage();
            return;
        }
    }
    showToast("已儲存 " + saved + " 筆變更，已通知相關的人 Saved");
    await loadManage();
}

window.addEventListener("beforeunload", (e) => {
    if (pending.size) { e.preventDefault(); e.returnValue = ""; }
});

function renderBoardDay(d) {
    const labels = manageData.labels;
    const main = el("div", { className: "board-main" });
    if (!d.legs.length) main.append(el("p", { className: "muted", text: "這天沒有人需要交通。" }));
    for (const leg of d.legs) {
        const { groups, orig } = workingLeg(d.id, leg);
        const showMeet = manageData.meet_legs.includes(leg.leg);
        const chip = (p, loc) => arrChip(d.id, leg.leg, p, loc, orig.get(p.id) !== loc);
        const rows = el("div", { className: "arr-cars" });
        for (const c of leg.cars) {
            const loc = "car:" + c.car_id;
            const pax = groups.get(loc);
            const slots = el("div", { className: "arr-slots" }, pax.map((p) => chip(p, loc)));
            for (let i = pax.length; i < c.seats; i++) slots.append(dropButton(d.id, leg.leg, loc, "空位", "arr-empty"));
            const over = pax.length > c.seats;
            rows.append(el("div", { className: "arr-car" + (c.driving ? "" : " is-warn") + (over ? " is-over" : ""),
                dataset: { drop: loc, date: String(d.id), leg: leg.leg } }, [
                el("p", { className: "arr-car-head" }, [el("strong", { text: c.driver + " 的車" }),
                    el("span", { className: "arr-cap", text: "(" + pax.length + "/" + c.seats + ")" }), "："]),
                slots,
                showMeet ? carMeet(c.meet) : null,
                c.driving ? null : el("p", { className: "car-warn", text: "⚠ 駕駛這段沒有選自己開車" })
            ]));
        }
        if (!leg.cars.length) rows.append(el("p", { className: "muted small", text: "這一段沒有開放的車" }));
        const pools = el("div", { className: "arr-pools" });
        for (const [loc, title, cls] of POOLS) {
            const people = groups.get(loc);
            if (loc === "minibus" && !leg.minibus_open && !people.length) continue;
            pools.append(el("div", { className: "arr-pool " + cls, dataset: { drop: loc, date: String(d.id), leg: leg.leg } }, [
                el("p", { className: "side-group-title", text: title + "（" + people.length + "）" }),
                el("div", { className: "arr-slots" }, [...people.map((p) => chip(p, loc)),
                    dropButton(d.id, leg.leg, loc, "移到這裡", "arr-here")])
            ]));
        }
        main.append(el("section", { className: "board-leg" }, [
            el("h3", { className: "board-leg-title", text: labels[leg.leg].zh }), rows, pools]));
    }
    const aside = el("aside", { className: "board-aside" }, [
        el("p", { className: "board-count" }, ["出賽球員 ", el("strong", { text: String(d.players) }), " 人",
            d.staff ? el("span", { className: "muted", text: " · " + roleBreakdown(d.staff_roles || []) }) : null]),
        sideList("當天沒有去", d.not_going, "is-absent")
    ]);
    return el("div", { className: "board-day" + (picked ? " is-picking" : "") }, [main, aside]);
}

/* 空位與「移到這裡」：點選模式的目的地（拖曳時整個區塊都可以放） */
function dropButton(dateId, legKey, loc, text, cls) {
    const b = el("button", { type: "button", className: "arr-drop " + cls, text, "aria-label": text });
    b.addEventListener("click", () => {
        if (!picked) { showToast("先點一位乘客的名字，再點這裡"); return; }
        if (picked.dateId !== dateId || picked.leg !== legKey) { showToast("只能在同一段之間移動"); return; }
        boardMove(dateId, legKey, picked.mid, loc);
    });
    return b;
}

function arrChip(dateId, legKey, p, loc, moved) {
    const isPicked = picked && picked.mid === p.id && picked.dateId === dateId && picked.leg === legKey;
    const b = el("button", { type: "button", className: "arr-chip" + (moved ? " is-moved" : "") + (isPicked ? " is-picked" : ""),
        text: p.name, title: moved ? "尚未儲存的變更" : "拖曳或點選來移動", "aria-pressed": String(Boolean(isPicked)),
        dataset: { mid: String(p.id), date: String(dateId), leg: legKey, loc } });
    b.addEventListener("pointerdown", (e) => startDrag(e, b));
    b.addEventListener("click", () => {
        if (suppressClick) { suppressClick = false; return; }
        if (picked && !isPicked && picked.dateId === dateId && picked.leg === legKey && loc.startsWith("car:")) {
            // 已選了一個人，再點另一台車上的乘客：兩人互換
            if (locOfPicked() !== loc) { boardMove(dateId, legKey, picked.mid, loc, p.id); return; }
        }
        picked = isPicked ? null : { dateId, leg: legKey, mid: p.id };
        renderBoard();
    });
    return b;
}

function locOfPicked() {
    const leg = picked && findLeg(picked.dateId, picked.leg);
    return leg ? locOf(workingLeg(picked.dateId, leg).groups, picked.mid) : null;
}

/* 拖曳：用 Pointer Events，滑鼠、觸控、觸控筆都適用 */
function startDrag(e, chip) {
    if (e.button !== 0) return;
    drag = { chip, id: e.pointerId, x0: e.clientX, y0: e.clientY, ghost: null, over: null,
        info: { dateId: Number(chip.dataset.date), leg: chip.dataset.leg, mid: Number(chip.dataset.mid), loc: chip.dataset.loc } };
    try { chip.setPointerCapture(e.pointerId); } catch { /* 忽略 */ }
}

function dropTargetAt(x, y, d = drag) {
    const hit = document.elementFromPoint(x, y);
    if (!hit) return null;
    const person = hit.closest(".arr-chip");
    const zone = hit.closest("[data-drop]");
    if (!zone || Number(zone.dataset.date) !== d.info.dateId || zone.dataset.leg !== d.info.leg) return null;
    if (zone.dataset.drop === d.info.loc) return null;
    return { zone, person: person && person !== d.chip && zone.contains(person) ? person : null };
}

document.addEventListener("pointermove", (e) => {
    if (!drag || e.pointerId !== drag.id) return;
    if (!drag.ghost) {
        if (Math.hypot(e.clientX - drag.x0, e.clientY - drag.y0) < 6) return;
        drag.ghost = el("span", { className: "arr-ghost", text: drag.chip.textContent, "aria-hidden": "true" });
        document.body.append(drag.ghost);
        drag.chip.classList.add("is-dragging");
        document.body.classList.add("is-dragging-chip");
    }
    drag.ghost.style.left = e.clientX + "px";
    drag.ghost.style.top = e.clientY + "px";
    const t = dropTargetAt(e.clientX, e.clientY);
    if (drag.over && drag.over !== t?.zone) drag.over.classList.remove("is-over-target");
    drag.over = t ? t.zone : null;
    if (drag.over) drag.over.classList.add("is-over-target");
    // 拖到畫面上下邊緣時自動捲動
    if (e.clientY < 48) window.scrollBy(0, -14);
    else if (e.clientY > window.innerHeight - 48) window.scrollBy(0, 14);
});

function endDrag(e, drop) {
    if (!drag || e.pointerId !== drag.id) return;
    const d = drag;
    drag = null;
    if (!d.ghost) return;  // 沒有移動：當作一般點擊
    suppressClick = true;
    setTimeout(() => { suppressClick = false; }, 0);
    d.ghost.remove();
    d.chip.classList.remove("is-dragging");
    document.body.classList.remove("is-dragging-chip");
    if (d.over) d.over.classList.remove("is-over-target");
    if (!drop) return;
    const t = dropTargetAt(e.clientX, e.clientY, d);
    if (!t) return;
    const loc = t.zone.dataset.drop;
    const leg = findLeg(d.info.dateId, d.info.leg);
    const car = carOfLoc(leg, loc);
    // 拖到滿車的乘客身上：互換
    const full = car && workingLeg(d.info.dateId, leg).groups.get(loc).length >= car.seats;
    boardMove(d.info.dateId, d.info.leg, d.info.mid, loc, full && t.person ? Number(t.person.dataset.mid) : null);
}

document.addEventListener("pointerup", (e) => endDrag(e, true));
document.addEventListener("pointercancel", (e) => endDrag(e, false));
document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && picked) { picked = null; renderBoard(); }
});

function sideList(title, names, cls) {
    return el("div", { className: "side-group " + cls }, [
        el("p", { className: "side-group-title", text: title + "（" + names.length + "）" }),
        names.length ? el("ul", { className: "name-chips" }, names.map((n) => el("li", { text: n }))) : el("p", { className: "muted small", text: "—" })
    ]);
}

/* 車子形狀：車頂、駕駛座與乘客座位，空位顯示虛線（18.2 起用在成員的交通頁） */
function carShape(c, showMeet, opts = {}) {
    const seats = el("div", { className: "car-seats" });
    const mark = (n) => (opts.me && n === opts.me ? " is-me" : "");
    seats.append(el("span", { className: "seat is-driver" + (c.driving ? "" : " is-warn") + mark(c.driver), title: c.driving ? "駕駛" : "駕駛這段沒有選自己開車" },
        [el("span", { className: "seat-k", text: "駕駛" }), c.driver]));
    for (const p of c.passengers) seats.append(el("span", { className: "seat" + mark(p), text: p }));
    for (let i = c.passengers.length; i < c.seats; i++) seats.append(el("span", { className: "seat is-empty", text: "空位" }));
    return el("div", { className: "car-shape" + (c.driving ? "" : " is-warn") }, [
        el("div", { className: "car-roof", "aria-hidden": "true" }),
        el("div", { className: "car-body" }, [
            el("p", { className: "car-title" }, [c.driver + " 的車", el("span", { className: "car-cap", text: c.passengers.length + "/" + c.seats })]),
            seats,
            showMeet ? carMeet(c.meet, opts.emptyMeet) : null,
            c.driving ? null : el("p", { className: "car-warn", text: "⚠ 駕駛這段沒有選自己開車" })
        ]),
        el("div", { className: "car-wheels", "aria-hidden": "true" }, [el("span"), el("span")])
    ]);
}

/* 車子底下的集合資訊（17.2）：時間、地點各一行，各自用小方塊包起來 */
function carMeet(meet, emptyText) {
    if (!meet || !(meet.time || meet.place || meet.map_url || meet.campus)) {
        return el("div", { className: "car-meet" }, [el("p", { className: "meet-chip is-empty", text: emptyText || "尚未設定集合" })]);
    }
    const map = mapLink(meet.map_url, "📍 導航");
    return el("div", { className: "car-meet" }, [
        el("p", { className: "meet-chip is-time" }, [el("span", { className: "meet-chip-k", text: "集合時間" }),
            el("strong", { text: meet.time || "未定" })]),
        el("p", { className: "meet-chip is-place" }, [el("span", { className: "meet-chip-k", text: "集合地點" }),
            campusTag(meet), el("strong", { className: "meet-chip-v", text: meet.place || "未定" }), ...(map ? [map] : [])])
    ]);
}

/* ---------- 設定 ---------- */
function renderManageSettings() {
    const s = manageData.settings;
    document.getElementById("originName").value = s.origin_name;
    document.getElementById("tLocked").checked = s.transport_locked;
    document.getElementById("busEnabled").checked = s.bus_enabled;
    for (const id of ["busSection", "busPayerField"]) document.getElementById(id).hidden = !s.bus_enabled;
    const payer = document.getElementById("busPayer");
    payer.replaceChildren(el("option", { value: "", text: "尚未指定" }));
    document.getElementById("fareLong").value = String(s.fare_long);
    document.getElementById("fareShort").value = String(s.fare_short);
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
        const own = new Set(car.driver_needs.map((x) => x.date_id + "|" + x.leg));
        const riders = new Map(Object.entries(car.riders));
        const fresh = car.legs.length === 0;
        const editor = legEditor({ dates: manageData.dates, labels: manageData.labels,
            selected: fresh ? own : new Set(car.legs.map((x) => x.date_id + "|" + x.leg)),
            demand: manageData.leg_demand, riders, own, who: car.driver, locked: false });
        const useOwn = el("button", { type: "button", className: "btn btn-ghost btn-sm", text: "依駕駛自己的行程勾選" });
        useOwn.addEventListener("click", () => editor.useOwn());
        const save = el("button", { type: "button", className: "btn btn-primary btn-sm", text: "儲存這台車" });
        save.addEventListener("click", () => {
            const s = Number(seats.value);
            if (!Number.isInteger(s) || s < 1 || s > 12) { showToast("可載乘客數請填 1–12"); return; }
            if (!confirmLegWarnings(editor)) return;
            manageAct(() => Api.put("api/transport/manage/cars/" + car.id, {
                seats: s,
                legs: editor.keys().map((k) => { const [did, leg] = k.split("|"); return { date_id: Number(did), leg }; })
            }), "已更新 " + car.driver + " 的車");
        });
        const del = el("button", { type: "button", className: "btn btn-danger btn-sm", text: "移除駕駛" });
        del.addEventListener("click", () => {
            if (confirm("移除 " + car.driver + " 的車？搭這台車的人會變回未選擇。"))
                manageAct(() => Api.del("api/transport/manage/cars/" + car.id), "已移除");
        });
        list.append(collapsible(car.driver + " 的車（" + car.seats + " 人座，" + car.legs.length + " 段）", "", el("div", { className: "car-card" }, [
            el("div", { className: "inline-form" }, [el("label", { className: "field" }, [el("span", { text: "可載乘客數" }), seats]), useOwn]),
            fresh ? el("p", { className: "notice small", text: "這台車還沒有路段，已先依駕駛自己的行程勾好，確認後按「儲存這台車」。" }) : null,
            editor.node,
            el("div", { className: "modal-actions" }, [del, save])
        ]), "car-fold"));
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

/* ---------- 開車申請 ---------- */
function renderApplications() {
    const apps = manageData.applications;
    const badge = document.getElementById("applyBadge");
    badge.hidden = !apps.length;
    badge.textContent = String(apps.length);
    document.getElementById("applySection").hidden = !apps.length;
    const list = document.getElementById("applyList");
    list.replaceChildren();
    for (const a of apps) {
        const ok = el("button", { type: "button", className: "btn btn-primary btn-sm", text: "核准" });
        ok.addEventListener("click", () => manageAct(() => Api.post("api/transport/manage/applications/" + a.id + "/approve"), "已核准 " + a.name));
        const no = el("button", { type: "button", className: "btn btn-ghost btn-sm", text: "不核准" });
        no.addEventListener("click", () => {
            if (confirm("不核准 " + a.name + " 的開車申請？他會收到通知。"))
                manageAct(() => Api.post("api/transport/manage/applications/" + a.id + "/reject"), "已通知 " + a.name);
        });
        list.append(el("div", { className: "apply-row" }, [
            el("div", null, [el("strong", { text: a.name }), el("span", { className: "muted", text: "　可載 " + a.seats + " 人" }),
                a.note ? el("p", { className: "small", text: "備註：" + a.note }) : null]),
            el("div", { className: "meet-actions" }, [no, ok])]));
    }
}

/* ---------- 代成員修改 ---------- */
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

let actAsDate = null;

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

/* ---------- 交通費（交通負責人可標記小巴付款；社長、副社長唯讀） ---------- */
async function loadFeesOnly() {
    let data;
    try {
        data = await Api.get("api/transport/fees");
    } catch (error) {
        showToast(error.message);
        return;
    }
    document.getElementById("feesPanel").hidden = false;
    document.getElementById("readOnlyNote").hidden = data.can_edit;
    renderFees(data, data.can_edit, loadFeesOnly);
}

function renderFees(data, canEdit, reload) {
    document.getElementById("fareInfo").textContent = "每人每趟車資：遠程 " + money(data.fares.long) + "、近程 " + money(data.fares.short);
    document.getElementById("busPaySection").hidden = !data.bus_enabled && !data.bus_payments.grand_total;
    renderBusPayments(data.bus_payments, canEdit, reload);
    renderCarDebts(data.car_debts);
    renderExtras(data, canEdit, reload);
}

/* ---------- 其他費用（18.1）：停車費、過路費、取消費；成員分攤或社費負擔 ---------- */
function renderExtras(data, canEdit, reload) {
    const box = document.getElementById("extraCosts");
    if (!box) return;
    box.replaceChildren();
    const extras = data.extras || [];
    if (!extras.length) box.append(el("p", { className: "muted small", text: "目前沒有其他費用。" }));
    for (const x of extras) {
        const head = el("div", { className: "cost-head" }, [
            el("strong", { text: (x.day ? formatDay(x.day) + " " : "") + x.title }),
            el("span", { className: "cost-total", text: money(x.amount) })]);
        const meta = el("p", { className: "small muted", text: (x.club ? "社費負擔" : x.shares.length + " 人分攤")
            + " · 先墊錢：" + (x.paid_by || "未指定") + (x.created_by ? " · 建立：" + x.created_by : "") });
        const card = el("div", { className: "t-cost-block extra-card" }, [head, meta]);
        if (x.club) {
            const status = x.club_settled ? el("span", { className: "tag-paid", text: "社費已撥款" }) : el("span", { className: "tag-due", text: "社費尚未撥款" });
            const row = el("div", { className: "pay-status" }, [status]);
            if (canEdit) row.append(extraToggle(x.club_settled ? "取消" : "標記已撥款", !x.club_settled,
                "api/transport/fees/extras/" + x.id + "/club-settled", reload));
            card.append(row);
        } else {
            const ul = el("ul", { className: "cost-list" });
            for (const sh of x.shares) {
                const right = el("span", { className: "pay-status" }, [el("span", { text: money(sh.amount) }),
                    sh.paid ? el("span", { className: "tag-paid", text: "已付" }) : el("span", { className: "tag-due", text: "未付" })]);
                if (canEdit) right.append(extraToggle(sh.paid ? "取消" : "標記已付", !sh.paid,
                    "api/transport/fees/extras/" + x.id + "/shares/" + sh.member_id, reload));
                ul.append(el("li", null, [el("span", { text: sh.name }), right]));
            }
            card.append(collapsible("分攤明細（已收 " + money(x.collected) + "）", "", ul));
        }
        if (canEdit) {
            const del = el("button", { type: "button", className: "btn btn-danger btn-sm no-print", text: "刪除這筆" });
            del.addEventListener("click", async () => {
                if (!confirm("刪除「" + x.title + "」？" + (x.club ? "" : "分攤的人會收到取消通知。"))) return;
                try { await Api.del("api/transport/fees/extras/" + x.id); showToast("已刪除"); } catch (error) { showToast(error.message); }
                await reload();
            });
            card.append(el("div", { className: "extra-actions" }, [del]));
        }
        box.append(card);
    }
    if (canEdit && (data.members || []).length) box.append(extraForm(data.members, reload));
}

function extraToggle(text, value, url, reload) {
    const b = el("button", { type: "button", className: "btn btn-sm no-print " + (value ? "btn-primary" : "btn-ghost"), text });
    b.addEventListener("click", async () => {
        try { await Api.post(url, { paid: value }); } catch (error) { showToast(error.message); }
        await reload();
    });
    return b;
}

function extraForm(members, reload) {
    const title = el("input", { type: "text", maxLength: 40, placeholder: "名稱，例如：比賽場地停車費", required: true, "aria-label": "費用名稱" });
    const amount = el("input", { type: "number", min: "1", max: "200000", step: "1", placeholder: "金額", required: true, className: "extra-amount", "aria-label": "金額" });
    const day = el("input", { type: "date", "aria-label": "日期（選填）" });
    const payer = el("select", { "aria-label": "先墊錢的人" }, [el("option", { value: "", text: "先墊錢的人（選填）" }),
        ...members.map((m) => el("option", { value: String(m.id), text: m.name }))]);
    const modeSplit = el("input", { type: "radio", name: "extraMode", value: "split", checked: true });
    const modeClub = el("input", { type: "radio", name: "extraMode", value: "club" });
    const picks = el("div", { className: "extra-picks" }, members.map((m) =>
        el("label", { className: "extra-pick" }, [el("input", { type: "checkbox", value: String(m.id) }), m.name])));
    const all = el("button", { type: "button", className: "btn btn-ghost btn-sm", text: "全選／全不選" });
    all.addEventListener("click", () => {
        const boxes = [...picks.querySelectorAll("input")];
        const on = !boxes.every((b) => b.checked);
        boxes.forEach((b) => { b.checked = on; });
    });
    const pickWrap = el("div", { className: "extra-pickwrap" }, [el("div", { className: "inline-form" }, [el("span", { className: "small", text: "分攤的人：" }), all]), picks]);
    const sync = () => { pickWrap.hidden = modeClub.checked; };
    modeSplit.addEventListener("change", sync);
    modeClub.addEventListener("change", sync);
    const submit = el("button", { type: "submit", className: "btn btn-primary btn-sm", text: "新增費用" });
    const form = el("form", { className: "extra-form no-print" }, [
        el("h3", { className: "extra-form-title", text: "新增其他費用" }),
        el("div", { className: "inline-form" }, [title, amount, day]),
        el("div", { className: "inline-form" }, [payer]),
        el("div", { className: "inline-form" }, [
            el("label", { className: "campus-opt" }, [modeSplit, "由指定的人平均分攤"]),
            el("label", { className: "campus-opt" }, [modeClub, "社費負擔（例如駕駛幫忙載人時的停車費）"])]),
        pickWrap, submit]);
    form.addEventListener("submit", async (event) => {
        event.preventDefault();
        const n = Number(amount.value);
        const body = { title: title.value.trim(), amount: n, day: day.value || null,
            paid_by_id: Number(payer.value) || null, club: modeClub.checked,
            member_ids: modeClub.checked ? [] : [...picks.querySelectorAll("input:checked")].map((b) => Number(b.value)) };
        if (!body.title) { showToast("請填寫費用名稱"); return; }
        if (!Number.isInteger(n) || n < 1 || n > 200000) { showToast("金額請輸入 1～200000 的整數"); return; }
        if (body.club && !body.paid_by_id) { showToast("社費負擔時請選擇先墊錢的人"); return; }
        if (!body.club && !body.member_ids.length) { showToast("請選擇分攤的人"); return; }
        submit.disabled = true;
        try {
            await Api.post("api/transport/fees/extras", body);
            showToast(body.club ? "已新增（社費負擔）" : "已新增，分攤的人都已收到通知");
            await reload();
        } catch (error) {
            showToast(error.message);
            submit.disabled = false;
        }
    });
    return form;
}

function renderBusPayments(data, canEdit, reload) {
    const box = document.getElementById("busPayments");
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
            status.append(el("span", { className: canEdit ? "print-only" : "tag-due", text: "未付 Unpaid" }));
        }
        if (canEdit) {
            const btn = el("button", { type: "button", className: "no-print btn btn-sm " + (r.paid && !r.changed ? "btn-ghost" : "btn-primary"),
                text: r.paid ? (r.changed ? "以新金額標記" : "取消") : "標記已付" });
            btn.addEventListener("click", async () => {
                try { await Api.post("api/transport/manage/bus-payments/" + r.member_id, { paid: !r.paid || r.changed }); }
                catch (error) { showToast(error.message); }
                await reload();
            });
            status.append(btn);
        }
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
        el("div", { className: "pay-tools no-print" }, [el("span", { className: "small", text: "代墊人：" + (data.payer || "尚未指定") }), pdf]),
        el("div", { className: "pay-summary" }, [
            el("div", null, [bi("應收總額", "Total due", "pay-k"), el("strong", { text: money(data.grand_total) })]),
            el("div", null, [bi("已收", "Received", "pay-k"), el("strong", { text: money(data.paid_total) })]),
            el("div", null, [bi("未付人數", "Unpaid", "pay-k"), el("strong", { text: String(unpaid) })])
        ]),
        el("div", { className: "table-wrap" }, [el("table", { className: "data-table pay-table" }, [
            el("thead", null, [el("tr", null, [el("th", { text: "名字" }), el("th", { text: "明細" }), el("th", { text: "應付" }), el("th", { text: "狀態" })])]),
            tbody])]));
}

function renderCarDebts(debts) {
    const box = document.getElementById("carDebts");
    box.replaceChildren();
    if (!debts.length) { box.append(el("p", { className: "muted small", text: "目前沒有人搭成員的車。" })); return; }
    for (const dv of debts) {
        const ul = el("ul", { className: "cost-list" });
        for (const e of dv.debtors) ul.append(el("li", null, [el("span", { text: e.debtor + "（" + e.rides.length + " 趟）" }), el("span", { text: money(e.total) })]));
        box.append(el("div", { className: "t-cost-block" }, [
            el("div", { className: "cost-head" }, [el("strong", { text: dv.driver + " 可收" }), el("span", { className: "cost-total", text: money(dv.total) })]),
            collapsible("明細（" + dv.debtors.length + " 位乘客）", "", ul)]));
    }
}

/* ---------- Event binding ---------- */
document.getElementById("logoutBtn")?.addEventListener("click", async () => {
    try { await Api.post("api/logout"); } catch { /* 忽略 */ }
    location.replace("./");
});

init();
