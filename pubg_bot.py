import os
import json
import time
import unicodedata
import requests
from datetime import datetime, timezone, timedelta

PUBG_API_KEY = os.environ["PUBG_API_KEY"]
DISCORD_WEBHOOK_URL = os.environ["DISCORD_WEBHOOK_URL"]

TRACKED_PLAYERS = ["P1a0Yu0905", "HAHAA_Uccu", "DuuuuuD____"]
SHARD = "steam"
HISTORY_FILE = "sent_matches.json"

# 顯示模式："list"（預設，分組清單，手機/桌機都不歪）
#           "table"（code block 表格，已修正欄寬與置中奇偶問題）
DISPLAY_MODE = os.environ.get("DISPLAY_MODE", "list").strip().lower()

MAP_NAMES = {
    "Baltic_Main": "艾倫格 (Erangel)",
    "Erangel_Main": "艾倫格 (Erangel)",
    "Desert_Main": "米拉瑪 (Miramar)",
    "Savage_Main": "薩諾 (Sanhok)",
    "DihorOtok_Main": "維寒迪 (Vikendi)",
    "Tiger_Main": "泰戈 (Taego)",
    "Kiki_Main": "帝斯頓 (Deston)",
    "Neon_Main": "榮都 (Rondo)",
    "Chimera_Main": "帕拉莫 (Paramo)",
    "Summerland_Main": "卡拉金 (Karakin)",
    "Heaven_Main": "褐灣 (Haven)"
}

MODE_NAMES = {
    "solo": "單排 TPP",
    "solo-fpp": "單排 FPP",
    "duo": "雙排 TPP",
    "duo-fpp": "雙排 FPP",
    "squad": "四排 TPP",
    "squad-fpp": "四排 FPP",
    "ranked-solo": "競技單排 TPP",
    "ranked-solo-fpp": "競技單排 FPP",
    "ranked-duo": "競技雙排 TPP",
    "ranked-duo-fpp": "競技雙排 FPP",
    "ranked-squad": "競技四排 TPP",
    "ranked-squad-fpp": "競技四排 FPP",
    "competitive-solo": "競技單排 TPP",
    "competitive-solo-fpp": "競技單排 FPP",
    "competitive-duo": "競技雙排 TPP",
    "competitive-duo-fpp": "競技雙排 FPP",
    "competitive-squad": "競技四排 TPP",
    "competitive-squad-fpp": "競技四排 FPP"
}

SLOT_BADGES = {
    1: "<:slot1:1582052929718718545>",
    2: "<:slot2:1582052957275557968>",
    3: "<:slot3:1582052975386304623>",
    4: "<:slot4:1582052991588900924>"
}

headers = {
    "Authorization": f"Bearer {PUBG_API_KEY}",
    "Accept": "application/vnd.api+json"
}


def load_history():
    if os.path.exists(HISTORY_FILE):
        with open(HISTORY_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return []


def save_history(history):
    with open(HISTORY_FILE, "w", encoding="utf-8") as f:
        json.dump(history[-50:], f, indent=2)


def get_latest_matches(player_names):
    names_str = ",".join(player_names)
    url = f"https://api.pubg.com/shards/{SHARD}/players?filter[playerNames]={names_str}"
    res = requests.get(url, headers=headers)
    if res.status_code != 200:
        print(f"查詢玩家失敗: {res.status_code} - {res.text}")
        return []

    data = res.json().get("data", [])
    ordered_match_ids = []
    seen = set()

    for player in data:
        matches = player.get("relationships", {}).get("matches", {}).get("data", [])
        recent_matches = list(reversed(matches[:5]))
        for m in recent_matches:
            mid = m["id"]
            if mid not in seen:
                seen.add(mid)
                ordered_match_ids.append(mid)

    return ordered_match_ids


def classify_throwable(item_id):
    if not item_id:
        return None
    if "SmokeBomb" in item_id:
        return "smoke"
    if "Bluezone" in item_id:
        return "bluezone"
    if "FlashBang" in item_id or "Stun" in item_id:
        return "flash"
    if "Molotov" in item_id:
        return "molotov"
    if "Grenade" in item_id and "Decoy" not in item_id:
        return "frag"
    return None


def get_telemetry_data(telemetry_url, target_names):
    stats = {
        name: {
            "knocked_down": 0,
            "recall_revive": 0,
            "heal_pack": 0,
            "boost_use": 0,
            "hp_recovered": 0.0,
            "smoke_picked": 0,
            "smoke_used": 0,
            "frag_picked": 0,
            "frag_used": 0,
            "flash_picked": 0,
            "flash_used": 0,
            "bluezone_picked": 0,
            "bluezone_used": 0,
            "molotov_picked": 0,
            "molotov_used": 0
        }
        for name in target_names
    }
    slot_order = {}
    last_health = {}
    in_match = False

    if not telemetry_url:
        return stats, slot_order

    try:
        res = requests.get(telemetry_url, headers={"Accept-Encoding": "gzip"}, timeout=20)
        if res.status_code != 200:
            print(f"讀取 Telemetry 失敗: {res.status_code}")
            return stats, slot_order

        events = res.json()
        pickup_events = {
            "LogItemPickup",
            "LogItemPickupFromLootBox",
            "LogItemPickupFromCarepackage"
        }
        heal_pack_keywords = ("FirstAid", "MedKit", "Bandage")
        boost_keywords = ("PainKiller", "EnergyDrink", "Adrenaline")

        for ev in events:
            ev_type = ev.get("_T")

            if ev_type == "LogMatchStart":
                in_match = True
                idx = 1
                for c in ev.get("characters", []):
                    char_info = c.get("character") or c
                    c_name = char_info.get("name")
                    if c_name in stats:
                        if c_name not in slot_order:
                            slot_order[c_name] = idx
                        last_health[c_name] = float(char_info.get("health", 100.0))
                    idx += 1

            if in_match:
                for key in ("character", "attacker", "victim", "reviver"):
                    obj = ev.get(key)
                    if isinstance(obj, dict):
                        p_name = obj.get("name")
                        if p_name in stats and "health" in obj and obj["health"] is not None:
                            curr_hp = float(obj["health"])
                            prev_hp = last_health.get(p_name)
                            if prev_hp is not None and prev_hp > 0 and curr_hp > prev_hp:
                                stats[p_name]["hp_recovered"] += (curr_hp - prev_hp)
                            last_health[p_name] = curr_hp

            if ev_type == "LogPlayerMakeGroggy":
                victim = ev.get("victim") or {}
                v_name = victim.get("name")
                if v_name in stats:
                    stats[v_name]["knocked_down"] += 1

            elif ev_type == "LogItemUse":
                item = ev.get("item") or {}
                item_id = item.get("itemId", "")
                char = ev.get("character") or {}
                p_name = char.get("name")
                if p_name in stats:
                    if any(k in item_id for k in heal_pack_keywords):
                        stats[p_name]["heal_pack"] += 1
                    elif any(k in item_id for k in boost_keywords):
                        stats[p_name]["boost_use"] += 1
                    elif "BlueChip" in item_id or "Recall" in item_id:
                        stats[p_name]["recall_revive"] += 1

            elif ev_type in pickup_events:
                char = ev.get("character") or {}
                p_name = char.get("name")
                if p_name in stats:
                    item = ev.get("item") or {}
                    item_id = item.get("itemId", "")
                    count = int(item.get("stackCount", 1))
                    t_type = classify_throwable(item_id)
                    if t_type:
                        stats[p_name][f"{t_type}_picked"] += count

            elif ev_type == "LogPlayerUseThrowable":
                attacker = ev.get("attacker") or {}
                p_name = attacker.get("name")
                if p_name in stats:
                    weapon = ev.get("weapon") or {}
                    item_id = weapon.get("itemId", "")
                    t_type = classify_throwable(item_id)
                    if t_type:
                        stats[p_name][f"{t_type}_used"] += 1

    except Exception as e:
        print(f"解析 Telemetry 數據時發生例外: {e}")

    return stats, slot_order


# ============================================================
# 顯示層（本次修改都在這一區，資料抓取與 telemetry 解析未動）
# ============================================================

def escape_md(text):
    """玩家名稱含 _ * ` 等符號時，避免被 Discord 當 Markdown 解析。"""
    s = str(text)
    for ch in r"\*_`~|>":
        s = s.replace(ch, "\\" + ch)
    return s


def player_groups(p):
    """把一位玩家的數據依重要性分組：戰鬥 → 支援 → 狀態 → 投擲物。

    投擲物的「拾取 / 丟擲」兩列合併成「拾取→丟擲」，
    例如煙霧 6→1，一眼就知道撿了幾顆、丟了幾顆，也少佔一列。
    """
    return [
        ("⚔️ 戰鬥", [
            ("擊殺", p["kills"]),
            ("擊倒", p["dbnos"]),
            ("倒地", p["knocked_down"]),
            ("傷害", int(round(p["damage"]))),
        ]),
        ("🛟 支援", [
            ("救援", p["revives"]),
            ("復活", p["recall_revive"]),
            ("助攻", p["assists"]),
        ]),
        ("💊 狀態", [
            ("打包", p["heal_pack"]),
            ("打藥", p["boost_use"]),
            ("回血", p["hp_recovered"]),
        ]),
        ("💣 投擲", [
            ("煙霧", f"{p['smoke_picked']}→{p['smoke_used']}"),
            ("手雷", f"{p['frag_picked']}→{p['frag_used']}"),
            ("閃光", f"{p['flash_picked']}→{p['flash_used']}"),
            ("藍圈", f"{p['bluezone_picked']}→{p['bluezone_used']}"),
            ("燃燒", f"{p['molotov_picked']}→{p['molotov_used']}"),
        ]),
    ]


def format_player_list(p):
    """預設版面：每組一列，項目與數值同列，不需要對齊欄位，所以不會歪。

    ⚔️ 戰鬥｜擊殺 **3** · 擊倒 **3** · 倒地 **1** · 傷害 **366**
    """
    lines = []
    for title, items in player_groups(p):
        body = " · ".join(f"{label} **{value}**" for label, value in items)
        lines.append(f"{title}｜{body}")
    return "\n".join(lines)


def disp_width(text):
    """計算字串顯示寬度（全形/中文字算 2，半形字元算 1）"""
    total = 0
    for ch in str(text):
        if unicodedata.combining(ch):
            continue
        total += 2 if unicodedata.east_asian_width(ch) in ("F", "W") else 1
    return total


def align_cell(text, width, align="center"):
    """依顯示寬度補齊半形空白，支援 left / center / right"""
    s = str(text)
    w = disp_width(s)
    if w >= width:
        return s
    pad = width - w
    if align == "left":
        return s + (" " * pad)
    if align == "right":
        return (" " * pad) + s
    left_pad = pad // 2
    right_pad = pad - left_pad
    return (" " * left_pad) + s + (" " * right_pad)


# 表格版欄寬必須用奇數（5）：
# 原本用 6（偶數），中文標籤寬 4、單位數寬 1，兩者置中後中心點差半格，
# 數值永遠偏左半格，看起來就是歪的。欄寬 5 時標籤與數值中心對齊，
# 6 欄總寬 30，手機 code block 也放得下（原本 6 欄 × 6 = 36 太寬）。
CELL_W = 5
COLUMNS = 6  # 所有分區統一 6 欄，各區欄位起點才會一致


def format_row(cells):
    cells = list(cells) + [""] * (COLUMNS - len(cells))
    parts = [
        align_cell(cell, CELL_W, "left" if i == 0 else "center")
        for i, cell in enumerate(cells)
    ]
    return "".join(parts).rstrip()


def format_player_table(p):
    """表格版（DISPLAY_MODE=table）：保留原本的 code block 表格感，
    但修正欄寬奇偶、統一欄數，投擲物維持拾取/丟擲兩列。
    """
    rows = [
        format_row(["戰鬥", "擊殺", "擊倒", "倒地", "傷害"]),
        format_row(["", p["kills"], p["dbnos"], p["knocked_down"], int(round(p["damage"]))]),
        format_row(["支援", "救援", "復活", "助攻"]),
        format_row(["", p["revives"], p["recall_revive"], p["assists"]]),
        format_row(["狀態", "打包", "打藥", "回血"]),
        format_row(["", p["heal_pack"], p["boost_use"], p["hp_recovered"]]),
        "",
        format_row(["", "煙霧", "手雷", "閃光", "藍圈", "燃燒"]),
        format_row(["拾取", p["smoke_picked"], p["frag_picked"], p["flash_picked"],
                    p["bluezone_picked"], p["molotov_picked"]]),
        format_row(["丟擲", p["smoke_used"], p["frag_used"], p["flash_used"],
                    p["bluezone_used"], p["molotov_used"]]),
    ]
    return "```\n" + "\n".join(rows) + "\n```"


def format_player(p):
    if DISPLAY_MODE == "table":
        return format_player_table(p)
    return format_player_list(p)



def process_and_send_match(match_id):
    url = f"https://api.pubg.com/shards/{SHARD}/matches/{match_id}"
    res = requests.get(url, headers=headers)
    if res.status_code != 200:
        print(f"查詢對戰失敗: {res.status_code}")
        return False

    match_json = res.json()
    attributes = match_json["data"]["attributes"]
    game_mode = attributes.get("gameMode", "")

    if game_mode not in MODE_NAMES:
        print(f"跳過非標準模式: {game_mode}")
        return True

    map_name = MAP_NAMES.get(attributes.get("mapName", ""), attributes.get("mapName", "未知地圖"))
    mode_label = MODE_NAMES.get(game_mode, game_mode)

    tz_tw = timezone(timedelta(hours=8))
    start_dt = datetime.fromisoformat(attributes["createdAt"].replace("Z", "+00:00")).astimezone(tz_tw)
    duration_sec = int(attributes.get("duration", 0))
    end_dt = start_dt + timedelta(seconds=duration_sec)
    start_str = start_dt.strftime("%Y/%m/%d %H:%M")
    end_str = end_dt.strftime("%H:%M")

    game_dur_min = duration_sec // 60
    game_dur_sec = duration_sec % 60
    game_dur_str = f"{game_dur_min}m{game_dur_sec:02d}s"

    included = match_json.get("included", [])
    participants = {}
    rosters = []
    telemetry_url = None

    for item in included:
        if item["type"] == "participant":
            participants[item["id"]] = item["attributes"]["stats"]
        elif item["type"] == "roster":
            rosters.append(item)
        elif item["type"] == "asset":
            telemetry_url = item.get("attributes", {}).get("URL")

    target_roster = None
    tracked_lower = [p.lower() for p in TRACKED_PLAYERS]

    for roster in rosters:
        p_refs = roster["relationships"]["participants"]["data"]
        for ref in p_refs:
            p_stats = participants.get(ref["id"], {})
            if p_stats.get("name", "").lower() in tracked_lower:
                target_roster = roster
                break
        if target_roster:
            break

    if not target_roster:
        return True

    team_names = [
        participants[ref["id"]].get("name", "Unknown")
        for ref in target_roster["relationships"]["participants"]["data"]
    ]
    telemetry_stats, slot_order = get_telemetry_data(telemetry_url, team_names)

    rank = target_roster["attributes"]["stats"]["rank"]
    team_stats = []

    for default_idx, ref in enumerate(target_roster["relationships"]["participants"]["data"], start=1):
        s = participants[ref["id"]]
        p_name = s.get("name", "Unknown")
        kills = s.get("kills", 0)
        assists = s.get("assists", 0)
        dbnos = s.get("DBNOs", 0)
        revives = s.get("revives", 0)
        damage = s.get("damageDealt", 0.0)
        api_heals = s.get("heals", 0)
        api_boosts = s.get("boosts", 0)
        survive_min = int(s.get("timeSurvived", 0) // 60)
        survive_sec = int(s.get("timeSurvived", 0) % 60)

        t_stat = telemetry_stats.get(p_name, {})
        heal_pack = t_stat.get("heal_pack", 0) if t_stat.get("heal_pack", 0) > 0 else api_heals
        boost_use = t_stat.get("boost_use", 0) if t_stat.get("boost_use", 0) > 0 else api_boosts
        hp_recovered = round(t_stat.get("hp_recovered", 0.0))

        team_stats.append({
            "raw_order": slot_order.get(p_name, 999 + default_idx),
            "name": p_name,
            "kills": kills,
            "assists": assists,
            "dbnos": dbnos,
            "knocked_down": t_stat.get("knocked_down", 0),
            "revives": revives,
            "recall_revive": t_stat.get("recall_revive", 0),
            "damage": damage,
            "heal_pack": heal_pack,
            "boost_use": boost_use,
            "hp_recovered": hp_recovered,
            "survive": f"{survive_min:02d}:{survive_sec:02d}",
            "smoke_picked": t_stat.get("smoke_picked", 0),
            "smoke_used": t_stat.get("smoke_used", 0),
            "frag_picked": t_stat.get("frag_picked", 0),
            "frag_used": t_stat.get("frag_used", 0),
            "flash_picked": t_stat.get("flash_picked", 0),
            "flash_used": t_stat.get("flash_used", 0),
            "bluezone_picked": t_stat.get("bluezone_picked", 0),
            "bluezone_used": t_stat.get("bluezone_used", 0),
            "molotov_picked": t_stat.get("molotov_picked", 0),
            "molotov_used": t_stat.get("molotov_used", 0)
        })

    team_stats.sort(key=lambda x: x["raw_order"])

    mvp_name = None
    top_dmg_name = None
    top_smoke_name = None
    top_revive_name = None

    if team_stats:
        best_mvp = max(team_stats, key=lambda x: (x["damage"] * 0.3 + x["kills"] * 15 + x["revives"] * 25 + x["assists"] * 15))
        if best_mvp["damage"] > 0 or best_mvp["kills"] > 0:
            mvp_name = best_mvp["name"]

        best_dmg = max(team_stats, key=lambda x: x["damage"])
        if best_dmg["damage"] > 0:
            top_dmg_name = best_dmg["name"]

        best_smoke = max(team_stats, key=lambda x: x["smoke_used"])
        if best_smoke["smoke_used"] > 0:
            top_smoke_name = best_smoke["name"]

        best_revive = max(team_stats, key=lambda x: x["revives"])
        if best_revive["revives"] > 0:
            top_revive_name = best_revive["name"]

    if rank == 1:
        title = "🍗 大吉大利，今晚吃雞！｜排名 #1"
        color = 16766720
    elif rank <= 5:
        title = f"🔥 差一點吃雞！｜排名 #{rank}"
        color = 15105570
    else:
        title = f"💀 對戰結算｜排名 #{rank}"
        color = 9807270

    fields = []
    for team_slot, p in enumerate(team_stats, start=1):
        slot_prefix = SLOT_BADGES.get(team_slot, f"{team_slot}.")
        crown_str = "👑 " if p["name"] == mvp_name else ""
        badges = []
        if p["name"] == top_dmg_name:
            badges.append("💥")
        if p["name"] == top_smoke_name:
            badges.append("🌫️")
        if p["name"] == top_revive_name:
            badges.append("🩹")
        if p["hp_recovered"] >= 300:
            badges.append("😥")

        badge_str = (" " + " ".join(badges)) if badges else ""
        # 原本用盲文空白（U+2800）把「存活」推到固定位置，
        # 但 field name 是比例字體，空白寬度因裝置而異，且 pad 數用 len()
        # 算，含 emoji/徽章時更不準，所以每位玩家的「存活」位置都不一樣。
        # 改成直接接在名字後面用「·」分隔，位置自然一致。
        header_line = (
            f"{slot_prefix} {crown_str}{escape_md(p['name'])}{badge_str}"
            f"　·　存活 {p['survive']}"
        )

        fields.append({
            "name": header_line[:256],
            "value": format_player(p)[:1024],
            "inline": False
        })

    payload = {
        "username": "不想上班小秘書",
        "avatar_url": "https://raw.githubusercontent.com/P1a0Yu/DC/main/DC_LOGO.png",
        "embeds": [
            {
                "title": title,
                # 原本兩列塞太多資訊，手機上會折行折得很亂；
                # 拆成三列、每列一個主題，折行位置固定。
                "description": (
                    f"🗺️ {map_name}　·　{mode_label}\n"
                    f"🕐 {start_str} – {end_str} (UTC+8)\n"
                    f"⏱️ 遊戲時間 {game_dur_str}"
                ),
                "color": color,
                "fields": fields,
                # 圖例原本接在最後一位玩家的表格後面，長到折行；
                # 移到 footer，字小一號且不干擾數據。
                "footer": {
                    "text": "👑 綜合MVP　💥 傷害最高　🌫️ 煙霧最多　🩹 救援最多　😥 回血破300"
                },
            }
        ]
    }

    webhook_res = requests.post(DISCORD_WEBHOOK_URL, json=payload)
    print(f"Discord Webhook 回應狀態碼: {webhook_res.status_code}")
    return webhook_res.status_code in [200, 204]


def main():
    history = load_history()
    latest_matches = get_latest_matches(TRACKED_PLAYERS)
    updated = False

    for mid in latest_matches:
        if mid not in history:
            print(f"發現新對戰 {mid}，準備發送戰報...")
            if process_and_send_match(mid):
                history.append(mid)
                updated = True
                time.sleep(1)

    if updated:
        save_history(history)
    else:
        print("目前沒有新的對戰紀錄。")


if __name__ == "__main__":
    main()
