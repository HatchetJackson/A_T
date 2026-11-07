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
            const details = r.nights.length ? collapsible(r.nights.length + " 晚", "", list) : el("span", { className: "muted", text: "—" });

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
        summary, payerBox, el("div", { className: "table-wrap" }, [table]));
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
