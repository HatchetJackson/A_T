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
    for (const m of shown) list.append(messageCard(m));
}

function messageCard(m) {
    const t = new Date(m.at);
    const when = (t.getMonth() + 1) + "/" + t.getDate() + " " + String(t.getHours()).padStart(2, "0") + ":" + String(t.getMinutes()).padStart(2, "0");
    const cat = msgData.categories[m.category] || m.category;
    // 發送人：身分 + 名字 + 身分標籤；收件人：名字 + 身分標籤
    // 有名字的發送人：名字後面接身分標籤（沒有特殊身分時顯示他的身分，例如球員）；系統、管理員則顯示一個深色標籤
    const from = m.sender_name
        ? el("span", { className: "msg-from" }, [el("strong", { text: m.sender_name }),
            tagChips(m.sender_tags.length ? m.sender_tags : [m.sender_role])])
        : el("span", { className: "msg-from" }, [
            el("span", { className: "role-chip from-" + (m.sender_role === "系統" ? "system" : "person"), text: m.sender_role || "—" })]);
    const card = el("article", { className: "card msg msg-cat-" + m.category + (m.unread ? " is-unread" : "") }, [
        el("div", { className: "msg-head" }, [
            el("span", { className: "msg-tag", text: cat + " " + (CAT_EN[m.category] || "") }),
            from,
            el("span", { className: "msg-to" }, [el("span", { className: "muted small", text: "→ " + m.to }), tagChips(m.to_tags)]),
            m.unread ? el("span", { className: "msg-new", text: "新 New" }) : null,
            el("span", { className: "msg-time", text: when })
        ]),
        m.as_role ? el("p", { className: "msg-as" }, ["你以 ", el("span", { className: "role-chip as", text: m.as_role }),
            " 的身分收到", el("span", { className: "en-inline", text: "Received as " + m.as_role })]) : null,
        m.reply_to ? el("p", { className: "msg-quote" }, ["回覆 " + m.reply_to.sender + "：「" + m.reply_to.snippet + (m.reply_to.snippet.length >= 60 ? "…" : "") + "」"]) : null,
        el("p", { className: "msg-body", text: m.body })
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
    const target = m.sender_name ? m.sender_name : (m.sender_role === "系統" ? "負責人與管理員" : m.sender_role);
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

document.getElementById("readAllBtn").addEventListener("click", () => markRead("api/messages/read"));

document.getElementById("logoutBtn").addEventListener("click", async () => {
    try { await Api.post("api/logout"); } catch { /* 忽略 */ }
    location.replace("./");
});

init();
