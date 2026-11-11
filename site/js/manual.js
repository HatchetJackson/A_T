/* 使用說明：每個身分與職位各自一份（一般功能、接送駕駛、駕駛、教練／領隊、社長／副社長、住宿負責人、交通負責人）。
 * 先顯示自己的身分，其他身分的說明收合在下方。內容是固定文字，用 textContent 顯示。
 */
"use strict";

/* 每份說明：icon、title、intro、modules。
 * module：icon、name、where（在哪裡找到）、steps（怎麼做）、tips（小提醒）、warn（要特別注意）。
 * 只寫這個網站特有的操作，登入、翻頁這類基本操作不另外說明。 */
const GUIDES = {
    member: {
        icon: "🙋", title: ["一般功能", "General guide"],
        intro: ["球員與隨行人員（例如家屬）都用這份。隨行人員的用法相同，只是不會被算進出賽球員人數。",
            "For players and companions. Companions are not counted as players."],
        modules: [
            { icon: "📲", name: ["安裝到手機主畫面", "Install on your phone"], where: ["側邊欄最下方「安裝到主畫面」", "Sidebar → Install app"], steps: [
                ["Android 或電腦的 Chrome／Edge：按側邊欄的「安裝到主畫面」，再按「安裝」。", "Android / desktop Chrome or Edge: tap “Install app”, then “Install”."],
                ["iPhone／iPad：一定要用 Safari 開網站，按下方的「分享」→「加入主畫面」→「加入」。", "iPhone / iPad: open in Safari, tap Share → Add to Home Screen."],
                ["之後點主畫面上的社團圖示，就會像 App 一樣全螢幕開啟，登入狀態也會保留。", "Open it from the home screen icon like an app."]],
              tips: [["裝好的 App 和網站是同一個，資料即時同步；網站更新後重新開啟就是新版。", "It’s the same site, always up to date."],
                ["沒有網路時（例如比賽場地收訊差），仍可打開「交通」「我的開車行程」「注意事項」查看你最後一次上網時存下的資料，頁面上方會顯示存檔時間；離線時不能修改。比賽前一天記得在有網路時打開一次這些頁面。", "Offline, you can still view your transport, driving and notes as last saved; changes need a connection."]] },
            { icon: "🗓", name: ["填寫出席", "Attendance"], where: ["住宿頁 → 頁首「修改出席」", "Lodging → Edit"], steps: [
                ["每一天都要選一個選項。需要住宿的晚上可選：和大家一起訂、自己訂、當日返回、沒有去；不需住宿的日子只有：會去、沒有去。", "Answer every date. Nights with lodging have four options; other days have two."],
                ["那天只來住、不比賽：選一起訂或自己訂後，再勾「這天只住宿，不去比賽」。", "Staying only? Tick “Staying only, not competing”."]],
              warn: [["負責人訂完房後才改選項，可能仍要負擔已訂房間的費用；每次修改都會留下紀錄。", "Changing after booking may still cost you; every change is recorded."]] },
            { icon: "🛏", name: ["看名單與選房", "Lists and rooms"], where: ["側邊欄 → 住宿", "Sidebar → Lodging"], steps: [
                ["點數字方塊可以看每一類的名單；一起訂名單裡綠色是已選房、橘紅色是還沒選房。", "Tap a number to see names. Green = room chosen, orange-red = not yet."],
                ["開放選房後，在你「一起訂」的晚上按「住這間」加入，可以換房或離開。", "When rooms open, tap “Join” on your team-booking nights."]],
              tips: [["標示「保留」的房間由負責人安排，不能自己選入或離開。", "Reserved rooms are assigned by the organizer."],
                ["「我的住宿費」＝房價 ÷ 實際入住人數，有人換房時會跟著變動。", "Your cost = room price ÷ current occupants."]] },
            { icon: "🚐", name: ["選交通", "Transport"], where: ["側邊欄 → 交通", "Sidebar → Transport"], steps: [
                ["系統會依你的出席與住宿，自動列出你每天需要的路段（例如 學校 → 比賽場地）。", "Your legs are listed automatically from your attendance."],
                ["每一段選一種：小巴（有開時）、搭某位成員的車、自行前往。已滿的選項不能選。", "Choose minibus, a member’s car, or on your own for each leg."],
                ["「我的交通費」會列出小巴費要付給代墊人多少、搭車費要付給哪位駕駛多少。", "“My transport cost” shows what to pay and to whom."]],
              tips: [["想幫忙開車載人？在交通頁「我可以開車載人」填可載人數送出申請，交通負責人核准後你就是駕駛。", "Want to drive? Apply on the Transport page; the transport manager approves it."],
                ["交通負責人設為「安排完畢」後，你只會看到自己的交通方式、同車的人，以及駕駛設定的集合時間與地點，不能再自己修改。", "Once arranged, you only see your own transport and meeting info, and cannot change it."]] },
            { icon: "📋", name: ["注意事項與比賽資訊", "Notes and match info"], where: ["側邊欄 → 注意事項", "Sidebar → Notes"], steps: [
                ["上方「比賽資訊」每天一張卡片：對手、球衣顏色、比賽時間，以及球員要到場集合的時間。", "Match cards show opponent, jersey, kick-off and assembly time."],
                ["下方是要帶的東西；勾選框只是幫你自己確認，不會儲存。", "Below is the packing list; checkboxes are not saved."]] },
            { icon: "📞", name: ["電話簿", "Phone book"], where: ["側邊欄 → 電話簿", "Sidebar → Phone book"], steps: [
                ["在上方填你的手機號碼（09 開頭 10 碼；國際號碼用 +國碼 開頭），緊急時負責人才聯絡得到你。", "Enter your mobile so organizers can reach you in an emergency."],
                ["下方列出你可以聯絡的人：社長、副社長；有一起訂房時看得到住宿負責人；駕駛看得到交通負責人。", "You see the officers, plus the lodging or transport manager when relevant."],
                ["交通安排完畢後，比賽當天與前一天，駕駛和同車乘客看得到彼此的電話，比賽結束後自動看不到。", "Drivers and their passengers see each other’s numbers on match day and the day before."]],
              warn: [["電話只用在聯絡比賽相關事務，請不要轉傳或截圖外流。", "Use numbers only for team matters; don’t share them."]] },
            { icon: "🔔", name: ["通知", "Messages"], where: ["側邊欄 → 通知（紅色數字是未讀數）", "Sidebar → Messages"], steps: [
                ["訊息分成：公告（給所有人）、私訊（只給你，包含駕駛發的集合通知）、系統（例如你的車被取消，要重新選擇）。", "Announcements, direct messages (incl. meeting notices) and system notices."],
                ["每則訊息會標出分類（公告、駕駛群組、私訊、集合通知、住宿通知、交通通知）、發送人的身分（系統、社長、駕駛…），以及你是以什麼身分收到（球員、乘客、駕駛…）；上方可以依分類篩選。", "Each message shows its category, the sender’s role and the role you received it as."],
                ["看完後按該則的「標為已讀」，或按「全部標為已讀」，未讀數字才會消失。", "Press “Mark as read” (or “Mark all read”) to clear the unread count."],
                ["別人發給你的訊息可以按「👍 收到」讓對方知道你看到了，有疑問就按「❓ 有問題」或「回覆」。回覆只有對方看得到；回覆系統通知會轉給負責的住宿或交通負責人與管理員。", "Tap “Got it” or “Question”, or reply — only the sender sees your reply."]],
              warn: [["想在手機收到提醒：在「通知」頁按「在這台裝置開啟推播」並允許通知。iPhone／iPad 要先用 Safari 加入主畫面，從主畫面的圖示打開後才能開啟。每台裝置要各自開啟。", "To get alerts, tap “Enable” on the Messages page (iPhone: add to Home Screen first)."],
                ["開啟推播後，App 圖示右上角會顯示未讀數（iPhone 與電腦顯示數字；Android 只顯示小點）。數字是「還沒按已讀」的則數，看完記得按「標為已讀」。", "The app icon shows your unread count; mark messages as read to clear it."]],
              tips: [["你自己發的訊息下方會顯示幾人已回應，點開可以看到誰收到、誰有問題、誰還沒回應。", "Under your own messages you can see who has responded."]] }
        ]
    },
    coach: {
        icon: "🧢", title: ["教練／領隊", "Coaches and leaders"],
        intro: ["權限和球員相同，另外可以看球員出席名單；不會被算進出賽球員人數。教練還可以發訊息。", "Same as players, plus the roster. Coaches can send messages."],
        modules: [
            { icon: "👥", name: ["球員出席名單", "Player roster"], where: ["側邊欄 → 教練／領隊 → 球員出席名單", "Sidebar → Roster"], steps: [
                ["總覽表列出每天會去、不去、未填寫的人數；下方可逐日查看名單。", "Counts per day, then names for each day."]],
              tips: [["名單只包含球員，不含教練、領隊、隨行人員與接送駕駛。", "Players only."]] },
            { icon: "✉️", name: ["發送訊息（教練）", "Messages (coaches)"], where: ["側邊欄 → 通知 → 發送訊息", "Messages → Send"], steps: [
                ["收件人選「所有人」或某一位成員，內容最多 1000 字，可換行。", "Send to everyone or one member, up to 1000 characters."]],
              tips: [["領隊目前不能發訊息。", "Leaders cannot send messages."]] },
            { icon: "🎒", name: ["領隊攜帶物品", "Leader items"], where: ["側邊欄 → 注意事項", "Notes"], steps: [
                ["有「領隊與幹部」標籤的區塊，是你們要準備的東西（例如在學證明）。", "Sections tagged “Leaders” are what you must bring."]] }
        ]
    },
    driver: {
        icon: "🚗", title: ["駕駛", "Drivers"],
        intro: ["由交通負責人設定為駕駛後，側邊欄會出現「我的開車行程」。你在這裡管理每天的行程、集合資訊、你的車，以及可以收到的車資。",
            "Once you are a driver, use “My driving” for trips, meeting info, your car and fares."],
        modules: [
            { icon: "🗓", name: ["每天的開車行程", "Daily trips"], where: ["側邊欄 → 駕駛 → 我的開車行程", "Sidebar → My driving"], steps: [
                ["每天一張卡片，列出你這天要開的每一段與乘客（目前人數／可載人數）。", "Each day lists your legs and passengers."],
                ["你的車有開放某一段、而你自己也需要那一段時，你的交通會自動設成「自己開車」。", "If you also need a leg your car serves, your own transport is set to “I'm driving”."]],
              warn: [["如果你把自己的交通改成不開車，交通負責人、社長、副社長和這段的乘客都會收到通知。", "If you switch away from driving, managers and your passengers are notified."]] },
            { icon: "📍", name: ["集合時間地點與一鍵通知", "Meeting info and notify"], where: ["我的開車行程 → 每一段的「集合時間／集合地點」", "My driving → each leg"], steps: [
                ["出發的路段（學校 → 住宿處、學校 → 比賽場地、住宿處 → 比賽場地）可以填集合時間與地點，按「儲存」。", "For departure legs, fill in the time and place and press Save."],
                ["從學校出發的路段（學校 → 住宿處、學校 → 比賽場地）可以再勾「校內」或「校外」，球員選車時就會看到，方便挑離自己近的車。", "For legs leaving school, mark on or off campus; riders see it when choosing a car."],
                ["地點也可以貼上 Google 地圖的分享連結（在 Google 地圖按「分享 → 複製連結」），乘客點了就能直接導航。", "You can also paste a Google Maps share link so passengers can navigate."],
                ["按「通知乘客」會把集合資訊私訊給這一段搭你車的所有乘客（會先自動儲存）。", "“Notify” sends the meeting info to this leg’s passengers."]],
              tips: [["乘客在交通頁也看得到你設定的集合資訊；改了時間地點記得再通知一次。", "Passengers also see it on their Transport page; notify again after changes."]] },
            { icon: "🔧", name: ["設定我的車", "My car"], where: ["我的開車行程 → 設定我的車", "My driving → Set up my car"], steps: [
                ["修改可載乘客數，勾選可以載人的日期與路段（就算你當天沒去比賽也可以，例如晚上接送）。", "Set seats and tick the legs you can drive, even on days you don’t compete."],
                ["每天分成去程、回程，每一段下面寫著是給誰用的，旁邊是目前需要的人數。大部分情況按「依我自己的行程勾選」就對了，例如從學校去比賽、比完去旅館，就是「學校 → 比賽場地」加「比賽場地 → 住宿處」。", "Usually just press “match my own trip”."],
                ["「學校 → 住宿處」只給當天不比賽、直接去旅館的人，不是「最後會到住宿處」的意思。", "“School → Lodging” is only for people who skip the match that day."]],
              warn: [["已有乘客的路段不能取消，人數也不能少於乘客數；安排完畢後路段不能再改，請聯絡交通負責人。", "Legs with passengers can’t be removed; after arrangement, contact the transport manager."]] },
            { icon: "💰", name: ["可以收到的車資", "Fares you receive"], where: ["我的開車行程 → 我可以收到的車資", "My driving"], steps: [
                ["列出每位乘客要付你多少，點「明細」看每一趟。車資（遠程／近程）由交通負責人統一設定，請直接向乘客收取。", "What each passenger owes you; fares are set by the transport manager."]] }
        ]
    },
    helper: {
        icon: "🚙", title: ["接送駕駛", "Helper drivers"],
        intro: ["你是來幫忙接送的駕駛（非社員），平常只會使用交通、注意事項與通知。如果你也要跟大家一起住宿，請社長或副社長幫你開放住宿功能，開放後側邊欄會出現「住宿」，用法和一般成員相同。開車相關的操作請看本頁上方的「駕駛」分頁。",
            "You normally use Transport, Notes and Messages. If you also need lodging, ask the president or vice president to turn it on for you."],
        modules: [
            { icon: "🚗", name: ["開車行程與集合通知", "Trips and meeting notices"], where: ["側邊欄 → 駕駛 → 我的開車行程", "Sidebar → My driving"], steps: [
                ["在「設定我的車」勾選你可以接送的日期與路段並設定可載人數。", "Tick the legs you can drive and set seats."],
                ["每天的卡片列出要載的人；出發路段可以設定集合時間地點並一鍵通知乘客。", "Set meeting info and notify passengers."]] }
        ]
    },
    officer: {
        icon: "🎖", title: ["社長／副社長", "President / Vice president"],
        intro: ["負責指派住宿負責人與交通負責人，並可以查看住宿費與交通費。住宿與交通的管理工作由負責人處理；如果你也要管理，請在「幹部指派」把自己設為負責人。",
            "You assign managers and can view fees. To manage lodging or transport yourself, assign yourself as a manager."],
        modules: [
            { icon: "🧭", name: ["幹部指派", "Assign managers"], where: ["側邊欄 → 社長 → 幹部指派", "Sidebar → Assign managers"], steps: [
                ["勾選誰擔任「住宿負責人」或「交通負責人」，立即生效；同一人可以兩種都擔任，也可以指派你自己。", "Tick lodging or transport manager; you can assign yourself."],
                ["取消勾選就立即收回權限。接送駕駛不是社員，不能擔任負責人。", "Untick to remove. Helper drivers can’t be managers."]] },
            { icon: "💵", name: ["查看住宿費與交通費（唯讀）", "View fees (read only)"], where: ["側邊欄 → 住宿費／交通費", "Sidebar → Lodging fees / Transport fees"], steps: [
                ["住宿費列出每個人的應付金額與付款狀態；交通費列出小巴費付款狀態與每位駕駛可收的車資。", "See lodging payments, minibus payments and car fares."],
                ["在「通知」頁可以發給所有人或所有駕駛，也可以發給某一個人。", "On Messages you can message everyone, all drivers, or one person."],
                ["可以下載 PDF，但不能標記付款；標記付款由住宿負責人、交通負責人處理。", "You can download PDFs but cannot mark payments."]] },
            { icon: "🕘", name: ["變更紀錄、名單與通知", "History, roster, messages"], where: ["側邊欄 → 社長", "Sidebar"], steps: [
                ["可以看所有類別的變更紀錄、球員出席名單，並編輯注意事項與比賽資訊。", "View all history and the roster; edit notes and match info."],
                ["住宿與交通的重要變動（例如安排完畢後駕駛不開車）你也會收到通知；可以在「通知」頁發訊息，署名會顯示你的職位。", "You get important alerts and can send messages."]] }
        ]
    },
    lodging: {
        icon: "🏨", title: ["住宿負責人", "Lodging manager"],
        intro: ["負責所有住宿事務：階段、旅館資料、房型、房間、分配與收款。比賽日期與成員名單由管理員設定。", "You run lodging: phase, hotel, room types, rooms, assignments and payments."],
        modules: [
            { icon: "⚙️", name: ["階段與旅館", "Phase and hotel"], where: ["側邊欄 → 住宿負責人 → 住宿管理", "Sidebar → Lodging admin"], steps: [
                ["「規劃中」只統計人數；確定旅館後填旅館名稱、地址、電話與 Google 地圖連結（成員點了可以直接導航），再切到「開放選房」讓大家選房。", "Planning counts people; fill in the hotel and map link, then switch to Open."],
                ["「住宿費代墊人」選先付旅館全額的人。", "Choose the lodging payer — the person who pays the hotel."],
                ["訂完房、名單確定後切到「鎖定名單」，成員就不能再改出席或自己換房。", "Lock the list when booking is final."]] },
            { icon: "🛏", name: ["房型、房間與分配", "Rooms and assignments"], where: ["住宿管理 → 房型／每日房間與出席", "Lodging admin"], steps: [
                ["先新增房型（名稱、可住人數、每晚房價），再到「每日房間與出席」一天一天新增房間。", "Add room types, then add rooms day by day."],
                ["每間房可以「放入」當晚一起訂的人，可同時放入他其他晚上的同一間；勾「保留」後，其他人不能自己選入或離開。", "Assign people (optionally on all nights) and reserve rooms."]],
              tips: [["每天的卡片也有出賽球員人數、未填寫名單與尚未選房的人，方便提醒。", "Each day shows players, who hasn’t answered, and who has no room."]],
              warn: [["有人臨時從一起訂改成不去、但已付了錢：在那間房點開「加入假人」，假人會占一個床位，房內其他人每人分攤不變；選「誰付」可把這個床位的費用算在他身上（例如原本那個人），不選就由代墊人吸收。", "Use a placeholder to keep a bed paid for when someone drops out."],
                    ["「誰付」可以選任何使用住宿的人；預設金額是這晚這間房的平均分攤。如果實際收的錢不一樣（例如他交來原本兩晚的錢、或房型已經變動），在「指定金額」填實際金額；和平均分攤的差額由代墊人吸收，代墊人實付會跟著減少或增加。已加入的假人可以按 ✎ 修改，每次修改都記在變更紀錄。", "Set a fixed amount when the actual money differs; the payer’s net adjusts. Edit with ✎."]] },
            { icon: "💰", name: ["住宿費收款", "Lodging payments"], where: ["側邊欄 → 住宿費", "Sidebar → Lodging fees"], steps: [
                ["收到錢後按「標記已付」；標記後若金額變動（例如有人換房）會出現「金額已變動」，確認後按「以新金額標記」。", "Mark paid; re-mark when the amount changes."],
                ["代墊人那一列不依房間計算：代墊人實付 = 住宿費總額（所有房間的房價，含空房）− 已從其他人收到的錢。", "The payer’s amount is hotel total minus what has been collected."],
                ["可勾「只顯示需付款的人」；「下載 PDF」會開啟列印視窗，選「另存為 PDF」。", "Filter people who owe; Download PDF opens print."]] },
            { icon: "🧾", name: ["保留的住宿費（取消不退）", "Kept after cancellation"], where: ["側邊欄 → 住宿費 → 「保留的住宿費」", "Lodging fees → Kept"], steps: [
                ["管理員刪除比賽日時若勾了「保留住宿費」，取消的那幾晚會照原本的分攤收，金額仍算進住宿費總額。", "When a match day is deleted with fees kept, those nights are still charged."],
                ["旅館事後部分退費：修改「旅館收取」的金額，或每個人的金額後按「儲存」（被改金額的人會收到通知）。", "Partial refund: edit the hotel amount or each person’s amount."],
                ["旅館全額退費：按「整筆取消」，大家都不用再付這晚的錢。", "Full refund: cancel the whole entry."]] },
            { icon: "🤝", name: ["代付住宿費", "Paid on behalf"], where: ["側邊欄 → 住宿費 → 最下方「代付住宿費」", "Lodging fees → Paid on behalf"], steps: [
                ["選「代付人」幫「誰」付，再選「全額」或「指定金額」，可加備註（例如：接送駕駛住宿），按「新增代付」。", "Choose who pays for whom, full or a fixed amount, then add."],
                ["被代付的人應付會減少、代付人會增加，兩人都會收到通知；所有人的應付加起來不變。", "One person’s amount goes down, the other’s up; both are notified; the total is unchanged."],
                ["要改金額：先刪除那筆設定再重新新增。", "To change the amount, delete and add again."]],
              tips: [["「全額」會跟著對方的房費自動變動；指定金額比對方的房費大時，只會抵到房費為止，畫面會提醒。", "“Full” follows their room cost; a fixed amount never exceeds it."],
                     ["代付只抵對方「自己的房費」。如果有人取消不去但錢不退，請用住宿管理的「假人」處理（見「房間」說明）。", "For dropouts who are not refunded, use a placeholder instead."]] },
            { icon: "🕘", name: ["變更紀錄與通知", "History and alerts"], where: ["側邊欄 → 變更紀錄／通知", "Sidebar"], steps: [
                ["可看到每個人出席與房間的每次修改；紅底代表從「和大家一起訂」改成其他選項。", "Red rows left team booking."],
                ["開放選房後，有人在「一起訂（含只住宿）」與「自己訂、當日返回、沒有去」兩組之間改變，或有新成員第一次填寫時，你會收到通知。", "After rooms open, you are alerted when someone joins or leaves team booking, or fills in for the first time."]] }
        ]
    },
    transport: {
        icon: "🚦", title: ["交通負責人", "Transport manager"],
        intro: ["負責交通安排、車資與小巴。「交通管理」分成三個分頁：車輛安排、交通費、設定與車輛。", "Transport admin has three tabs: arrangement, fees, settings."],
        modules: [
            { icon: "⚙️", name: ["設定與車輛", "Settings and cars"], where: ["交通管理 → ⚙️ 設定與車輛", "Transport admin → Settings"], steps: [
                ["設定出發地名稱與車資：遠程（學校 ↔ 比賽場地、學校 ↔ 住宿處）、近程（住宿處 ↔ 比賽場地），所有駕駛同一價格。", "Set the origin and the long/short fares."],
                ["小巴：開關「這次有訂小巴」、選代墊人，每天填價格、人數上限（0 為不限）與有開的路段。", "Minibus: on/off, payer, daily price, capacity and legs."],
                ["駕駛：選成員並填可載人數，點開那台車勾選可搭乘的路段；駕駛本人需要的路段會自動設成「自己開車」。", "Drivers: add a member, set seats and legs; the driver is set to “I'm driving”."],
                ["路段分成去程、回程，每一段寫著是給誰用的、目前有幾人需要；通常按「依駕駛自己的行程勾選」再補勾額外的接送就好。勾到可能有誤的路段（例如同一天兩段都從學校出發）儲存時會提醒。", "Each leg shows who it is for and how many need it; use “match the driver’s own trip” first."],
                ["成員送出開車申請時你會收到通知，分頁上會出現紅色數字；在「開車申請」按「核准」就會用他填的人數建立車輛，按「不核准」他會收到通知。", "Approve or reject driver applications at the top of the tab."]] },
            { icon: "🚗", name: ["車輛安排", "Arrangement"], where: ["交通管理 → 🚗 車輛安排", "Transport admin → Arrangement"], steps: [
                ["每天每一段把每台車畫成車子：駕駛、乘客與空位一目了然；右側列出小巴、自行前往、未選擇，以及當天沒去的人。", "Each car shows the driver, passengers and empty seats; others are listed on the right."],
                ["車子出現「⚠」代表駕駛這段沒有選自己開車，請確認。", "⚠ means the driver isn’t driving this leg."],
                ["「代成員修改交通」可以替任何人選擇（不受安排完畢限制）。", "Change anyone’s transport below."]] },
            { icon: "✅", name: ["安排完畢", "Arranged"], where: ["設定與車輛 → 勾「安排完畢」", "Settings → Arranged"], steps: [
                ["勾選後，成員只看得到自己的交通方式、同車的人與集合資訊，不能再自己修改。", "Members only see their own arrangement and cannot change it."],
                ["之後如果駕駛改成不開車，或車輛的日期、路段有變動，交通負責人、社長、副社長（與受影響的乘客）都會收到通知。", "Later driver or leg changes notify managers, officers and affected passengers."]] },
            { icon: "💵", name: ["交通費", "Fees"], where: ["交通管理 → 💵 交通費", "Transport admin → Fees"], steps: [
                ["小巴費可以標記付款、下載 PDF；汽車費列出每位駕駛可收多少（點開看明細，不追蹤付款）。", "Mark minibus payments; see what each driver collects."]] },
            { icon: "🧾", name: ["其他費用（停車費、過路費、取消費）", "Other costs"], where: ["交通管理 → 💵 交通費 → 其他費用", "Transport admin → Fees → Other costs"], steps: [
                ["填名稱、金額、日期（選填）與「先墊錢的人」。", "Enter a title, amount, optional date and who paid first."],
                ["選「由指定的人平均分攤」並勾選分攤的人：每個人都會收到通知，付給先墊錢的人；之後可以逐一標記已付。", "Split among chosen members, who are notified and pay the person who paid first."],
                ["選「社費負擔」：不向成員收，例如駕駛幫忙載人時的停車費；社費撥還給他之後按「標記已撥款」。", "Or let the club fund pay, e.g. a volunteer driver’s parking."]],
              tips: [["刪除比賽日時填的「小巴取消費」，也會自動變成這裡的一筆，由原本登記搭小巴的人分攤。", "A minibus cancellation fee from deleting a match day appears here too."]] },
            { icon: "📣", name: ["群發給所有駕駛", "Message all drivers"], where: ["側邊欄 → 通知 → 發送訊息", "Messages → Send"], steps: [
                ["收件人選「所有駕駛」，同一則訊息會發給目前所有駕駛（包含之後才加入的駕駛也看得到）。", "Choose “All drivers” to send one message to every driver."]] }
        ]
    }
};

/* 這個人擁有的說明（依身分與職位） */
function myGuideKeys(session) {
    const m = session.is_admin ? null : session.member;
    if (!m) return ["lodging", "transport", "officer", "member", "coach", "driver", "helper"];  // 管理員：全部供參考
    const keys = [m.role === "helper" ? "helper" : "member"];
    if (m.role === "coach" || m.role === "leader") keys.push("coach");
    if (m.is_driver || m.role === "helper") keys.push("driver");
    if (m.officer) keys.push("officer");
    if (m.lodging_manager) keys.push("lodging");
    if (m.transport_manager) keys.push("transport");
    return keys;
}

function renderGuide(key) {
    const g = GUIDES[key];
    const box = el("div", { className: "guide guide-" + key });
    // 標題區：身分圖示、標題、簡介，以及本頁功能的目錄
    box.append(el("header", { className: "guide-hero" }, [
        el("span", { className: "guide-icon", "aria-hidden": "true", text: g.icon }),
        el("div", null, [
            el("h2", { className: "guide-title" }, [g.title[0], el("span", { className: "en-inline", text: g.title[1] })]),
            el("p", { className: "guide-intro" }, [g.intro[0], el("span", { className: "en", text: g.intro[1] })])
        ])
    ]));
    box.append(el("nav", { className: "guide-toc", "aria-label": "本頁功能 On this page" }, g.modules.map((mod, i) =>
        el("a", { href: "#m" + i, className: "toc-chip" }, [el("span", { "aria-hidden": "true", text: mod.icon + " " }), mod.name[0]]))));
    g.modules.forEach((mod, i) => {
        const ol = el("ol", { className: "guide-steps" });
        for (const [zh, en] of mod.steps) ol.append(el("li", null, [zh, el("span", { className: "en", text: en })]));
        const notes = [];
        for (const [zh, en] of mod.tips || []) notes.push(el("p", { className: "guide-note is-tip" }, [el("strong", { text: "💡 小提醒 " }), zh, el("span", { className: "en", text: en })]));
        for (const [zh, en] of mod.warn || []) notes.push(el("p", { className: "guide-note is-warn" }, [el("strong", { text: "⚠️ 注意 " }), zh, el("span", { className: "en", text: en })]));
        box.append(el("section", { className: "card guide-module", id: "m" + i }, [
            el("div", { className: "module-head" }, [
                el("span", { className: "module-icon", "aria-hidden": "true", text: mod.icon }),
                el("h3", null, [mod.name[0], el("span", { className: "en-inline", text: mod.name[1] })])
            ]),
            mod.where ? el("p", { className: "module-where" }, [el("span", { className: "where-k", text: "在哪裡" }), mod.where[0],
                el("span", { className: "en-inline", text: mod.where[1] })]) : null,
            ol, ...notes
        ]));
    });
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
    guideKeys = myGuideKeys(session);
    isAdminView = session.is_admin;
    const body = document.getElementById("manualBody");
    body.replaceChildren();
    // 17.5：有多個身分時，頁面上方用分頁切換；17.6：切換分頁不重新載入整頁（SPA 方式）
    if (guideKeys.length > 1) body.append(guideTabs(guideKeys));
    body.append(el("div", { id: "guideView" }));
    showGuide(guideFromUrl(), { focus: false });
    // 瀏覽器的「上一頁／下一頁」：依網址換回對應的說明（只按目錄跳到 #m0 這類錨點時，說明不變就不重畫）
    window.addEventListener("popstate", () => {
        const key = guideFromUrl();
        if (key !== currentGuide) showGuide(key, { focus: true });
    });
}

let guideKeys = [];
let isAdminView = false;
let currentGuide = null;

/* 網址 ?guide=xxx → 要顯示哪一份（只接受這個人擁有的說明；管理員可看全部） */
function guideFromUrl() {
    const asked = new URLSearchParams(location.search).get("guide");
    return guideKeys.includes(asked) || (isAdminView && GUIDES[asked]) ? asked : guideKeys[0];
}

/* 在原地換掉說明內容，不重新載入頁面 */
function showGuide(key, { focus }) {
    currentGuide = key;
    document.getElementById("guideView").replaceChildren(renderGuide(key));
    for (const a of document.querySelectorAll(".guide-tab")) {
        if (a.dataset.guide === key) a.setAttribute("aria-current", "page");
        else a.removeAttribute("aria-current");
    }
    document.title = "使用說明：" + (TAB_NAMES[key] || GUIDES[key].title[0]) + " User guide";
    if (focus) {
        // 換內容後回到頂端，並把焦點移到新說明的標題（讓螢幕閱讀器使用者知道內容換了）
        window.scrollTo({ top: 0 });
        const title = document.querySelector("#guideView .guide-title");
        title.tabIndex = -1;
        title.focus({ preventScroll: true });
    }
}

const TAB_NAMES = { member: "一般", helper: "一般", driver: "駕駛", coach: "教練／領隊", officer: "社長／副社長",
    lodging: "住宿負責人", transport: "交通負責人" };

function guideTabs(keys) {
    return el("nav", { className: "guide-tabs", "aria-label": "選擇說明 Choose a guide" }, keys.map((k) => {
        // 保留真正的連結：JS 沒載入、或按右鍵「在新分頁開啟」時照樣能用（漸進增強）
        const a = el("a", { className: "guide-tab", href: "manual.html?guide=" + k }, [
            el("span", { "aria-hidden": "true", text: GUIDES[k].icon + " " }),
            k === "helper" && keys.includes("member") ? "接送駕駛" : TAB_NAMES[k] || GUIDES[k].title[0]]);
        a.dataset.guide = k;
        a.addEventListener("click", (event) => {
            // Ctrl／Cmd／Shift／中鍵：交給瀏覽器（開新分頁、新視窗）
            if (event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
            event.preventDefault();
            if (k === currentGuide) return;
            history.pushState({ guide: k }, "", "manual.html?guide=" + k);  // 網址照樣可以分享、加書籤、重新整理
            showGuide(k, { focus: true });
        });
        return a;
    }));
}

document.getElementById("logoutBtn").addEventListener("click", async () => {
    try { await Api.post("api/logout"); } catch { /* 忽略 */ }
    location.replace("./");
});

init();
