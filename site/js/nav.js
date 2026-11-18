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
    tactics: { href: "tactics.html", zh: "戰術板", en: "Tactics", icon: "⚽" },
    phonebook: { href: "phonebook.html", zh: "電話簿", en: "Phone book", icon: "📞" },
    messages: { href: "messages.html", zh: "訊息與通知", en: "Inbox", icon: "🔔" },
    payments: { href: "payments.html", zh: "住宿費", en: "Lodging fees", icon: "💰" },
    lodgingManage: { href: "admin.html", zh: "住宿管理", en: "Lodging admin", icon: "🏨" },
    transportFees: { href: "transport-fees.html", zh: "交通費", en: "Transport fees", icon: "💵" },
    transportManage: { href: "transport-manage.html", zh: "交通管理", en: "Transport admin", icon: "🛠" },
    history: { href: "history.html", zh: "變更紀錄", en: "Change history", icon: "🕘" },
    roster: { href: "roster.html", zh: "球員出席名單", en: "Player roster", icon: "👥" },
    editNotices: { href: "notices.html#edit", zh: "編輯注意事項", en: "Edit notes", icon: "✏️" },
    assign: { href: "assign.html", zh: "幹部指派", en: "Assign managers", icon: "🧭" },
    driving: { href: "driving.html", zh: "我的開車行程", en: "My driving", icon: "🚗" },
    admin: { href: "admin.html", zh: "管理頁", en: "Admin", icon: "⚙️" },
    // 17.5：使用說明合併成一個連結；說明頁上方用分頁切換各身分的說明
    guide: { href: "manual.html", zh: "使用說明", en: "Guide", icon: "❓" }
};

const ROLE_NAMES = { player: "球員 Player", coach: "教練 Coach", leader: "領隊 Leader", helper: "接送駕駛 Helper driver",
    companion: "隨行人員 Companion" };
const OFFICER_NAMES = { president: "社長 President", vice_president: "副社長 Vice president" };

/* 依身分與職位決定要顯示哪些區塊（後端仍會再檢查權限）。
 * 管理員模式只顯示管理員區塊；成員模式只顯示成員的區塊，兩者不混在一起。 */
function navSections(session) {
    const m = session.is_admin ? null : session.member;
    const sections = [];
    if (m) {
        const helper = m.role === "helper";
        sections.push({ zh: "一般功能", en: "General", items: helper
            ? (m.uses_lodging ? ["messages", "lodging", "transport", "notices", "phonebook", "guide"]
                : ["messages", "transport", "notices", "phonebook", "guide"])
            : ["messages", "lodging", "transport", "notices", ...(m.tactics ? ["tactics"] : []), "phonebook", "guide"] });
        if (m.is_driver || helper) sections.push({ zh: "駕駛", en: "Driver", items: ["driving"] });
        if (m.role === "coach" || m.role === "leader") {
            sections.push({ zh: m.role === "coach" ? "教練" : "領隊", en: m.role === "coach" ? "Coach" : "Leader", items: ["roster"] });
        }
        if (m.officer) {
            sections.push({ zh: m.officer === "president" ? "社長" : "副社長", en: m.officer === "president" ? "President" : "Vice president",
                items: ["assign", "payments", "transportFees", "history", "roster", "editNotices"] });
        }
        if (m.lodging_manager) {
            sections.push({ zh: "住宿負責人", en: "Lodging manager", items: ["lodgingManage", "payments", "history", "roster"] });
        }
        if (m.transport_manager) {
            sections.push({ zh: "交通負責人", en: "Transport manager", items: ["transportManage", "history"] });
        }
    }
    if (session.is_admin) {
        sections.push({ zh: "管理員", en: "Admin", items: ["admin", "messages", "assign", "transportManage", "payments", "history", "roster", "notices", "tactics", "phonebook", "guide"] });
    }
    // 同一個功能只出現一次（例如社長兼住宿負責人時，住宿付款管理只列在社長區塊）
    const seen = new Set();
    for (const sec of sections) {
        sec.items = sec.items.filter((k) => !seen.has(NAV_ITEMS[k].href) && seen.add(NAV_ITEMS[k].href));
    }
    return sections.filter((sec) => sec.items.length);
}

function mountNav(session, current) {
    document.body.dataset.adminMode = session.is_admin ? "1" : "0";
    document.getElementById("sidebar")?.remove();
    document.getElementById("sidebarBackdrop")?.remove();
    const sections = navSections(session);
    if (!sections.length) return;

    const aside = el("aside", { className: "sidebar", id: "sidebar", "aria-label": "主選單 Main menu" });
    const m = session.is_admin ? null : session.member;
    if (m) {
        const tags = [ROLE_NAMES[m.role] || ""];
        if (m.officer) tags.push(OFFICER_NAMES[m.officer]);
        if (m.lodging_manager) tags.push("住宿負責人");
        if (m.transport_manager) tags.push("交通負責人");
        if (m.is_driver && m.role !== "helper") tags.push("駕駛 Driver");
        aside.append(el("div", { className: "side-user" }, [el("strong", { text: m.name }), el("span", { className: "side-roles", text: tags.join(" · ") })]));
    } else if (session.is_admin) {
        aside.append(el("div", { className: "side-user" }, [el("strong", { text: "管理員" }), el("span", { className: "side-roles", text: "Admin" })]));
    }
    // 17.5：身分區塊（駕駛、社長、負責人…）有兩個以上時預設收合，只顯示標題與功能數；
    // 目前所在頁面的區塊自動展開；展開狀態記在 sessionStorage（只是方便用，讀不到就全部收合）
    const roleCount = sections.length - 1;
    const opened = readOpenSections();
    sections.forEach((sec, i) => {
        const list = el("ul", { className: "side-list" });
        let here = false;
        for (const key of sec.items) {
            const it = NAV_ITEMS[key];
            const a = el("a", { href: it.href, className: "side-link" }, [
                el("span", { className: "side-icon", "aria-hidden": "true", text: it.icon }),
                el("span", null, [it.zh, el("span", { className: "en", text: it.en })]),
                key === "messages" ? el("span", { className: "side-badge", id: "msgBadge", hidden: true }) : null
            ]);
            if (key === current || (current === "manual" && key === "guide")) {
                a.setAttribute("aria-current", "page");
                here = true;
            }
            a.addEventListener("click", closeSidebar);
            list.append(el("li", null, [a]));
        }
        const title = [sec.zh, el("span", { className: "en-inline", text: sec.en })];
        if (i === 0 || roleCount < 2) {
            aside.append(el("nav", { className: "side-section" + (i === 0 ? " is-general" : " is-role"), "aria-label": sec.zh }, [
                el("p", { className: "side-title" }, title), list]));
            return;
        }
        const box = el("details", { className: "side-fold" }, [
            el("summary", { className: "side-title side-fold-title" }, [...title,
                el("span", { className: "side-count", text: String(sec.items.length), "aria-label": sec.items.length + " 項功能" })]),
            list]);
        box.open = here || opened.includes(sec.zh);
        box.addEventListener("toggle", () => saveOpenSection(sec.zh, box.open));
        aside.append(el("nav", { className: "side-section is-role", "aria-label": sec.zh }, [box]));
    });

    // 同時有管理員登入的人：自己按按鈕切換模式，頁面不會自動切換
    if (session.can_admin) {
        const toMember = session.is_admin;
        const btn = el("button", { type: "button", className: "mode-switch" + (toMember ? "" : " to-admin") }, [
            el("span", { className: "side-icon", "aria-hidden": "true", text: "⇄" }),
            el("span", null, [toMember ? "切換到成員模式" : "切換到管理員模式",
                el("span", { className: "en", text: toMember ? "Switch to member mode" : "Switch to admin mode" })])]);
        btn.addEventListener("click", () => switchMode(toMember ? "member" : "admin"));
        aside.append(el("div", { className: "side-mode" }, [
            el("p", { className: "side-mode-now", text: "目前：" + (toMember ? "管理員模式" : "成員模式") }), btn]));
    }

    // 安裝成 App：已經從主畫面開啟就不顯示；Chrome/Edge 有安裝提示時、或 iPhone/iPad 時才顯示
    const install = el("button", { type: "button", className: "install-btn", hidden: true }, [
        el("span", { className: "side-icon", "aria-hidden": "true", text: "📲" }),
        el("span", null, ["安裝到主畫面", el("span", { className: "en", text: "Install app" })])]);
    install.addEventListener("click", promptInstall);
    const refreshInstall = () => { install.hidden = isStandalone() || !(deferredInstall || isIos()); };
    document.addEventListener("pwa-installable", refreshInstall);
    refreshInstall();
    aside.append(el("div", { className: "side-install" }, [install]));

    const backdrop = el("div", { className: "sidebar-backdrop", id: "sidebarBackdrop" });
    backdrop.addEventListener("click", closeSidebar);
    document.body.append(aside, backdrop);
    document.body.classList.add("has-sidebar");
    if (m || session.is_admin) refreshUnread();  // 管理員也有自己的未讀（回覆給管理員的訊息）

    // 手機的選單按鈕（放在頁首最左邊）
    const inner = document.querySelector(".topbar-inner");
    if (inner && !document.getElementById("menuToggle")) {
        const btn = el("button", { type: "button", className: "menu-toggle", id: "menuToggle", "aria-label": "開啟選單 Menu",
            "aria-controls": "sidebar", "aria-expanded": "false", text: "☰" });
        btn.addEventListener("click", () => (document.body.classList.contains("sidebar-open") ? closeSidebar() : openSidebar()));
        inner.prepend(btn);
    }
}

function readOpenSections() {
    try { return JSON.parse(sessionStorage.getItem("navOpen") || "[]"); } catch { return []; }
}

function saveOpenSection(name, open) {
    const list = readOpenSections().filter((n) => n !== name);
    if (open) list.push(name);
    try { sessionStorage.setItem("navOpen", JSON.stringify(list)); } catch { /* 忽略 */ }
}

async function switchMode(mode) {
    try {
        await Api.post("api/mode", { mode });
    } catch (error) {
        showToast(error.message);
        return;
    }
    location.href = mode === "admin" ? "admin.html" : "./";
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
    syncAppBadge(count);
}

/* App 圖示徽章與網站未讀數同步（只在成員模式；管理員不收推播） */
function syncAppBadge(count) {
    if (!("setAppBadge" in navigator) || document.body.dataset.adminMode === "1") return;
    (count > 0 ? navigator.setAppBadge(count) : navigator.clearAppBadge()).catch(() => null);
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
