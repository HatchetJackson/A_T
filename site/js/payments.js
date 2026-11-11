/* 付款管理表格：管理頁與住宿付款管理頁共用。權限由後端 /api/payments 檢查。 */
"use strict";

async function loadPayments(container) {
    let data;
    try {
        data = await Api.get("api/payments");
    } catch (error) {
        container.replaceChildren(el("p", { className: "form-error", text: error.message }));
        return;
    }
    renderPayments(container, data);
}

function renderPayments(container, data) {
    const unpaid = data.rows.filter((r) => r.total > 0 && !r.paid && !r.is_payer).length;
    const summary = el("div", { className: "pay-summary" }, [
        el("div", null, [bi("住宿費總額", "Hotel total", "pay-k"), el("strong", { text: money(data.hotel_total) })]),
        el("div", null, [bi("應收總額", "Total due", "pay-k"), el("strong", { text: money(data.grand_total) })]),
        el("div", null, [bi("已收", "Received", "pay-k"), el("strong", { text: money(data.paid_total) })]),
        el("div", null, [bi("未付人數", "Unpaid", "pay-k"), el("strong", { text: String(unpaid) })])
    ]);
    // 代墊人：實付 = 住宿費總額 − 已從其他人收到的錢（不是依自己住的房間計算）
    const p = data.payer;
    const payerBox = p ? el("div", { className: "payer-box" }, [
        el("p", { className: "payer-title" }, ["代墊人 Payer：", el("strong", { text: p.name })]),
        el("p", { className: "payer-calc" }, [
            "住宿費總額 " + money(p.hotel_total) + " − 已收 " + money(p.received) + " = ",
            el("strong", { text: "代墊人實付 " + money(p.net) })]),
        el("p", { className: "small muted", text: "還沒收到的錢 Still to collect：" + money(p.outstanding)
            + "。全部收齊後，代墊人實付會等於總額扣掉其他人的分攤（含沒人住的空房與四捨五入差額）。" })
    ]) : el("p", { className: "small muted no-print", text: "尚未指定住宿費代墊人（住宿負責人可在住宿管理的「階段與旅館」設定）。" });

    const now = new Date();
    const stamp = now.getFullYear() + "/" + (now.getMonth() + 1) + "/" + now.getDate() + " "
        + String(now.getHours()).padStart(2, "0") + ":" + String(now.getMinutes()).padStart(2, "0");
    const printHead = el("div", { className: "print-only print-head" }, [
        el("h2", { text: "住宿費付款明細 Lodging payments" }),
        el("p", { text: "產生時間 Generated: " + stamp })
    ]);
    const pdfBtn = el("button", { type: "button", className: "btn btn-ghost btn-sm no-print", text: "下載 PDF Download PDF" });
    pdfBtn.addEventListener("click", () => printSection(container));

    const filter = el("label", { className: "pay-filter no-print" }, [
        el("input", { type: "checkbox", id: "payOnlyDue" }), " 只顯示需付款的人 Only people who owe"
    ]);

    const tbody = el("tbody");
    const table = el("table", { className: "data-table pay-table" }, [
        el("thead", null, [el("tr", null, [
            el("th", { text: "名字 Name" }), el("th", { text: "明細 Details" }),
            el("th", { text: "應付 Due" }), el("th", { text: "狀態 Status" })
        ])]),
        tbody
    ]);

    function draw() {
        const onlyDue = filter.querySelector("input").checked;
        tbody.replaceChildren();
        for (const r of data.rows) {
            if (onlyDue && r.total === 0) continue;
            const list = el("div", { className: "pay-nights" });
            for (const n of r.nights) list.append(el("span", { text: formatDay(n.day) + " " + n.room + "：" + money(n.share) }));
            // 明細預設收合，點開才看；列印時會自動全部展開
            const nightsBox = r.nights.length ? collapsible(r.nights.length + " 晚", "", list) : el("span", { className: "muted", text: "—" });
            // 代付（17.7）：直接顯示，不收合
            const adj = sponsorLines(r);
            const details = adj ? el("div", null, [nightsBox, adj]) : nightsBox;

            const status = el("div", { className: "pay-status" });
            if (r.is_payer && p) {
                status.append(el("span", { className: "tag-payer", text: "代墊人 Payer" }));
                tbody.append(el("tr", { className: "is-payer" }, [el("td", { text: r.name }), el("td", null, [details]),
                    el("td", { className: "num" }, [el("strong", { text: money(p.net) }),
                        el("span", { className: "muted small", text: "（實付）" })]), el("td", null, [status])]));
                continue;
            }
            if (r.paid) {
                status.append(el("span", { className: "tag-paid", text: "已付 Paid " + money(r.paid_amount) }));
                if (r.changed) status.append(el("span", { className: "tag-warn", text: "金額已變動 Amount changed" }));
                if (r.changed && r.total < r.paid_amount && data.can_edit) {
                    // 付款後金額變少：常見的情況是取消不去，但房間不能退
                    status.append(el("p", { className: "pay-hint small" }, ["如果他取消不去、但已付的住宿費不退：到「住宿管理」新增「假人」並指定由他付，",
                        "「指定金額」填他實際交來的錢；其他人的分攤不變，代墊人實付會跟著減少。"]));
                }
            }
            if (!r.paid && r.total === 0) {
                status.append(el("span", { className: "muted small", text: "不需付 None due" }));
                tbody.append(el("tr", null, [el("td", { text: r.name }), el("td", null, [details]),
                    el("td", { className: "num", text: money(r.total) }), el("td", null, [status])]));
                continue;
            }
            // 社長、副社長只能查看（後端也不允許他們標記）
            if (data.can_edit === false) {
                if (!r.paid) status.append(el("span", { className: "tag-due", text: "未付 Unpaid" }));
                tbody.append(el("tr", { className: r.paid && !r.changed ? "is-paid" : "" }, [el("td", { text: r.name }), el("td", null, [details]),
                    el("td", { className: "num", text: money(r.total) }), el("td", null, [status])]));
                continue;
            }
            if (!r.paid) status.append(el("span", { className: "print-only", text: "未付 Unpaid" }));
            const btn = el("button", {
                type: "button",
                className: "no-print btn btn-sm " + (r.paid && !r.changed ? "btn-ghost" : "btn-primary"),
                text: r.paid ? (r.changed ? "以新金額標記 Re-mark" : "取消 Undo") : "標記已付 Mark paid"
            });
            btn.addEventListener("click", async () => {
                const nextPaid = !r.paid || r.changed;
                btn.disabled = true;
                try {
                    await Api.post("api/payments/" + r.member_id, { paid: nextPaid });
                    await loadPayments(container);
                } catch (error) {
                    showToast(error.message);
                    btn.disabled = false;
                }
            });
            status.append(btn);

            tbody.append(el("tr", { className: r.paid && !r.changed ? "is-paid" : "" }, [
                el("td", { text: r.name }), el("td", null, [details]),
                el("td", { className: "num", text: money(r.total) }), el("td", null, [status])
            ]));
        }
    }

    filter.querySelector("input").addEventListener("change", draw);
    draw();
    container.replaceChildren(printHead, el("div", { className: "pay-tools no-print" }, [filter, pdfBtn]),
        summary, payerBox, el("div", { className: "table-wrap" }, [table]), keptSection(container, data), sponsorSection(container, data));
}

/* 付款表格中「代付」的說明行：誰幫我付、我幫誰付 */
function sponsorLines(r) {
    if (!r.covered.length && !r.covers.length) return null;
    const box = el("div", { className: "pay-adj" });
    if (r.covered.length || r.covers.length) box.append(el("span", { className: "muted small", text: "自己的房費 " + money(r.base) }));
    for (const c of r.covered) box.append(el("span", { className: "adj-minus", text: "由 " + c.name + " 代付 −" + money(c.amount) }));
    for (const c of r.covers) box.append(el("span", { className: "adj-plus", text: "幫 " + c.name + " 代付 +" + money(c.amount) }));
    return box;
}

/* ---- 代付住宿費（17.7）：住宿負責人、管理員可以設定；社長、副社長可以查看 ---- */
function sponsorSection(container, data) {
    const list = el("ul", { className: "behalf-list" });
    for (const sp of data.sponsors) {
        const set = sp.amount === null ? "全額" : money(sp.amount);
        const li = el("li", { className: "behalf-item" }, [
            el("span", { className: "behalf-who" }, [el("strong", { text: sp.sponsor }), " 幫 ", el("strong", { text: sp.beneficiary }), " 付"]),
            el("span", { className: "behalf-amt", text: set + (sp.amount === null ? "（目前 " + money(sp.effective) + "）" : "") }),
            sp.note ? el("span", { className: "muted small", text: sp.note }) : null,
            sp.capped ? el("span", { className: "tag-warn", text: "對方房費只有 " + money(sp.effective) + "，只抵這麼多" }) : null
        ]);
        if (data.can_edit) {
            li.append(el("button", { type: "button", className: "btn btn-ghost btn-sm no-print", text: "刪除", onclick: async () => {
                if (!confirm("取消「" + sp.sponsor + " 幫 " + sp.beneficiary + " 付」？兩個人都會收到通知。")) return;
                try {
                    await Api.del("api/payments/sponsors/" + sp.id);
                    showToast("已取消代付");
                    await loadPayments(container);
                } catch (error) {
                    showToast(error.message);
                }
            } }));
        }
        list.append(li);
    }
    const section = el("section", { className: "behalf-box" }, [
        el("h3", { className: "behalf-title" }, ["代付住宿費 ", el("span", { className: "en-inline", text: "Paid on behalf" })]),
        el("p", { className: "small muted", text: "例如社長幫接送駕駛付住宿費。代付人的應付會增加、被代付的人會減少，兩人都會收到通知；總額不變。" }),
        data.sponsors.length ? list : el("p", { className: "muted small", text: "目前沒有代付設定。" })
    ]);
    if (data.can_edit && data.members.length > 1) section.append(sponsorForm(container, data));
    return section;
}

function sponsorForm(container, data) {
    const opts = (label) => [el("option", { value: "", text: label }),
        ...data.members.map((m) => el("option", { value: String(m.id), text: m.name }))];
    const sponsor = el("select", { required: true, "aria-label": "代付人" }, opts("代付人…"));
    const ben = el("select", { required: true, "aria-label": "被代付的人" }, opts("幫誰付…"));
    const full = el("input", { type: "radio", name: "sponsorMode", value: "full", checked: true });
    const part = el("input", { type: "radio", name: "sponsorMode", value: "part" });
    const amount = el("input", { type: "number", min: "1", max: "200000", step: "1", inputMode: "numeric",
        placeholder: "金額", disabled: true, className: "behalf-amount", "aria-label": "代付金額" });
    full.addEventListener("change", () => { amount.disabled = true; });
    part.addEventListener("change", () => { amount.disabled = false; amount.focus(); });
    const note = el("input", { type: "text", maxLength: 40, placeholder: "備註（選填），例如：接送駕駛住宿", "aria-label": "備註" });
    const submit = el("button", { type: "submit", className: "btn btn-primary btn-sm", text: "新增代付" });
    const form = el("form", { className: "behalf-form no-print" }, [
        el("div", { className: "inline-form" }, [sponsor, el("span", { text: "幫" }), ben, el("span", { text: "付" })]),
        el("div", { className: "inline-form" }, [
            el("label", null, [full, " 全額（他自己的房費全部）"]),
            el("label", null, [part, " 指定金額 "]), amount]),
        el("div", { className: "inline-form" }, [note, submit])
    ]);
    form.addEventListener("submit", async (event) => {
        event.preventDefault();
        if (!sponsor.value || !ben.value) { showToast("請選擇代付人與被代付的人"); return; }
        if (sponsor.value === ben.value) { showToast("代付人和被代付的人不能是同一個人"); return; }
        const body = { sponsor_id: Number(sponsor.value), beneficiary_id: Number(ben.value), note: note.value.trim(), amount: null };
        if (part.checked) {
            const n = Number(amount.value);
            if (!Number.isInteger(n) || n < 1) { showToast("請輸入正整數金額"); return; }
            body.amount = n;
        }
        submit.disabled = true;
        try {
            await Api.post("api/payments/sponsors", body);
            showToast("已新增代付，兩個人都已收到通知");
            await loadPayments(container);
        } catch (error) {
            showToast(error.message);
            submit.disabled = false;
        }
    });
    return form;
}

/* 只列印付款區塊：瀏覽器的列印視窗選「另存為 PDF」即可下載 */
function printSection(container) {
    const target = container.closest("section") || container;
    target.classList.add("print-target");
    document.body.classList.add("printing-section");
    // 列印時展開所有明細，印完恢復原狀
    const closed = [...target.querySelectorAll("details:not([open])")];
    for (const d of closed) d.open = true;
    const cleanup = () => {
        for (const d of closed) d.open = false;
        target.classList.remove("print-target");
        document.body.classList.remove("printing-section");
        window.removeEventListener("afterprint", cleanup);
    };
    window.addEventListener("afterprint", cleanup);
    window.print();
}

/* ---- 保留的住宿費（18.1）：刪除比賽日時旅館不退費的那幾晚 ---- */
function keptSection(container, data) {
    if (!data.kept || !data.kept.length) return el("span", { hidden: true });
    const box = el("section", { className: "kept-box" }, [
        el("h3", { className: "behalf-title" }, ["保留的住宿費 ", el("span", { className: "en-inline", text: "Kept after cancellation" })]),
        el("p", { className: "small muted", text: "刪除比賽日時選擇「保留住宿費」的晚上：房間已取消，但旅館不退費，所以照原本的分攤收。旅館如果事後部分退費，可以修改旅館收取的金額或每個人的金額；全額退費就整筆取消。" })
    ]);
    for (const k of data.kept) {
        const card = el("div", { className: "kept-card" }, [el("p", { className: "kept-head" }, [el("strong", { text: k.label })])]);
        if (data.can_edit) {
            const hotel = el("input", { type: "number", min: "0", max: "200000", step: "1", value: String(k.hotel_amount), className: "kept-amount",
                "aria-label": "旅館收取的金額" });
            const save = el("button", { type: "button", className: "btn btn-ghost btn-sm no-print", text: "儲存" });
            save.addEventListener("click", () => keptSave(container, "api/payments/kept/" + k.id, hotel.value));
            const del = el("button", { type: "button", className: "btn btn-danger btn-sm no-print", text: "整筆取消" });
            del.addEventListener("click", async () => {
                if (!confirm("整筆取消「" + k.label + "」？大家都不用再付這晚的錢，相關的人會收到通知。")) return;
                try { await Api.del("api/payments/kept/" + k.id); showToast("已取消"); } catch (error) { showToast(error.message); }
                await loadPayments(container);
            });
            card.append(el("div", { className: "inline-form" }, [el("span", { className: "small", text: "旅館收取" }), hotel, save, del]));
        } else {
            card.append(el("p", { className: "small", text: "旅館收取 " + money(k.hotel_amount) }));
        }
        const ul = el("ul", { className: "kept-list" });
        for (const c of k.charges) {
            const row = el("li", null, [el("span", { text: c.name + (c.room ? "（" + c.room + "）" : "") })]);
            if (data.can_edit) {
                const amt = el("input", { type: "number", min: "0", max: "200000", step: "1", value: String(c.amount), className: "kept-amount",
                    "aria-label": c.name + " 的金額" });
                const save = el("button", { type: "button", className: "btn btn-ghost btn-sm no-print", text: "儲存" });
                save.addEventListener("click", () => keptSave(container, "api/payments/kept-charges/" + c.id, amt.value));
                row.append(el("span", { className: "inline-form" }, [amt, save]));
            } else {
                row.append(el("span", { text: money(c.amount) }));
            }
            ul.append(row);
        }
        card.append(ul, el("p", { className: "small muted", text: "向成員收取合計 " + money(k.charged_total)
            + (k.hotel_amount > k.charged_total ? "；差額 " + money(k.hotel_amount - k.charged_total) + " 由代墊人吸收（例如空床）" : "") }));
        box.append(card);
    }
    return box;
}

async function keptSave(container, url, raw) {
    const n = Number(raw);
    if (!Number.isInteger(n) || n < 0 || n > 200000) { showToast("金額請輸入 0～200000 的整數"); return; }
    try { await Api.put(url, { amount: n }); showToast("已更新"); } catch (error) { showToast(error.message); }
    await loadPayments(container);
}
