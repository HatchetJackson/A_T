/* 使用說明：每個身分與職位各自一份（一般功能、接送駕駛、駕駛、教練／領隊、社長／副社長、住宿負責人、交通負責人）。
 * 先顯示自己的身分，其他身分的說明收合在下方。內容是固定文字，用 textContent 顯示。
 */
"use strict";

/* 每份說明：title、who（誰會看到）、modules（功能模組 → 能做什麼、怎麼做） */
const GUIDES = {
    member: {
        title: ["一般功能（球員、隨行人員）", "General guide"],
        intro: ["登入後可以填寫出席、選房間、選交通方式，並查看自己的費用。隨行人員（例如家屬）的用法也相同，只是不會被算進出賽球員。",
            "Fill in attendance, pick rooms and transport, and check your costs. Companions use the same features but are not counted as players."],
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
                ["交通鎖定後無法自行修改，請聯絡交通負責人。", "After transport is locked, contact the transport manager."]] },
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
                ["「注意事項」中有「領隊與幹部」標籤的區塊，是你們需要準備的東西（例如在學證明表）。", "Sections tagged “Leaders” in Notes list what you must bring."]] }
        ]
    },
    driver: {
        title: ["駕駛", "Drivers"],
        intro: ["由交通負責人設定為駕駛後，你可以設定自己的車可以載人的路段與人數，並看到要載誰、可以收多少車資。", "Once added as a driver, you can choose your legs and seats and see your passengers and fares."],
        modules: [
            { name: ["我的開車行程", "My driving schedule"], steps: [
                ["在側邊欄「駕駛」區塊點「我的開車行程」，會列出每一趟的日期、路段、乘客。", "Open “My driving” to see each trip and its passengers."],
                ["就算你那天沒去比賽，只要開放了路段，別人也可以選你的車（例如晚上接送）。", "Even on days you don’t compete, others can ride if you open those legs."]] },
            { name: ["設定我的車", "Set up my car"], steps: [
                ["展開「設定我的車」，修改可載乘客數，並勾選可以載人的日期與路段，按「儲存」。", "Open “Set up my car”, set seats and tick legs, then Save."],
                ["車資由交通負責人統一設定（遠程／近程兩種），你不能修改。", "Fares (long / short) are set by the transport manager."],
                ["已有乘客的路段不能取消，人數也不能少於乘客數；需要調整請先和乘客協調或聯絡交通負責人。", "Legs with passengers cannot be removed; talk to your passengers or the transport manager."]] },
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
                ["車資由交通負責人設定；已有乘客的路段不能自行取消。", "Fares are set by the transport manager; legs with passengers cannot be removed."]] }
        ]
    },
    officer: {
        title: ["社長／副社長", "President / Vice president"],
        intro: ["擁有住宿與交通的所有管理權限，並負責指派住宿負責人與交通負責人。側邊欄「社長／副社長」區塊是你的專屬功能。",
            "You have all lodging and transport management powers and assign the managers."],
        modules: [
            { name: ["幹部指派", "Assign managers"], steps: [
                ["在「幹部指派」頁，勾選誰擔任「住宿負責人」或「交通負責人」，勾選後立即生效；同一人可以同時擔任兩種。", "Tick who is the lodging or transport manager; changes apply immediately."],
                ["取消勾選就會立即收回權限。接送駕駛不是社員，不能擔任負責人。", "Untick to remove. Helper drivers cannot be managers."],
                ["社長、副社長本身由管理員在管理頁指定。", "Presidents are set by the admin."]] },
            { name: ["住宿與交通管理", "Lodging and transport"], steps: [
                ["你可以使用住宿付款管理、交通管理、變更紀錄（全部類別）、球員出席名單、編輯注意事項。操作方式請看「住宿負責人說明」與「交通負責人說明」。",
                    "You can use every manager tool; see the lodging and transport manager guides."],
                ["住宿與交通的變動通知你都會收到。", "You receive all lodging and transport alerts."]] },
            { name: ["發送訊息", "Messages"], steps: [
                ["在「通知」頁可以發訊息給所有人或某一位成員，署名會顯示你的職位。", "Send messages to everyone or one member; your title is shown."]] }
        ]
    },
    lodging: {
        title: ["住宿負責人", "Lodging manager"],
        intro: ["負責住宿收款與追蹤住宿變動。側邊欄「住宿負責人」區塊是你的專屬功能。", "You handle lodging payments and changes."],
        modules: [
            { name: ["住宿付款管理", "Lodging payments"], steps: [
                ["列出每個人的應付金額；按「X 晚」可以展開每晚的房間與金額明細。", "Shows what each person owes; tap “N nights” for details."],
                ["收到錢後按「標記已付」。標記後若金額變動（例如有人換房），會出現「金額已變動」，確認後按「以新金額標記」。", "Mark paid; re-mark if the amount changes."],
                ["可勾「只顯示需付款的人」；按「下載 PDF」會開啟列印視窗，目的地選「另存為 PDF」（明細會自動展開）。", "Filter people who owe; Download PDF opens print."]] },
            { name: ["變更紀錄與通知", "History and alerts"], steps: [
                ["「變更紀錄」可看到每個人出席與房間的每次修改：時間、改前改後、修改者、當時階段。紅底代表從「和大家一起訂」改成其他選項。", "See every attendance and room change; red rows left team booking."],
                ["開放選房後，有人的出席在「和大家一起訂」相關選項之間變動時，你會在「通知」收到系統訊息。", "You are alerted when someone joins or leaves team booking after rooms open."],
                ["建議訂完房後請管理員把住宿階段切到「鎖定名單」，避免再被修改。", "Ask the admin to lock the list after booking."]] },
            { name: ["其他", "Other tools"], steps: [
                ["可以查看「球員出席名單」、編輯「注意事項」，並在「通知」頁發訊息（例如提醒繳費）。", "Roster, edit notes, and send messages such as payment reminders."]] }
        ]
    },
    transport: {
        title: ["交通負責人", "Transport manager"],
        intro: ["負責交通安排、車資與小巴。側邊欄「交通負責人」區塊是你的專屬功能。", "You handle transport, fares and the minibus."],
        modules: [
            { name: ["基本設定與車資", "Settings and fares"], steps: [
                ["在「交通管理」設定出發地名稱，以及每人每趟的車資：遠程（學校 ↔ 比賽場地、學校 ↔ 住宿處）與近程（住宿處 ↔ 比賽場地）。所有駕駛同一價格。",
                    "Set the origin name and the per-ride fares: long (origin ↔ venue/lodging) and short (lodging ↔ venue)."],
                ["可以開關「這次有訂小巴」、選小巴費代墊人（交通負責人或社長、副社長），以及鎖定交通。", "Turn the minibus on/off, choose the payer, lock transport."]] },
            { name: ["小巴與駕駛", "Minibus and drivers"], steps: [
                ["小巴：每天填一天的價格、人數上限（0 為不限），並勾選有開的路段。", "Minibus: daily price, capacity, legs."],
                ["駕駛：選成員（可以是接送駕駛）並填可載人數，再勾選哪天哪段可以搭。駕駛本人也能自己調整。", "Drivers: add a member, set seats and legs; drivers can adjust their own."]] },
            { name: ["追蹤與代改", "Follow-up"], steps: [
                ["「尚未選擇交通」列出還沒選的人；「代成員修改交通」可以替任何人選擇（不受鎖定限制）。", "See who hasn’t chosen; change anyone’s transport."],
                ["小巴費付款管理可標記付款、下載 PDF；汽車費總覽列出每位駕駛可收多少（點開看明細）。", "Mark minibus payments; see what each driver collects."],
                ["有人加入或退出小巴時，你會在「通知」收到系統訊息；「變更紀錄」可以看到出席與交通的每次修改。", "You are alerted on minibus changes; see the change history."]] }
        ]
    }
};

/* 這個人擁有的說明（依身分與職位） */
function myGuideKeys(session) {
    const m = session.member;
    if (!m) return ["officer", "lodging", "transport", "member", "coach", "driver", "helper"];  // 管理員：全部供參考
    const keys = [m.role === "helper" ? "helper" : "member"];
    if (m.role === "coach" || m.role === "leader") keys.push("coach");
    if (m.is_driver && m.role !== "helper") keys.push("driver");
    if (m.officer) keys.push("officer");
    if (m.lodging_manager) keys.push("lodging");
    if (m.transport_manager) keys.push("transport");
    return keys;
}

function renderGuide(key) {
    const g = GUIDES[key];
    const box = el("section", { className: "card guide" });
    box.append(el("h2", { className: "guide-title" }, [g.title[0], el("span", { className: "en-inline", text: g.title[1] })]));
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
    // 每份說明各自一頁：網址 ?guide=xxx，沒有指定就顯示一般功能的說明
    const asked = new URLSearchParams(location.search).get("guide");
    const key = GUIDES[asked] ? asked : mine[0];
    const body = document.getElementById("manualBody");
    body.replaceChildren(renderGuide(key));
    const others = mine.filter((k) => k !== key);
    if (others.length) {
        body.append(el("nav", { className: "card guide-links", "aria-label": "其他說明 Other guides" }, [
            el("p", { className: "small muted", text: "你的其他說明 Your other guides" }),
            el("div", { className: "inline-form" }, others.map((k) => el("a", { className: "btn btn-ghost btn-sm",
                href: "manual.html?guide=" + k, text: GUIDES[k].title[0] })))
        ]));
    }
}

document.getElementById("logoutBtn").addEventListener("click", async () => {
    try { await Api.post("api/logout"); } catch { /* 忽略 */ }
    location.replace("./");
});

init();
