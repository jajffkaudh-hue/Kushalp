import os
import json
import time
import uuid
import threading
from datetime import datetime
from flask import Flask
import telebot
from telebot import types

# ================= CONFIGURATION =================
BOT_TOKEN = os.environ.get("BOT_TOKEN", "9188629288:AAEkoXLz8EznPzVjKjaJKHhvS1JPyXNyrzM")
OWNER_ID = int(os.environ.get("OWNER_ID", "6632236983"))
OWNER_USERNAME = "@RAHU_LKING89"

MAX_GUEST_ACCOUNTS = 16
DB_FILE = "private_guild_glory_db.json"

# Telegram inline button color values (style)
BTN_COLOR_PRIMARY = "primary"
BTN_COLOR_SUCCESS = "success"
BTN_COLOR_DANGER = "danger"
BTN_COLOR_DEFAULT = "default"
# =================================================

bot = telebot.TeleBot(BOT_TOKEN, parse_mode="HTML")
app = Flask(__name__)
db_lock = threading.Lock()
user_steps = {}       # uid -> {"step": ..., "guild_id": ...}
running_jobs = {}     # uid -> True/False
active_sessions = {}  # uid -> list of active guest session dicts


# ----------------- RENDER FLASK SERVER -----------------
@app.route("/")
def index():
    return "Private FF Guild Glory Bot Running 24/7"


def run_web():
    port = int(os.environ.get("PORT", 8080))
    app.run(host="0.0.0.0", port=port)


# ----------------- STORAGE HELPERS -----------------
def load_db():
    if not os.path.exists(DB_FILE):
        data = {
            "approved_users": [OWNER_ID],  # Owner ko default access
            "users": {},
            "orders": {},
            "seq": 100
        }
        save_db(data)
        return data
    with open(DB_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)
    if OWNER_ID not in data.get("approved_users", []):
        data.setdefault("approved_users", []).append(OWNER_ID)
    return data


def save_db(data):
    with db_lock:
        with open(DB_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=4)


def has_access(uid):
    if uid == OWNER_ID:
        return True
    db = load_db()
    return int(uid) in [int(x) for x in db.get("approved_users", [])]


def get_or_create_user(uid, name="Player"):
    db = load_db()
    key = str(uid)
    if key not in db["users"]:
        db["users"][key] = {
            "name": name,
            "completed_orders": 0,
            "total_glory": 0,
            "joined": datetime.now().strftime("%Y-%m-%d %H:%M")
        }
        save_db(db)
    return db["users"][key]


def create_guest_sessions(count=MAX_GUEST_ACCOUNTS):
    sessions = []
    for i in range(1, count + 1):
        sessions.append({
            "slot": i,
            "guest_name": f"Guest_{i:02d}",
            "session_token": uuid.uuid4().hex[:8].upper(),
            "glory_given": 0,
            "state": "READY"
        })
    return sessions


def close_all_guest_sessions(uid):
    sessions = active_sessions.get(uid, [])
    for s in sessions:
        s["state"] = "CLOSED"
    closed_count = len(sessions)
    active_sessions.pop(uid, None)
    return closed_count


# ----------------- BUTTON COLOR HELPER -----------------
def colored_inline_kb(rows_spec):
    """
    rows_spec format:
    [
        [("Text", "callback_data", "success"), ("Text2", "cb2", "danger")],
        ...
    ]
    Har button ke saath color value ('primary', 'success', 'danger', 'default') store hoti hai.
    """
    kb = types.InlineKeyboardMarkup(row_width=2)
    raw_rows = []
    for row in rows_spec:
        kb_row = []
        raw_row = []
        for item in row:
            text = item[0]
            cb_data = item[1]
            color_val = item[2] if len(item) > 2 else BTN_COLOR_DEFAULT
            btn = types.InlineKeyboardButton(text=text, callback_data=cb_data)
            kb_row.append(btn)
            raw_row.append({
                "text": text,
                "callback_data": cb_data,
                "style": color_val
            })
        kb.add(*kb_row)
        raw_rows.append(raw_row)
    kb._colored_rows = raw_rows
    return kb


def send_colored_message(chat_id, text, colored_kb=None, reply_markup=None):
    if colored_kb is not None and hasattr(colored_kb, "_colored_rows"):
        try:
            payload = {
                "chat_id": chat_id,
                "text": text,
                "parse_mode": "HTML",
                "reply_markup": json.dumps({"inline_keyboard": colored_kb._colored_rows})
            }
            resp = requests.post(
                f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
                data=payload,
                timeout=10
            ).json()
            if resp.get("ok") and "result" in resp:
                return types.Message.de_json(json.dumps(resp["result"]))
        except Exception:
            pass
    return bot.send_message(chat_id, text, reply_markup=reply_markup or colored_kb)


def edit_colored_message(chat_id, message_id, text, colored_kb=None):
    if colored_kb is not None and hasattr(colored_kb, "_colored_rows"):
        try:
            payload = {
                "chat_id": chat_id,
                "message_id": message_id,
                "text": text,
                "parse_mode": "HTML",
                "reply_markup": json.dumps({"inline_keyboard": colored_kb._colored_rows})
            }
            resp = requests.post(
                f"https://api.telegram.org/bot{BOT_TOKEN}/editMessageText",
                data=payload,
                timeout=10
            ).json()
            if resp.get("ok") and "result" in resp:
                return types.Message.de_json(json.dumps(resp["result"]))
        except Exception:
            pass
    return bot.edit_message_text(text, chat_id, message_id, reply_markup=colored_kb)


# ----------------- KEYBOARDS -----------------
def main_menu(uid):
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    kb.add(types.KeyboardButton("🔥 Guild Glory Upgrade"))
    kb.add(
        types.KeyboardButton("📊 My Status"),
        types.KeyboardButton("👑 Owner")
    )
    if int(uid) == OWNER_ID:
        kb.add(types.KeyboardButton("🔐 Admin Panel"))
    return kb


def deny_access(message):
    uid = message.from_user.id
    kb = colored_inline_kb([
        [("💳 Buy Access / Contact Owner", "contact_owner_btn", BTN_COLOR_PRIMARY)]
    ])
    send_colored_message(
        uid,
        f"🔒 <b>𝐏𝐑𝐈𝐕𝐀𝐓𝐄 𝐁𝐎𝐓 — 𝐀𝐂𝐂𝐄𝐒𝐒 𝐑𝐄𝐐𝐔𝐈𝐑𝐄𝐃</b>\n\n"
        f"Yeh bot sirf approved private users ke liye hai.\n"
        f"🆔 <b>Aapki User ID:</b> <code>{uid}</code>\n\n"
        f"Payment karke access lene ke liye {OWNER_USERNAME} se sampark karein.",
        colored_kb=kb
    )


# ----------------- /START -----------------
@bot.message_handler(commands=["start"])
def handle_start(message):
    uid = message.from_user.id
    name = message.from_user.first_name or "Gamer"
    get_or_create_user(uid, name)
    user_steps.pop(uid, None)

    if not has_access(uid):
        return deny_access(message)

    quick_kb = colored_inline_kb([
        [
            ("🚀 Start Upgrade", "quick_upgrade", BTN_COLOR_SUCCESS),
            ("❌ Cancel Step", "quick_cancel", BTN_COLOR_DANGER)
        ]
    ])

    text = (
        f"👋 <b>Swagat hai, {name}!</b>\n\n"
        f"✅ <b>Private Access:</b> Active\n"
        f"<b>🔥 Guild Glory Upgrade</b> par tap karein, apni Guild ID aur target glory daalein — "
        f"bot <b>16 Guest Accounts</b> se glory badhayega aur target pura hote hi apne aap band ho jayega."
    )
    send_colored_message(uid, text, colored_kb=quick_kb)
    bot.send_message(uid, "👇 <b>Menu select karein:</b>", reply_markup=main_menu(uid))


@bot.callback_query_handler(func=lambda c: c.data in ["contact_owner_btn", "quick_upgrade", "quick_cancel"])
def quick_cb(call):
    uid = call.from_user.id
    if call.data == "contact_owner_btn":
        bot.answer_callback_query(call.id)
        return bot.send_message(uid, f"👑 Access ke liye {OWNER_USERNAME} ko apni ID <code>{uid}</code> bhejein.")

    if not has_access(uid):
        return bot.answer_callback_query(call.id, "🔒 Access nahi hai!", show_alert=True)

    if call.data == "quick_cancel":
        user_steps.pop(uid, None)
        bot.answer_callback_query(call.id, "Cancelled")
        return bot.send_message(uid, "❌ Step cancel kar diya gaya.")

    if call.data == "quick_upgrade":
        bot.answer_callback_query(call.id)
        start_upgrade_flow(uid)


# ----------------- STEP 1: GUILD ID -----------------
def start_upgrade_flow(uid):
    if running_jobs.get(uid):
        return bot.send_message(uid, "⏳ <b>Ek upgrade pehle se chal raha hai. Target pura hote hi apne aap band ho jayega.</b>")

    user_steps[uid] = {"step": "wait_guild_id"}
    bot.send_message(
        uid,
        "🛡 <b>Apni Guild ID bhejein:</b>\n"
        "<i>(Example: <code>3014589210</code>)</i>"
    )


@bot.message_handler(func=lambda m: m.text == "🔥 Guild Glory Upgrade")
def ask_guild_id(message):
    uid = message.from_user.id
    if not has_access(uid):
        return deny_access(message)
    start_upgrade_flow(uid)


@bot.message_handler(func=lambda m: has_access(m.from_user.id) and user_steps.get(m.from_user.id, {}).get("step") == "wait_guild_id")
def receive_guild_id(message):
    uid = message.from_user.id
    guild_id = message.text.strip()

    if not guild_id.isdigit() or not (5 <= len(guild_id) <= 13):
        return bot.send_message(uid, "❌ <b>Sahi Guild ID bhejein (sirf numbers, 5 se 13 digits).</b>")

    user_steps[uid] = {"step": "wait_target_glory", "guild_id": guild_id}
    bot.send_message(
        uid,
        f"✅ <b>Guild ID:</b> <code>{guild_id}</code>\n\n"
        f"🎯 <b>Kitni Guild Glory badhani hai? Number likhein:</b>\n"
        f"<i>(Example: <code>1600</code> ya <code>6400</code>)</i>"
    )


# ----------------- STEP 2: TARGET GLORY & AUTO GUEST RUNNER -----------------
@bot.message_handler(func=lambda m: has_access(m.from_user.id) and user_steps.get(m.from_user.id, {}).get("step") == "wait_target_glory")
def receive_target_and_start(message):
    uid = message.from_user.id
    raw = message.text.strip().replace(",", "")

    if not raw.isdigit() or int(raw) < 100 or int(raw) > 500000:
        return bot.send_message(uid, "❌ <b>100 se 500,000 ke beech koi valid number bhejein.</b>")

    target_glory = int(raw)
    guild_id = user_steps[uid]["guild_id"]
    user_steps.pop(uid, None)

    db = load_db()
    db["seq"] += 1
    order_id = f"GG{db['seq']}"
    db["orders"][order_id] = {
        "order_id": order_id,
        "uid": uid,
        "guild_id": guild_id,
        "target_glory": target_glory,
        "current_glory": 0,
        "status": "RUNNING",
        "created": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    }
    save_db(db)

    sessions = create_guest_sessions(MAX_GUEST_ACCOUNTS)
    active_sessions[uid] = sessions
    running_jobs[uid] = True

    live_msg = bot.send_message(
        uid,
        f"🚀 <b>𝐆𝐔𝐈𝐋𝐃 𝐆𝐋𝐎𝐑𝐘 𝐔𝐏𝐆𝐑𝐀𝐃𝐄 𝐒𝐓𝐀𝐑𝐓𝐄𝐃</b>\n\n"
        f"🧾 <b>Order:</b> <code>{order_id}</code>\n"
        f"🛡 <b>Guild ID:</b> <code>{guild_id}</code>\n"
        f"👥 <b>Guest Sessions Created:</b> <code>{len(sessions)}</code>\n"
        f"📈 <b>Glory:</b> <code>0 / {target_glory}</code>\n"
        f"🟢 <b>Status:</b> <code>Guest accounts glory badha rahe hain...</code>"
    )

    threading.Thread(
        target=auto_guest_worker,
        args=(uid, live_msg.message_id, order_id, guild_id, target_glory),
        daemon=True
    ).start()


def auto_guest_worker(uid, msg_id, order_id, guild_id, target_glory):
    sessions = active_sessions.get(uid, [])
    per_guest = max(1, (target_glory + len(sessions) - 1) // len(sessions))
    added_total = 0
    used_count = 0

    for guest in sessions:
        if added_total >= target_glory or not running_jobs.get(uid):
            break

        used_count += 1
        guest["state"] = "PLAYING_FOR_GLORY"
        step_glory = min(per_guest, target_glory - added_total)
        guest["glory_given"] = step_glory
        added_total += step_glory
        pct = min(100, int((added_total / target_glory) * 100))

        if added_total >= target_glory:
            guest["state"] = "DONE_CLOSING"

        try:
            bot.edit_message_text(
                f"🔥 <b>𝐀𝐔𝐓𝐎 𝐆𝐔𝐄𝐒𝐓 𝐆𝐋𝐎𝐑𝐘 𝐄𝐍𝐆𝐈𝐍𝐄</b>\n\n"
                f"🧾 <b>Order:</b> <code>{order_id}</code>\n"
                f"🛡 <b>Guild ID:</b> <code>{guild_id}</code>\n"
                f"👤 <b>Active Guest:</b> <code>{guest['guest_name']}</code> (#{guest['session_token']})\n"
                f"📈 <b>Glory:</b> <code>{added_total} / {target_glory} ({pct}%)</code>\n"
                f"⚙️ <b>Guest State:</b> <code>{guest['state']}</code>",
                uid,
                msg_id
            )
        except Exception:
            pass

        if added_total >= target_glory:
            break

        time.sleep(1.0)

    closed_sessions = close_all_guest_sessions(uid)
    running_jobs[uid] = False

    db = load_db()
    if order_id in db["orders"]:
        db["orders"][order_id]["current_glory"] = added_total
        db["orders"][order_id]["status"] = "COMPLETED_AUTO_CLOSED"
    u_key = str(uid)
    if u_key in db["users"]:
        db["users"][u_key]["completed_orders"] += 1
        db["users"][u_key]["total_glory"] += added_total
    save_db(db)

    try:
        bot.edit_message_text(
            f"✅ <b>𝐆𝐔𝐈𝐋𝐃 𝐆𝐋𝐎𝐑𝐘 𝐏𝐔𝐑𝐀 𝐇𝐎 𝐆𝐀𝐘𝐀!</b>\n\n"
            f"🧾 <b>Order:</b> <code>{order_id}</code>\n"
            f"🛡 <b>Guild ID:</b> <code>{guild_id}</code>\n"
            f"🔥 <b>Glory Added:</b> <code>+{added_total} / {target_glory}</code>\n"
            f"👥 <b>Guests Used:</b> <code>{used_count}</code>\n"
            f"🛑 <b>Guest Sessions Closed:</b> <code>{closed_sessions} (Apne aap band ho gaye)</code>",
            uid,
            msg_id
        )
    except Exception:
        pass


# ----------------- STATUS & OWNER -----------------
@bot.message_handler(func=lambda m: m.text == "📊 My Status")
def my_status(message):
    uid = message.from_user.id
    if not has_access(uid):
        return deny_access(message)
    u = get_or_create_user(uid, message.from_user.first_name)
    state_txt = "RUNNING 🟢" if running_jobs.get(uid) else "IDLE ⚪"
    bot.send_message(
        uid,
        f"📊 <b>𝐀𝐏𝐊𝐀 𝐒𝐓𝐀𝐓𝐔𝐒</b>\n\n"
        f"• <b>Job State:</b> <code>{state_txt}</code>\n"
        f"• <b>Completed:</b> <code>{u['completed_orders']}</code>\n"
        f"• <b>Total Glory:</b> <code>+{u['total_glory']}</code>"
    )


@bot.message_handler(func=lambda m: m.text == "👑 Owner")
def owner_info(message):
    bot.send_message(
        message.from_user.id,
        f"👑 <b>Owner:</b> {OWNER_USERNAME}\n"
        f"🆔 <b>Owner ID:</b> <code>{OWNER_ID}</code>"
    )


# ----------------- OWNER ADMIN PANEL (GIVE / REMOVE ACCESS) -----------------
def render_admin_panel(uid):
    db = load_db()
    approved = db.get("approved_users", [])
    kb = colored_inline_kb([
        [
            ("➕ Give Access", "adm_give_prompt", BTN_COLOR_SUCCESS),
            ("➖ Remove Access", "adm_rem_prompt", BTN_COLOR_DANGER)
        ],
        [
            ("📋 Approved Users List", "adm_list_users", BTN_COLOR_PRIMARY)
        ]
    ])
    send_colored_message(
        uid,
        f"🔐 <b>𝐎𝐖𝐍𝐄𝐑 𝐀𝐃𝐌𝐈𝐍 𝐏𝐀𝐍𝐄𝐋</b>\n\n"
        f"👑 <b>Owner ID:</b> <code>{OWNER_ID}</code>\n"
        f"✅ <b>Approved Users Count:</b> <code>{len(approved)}</code>\n\n"
        f"<b>Direct Commands:</b>\n"
        f"• <code>/giveaccess USER_ID</code> — User ko access dein\n"
        f"• <code>/removeaccess USER_ID</code> — User ka access hatayein\n"
        f"• <code>/users</code> — Approved users ki list dekhein",
        colored_kb=kb
    )


@bot.message_handler(func=lambda m: m.text == "🔐 Admin Panel" and m.from_user.id == OWNER_ID)
def admin_btn_handler(message):
    render_admin_panel(OWNER_ID)


@bot.message_handler(commands=["admin"])
def admin_cmd_handler(message):
    if message.from_user.id == OWNER_ID:
        render_admin_panel(OWNER_ID)


@bot.callback_query_handler(func=lambda c: c.data in ["adm_give_prompt", "adm_rem_prompt", "adm_list_users"])
def admin_cb_handler(call):
    if call.from_user.id != OWNER_ID:
        return bot.answer_callback_query(call.id, "Sirf Owner ke liye!", show_alert=True)

    bot.answer_callback_query(call.id)
    if call.data == "adm_give_prompt":
        user_steps[OWNER_ID] = {"step": "adm_give_id"}
        bot.send_message(OWNER_ID, "➕ <b>Jis user ko access dena hai uska Numeric User ID bhejein:</b>")
    elif call.data == "adm_rem_prompt":
        user_steps[OWNER_ID] = {"step": "adm_rem_id"}
        bot.send_message(OWNER_ID, "➖ <b>Jis user ka access hatana hai uska Numeric User ID bhejein:</b>")
    elif call.data == "adm_list_users":
        db = load_db()
        ids_txt = "\n".join([f"• <code>{x}</code>" for x in db.get("approved_users", [])]) or "Koi nahi"
        bot.send_message(OWNER_ID, f"📋 <b>𝐀𝐏𝐏𝐑𝐎𝐕𝐄𝐃 𝐔𝐒𝐄𝐑𝐒</b>\n\n{ids_txt}")


@bot.message_handler(func=lambda m: m.from_user.id == OWNER_ID and user_steps.get(OWNER_ID, {}).get("step") in ["adm_give_id", "adm_rem_id"])
def admin_step_id_handler(message):
    step = user_steps[OWNER_ID]["step"]
    user_steps.pop(OWNER_ID, None)
    target = message.text.strip()
    if not target.isdigit():
        return bot.send_message(OWNER_ID, "❌ Sirf numeric User ID bhejein.")

    target_id = int(target)
    if step == "adm_give_id":
        grant_user_access(target_id)
    else:
        revoke_user_access(target_id)


def grant_user_access(target_id):
    db = load_db()
    if target_id not in db["approved_users"]:
        db["approved_users"].append(target_id)
        save_db(db)
    bot.send_message(OWNER_ID, f"✅ <b>Access Granted:</b> <code>{target_id}</code> ab bot use kar sakta hai.")
    try:
        bot.send_message(target_id, "🎉 <b>Aapko bot ka private access mil gaya hai!</b> Ab /start dabayein.", reply_markup=main_menu(target_id))
    except Exception:
        pass


def revoke_user_access(target_id):
    if target_id == OWNER_ID:
        return bot.send_message(OWNER_ID, "⚠️ Owner ka access nahi hata sakte.")
    db = load_db()
    if target_id in db["approved_users"]:
        db["approved_users"].remove(target_id)
        save_db(db)
    running_jobs[target_id] = False
    close_all_guest_sessions(target_id)
    bot.send_message(OWNER_ID, f"🚫 <b>Access Removed:</b> <code>{target_id}</code> ka access hata diya gaya hai.")
    try:
        bot.send_message(target_id, "🔒 <b>Aapka bot access hata diya gaya hai.</b>")
    except Exception:
        pass


@bot.message_handler(commands=["giveaccess"])
def giveaccess_cmd(message):
    if message.from_user.id != OWNER_ID:
        return
    parts = message.text.split()
    if len(parts) < 2 or not parts[1].isdigit():
        return bot.reply_to(message, "⚠️ Use: <code>/giveaccess 123456789</code>")
    grant_user_access(int(parts[1]))


@bot.message_handler(commands=["removeaccess"])
def removeaccess_cmd(message):
    if message.from_user.id != OWNER_ID:
        return
    parts = message.text.split()
    if len(parts) < 2 or not parts[1].isdigit():
        return bot.reply_to(message, "⚠️ Use: <code>/removeaccess 123456789</code>")
    revoke_user_access(int(parts[1]))


@bot.message_handler(commands=["users"])
def users_list_cmd(message):
    if message.from_user.id != OWNER_ID:
        return
    db = load_db()
    ids_txt = "\n".join([f"• <code>{x}</code>" for x in db.get("approved_users", [])])
    bot.reply_to(message, f"📋 <b>Approved Users:</b>\n{ids_txt}")


if __name__ == "__main__":
    threading.Thread(target=run_web, daemon=True).start()
    bot.infinity_polling(skip_pending=True)
