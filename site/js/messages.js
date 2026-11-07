/* 通知頁：收件匣與發送訊息。
 * 每則訊息顯示：分類、發送人身分（系統、社長、駕駛…）、你是以什麼身分收到（球員、交通負責人、乘客…）。
 * 發給所有人：管理員、社長、副社長；發給所有駕駛：再加上交通負責人；發給某個人：負責人、教練也可以。
 * 權限由後端 /api/messages 檢查；訊息內容一律用 textContent 顯示。
 */
"use strict";

const CAT_EN = { announce: "Announcement", drivers: "Drivers", direct: "Direct", meet: "Meeting", lodging: "Lodging", transport: "Transport" };
let msgData = null;
let filter = "all";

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
    await load();
}

/* 未讀訊息不會自動變成已讀：看完後按「標為已讀」或「全部標為已讀」。 */
async function load() {
    try {
        msgData = await Api.get("api/messages");
    } catch (error) {
        showToast(error.message);
        return;
    }
    renderCompose();
    renderCats();
    renderList();
    document.getElementById("readAllBtn").hidden = !msgData.messages.some((m) => m.unread);
    refreshUnread();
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
        for (const m of msgData.members) group.append(el("option", { value: String(m.id), text: m.name }));
        to.append(group);
    }
    if ([...to.options].some((o) => o.value === prev)) to.value = prev;
}

/* 分類篩選：全部、未讀、各分類（有訊息的才顯示）、我發的 */
function renderCats() {
    const box = document.getElementById("msgCats");
    box.replaceChildren();
    const count = (fn) => msgData.messages.filter(fn).length;
    const items = [["all", "全部 All", msgData.messages.length], ["unread", "未讀 Unread", count((m) => m.unread)]];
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
        box.append(b);
    }
}

function renderList() {
    const list = document.getElementById("msgList");
    list.replaceChildren();
    const shown = msgData.messages.filter((m) =>
        filter === "all" || (filter === "unread" && m.unread) || (filter === "sent" && m.sent_by_me) ||
        (m.category === filter && !m.sent_by_me));
    if (!shown.length) {
        list.append(el("p", { className: "card muted" }, [bi("目前沒有訊息。", "No messages.")]));
        return;
    }
    for (const m of shown) {
        const t = new Date(m.at);
        const when = (t.getMonth() + 1) + "/" + t.getDate() + " " + String(t.getHours()).padStart(2, "0") + ":" + String(t.getMinutes()).padStart(2, "0");
        const cat = msgData.categories[m.category] || m.category;
        // 發送人：身分標籤 + 名字（系統通知沒有名字）
        const from = el("span", { className: "msg-from" }, [
            el("span", { className: "role-chip from-" + (m.sender_role === "系統" ? "system" : "person"), text: m.sender_role || "—" }),
            m.sender_name ? el("strong", { text: m.sender_name }) : null]);
        list.append(el("article", { className: "card msg msg-cat-" + m.category + (m.unread ? " is-unread" : "") }, [
            el("div", { className: "msg-head" }, [
                el("span", { className: "msg-tag", text: cat + " " + (CAT_EN[m.category] || "") }),
                from,
                el("span", { className: "muted small", text: "→ " + m.to }),
                m.unread ? el("span", { className: "msg-new", text: "新 New" }) : null,
                el("span", { className: "msg-time", text: when })
            ]),
            m.as_role && !m.sent_by_me ? el("p", { className: "msg-as" }, ["你以 ", el("span", { className: "role-chip as", text: m.as_role }),
                " 的身分收到", el("span", { className: "en-inline", text: "Received as " + m.as_role })]) : null,
            el("p", { className: "msg-body", text: m.body }),
            m.unread ? el("div", { className: "msg-actions" }, [el("button", { type: "button", className: "btn btn-ghost btn-sm",
                text: "✓ 標為已讀 Mark as read", onclick: () => markRead("api/messages/" + m.id + "/read") })]) : null
        ]));
    }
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

document.getElementById("readAllBtn").addEventListener("click", () => markRead("api/messages/read"));

document.getElementById("logoutBtn").addEventListener("click", async () => {
    try { await Api.post("api/logout"); } catch { /* 忽略 */ }
    location.replace("./");
});

init();
