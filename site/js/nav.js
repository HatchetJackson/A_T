/* 左側導覽列（side bar）
 * 上方「一般功能」：所有人都有的頁面；下方依身分顯示專屬功能區塊。
 * 只負責顯示連結；每個頁面與 API 仍由後端檢查權限。
 * 桌機固定在左側；手機收合成抽屜，按左上角選單按鈕開關。
 */
"use strict";

const NAV_ITEMS = {
    lodging: { href: "./", zh: "住宿", en: "Lodging", icon: "🛏" },
    transport: { href: "transport.html", zh: "交通", en: "Transport", icon: "🚐" },
    notices: { href: "notices.html", zh: "注意事項", en: "Notes", icon: "📋" },
    manual: { href: "manual.html", zh: "使用說明", en: "Guide", icon: "❓" },
    messages: { href: "messages.html", zh: "通知", en: "Messages", icon: "🔔" },
    payments: { href: "payments.html", zh: "住宿付款管理", en: "Lodging payments", icon: "💰" },
    transportManage: { href: "transport-manage.html", zh: "交通管理", en: "Transport admin", icon: "🛠" },
    history: { href: "history.html", zh: "變更紀錄", en: "Change history", icon: "🕘" },
    roster: { href: "roster.html", zh: "球員出席名單", en: "Player roster", icon: "👥" },
    editNotices: { href: "notices.html#edit", zh: "編輯注意事項", en: "Edit notes", icon: "✏️" },
    driving: { href: "transport.html#myDrives", zh: "我的開車行程", en: "My driving", icon: "🚗" },
    admin: { href: "admin.html", zh: "管理頁", en: "Admin", icon: "⚙️" }
};

const ROLE_NAMES = { player: "球員 Player", coach: "教練 Coach", leader: "領隊 Leader", helper: "接送駕駛 Helper driver" };

/* 依身分決定要顯示哪些區塊 */
function navSections(session) {
    const m = session.member;
    const sections = [];
    if (m) {
        const general = m.role === "helper" ? ["messages", "transport", "notices", "manual"]
            : ["messages", "lodging", "transport", "notices", "manual"];
        sections.push({ zh: "一般功能", en: "General", items: general });
        if (m.is_driver || m.role === "helper") sections.push({ zh: "駕駛", en: "Driver", items: ["driving"] });
        if (m.role === "coach" || m.role === "leader") {
            sections.push({ zh: m.role === "coach" ? "教練" : "領隊", en: m.role === "coach" ? "Coach" : "Leader", items: ["roster"] });
        }
        if (m.is_viewer) {
            sections.push({ zh: "檢視者", en: "Viewer", items: ["payments", "transportManage", "history", "roster", "editNotices"] });
        }
    }
    if (session.is_admin) {
        sections.push({ zh: "管理員", en: "Admin", items: ["admin", "messages", "transportManage", "payments", "history", "roster", "notices"] });
    }
    // 同一個功能只出現一次（例如同時是領隊與檢視者時，球員出席名單只列在領隊區塊）
    const seen = new Set();
    for (const sec of sections) {
        sec.items = sec.items.filter((k) => !seen.has(NAV_ITEMS[k].href) && seen.add(NAV_ITEMS[k].href));
    }
    return sections.filter((sec) => sec.items.length);
}

function mountNav(session, current) {
    document.getElementById("sidebar")?.remove();
    document.getElementById("sidebarBackdrop")?.remove();
    const sections = navSections(session);
    if (!sections.length) return;

    const aside = el("aside", { className: "sidebar", id: "sidebar", "aria-label": "主選單 Main menu" });
    const m = session.member;
    if (m) {
        const tags = [ROLE_NAMES[m.role] || ""];
        if (m.is_viewer) tags.push("檢視者 Viewer");
        if (m.is_driver && m.role !== "helper") tags.push("駕駛 Driver");
        aside.append(el("div", { className: "side-user" }, [el("strong", { text: m.name }), el("span", { className: "side-roles", text: tags.join(" · ") })]));
    } else if (session.is_admin) {
        aside.append(el("div", { className: "side-user" }, [el("strong", { text: "管理員" }), el("span", { className: "side-roles", text: "Admin" })]));
    }
    sections.forEach((sec, i) => {
        const list = el("ul", { className: "side-list" });
        for (const key of sec.items) {
            const it = NAV_ITEMS[key];
            const a = el("a", { href: it.href, className: "side-link" }, [
                el("span", { className: "side-icon", "aria-hidden": "true", text: it.icon }),
                el("span", null, [it.zh, el("span", { className: "en", text: it.en })]),
                key === "messages" ? el("span", { className: "side-badge", id: "msgBadge", hidden: true }) : null
            ]);
            if (key === current) a.setAttribute("aria-current", "page");
            a.addEventListener("click", closeSidebar);
            list.append(el("li", null, [a]));
        }
        aside.append(el("nav", { className: "side-section" + (i === 0 ? " is-general" : " is-role") }, [
            el("p", { className: "side-title" }, [sec.zh, el("span", { className: "en-inline", text: sec.en })]), list
        ]));
    });

    const backdrop = el("div", { className: "sidebar-backdrop", id: "sidebarBackdrop" });
    backdrop.addEventListener("click", closeSidebar);
    document.body.append(aside, backdrop);
    document.body.classList.add("has-sidebar");
    if (m) refreshUnread();

    // 手機的選單按鈕（放在頁首最左邊）
    const inner = document.querySelector(".topbar-inner");
    if (inner && !document.getElementById("menuToggle")) {
        const btn = el("button", { type: "button", className: "menu-toggle", id: "menuToggle", "aria-label": "開啟選單 Menu",
            "aria-controls": "sidebar", "aria-expanded": "false", text: "☰" });
        btn.addEventListener("click", () => (document.body.classList.contains("sidebar-open") ? closeSidebar() : openSidebar()));
        inner.prepend(btn);
    }
}

/* 未讀通知數量（顯示在側邊欄「通知」旁，手機也顯示在選單按鈕上） */
async function refreshUnread() {
    let count = 0;
    try { count = (await Api.get("api/messages/unread")).count; } catch { return; }
    const badge = document.getElementById("msgBadge");
    if (badge) {
        badge.hidden = count === 0;
        badge.textContent = count > 99 ? "99+" : String(count);
        badge.setAttribute("aria-label", count + " 則未讀");
    }
    document.getElementById("menuToggle")?.classList.toggle("has-unread", count > 0);
}

function openSidebar() {
    document.body.classList.add("sidebar-open");
    document.getElementById("menuToggle")?.setAttribute("aria-expanded", "true");
}

function closeSidebar() {
    document.body.classList.remove("sidebar-open");
    document.getElementById("menuToggle")?.setAttribute("aria-expanded", "false");
}

document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeSidebar(); });
