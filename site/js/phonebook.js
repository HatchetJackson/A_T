/* 電話簿：只顯示後端允許你看的號碼（看不到的號碼根本不會傳到瀏覽器）。
 * 管理員模式看得到全部並可代填。號碼一律以 textContent 顯示；撥號連結只用後端驗證過的格式。 */
"use strict";

let pb = null;

async function init() {
    let session;
    try {
        session = await Api.loadSession();
    } catch (error) {
        showToast(error.message);
        return;
    }
    if (!session.member && !session.is_admin) { location.replace("./"); return; }
    mountNav(session, "phonebook");
    if (session.member && !session.is_admin) {
        document.getElementById("meName").textContent = session.member.name;
        document.getElementById("meBox").hidden = false;
    }
    document.getElementById("main").hidden = false;
    await load();
}

async function load() {
    try {
        pb = await Api.get("api/phonebook");
    } catch (error) {
        if (error.status === 401) { location.replace("./"); return; }
        showToast(error.message);
        return;
    }
    if (pb.me) {
        document.getElementById("myPhoneCard").hidden = false;
        document.getElementById("myPhone").value = pb.me.phone;
    }
    document.getElementById("pbNote").textContent = pb.full
        ? "你可以看到完整名單。請只在需要聯絡時使用，不要轉傳或截圖外流。 Full list — please use it only when needed."
        : "依你的身分與搭車安排，你可以聯絡下面這些人。駕駛與乘客的電話只在交通安排完畢後、比賽當天與前一天顯示。";
    render();
}

function telHref(phone) {
    // 後端只允許 09xxxxxxxx 或 +國碼數字；台灣號碼轉成 +886 方便國際手機撥打
    if (/^09\d{8}$/.test(phone)) return "tel:+886" + phone.slice(1);
    if (/^\+[1-9]\d{7,14}$/.test(phone)) return "tel:" + phone;
    return null;
}

function prettyPhone(phone) {
    return /^09\d{8}$/.test(phone) ? phone.slice(0, 4) + "-" + phone.slice(4, 7) + "-" + phone.slice(7) : phone;
}

function render() {
    const list = document.getElementById("pbList");
    list.replaceChildren();
    if (!pb.entries.length) {
        list.append(el("p", { className: "muted" }, [bi("目前沒有可以顯示的聯絡人。", "No contacts to show right now.")]));
        return;
    }
    const ul = el("ul", { className: "pb-list" });
    for (const e of pb.entries) {
        const href = e.phone ? telHref(e.phone) : null;
        // 身分標籤放在名字後面；「為什麼看得到」（例如你的駕駛）另外顯示
        const why = e.why.filter((w) => !e.titles.includes(w));
        const row = el("li", { className: "pb-row" }, [
            el("div", { className: "pb-who" }, [
                el("strong", { text: e.name }),
                tagChips(e.titles),
                why.length ? el("span", { className: "pb-why", text: why.join("、") }) : null
            ]),
            href
                ? el("a", { className: "btn btn-ghost btn-sm pb-call", href, text: "📞 " + prettyPhone(e.phone) })
                : el("span", { className: "muted small", text: "未填寫 Not provided" })
        ]);
        if (pb.is_admin) row.append(adminEditor(e));
        ul.append(row);
    }
    list.append(ul);
}

/* 管理員代填 */
function adminEditor(e) {
    const input = el("input", { type: "tel", maxLength: 24, value: e.phone, "aria-label": e.name + " 的手機" });
    const save = el("button", { type: "button", className: "btn btn-ghost btn-sm", text: "儲存" });
    save.addEventListener("click", async () => {
        try {
            await Api.put("api/phonebook/" + e.id, { phone: input.value.trim() });
            showToast("已更新 " + e.name);
            await load();
        } catch (error) {
            showToast(error.message);
        }
    });
    return el("div", { className: "pb-edit" }, [input, save]);
}

document.getElementById("myPhoneForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    const phone = document.getElementById("myPhone").value.trim();
    const clean = phone.replace(/[\s\-()]/g, "");
    if (clean && !/^09\d{8}$/.test(clean) && !/^\+[1-9]\d{7,14}$/.test(clean)) {
        showToast("格式：09 開頭共 10 碼，或 +國碼 開頭（例如 +81901234567）");
        return;
    }
    try {
        await Api.put("api/phonebook/me", { phone });
        showToast("已儲存 Saved");
        await load();
    } catch (error) {
        showToast(error.message);
    }
});
document.getElementById("logoutBtn").addEventListener("click", async () => {
    try { await Api.post("api/logout"); } catch { /* 忽略 */ }
    location.replace("./");
});

init();
