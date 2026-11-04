/* 付款管理表格：管理頁與檢視者共用。權限由後端 /api/payments 檢查。 */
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
    const unpaid = data.rows.filter((r) => r.total > 0 && !r.paid).length;
    const summary = el("div", { className: "pay-summary" }, [
        el("div", null, [bi("應收總額", "Total due", "pay-k"), el("strong", { text: money(data.grand_total) })]),
        el("div", null, [bi("已收", "Received", "pay-k"), el("strong", { text: money(data.paid_total) })]),
        el("div", null, [bi("未付人數", "Unpaid", "pay-k"), el("strong", { text: String(unpaid) })])
    ]);

    const filter = el("label", { className: "pay-filter" }, [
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
            const details = el("div", { className: "pay-nights" });
            if (r.nights.length === 0) details.append(el("span", { className: "muted", text: "—" }));
            for (const n of r.nights) details.append(el("span", { text: formatDay(n.day) + " " + n.room + "：" + money(n.share) }));

            const status = el("div", { className: "pay-status" });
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
            const btn = el("button", {
                type: "button",
                className: "btn btn-sm " + (r.paid && !r.changed ? "btn-ghost" : "btn-primary"),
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
    container.replaceChildren(summary, filter, el("div", { className: "table-wrap" }, [table]));
}
