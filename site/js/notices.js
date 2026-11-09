/* 注意事項頁面：所有登入者可看；社長、副社長、負責人與管理員可編輯（權限由後端 /api/notices 檢查）。
 * 內容一律用 textContent 顯示，編輯者輸入的任何 HTML 都只會被當成文字。
 */
"use strict";

let notices = null;

async function init() {
    let session;
    try {
        session = await Api.loadSession();
    } catch (error) {
        showToast(error.message);
        return;
    }
    if (!session.member && !session.is_admin) {
        location.replace("./");  // 尚未登入 → 回住宿頁登入
        return;
    }
    mountNav(session, "notices");
    if (session.member) {
        document.getElementById("meName").textContent = session.member.name;
        document.getElementById("meBox").hidden = false;
    }
    document.getElementById("main").hidden = false;
    await load();
}

async function load() {
    try {
        notices = await Api.get("api/notices");
    } catch (error) {
        if (error.status === 401) { location.replace("./"); return; }
        showToast(error.message);
        return;
    }
    document.getElementById("editTools").hidden = !notices.can_edit;
    renderMatches();
    renderJerseys();
    renderView();
    // 從側邊欄「編輯注意事項」進來時直接打開編輯
    if (location.hash === "#edit" && notices.can_edit && document.getElementById("noticeEditor").hidden) openEditor();
}

function renderView() {
    const view = document.getElementById("noticeView");
    view.replaceChildren();
    if (!notices.sections.length) {
        view.append(el("p", { className: "card muted" }, [bi("目前沒有注意事項。", "No notes yet.")]));
        return;
    }
    for (const s of notices.sections) {
        const list = el("ol", { className: "notice-list" });
        for (const item of s.items) {
            // 含「務必」「!!」「！！」的項目特別標示
            const important = /務必|!!|！！/.test(item);
            list.append(el("li", { className: important ? "is-important" : "" }, [
                el("label", { className: "notice-check" }, [el("input", { type: "checkbox", "aria-label": "已準備 Packed" }), el("span", { text: item })])
            ]));
        }
        view.append(el("section", { className: "card notice-card" + (s.audience === "staff" ? " is-staff" : "") }, [
            el("div", { className: "notice-head" }, [
                el("h2", { text: s.title }),
                s.audience === "staff" ? el("span", { className: "staff-tag", text: "領隊與幹部 Leaders & officers" }) : null
            ]),
            s.items.length ? list : el("p", { className: "muted small", text: "—" })
        ]));
    }
    view.append(el("p", { className: "muted small" }, [bi("勾選框只是幫你自己確認有沒有帶齊，不會儲存。", "Checkboxes are just for you and are not saved.")]));
}

/* ---------- 比賽資訊：每天一張卡片，可切換日期 ---------- */
let matchDate = null;

function renderMatches() {
    const body = document.getElementById("matchBody");
    body.replaceChildren();
    if (!notices.days.length) {
        body.append(el("p", { className: "muted small" }, [bi("還沒有設定比賽日期。", "No dates yet.")]));
        return;
    }
    body.append(dayPager(notices.days, renderMatchDay, {
        key: null, current: matchDate, onChange: (d) => { matchDate = d.id; },
        label: (d) => d.matches.length ? d.matches.map((m) => m.opponent || "?").join("、") : ""
    }));
    body.append(el("p", { className: "jersey-reminder" }, ["⚠ 不管當天穿哪套球衣，深色、淺色兩套球衣都要帶到賽場。",
        el("span", { className: "en", text: "Bring both the dark and light kits to every match, whichever one we wear." })]));
}

function renderMatchDay(d) {
    const wrap = el("div", { className: "match-day" });
    if (!d.matches.length) {
        wrap.append(el("p", { className: "muted" }, [bi("這天的比賽資訊還沒公布。", "Not announced yet.")]));
    }
    for (const m of d.matches) {
        const row = (zh, en, value, strong) => el("div", { className: "match-row" + (strong ? " is-key" : "") }, [
            el("dt", null, [zh, el("span", { className: "en", text: en })]), el("dd", { text: value || "未定 TBD" })]);
        wrap.append(el("article", { className: "match" }, [
            el("p", { className: "match-vs" }, [el("span", { className: "vs-k", text: "對手 vs" }), el("strong", { text: m.opponent || "未定 TBD" })]),
            el("dl", { className: "match-grid" }, [
                row("球員到場集合", "Players assemble", m.assemble, true),
                row("比賽時間", "Kick-off", m.kickoff),
                jerseyRow(m.jersey)
            ]),
            m.note ? el("p", { className: "small match-note", text: m.note }) : null
        ]));
    }
    if (notices.can_edit) wrap.append(matchEditor(d));
    return wrap;
}

/* 球衣顏色那一格：文字含「深」或「淺」且有上傳圖片時，附上小圖 */
function jerseyRow(text) {
    const kind = /深/.test(text || "") ? "dark" : /淺|浅/.test(text || "") ? "light" : null;
    const dd = el("dd", { text: text || "未定 TBD" });
    if (kind && notices.jerseys[kind]) {
        dd.append(el("img", { className: "jersey-thumb", src: jerseyUrl(kind), alt: JERSEY[kind][0], loading: "lazy" }));
    }
    return el("div", { className: "match-row" }, [el("dt", null, ["球衣顏色", el("span", { className: "en", text: "Jersey" })]), dd]);
}

/* ---------- 球衣樣式（17.3）：深色、淺色各一張；只有管理員能上傳 ---------- */
const JERSEY = { dark: ["深色球衣", "Dark kit"], light: ["淺色球衣", "Light kit"] };
const jerseyUrl = (kind) => "api/notices/jersey/" + kind + "?v=" + notices.jerseys[kind];

function renderJerseys() {
    const body = document.getElementById("jerseyBody");
    const grid = el("div", { className: "jersey-grid" });
    for (const kind of ["dark", "light"]) {
        const has = Boolean(notices.jerseys[kind]);
        const fig = el("figure", { className: "jersey-item is-" + kind }, [
            el("figcaption", null, [el("span", { className: "jersey-swatch", "aria-hidden": "true" }),
                el("span", { text: JERSEY[kind][0] }), el("span", { className: "en", text: JERSEY[kind][1] })]),
            has ? el("img", { className: "jersey-img", src: jerseyUrl(kind), alt: JERSEY[kind][0] + "樣式", loading: "lazy" })
                : el("div", { className: "jersey-empty", text: "尚未上傳 Not uploaded" })
        ]);
        if (notices.can_upload_jersey) fig.append(jerseyTools(kind, has));
        grid.append(fig);
    }
    body.replaceChildren(grid);
    if (notices.can_upload_jersey) {
        body.append(el("p", { className: "muted small" }, [bi("可上傳 JPG、PNG、WebP；照片會自動縮小並移除拍攝地點等資訊。",
            "JPG, PNG or WebP. Photos are resized and their metadata removed.")]));
    }
}

function jerseyTools(kind, has) {
    const input = el("input", { type: "file", accept: "image/jpeg,image/png,image/webp", hidden: true });
    const pick = el("button", { type: "button", className: "btn btn-primary btn-sm", text: has ? "更換圖片" : "上傳圖片",
        onclick: () => input.click() });
    input.addEventListener("change", async () => {
        const file = input.files[0];
        input.value = "";
        if (!file) return;
        if (!["image/jpeg", "image/png", "image/webp"].includes(file.type)) { showToast("只接受 JPG、PNG、WebP 圖片"); return; }
        pick.disabled = true;
        pick.textContent = "上傳中…";
        try {
            await Api.upload("api/notices/jersey/" + kind, await shrinkImage(file));
            showToast("已上傳 Uploaded");
            await load();
        } catch (error) {
            showToast(error.message);
            pick.disabled = false;
            pick.textContent = has ? "更換圖片" : "上傳圖片";
        }
    });
    const del = has ? el("button", { type: "button", className: "btn btn-danger btn-sm", text: "刪除", onclick: async () => {
        if (!confirm("刪除" + JERSEY[kind][0] + "的圖片？")) return;
        try {
            await Api.del("api/notices/jersey/" + kind);
            showToast("已刪除 Deleted");
            await load();
        } catch (error) {
            showToast(error.message);
        }
    } }) : null;
    return el("div", { className: "jersey-actions" }, [pick, del, input]);
}

/* 手機照片常常好幾 MB：上傳前先在瀏覽器縮小（最長邊 1600），伺服器仍會再檢查一次 */
async function shrinkImage(file) {
    const LIMIT = 1600;
    let bitmap;
    try { bitmap = await createImageBitmap(file); } catch { return file; }
    const scale = Math.min(1, LIMIT / Math.max(bitmap.width, bitmap.height));
    if (scale === 1 && file.size <= 2 * 1024 * 1024) { bitmap.close(); return file; }
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(bitmap.width * scale);
    canvas.height = Math.round(bitmap.height * scale);
    const ctx = canvas.getContext("2d");
    const keepAlpha = file.type !== "image/jpeg";
    if (!keepAlpha) { ctx.fillStyle = "#fff"; ctx.fillRect(0, 0, canvas.width, canvas.height); }
    ctx.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
    bitmap.close();
    const type = keepAlpha ? "image/png" : "image/jpeg";
    const blob = await new Promise((resolve) => canvas.toBlob(resolve, type, 0.9));
    return blob && blob.size < file.size ? blob : file;
}

/* 編輯某天的比賽（一天可以有多場） */
function matchEditor(d) {
    const rows = el("div", { className: "stack" });
    const addRow = (m) => {
        const f = (cls, label, value, props) => el("label", { className: "field " + cls }, [el("span", { text: label }),
            el("input", { value: value || "", ...props })]);
        const box = el("div", { className: "match-edit-row" }, [
            f("me-opp", "對手", m.opponent, { maxLength: 60 }),
            f("me-jersey", "球衣顏色", m.jersey, { maxLength: 40 }),
            f("me-kick", "比賽時間", m.kickoff, { type: "time" }),
            f("me-ass", "球員到場集合", m.assemble, { type: "time" }),
            f("me-note", "備註", m.note, { maxLength: 120 }),
            el("button", { type: "button", className: "btn btn-danger btn-sm", text: "刪除這場", onclick: () => box.remove() })
        ]);
        rows.append(box);
    };
    for (const m of d.matches) addRow(m);
    if (!d.matches.length) addRow({});
    const save = el("button", { type: "button", className: "btn btn-primary btn-sm", text: "儲存這天" });
    save.addEventListener("click", async () => {
        const matches = [...rows.querySelectorAll(".match-edit-row")].map((r) => ({
            opponent: r.querySelector(".me-opp input").value.trim(),
            jersey: r.querySelector(".me-jersey input").value.trim(),
            kickoff: r.querySelector(".me-kick input").value,
            assemble: r.querySelector(".me-ass input").value,
            note: r.querySelector(".me-note input").value.trim()
        }));
        if (matches.length > 6) { showToast("一天最多 6 場"); return; }
        try {
            await Api.put("api/notices/matches/" + d.id, { matches });
            showToast("已儲存 Saved");
            matchDate = d.id;
            await load();
        } catch (error) {
            showToast(error.message);
        }
    });
    return collapsible("編輯這天的比賽資訊", "Edit", el("div", { className: "match-editor" }, [rows,
        el("div", { className: "modal-actions" }, [
            el("button", { type: "button", className: "btn btn-ghost btn-sm", text: "＋ 再加一場", onclick: () => addRow({}) }), save])]));
}

/* ---------- 編輯 ---------- */
function openEditor() {
    const box = document.getElementById("editorSections");
    box.replaceChildren();
    for (const s of notices.sections) box.append(sectionEditor(s));
    if (!notices.sections.length) box.append(sectionEditor({ title: "", audience: "all", items: [] }));
    document.getElementById("noticeEditor").hidden = false;
    document.getElementById("noticeView").hidden = true;
    document.getElementById("editTools").hidden = true;
}

function closeEditor() {
    document.getElementById("noticeEditor").hidden = true;
    document.getElementById("noticeView").hidden = false;
    document.getElementById("editTools").hidden = !notices.can_edit;
}

function sectionEditor(s) {
    const title = el("input", { className: "ed-title", maxLength: 80, value: s.title, "aria-label": "區塊標題" });
    const audience = el("select", { className: "ed-audience", "aria-label": "對象" }, [
        el("option", { value: "all", text: "所有人", selected: s.audience !== "staff" }),
        el("option", { value: "staff", text: "領隊與幹部", selected: s.audience === "staff" })
    ]);
    const body = el("textarea", { className: "ed-body", rows: Math.max(4, s.items.length + 1), maxLength: 3000, "aria-label": "內容（一行一個項目）" });
    body.value = s.items.join("\n");
    const box = el("div", { className: "editor-section" });
    const move = (dir) => {
        const sib = dir < 0 ? box.previousElementSibling : box.nextElementSibling;
        if (!sib) return;
        if (dir < 0) box.parentNode.insertBefore(box, sib); else box.parentNode.insertBefore(sib, box);
    };
    box.append(
        el("div", { className: "inline-form" }, [title, audience]),
        body,
        el("div", { className: "modal-actions" }, [
            el("button", { type: "button", className: "btn btn-ghost btn-sm", text: "↑ 上移", onclick: () => move(-1) }),
            el("button", { type: "button", className: "btn btn-ghost btn-sm", text: "↓ 下移", onclick: () => move(1) }),
            el("button", { type: "button", className: "btn btn-danger btn-sm", text: "刪除區塊",
                onclick: () => { if (confirm("刪除這個區塊？")) box.remove(); } })
        ]));
    return box;
}

async function save() {
    const sections = [];
    for (const box of document.querySelectorAll("#editorSections .editor-section")) {
        const title = box.querySelector(".ed-title").value.trim();
        const bodyText = box.querySelector(".ed-body").value;
        if (!title) { showToast("每個區塊都要有標題"); return; }
        if (title.length > 80 || bodyText.length > 3000) { showToast("標題最多 80 字，內容最多 3000 字"); return; }
        sections.push({ title, audience: box.querySelector(".ed-audience").value, body: bodyText });
    }
    try {
        await Api.put("api/notices", { sections });
        showToast("已儲存 Saved");
        closeEditor();
        await load();
    } catch (error) {
        showToast(error.message);
    }
}

document.getElementById("editBtn").addEventListener("click", openEditor);
document.getElementById("cancelEditBtn").addEventListener("click", closeEditor);
document.getElementById("saveNoticesBtn").addEventListener("click", save);
document.getElementById("addSectionBtn").addEventListener("click", () => {
    document.getElementById("editorSections").append(sectionEditor({ title: "", audience: "all", items: [] }));
});
document.getElementById("logoutBtn").addEventListener("click", async () => {
    try { await Api.post("api/logout"); } catch { /* 忽略 */ }
    location.replace("./");
});

init();
