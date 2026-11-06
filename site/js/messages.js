/* 通知頁：收件匣與發送訊息。
 * 管理員、社長、副社長、負責人、教練可以發給所有人或某個人；系統會在交通、住宿變動時自動通知相關的人。
 * 權限由後端 /api/messages 檢查；訊息內容一律用 textContent 顯示。
 */
"use strict";

const KIND_TAG = { broadcast: ["公告", "Announcement"], direct: ["私訊", "Direct"], system: ["系統", "System"] };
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
    document.getElementById("sentFilter").hidden = !msgData.can_send;
    if (!msgData.can_send) return;
    const to = document.getElementById("msgTo");
    const prev = to.value;
    to.replaceChildren(el("option", { value: "", text: "所有人 Everyone" }));
    for (const m of msgData.members) to.append(el("option", { value: String(m.id), text: m.name }));
    to.value = prev;
}

function renderList() {
    const list = document.getElementById("msgList");
    list.replaceChildren();
    const shown = msgData.messages.filter((m) =>
        filter === "all" || (filter === "unread" && m.unread) || (filter === "system" && m.kind === "system") ||
        (filter === "sent" && m.sent_by_me));
    if (!shown.length) {
        list.append(el("p", { className: "card muted" }, [bi("目前沒有訊息。", "No messages.")]));
        return;
    }
    for (const m of shown) {
        const t = new Date(m.at);
        const when = (t.getMonth() + 1) + "/" + t.getDate() + " " + String(t.getHours()).padStart(2, "0") + ":" + String(t.getMinutes()).padStart(2, "0");
        const tag = KIND_TAG[m.kind] || [m.kind, ""];
        list.append(el("article", { className: "card msg msg-" + m.kind + (m.unread ? " is-unread" : "") }, [
            el("div", { className: "msg-head" }, [
                el("span", { className: "msg-tag", text: tag[0] + " " + tag[1] }),
                el("strong", { text: m.sender }),
                m.kind !== "broadcast" || m.sent_by_me ? el("span", { className: "muted small", text: "→ " + m.to }) : null,
                m.unread ? el("span", { className: "msg-new", text: "新 New" }) : null,
                el("span", { className: "msg-time", text: when })
            ]),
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
    const target = to ? msgData.members.find((m) => String(m.id) === to)?.name : "所有人";
    if (!confirm("確定發送給「" + target + "」？")) return;
    try {
        await Api.post("api/messages", { recipient_id: to ? Number(to) : null, body });
        document.getElementById("msgBody").value = "";
        document.getElementById("msgCount").textContent = "0 / 1000";
        showToast("已發送 Sent");
        await load();
    } catch (error) {
        showToast(error.message);
    }
});

document.getElementById("readAllBtn").addEventListener("click", () => markRead("api/messages/read"));

for (const btn of document.querySelectorAll(".msg-filters button[data-filter]")) {
    btn.addEventListener("click", () => {
        filter = btn.dataset.filter;
        for (const b of document.querySelectorAll(".msg-filters button[data-filter]")) b.classList.toggle("is-active", b === btn);
        renderList();
    });
}

document.getElementById("logoutBtn").addEventListener("click", async () => {
    try { await Api.post("api/logout"); } catch { /* 忽略 */ }
    location.replace("./");
});

init();
