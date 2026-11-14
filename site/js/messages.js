/* 通知頁：收件匣與發送訊息。
 * 每則訊息顯示：分類、發送人身分（系統、社長、駕駛…）、你是以什麼身分收到（球員、交通負責人、乘客…）。
 * 發給所有人：管理員、社長、副社長；發給所有駕駛：再加上交通負責人；發給某個人：負責人、教練也可以。
 * 權限由後端 /api/messages 檢查；訊息內容一律用 textContent 顯示。
 */
"use strict";

const CAT_EN = { announce: "Announcement", drivers: "Drivers", direct: "Direct", meet: "Meeting", lodging: "Lodging", transport: "Transport" };
let msgData = null;
let filter = "all";
/* 18.2：真人發的「訊息」和系統自動產生的「系統通知」分成兩個分頁 */
const BOX_HINT = {
    messages: "社長、負責人、駕駛等真人發給你的公告、私訊、集合通知與回覆。 Messages sent by people.",
    system: "系統自動產生的通知，例如住宿、交通、比賽日異動。 Automatic notifications from the system."
};
const boxParam = new URLSearchParams(location.search).get("box");
let box = boxParam === "system" ? "system" : "messages";
let boxChosen = boxParam === "system" || boxParam === "messages";

async function init() {
    let session;
    try {
        session = await Api.loadSession();
    } catch (error) {
        showToast(error.message);
        return;
    }
    if (!session.member && !session.is_admin) { location.replace("./"); return; }
    mountNav(session, "messages");
    if (session.member) {
        document.getElementById("meName").textContent = session.member.name;
        document.getElementById("meBox").hidden = false;
    }
    document.getElementById("main").hidden = false;
    if (session.member && !session.is_admin) renderPush();  // 管理員不收推播
    await load();
}

/* ---------- 推播通知：每台裝置各自開啟 ---------- */
async function renderPush() {
    const card = document.getElementById("pushCard");
    const body = document.getElementById("pushBody");
    let cfg;
    try { cfg = await Api.get("api/push/config"); } catch { return; }
    if (!cfg.enabled) return;  // 伺服器還沒設定推播金鑰：不顯示
    card.hidden = false;
    body.replaceChildren();
    const note = (zh, en) => el("p", { className: "small" }, [bi(zh, en)]);
    if (!pushSupported()) {
        body.append(isIos() && !isStandalone()
            ? note("iPhone／iPad 要先用 Safari「分享」→「加入主畫面」，再從主畫面的圖示打開，才能開啟推播（需要 iOS 16.4 以上）。",
                "On iPhone/iPad, add this site to your Home Screen first, then open it from there.")
            : note("這個瀏覽器不支援推播通知。", "This browser does not support push notifications."));
        return;
    }
    if (Notification.permission === "denied") {
        body.append(note("你已封鎖這個網站的通知。要開啟請到手機或瀏覽器的「設定 → 通知」允許「暨大足球系統」，再回到這頁。",
            "Notifications are blocked. Allow them in your device or browser settings, then come back."));
        return;
    }
    const sub = await pushDeviceSubscription();
    let on = false;
    if (sub) {
        try { on = (await Api.post("api/push/claim", { endpoint: sub.endpoint })).mine; } catch { on = false; }
    }
    const preview = el("input", { type: "checkbox", checked: cfg.preview });
    preview.addEventListener("change", async () => {
        try {
            await Api.put("api/push/preview", { preview: preview.checked });
            showToast(preview.checked ? "鎖定畫面會顯示發送人與內容" : "鎖定畫面只顯示「你有一則新通知」");
        } catch (error) { showToast(error.message); preview.checked = !preview.checked; }
    });
    const previewRow = el("label", { className: "toggle small" }, [preview,
        " 在鎖定畫面顯示發送人與內容（預設只顯示「你有一則新的○○通知」，旁人看不到內容） ",
        el("span", { className: "en", text: "Show sender and text on the lock screen" })]);
    if (on) {
        const test = el("button", { type: "button", className: "btn btn-ghost btn-sm", text: "傳送測試通知 Test" });
        test.addEventListener("click", async () => {
            try {
                const r = await Api.post("api/push/test");
                showToast("已送出到 " + r.sent + " 台裝置，請看看有沒有跳出通知");
            } catch (error) { showToast(error.message); }
        });
        const off = el("button", { type: "button", className: "btn btn-ghost btn-sm", text: "在這台裝置關閉" });
        off.addEventListener("click", async () => {
            try {
                await Api.post("api/push/unsubscribe", { endpoint: sub.endpoint });
                await sub.unsubscribe();
                showToast("已關閉這台裝置的推播");
            } catch (error) { showToast(error.message); }
            renderPush();
        });
        body.append(el("p", { className: "push-status is-on" }, ["✅ 這台裝置已開啟推播",
            el("span", { className: "en", text: "Push is on for this device" })]),
        el("p", { className: "small muted", text: "有新通知時，即使沒開網站也會收到提醒。其他手機或電腦要各自開啟。" }),
        previewRow, el("div", { className: "modal-actions" }, [off, test]));
        return;
    }
    const enable = el("button", { type: "button", className: "btn btn-primary", text: "🔔 在這台裝置開啟推播 Enable" });
    enable.addEventListener("click", async () => {
        enable.disabled = true;
        try {
            const perm = await Notification.requestPermission();
            if (perm !== "granted") { showToast("沒有允許通知，推播未開啟"); renderPush(); return; }
            const reg = await navigator.serviceWorker.ready;
            const key = urlBase64ToUint8Array(cfg.public_key);
            let s = await reg.pushManager.getSubscription();
            if (s) await s.unsubscribe().catch(() => null);  // 金鑰更換過或屬於別人：重新訂閱
            s = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: key });
            await Api.post("api/push/subscribe", s.toJSON());
            showToast("已開啟推播 Push enabled");
        } catch (error) {
            showToast(error.message || "開啟失敗，請再試一次");
        }
        renderPush();
    });
    if (isIos() && !isStandalone()) body.append(note("iPhone／iPad 請先加入主畫面，並從主畫面的圖示打開。", "On iPhone, add to Home Screen first."));
    body.append(el("p", { className: "small" }, [bi("開啟後，有新的私訊、回覆、集合通知、公告或系統通知時，手機會直接跳出提醒，不用打開網站。每台裝置要各自開啟。",
        "Get alerts for new messages even when the site is closed. Enable on each device.")]),
    el("div", { className: "modal-actions" }, [enable]));
}

/* 未讀訊息不會自動變成已讀：看完後按「標為已讀」或「全部標為已讀」。 */
async function load() {
    try {
        msgData = await Api.get("api/messages");
    } catch (error) {
        showToast(error.message);
        return;
    }
    // 沒有指定分頁時：訊息沒有未讀、系統通知有未讀，就先打開系統通知
    if (!boxChosen) {
        boxChosen = true;
        const unread = (k) => msgData.messages.some((m) => m.box === k && m.unread);
        if (!unread("messages") && unread("system")) box = "system";
    }
    renderCompose();
    renderTabs();
    renderCats();
    renderList();
    document.getElementById("readAllBtn").hidden = !boxMessages().some((m) => m.unread);
    refreshUnread();
    closeReadNotifications();
}

/* 已讀的訊息，把手機通知欄裡對應的推播收掉（Android 的圖示小點會因此消失） */
async function closeReadNotifications() {
    if (!("serviceWorker" in navigator) || !msgData) return;
    try {
        const reg = await navigator.serviceWorker.getRegistration();
        if (!reg || !reg.getNotifications) return;
        const unread = new Set(msgData.messages.filter((m) => m.unread).map((m) => "msg-" + m.id));
        for (const n of await reg.getNotifications()) {
            if (!unread.has(n.tag)) n.close();
        }
    } catch { /* 忽略 */ }
}

async function markRead(path) {
    try {
        await Api.post(path);
    } catch (error) {
        showToast(error.message);
        return;
    }
    await load();
}

function renderCompose() {
    const card = document.getElementById("composeCard");
    card.hidden = !msgData.can_send;
    if (!msgData.can_send) return;
    const to = document.getElementById("msgTo");
    const prev = to.value;
    to.replaceChildren();
    const r = msgData.rights;
    if (r.all) to.append(el("option", { value: "@all", text: "📢 所有人 Everyone" }));
    if (r.drivers) to.append(el("option", { value: "@drivers", text: "🚗 所有駕駛 All drivers" }));
    if (r.one && msgData.members.length) {
        const group = el("optgroup", { label: "個人 One person" });
        // 收件人名字後面附上特殊身分，方便找到要發給誰（例如「Hua（社長・交通負責人・駕駛）」）
        for (const m of msgData.members) {
            group.append(el("option", { value: String(m.id), text: m.name + (m.tags.length ? "（" + m.tags.join("・") + "）" : "") }));
        }
        to.append(group);
    }
    if ([...to.options].some((o) => o.value === prev)) to.value = prev;
}

function boxMessages() {
    return msgData.messages.filter((m) => m.box === box);
}

/* 分頁：訊息／系統通知，各自顯示未讀數 */
function renderTabs() {
    for (const tab of document.querySelectorAll(".box-tab")) {
        const key = tab.dataset.box;
        const n = msgData.messages.filter((m) => m.box === key && m.unread).length;
        tab.classList.toggle("is-active", key === box);
        tab.setAttribute("aria-selected", String(key === box));
        const badge = tab.querySelector(".box-unread");
        badge.hidden = n === 0;
        badge.textContent = n > 99 ? "99+" : String(n);
    }
    document.getElementById("boxHint").textContent = BOX_HINT[box];
}

function switchBox(key) {
    if (key === box) return;
    box = key;
    filter = "all";
    const url = new URL(location.href);
    url.searchParams.set("box", key);
    history.replaceState(null, "", url);
    renderTabs();
    renderCats();
    renderList();
    document.getElementById("readAllBtn").hidden = !boxMessages().some((m) => m.unread);
}

for (const tab of document.querySelectorAll(".box-tab")) tab.addEventListener("click", () => switchBox(tab.dataset.box));

/* 分類篩選（在目前的分頁內）：全部、未讀、各分類（有訊息的才顯示）、我發的 */
function renderCats() {
    const cats = document.getElementById("msgCats");
    cats.replaceChildren();
    const mine = boxMessages();
    const count = (fn) => mine.filter(fn).length;
    const items = [["all", "全部 All", mine.length], ["unread", "未讀 Unread", count((m) => m.unread)]];
    for (const [key, zh] of Object.entries(msgData.categories)) {
        const n = count((m) => m.category === key && !m.sent_by_me);
        if (n) items.push([key, zh + " " + (CAT_EN[key] || ""), n]);
    }
    const sent = count((m) => m.sent_by_me);
    if (sent) items.push(["sent", "我發的 Sent", sent]);
    if (!items.some((x) => x[0] === filter)) filter = "all";
    for (const [key, label, n] of items) {
        const b = el("button", { type: "button", className: "btn btn-ghost btn-sm cat-" + key + (filter === key ? " is-active" : ""),
            dataset: { filter: key } }, [label, el("span", { className: "cat-count", text: String(n) })]);
        b.addEventListener("click", () => { filter = key; renderCats(); renderList(); });
        cats.append(b);
    }
}

function renderList() {
    const list = document.getElementById("msgList");
    list.replaceChildren();
    const shown = boxMessages().filter((m) =>
        filter === "all" || (filter === "unread" && m.unread) || (filter === "sent" && m.sent_by_me) ||
        (m.category === filter && !m.sent_by_me));
    if (!shown.length) {
        list.append(el("p", { className: "card muted" }, [box === "system"
            ? bi("目前沒有系統通知。", "No notifications.") : bi("目前沒有訊息。", "No messages.")]));
        return;
    }
    for (const m of shown) list.append(messageCard(m));
}

function messageCard(m) {
    const t = new Date(m.at);
    const when = (t.getMonth() + 1) + "/" + t.getDate() + " " + String(t.getHours()).padStart(2, "0") + ":" + String(t.getMinutes()).padStart(2, "0");
    const cat = msgData.categories[m.category] || m.category;
    // 發送人：身分 + 名字 + 身分標籤；收件人：名字 + 身分標籤
    // 發送人：發送時的身分 + 名字（系統通知沒有名字）
    const from = el("span", { className: "msg-from" }, [
        el("span", { className: "role-chip from-" + (m.sender_role === "系統" ? "system" : "person"), text: m.sender_role || "—" }),
        m.sender_name ? el("strong", { text: m.sender_name }) : null]);
    const card = el("article", { className: "card msg msg-cat-" + m.category + (m.unread ? " is-unread" : "") }, [
        el("div", { className: "msg-head" }, [
            el("span", { className: "msg-tag", text: cat + " " + (CAT_EN[m.category] || "") }),
            from,
            el("span", { className: "muted small", text: "→ " + m.to }),
            m.unread ? el("span", { className: "msg-new", text: "新 New" }) : null,
            el("span", { className: "msg-time", text: when })
        ]),
        m.as_role ? el("p", { className: "msg-as" }, ["你以 ", el("span", { className: "role-chip as", text: m.as_role }),
            " 的身分收到", el("span", { className: "en-inline", text: "Received as " + m.as_role })]) : null,
        m.reply_to ? el("p", { className: "msg-quote" }, ["回覆 " + m.reply_to.sender + "：「" + m.reply_to.snippet + (m.reply_to.snippet.length >= 60 ? "…" : "") + "」"]) : null,
        el("p", { className: "msg-body" }, linkify(m.body))
    ]);
    if (m.reactions) card.append(reactionSummary(m.reactions));
    const actions = el("div", { className: "msg-actions" });
    const replyBox = el("div", { className: "reply-box", hidden: true });
    if (m.can_react) {
        for (const [kind, label] of [["ok", "👍 收到"], ["question", "❓ 有問題"]]) {
            const on = m.my_reaction === kind;
            const b = el("button", { type: "button", className: "btn btn-sm react-btn" + (on ? " is-on" : ""), text: label,
                "aria-pressed": String(on) });
            b.addEventListener("click", async () => {
                try {
                    await Api.post("api/messages/" + m.id + "/react", { kind: on ? null : kind });
                } catch (error) { showToast(error.message); return; }
                if (kind === "question" && !on) openReply(replyBox, m, "我有個問題：");
                else await load();
            });
            actions.append(b);
        }
    }
    if (m.can_reply) {
        const r = el("button", { type: "button", className: "btn btn-ghost btn-sm", text: "↩ 回覆 Reply" });
        r.addEventListener("click", () => openReply(replyBox, m, ""));
        actions.append(r);
    }
    if (m.unread) actions.append(el("button", { type: "button", className: "btn btn-ghost btn-sm",
        text: "✓ 標為已讀 Mark as read", onclick: () => markRead("api/messages/" + m.id + "/read") }));
    if (actions.children.length) card.append(actions);
    card.append(replyBox);
    return card;
}

/* 訊息裡的 https 網址（例如集合通知的導航連結）變成可點的連結；其餘仍是純文字，不使用 innerHTML */
function linkify(text) {
    const parts = [];
    for (const piece of text.split(/(https:\/\/[^\s]+)/)) {
        let url = null;
        if (piece.startsWith("https://")) {
            try { url = new URL(piece); } catch { url = null; }
        }
        parts.push(url && url.protocol === "https:"
            ? el("a", { href: url.href, target: "_blank", rel: "noopener noreferrer", text: piece })
            : piece);
    }
    return parts;
}

/* 誰收到、誰有問題、誰還沒回應（只有發送人看得到） */
function reactionSummary(r) {
    const done = r.ok.length + r.question.length;
    const line = (label, names, cls) => names.length
        ? el("p", { className: "react-line " + cls }, [el("strong", { text: label + "（" + names.length + "）：" }), names.join("、")]) : null;
    return collapsible((r.total ? done + "/" + r.total + " 人已回應" : done + " 人已回應") +
        (r.question.length ? "・" + r.question.length + " 人有問題" : ""), "Responses",
    el("div", { className: "react-summary" }, [
        line("👍 收到", r.ok, "is-ok"), line("❓ 有問題", r.question, "is-q"), line("還沒回應", r.none, "is-none"),
        done || r.none.length ? null : el("p", { className: "muted small", text: "還沒有人回應" })]), "react-fold");
}

/* 回覆：收件人由後端依原訊息決定（發送人、管理員，或系統通知的負責人） */
function openReply(box, m, prefill) {
    box.hidden = false;
    box.replaceChildren();
    const target = m.sender_name ? m.sender_name : (m.sender_role === "系統" ? (m.category === "announce" ? "管理員" : "負責人與管理員") : m.sender_role);
    const ta = el("textarea", { rows: 3, maxLength: 1000, "aria-label": "回覆內容 Reply" });
    ta.value = prefill;
    const count = el("span", { className: "muted small", text: ta.value.length + " / 1000" });
    ta.addEventListener("input", () => { count.textContent = ta.value.length + " / 1000"; });
    const send = el("button", { type: "button", className: "btn btn-primary btn-sm", text: "送出回覆 Send" });
    const cancel = el("button", { type: "button", className: "btn btn-ghost btn-sm", text: "取消" });
    cancel.addEventListener("click", () => { box.hidden = true; box.replaceChildren(); load(); });
    send.addEventListener("click", async () => {
        const body = ta.value.trim();
        if (!body) { showToast("請輸入回覆內容"); return; }
        if (body.length > 1000) { showToast("最多 1000 字"); return; }
        send.disabled = true;
        try {
            const r = await Api.post("api/messages/" + m.id + "/reply", { body });
            showToast("已回覆給 " + r.to + " Sent");
            await load();
        } catch (error) {
            showToast(error.message);
            send.disabled = false;
        }
    });
    box.append(el("p", { className: "small muted", text: "回覆給：" + target + "（只有對方看得到）" }), ta,
        el("div", { className: "reply-actions" }, [count, cancel, send]));
    ta.focus();
}

document.getElementById("msgBody").addEventListener("input", (e) => {
    document.getElementById("msgCount").textContent = e.target.value.length + " / 1000";
});

document.getElementById("composeForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const body = document.getElementById("msgBody").value.trim();
    const to = document.getElementById("msgTo").value;
    if (!body) { showToast("請輸入內容 / Please write a message"); return; }
    if (body.length > 1000) { showToast("最多 1000 字 / Max 1000 characters"); return; }
    if (!to) { showToast("請選擇收件人"); return; }
    const group = to.startsWith("@") ? to.slice(1) : null;
    const target = group === "all" ? "所有人" : group === "drivers" ? "所有駕駛" : msgData.members.find((m) => String(m.id) === to)?.name;
    if (!confirm("確定發送給「" + target + "」？")) return;
    try {
        await Api.post("api/messages", group ? { recipient_id: null, audience: group, body } : { recipient_id: Number(to), body });
        document.getElementById("msgBody").value = "";
        document.getElementById("msgCount").textContent = "0 / 1000";
        showToast("已發送 Sent");
        await load();
    } catch (error) {
        showToast(error.message);
    }
});

document.getElementById("readAllBtn").addEventListener("click", () => markRead("api/messages/read?box=" + box));

document.getElementById("logoutBtn").addEventListener("click", async () => {
    try { await Api.post("api/logout"); } catch { /* 忽略 */ }
    location.replace("./");
});

init();
