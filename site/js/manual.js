/* 使用說明：依身分顯示對應的說明（球員、教練、領隊、駕駛、接送駕駛、檢視者）。
 * 先顯示自己的身分，其他身分的說明收合在下方。內容是固定文字，用 textContent 顯示。
 */
"use strict";

/* 每份說明：title、who（誰會看到）、modules（功能模組 → 能做什麼、怎麼做） */
const GUIDES = {
    member: {
        title: ["球員（一般成員）", "Players"],
        intro: ["登入後可以填寫出席、選房間、選交通方式，並查看自己的費用。", "After logging in you can fill in attendance, pick rooms and transport, and check your costs."],
        modules: [
            { name: ["登入", "Log in"], steps: [
                ["打開網站，在視窗中選自己的名字，輸入負責人私訊給你的 6 碼個人碼。", "Choose your name and enter the 6-character code from the organizer."],
                ["個人碼請自己保管；忘記了請找負責人重設。", "Keep your code private. Ask the organizer to reset it if you forget."]] },
            { name: ["住宿：填寫出席", "Lodging: attendance"], steps: [
                ["第一次登入會跳出出席視窗，每一天都要選一個選項。", "On first login, answer every date."],
                ["當晚需要住宿的日期可選：和大家一起訂、自己訂、當日返回、沒有去。不需住宿的日期只有：會去、沒有去。", "Nights with lodging: book with team / book myself / day trip / not attending. Other days: attending / not attending."],
                ["如果那天只是來住、不比賽，選一起訂或自己訂後再勾「這天只住宿，不去比賽」。", "If you only stay that night without competing, tick “Staying only”."],
                ["之後要修改，按頁首的「修改出席」。名單鎖定後就不能再改，請聯絡負責人。", "Use “Edit” in the header to change. After the list is locked, contact the organizer."],
                ["⚠️ 負責人訂完房後才改選項，可能仍需負擔已訂房間的費用（系統會留下變更紀錄）。", "⚠️ Changing after rooms are booked may still require you to pay (changes are recorded)."]] },
            { name: ["住宿：看名單與選房", "Lodging: lists and rooms"], steps: [
                ["每次顯示一天，用「‹ 上一天／下一天 ›」、下拉選單或在手機左右滑動切換。", "One day at a time: use ‹ ›, the dropdown, or swipe."],
                ["點數字方塊可以看名單；開放選房後，一起訂名單中綠色是已選房、橘紅色是還沒選房。", "Tap a number to see names. Green = room chosen, orange-red = no room yet."],
                ["開放選房時，在你「一起訂」的晚上按「住這間」加入，可以換房或離開。顯示「保留」的房間由負責人安排，不能自行選。", "When open, tap “Join” on nights you book with the team. Reserved rooms are assigned by the organizer."],
                ["「我的住宿費」會列出每晚金額：房價 ÷ 實際入住人數，有人換房時會變動。", "“My lodging cost” = room price ÷ current occupants; it changes when people move."]] },
            { name: ["交通", "Transport"], steps: [
                ["系統會依你的出席與住宿，自動列出你每天需要的路段（例如 學校 → 比賽場地）。", "The legs you need each day are listed automatically from your attendance."],
                ["每一段選一種方式：小巴（有開時）、搭某位成員的車、自行前往。已滿的選項不能選。", "Pick minibus (if available), a member’s car, or on your own for each leg."],
                ["「我的交通費」會顯示：小巴費要付給代墊人多少、搭車費要付給哪位駕駛多少。", "“My transport cost” shows what to pay the minibus payer and each driver."],
                ["交通鎖定後無法自行修改，請聯絡檢視者。", "After transport is locked, contact a viewer to change."]] },
            { name: ["注意事項", "Notes"], steps: [
                ["出發前看「注意事項」，確認要帶的東西。勾選框只是幫你自己確認，不會儲存。", "Check “Notes” before leaving. Checkboxes are just for you."]] },
            { name: ["通知", "Messages"], steps: [
                ["側邊欄「通知」旁的紅色數字是未讀訊息數；手機上選單按鈕會出現黃點。", "The red number next to “Messages” shows unread messages."],
                ["訊息分成：公告（給所有人）、私訊（只給你）、系統（例如你的交通因車輛取消需要重新選擇）。", "Announcements, direct messages, and system notices."],
                ["打開通知頁就會標成已讀；可以用「未讀」「系統」篩選。", "Opening the page marks messages as read. Use the filters to find them."]] }
        ]
    },
    coach: {
        title: ["教練／領隊", "Coaches and leaders"],
        intro: ["權限和球員相同，另外可以看球員出席名單；不會被算進「出賽球員」人數。教練還可以發訊息。", "Same as players, plus the player roster. Coaches can also send messages."],
        modules: [
            { name: ["發送訊息（教練）", "Sending messages (coaches)"], steps: [
                ["到「通知」頁，在「發送訊息」選收件人：所有人，或某一位成員。", "On Messages, choose Everyone or one member."],
                ["輸入內容（最多 1000 字，可以換行），按「發送」並確認。領隊目前不能發訊息。", "Write up to 1000 characters and press Send. Leaders cannot send."]] },
            { name: ["球員出席名單", "Player roster"], steps: [
                ["在側邊欄「教練／領隊」區塊點「球員出席名單」。", "Open “Player roster” in the sidebar."],
                ["上方總覽表列出每天會去比賽、不去、未填寫的人數；下方可逐日查看名單。", "The summary shows counts per day; below are the names for each day."],
                ["名單只包含球員，不含教練、領隊與接送駕駛。住宿頁每天的卡片中也有同一份名單。", "Players only. The same roster also appears on each lodging day card."]] },
            { name: ["領隊攜帶物品", "Leader items"], steps: [
                ["「注意事項」中有「領隊與檢視者」標籤的區塊，是你們需要準備的東西（例如在學證明表）。", "Sections tagged “Leaders” in Notes list what you must bring."]] }
        ]
    },
    driver: {
        title: ["駕駛", "Drivers"],
        intro: ["由檢視者設定為駕駛後，你可以設定自己的車可以載人的路段與人數，並看到要載誰、可以收多少車資。", "Once set up as a driver, you can choose your legs and seats and see your passengers and fares."],
        modules: [
            { name: ["我的開車行程", "My driving schedule"], steps: [
                ["在側邊欄「駕駛」區塊點「我的開車行程」，會列出每一趟的日期、路段、乘客。", "Open “My driving” to see each trip and its passengers."],
                ["就算你那天沒去比賽，只要開放了路段，別人也可以選你的車（例如晚上接送）。", "Even on days you don’t compete, others can ride if you open those legs."]] },
            { name: ["設定我的車", "Set up my car"], steps: [
                ["展開「設定我的車」，修改可載乘客數，並勾選可以載人的日期與路段，按「儲存」。", "Open “Set up my car”, set seats and tick legs, then Save."],
                ["車資由檢視者設定，你不能修改。", "Fares are set by viewers."],
                ["已有乘客的路段不能取消，人數也不能少於乘客數；需要調整請先和乘客協調或聯絡檢視者。", "Legs with passengers cannot be removed; talk to your passengers or a viewer."]] },
            { name: ["收車資", "Collecting fares"], steps: [
                ["「我可以收到的車資」列出每位乘客要付你多少，請直接向乘客收取。", "“Fares I receive” lists what each passenger owes you."]] },
            { name: ["乘客變動通知", "Passenger notices"], steps: [
                ["有人選擇搭你的車、換車或取消，或因為出席變更不再搭你的車時，你會在「通知」收到系統訊息。", "You get a system message when someone joins, leaves or no longer needs your car."]] }
        ]
    },
    helper: {
        title: ["接送駕駛", "Helper drivers"],
        intro: ["你是來幫忙接送的駕駛（非社員），只會使用交通與注意事項，住宿請自行處理。", "You help with driving. You only use Transport and Notes; arrange your own lodging."],
        modules: [
            { name: ["登入", "Log in"], steps: [
                ["用負責人給你的名字與個人碼登入，會直接進入交通頁。", "Log in with your name and code; you will go straight to Transport."]] },
            { name: ["設定與查看行程", "Your trips"], steps: [
                ["在「設定我的車」勾選你可以接送的日期與路段（例如 學校 → 住宿處、住宿處 → 學校），並設定可載人數。", "In “Set up my car”, tick the legs you can drive and set seats."],
                ["「我的開車行程」會列出每一趟要載的人；「我可以收到的車資」列出每位乘客應付的金額。", "See each trip’s passengers and the fares you will receive."],
                ["車資由檢視者設定；已有乘客的路段不能自行取消。", "Fares are set by viewers; legs with passengers cannot be removed."]] }
        ]
    },
    viewer: {
        title: ["檢視者", "Viewers"],
        intro: ["負責訂房、收款與交通安排的幹部。側邊欄「檢視者」區塊是你專屬的功能。", "Officers handling booking, payments and transport. Your tools are in the sidebar’s Viewer section."],
        modules: [
            { name: ["住宿付款管理", "Lodging payments"], steps: [
                ["列出每個人的住宿明細與應付金額。收到錢後按「標記已付」。", "Shows each person’s lodging cost. Press “Mark paid” after receiving money."],
                ["標記後如果金額變動（例如有人換房），會出現「金額已變動」，確認後按「以新金額標記」。", "If an amount changes after marking, re-mark it with the new amount."],
                ["按「下載 PDF」會開啟列印視窗，目的地選「另存為 PDF」。", "“Download PDF” opens print; choose “Save as PDF”."]] },
            { name: ["交通管理", "Transport admin"], steps: [
                ["基本設定：出發地名稱、這次有沒有訂小巴、小巴費代墊人（必須是檢視者）、是否鎖定交通。", "Settings: origin name, minibus on/off, minibus payer, lock."],
                ["小巴：每天填價格、人數上限（0 為不限）並勾選有開的路段。", "Minibus: price per day, capacity, legs."],
                ["駕駛與車輛：新增駕駛（可選接送駕駛），設定可載人數、每趟車資，勾選可搭乘的路段。", "Drivers: add a driver, set seats, fare and legs."],
                ["「尚未選擇交通」列出還沒選的人；「代成員修改交通」可以替任何人選擇（不受鎖定限制）。", "See who hasn’t chosen and change anyone’s transport."],
                ["小巴費付款管理可標記付款、下載 PDF；汽車費總覽列出每位駕駛可收多少。", "Mark minibus payments; see car fares per driver."]] },
            { name: ["變更紀錄", "Change history"], steps: [
                ["記錄每個人出席、房間、交通的每次修改：時間、改前改後、修改者、當時階段。", "Every change to attendance, rooms and transport is recorded."],
                ["可依成員、類別、日期篩選；勾「只看開放選房或鎖定階段」可找出訂房後才改的人。紅底代表從「和大家一起訂」改成其他選項。", "Filter by member, type, date. Red rows = left team booking."],
                ["紀錄從這個功能上線後才開始保存。", "Records start from when this feature went live."]] },
            { name: ["通知與變動提醒", "Messages and alerts"], steps: [
                ["在「通知」頁可以發訊息給所有人或某一位成員，例如提醒補繳費用。", "Send messages to everyone or one member, e.g. payment reminders."],
                ["開放選房後，有人的出席在「和大家一起訂」相關選項之間變動（例如改成當日返回），或有人加入／退出小巴，你會收到系統通知。", "After room selection opens, you are alerted when someone leaves or joins team booking or the minibus."],
                ["收到通知後，可到「變更紀錄」查看完整經過。", "Check “Change history” for details."]] },
            { name: ["球員出席名單與注意事項", "Roster and notes"], steps: [
                ["「球員出席名單」可看每天會去與不去比賽的球員。", "See which players attend each day."],
                ["「編輯注意事項」可修改、新增、刪除、排序區塊；內容一行一個項目，含「務必」或「!!」會以紅字標示。", "Edit notes: one item per line; items with “務必” or “!!” are highlighted."]] }
        ]
    }
};

function myGuideKeys(session) {
    const m = session.member;
    if (!m) return ["viewer", "member", "coach", "driver", "helper"];  // 管理員：全部列出供參考
    const keys = [];
    if (m.role === "helper") keys.push("helper");
    else keys.push("member");
    if (m.role === "coach" || m.role === "leader") keys.push("coach");
    if (m.is_driver && m.role !== "helper") keys.push("driver");
    if (m.is_viewer) keys.push("viewer");
    return keys;
}

function renderGuide(key, open) {
    const g = GUIDES[key];
    const box = el("details", { className: "card guide", open });
    box.append(el("summary", null, [el("span", { className: "guide-title", text: g.title[0] }), el("span", { className: "en-inline", text: g.title[1] })]));
    box.append(el("p", null, [g.intro[0], el("span", { className: "en", text: g.intro[1] })]));
    for (const mod of g.modules) {
        const ol = el("ol", { className: "guide-steps" });
        for (const [zh, en] of mod.steps) ol.append(el("li", null, [zh, el("span", { className: "en", text: en })]));
        box.append(el("section", { className: "guide-module" }, [
            el("h3", null, [mod.name[0], el("span", { className: "en-inline", text: mod.name[1] })]), ol]));
    }
    return box;
}

async function init() {
    let session;
    try {
        session = await Api.loadSession();
    } catch (error) {
        showToast(error.message);
        return;
    }
    if (!session.member && !session.is_admin) { location.replace("./"); return; }
    mountNav(session, "manual");
    if (session.member) {
        document.getElementById("meName").textContent = session.member.name;
        document.getElementById("meBox").hidden = false;
    }
    document.getElementById("main").hidden = false;
    const mine = myGuideKeys(session);
    const body = document.getElementById("manualBody");
    body.replaceChildren(el("p", { className: "muted small" }, [
        bi("以下是你的身分可以使用的功能與操作方式。", "Here is what you can do with your role(s) and how.")]));
    mine.forEach((k, i) => body.append(renderGuide(k, session.member ? true : i === 0)));
    const others = Object.keys(GUIDES).filter((k) => !mine.includes(k) && !(k === "member" && mine.includes("helper")));
    if (session.member && others.length) {
        body.append(el("h2", { className: "guide-others" }, ["其他身分的說明 ", el("span", { className: "en-inline", text: "Other roles" })]));
        for (const k of others) body.append(renderGuide(k, false));
    }
}

document.getElementById("logoutBtn").addEventListener("click", async () => {
    try { await Api.post("api/logout"); } catch { /* 忽略 */ }
    location.replace("./");
});

init();
