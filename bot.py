import telebot
from telebot.types import (InlineKeyboardMarkup, InlineKeyboardButton,
                           ReplyKeyboardMarkup, KeyboardButton, ReplyKeyboardRemove)
import requests as original_requests
import urllib3
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

class SafeRequestsShadow:
    def get(self, url, **kwargs):
        try:
            return original_requests.get(url, **kwargs)
        except (original_requests.exceptions.SSLError, Exception) as e:
            if "SSL" in str(e) or "certificate" in str(e).lower():
                kwargs["verify"] = False
                return original_requests.get(url, **kwargs)
            raise e
            
    def post(self, url, **kwargs):
        try:
            return original_requests.post(url, **kwargs)
        except (original_requests.exceptions.SSLError, Exception) as e:
            if "SSL" in str(e) or "certificate" in str(e).lower():
                kwargs["verify"] = False
                return original_requests.post(url, **kwargs)
            raise e

requests = SafeRequestsShadow()
import json
import os
import time
import threading
import asyncio
from telethon import TelegramClient
from telethon.sessions import StringSession
from telethon.errors import SessionPasswordNeededError

# ══════════════════════════════════════════════
#  CONFIGURATION
# ══════════════════════════════════════════════
TOKEN      = "8675682362:AAF9JqUqPexneLHV8UFrVG25K-7-YZI2RKw"
DB_FILE    = "users_db.json"
ADD_PROFIT = 0.00          # extra markup on API price shown to user
API_ID     = 27699293
API_HASH   = "2f0aa06fe4f782c5ebd5454c19774c79"

bot = telebot.TeleBot(TOKEN, parse_mode=None)

# ══════════════════════════════════════════════
#  FLAGS
# ══════════════════════════════════════════════
FLAGS = {
    'russia':'🇷🇺','england':'🇬🇧','usa':'🇺🇸','vietnam':'🇻🇳',
    'ivorycoast':'🇨🇮','macau':'🇲🇴','myanmar':'🇲🇲','kazakhstan':'🇰🇿',
    'ukraine':'🇺🇦','indonesia':'🇮🇩','india':'🇮🇳','philippines':'🇵🇭',
    'bangladesh':'🇧🇩','moldova':'🇲🇩','romania':'🇷🇴','brazil':'🇧🇷',
    'china':'🇨🇳','pakistan':'🇵🇰','nigeria':'🇳🇬','kenya':'🇰🇪',
    'ghana':'🇬🇭','cambodia':'🇰🇭','laos':'🇱🇦','georgia':'🇬🇪',
    'armenia':'🇦🇲','thailand':'🇹🇭','malaysia':'🇲🇾','ethiopia':'🇪🇹',
    'uzbekistan':'🇺🇿','kyrgyzstan':'🇰🇬','tajikistan':'🇹🇯',
    'azerbaijan':'🇦🇿','morocco':'🇲🇦','egypt':'🇪🇬','colombia':'🇨🇴',
    'algeria':'🇩🇿','hongkong':'🇭🇰','taiwan':'🇹🇼','iraq':'🇮🇶',
    'srilanka':'🇱🇰','nepal':'🇳🇵','sweden':'🇸🇪',
}

def flag(name: str) -> str:
    return FLAGS.get(str(name).lower().replace(' ', ''), '🌐')

# ══════════════════════════════════════════════
#  DATABASE
# ══════════════════════════════════════════════
users_db: dict = {}
if os.path.exists(DB_FILE):
    with open(DB_FILE, "r", encoding="utf-8") as _f:
        users_db = json.load(_f)

_db_lock = threading.Lock()

def save_db():
    with _db_lock:
        with open(DB_FILE, "w", encoding="utf-8") as _f:
            json.dump(users_db, _f, indent=2, ensure_ascii=False)

def ensure_user(chat_id) -> dict:
    cid = str(chat_id)
    if cid not in users_db:
        users_db[cid] = {"api_key": None, "fav_services": [],
                         "fav_countries": [], "history": []}
        save_db()
    u = users_db[cid]
    for k in ("fav_services", "fav_countries", "history"):
        if k not in u:
            u[k] = []
    if "checker_on" not in u:
        u["checker_on"] = False
    if "checker_bot" not in u:
        u["checker_bot"] = "@DustOtpBot"
    if "checker_session" not in u:
        u["checker_session"] = None
    return u

def save_history(chat_id, entry: dict):
    u = ensure_user(chat_id)
    u["history"].append(entry)
    if len(u["history"]) > 200:
        u["history"] = u["history"][-200:]
    save_db()

# ══════════════════════════════════════════════
#  SESSION
# ══════════════════════════════════════════════
sessions: dict     = {}
canceled_orders    = set()
_session_lock      = threading.Lock()

def get_session(chat_id) -> dict:
    with _session_lock:
        if chat_id not in sessions:
            sessions[chat_id] = {
                "provider": None,
                "service": None, "service_name": None,
                "country": None,  "country_name": None,
                "operator": "any", "max_price": "auto",
                "selected_price": "auto",
                "quantity": 1,    "stop": False,
                "services_cache": {}, "srv_page": 0, "srv_search": "",
                "countries_cache":{}, "ct_page":  0, "ct_search":  "",
                "price_tiers": [],
            }
        return sessions[chat_id]

# ══════════════════════════════════════════════
#  SAFE SEND / EDIT HELPERS  (handle flood limits)
# ══════════════════════════════════════════════
def safe_send(chat_id, text, **kwargs):
    for attempt in range(3):
        try:
            return bot.send_message(chat_id, text, **kwargs)
        except telebot.apihelper.ApiTelegramException as e:
            if "Too Many Requests" in str(e):
                delay = 3
                try:
                    if "retry after" in str(e):
                        delay = float(str(e).split("retry after ")[-1]) + 0.5
                except:
                    pass
                time.sleep(delay)
            elif "message is not modified" in str(e):
                return None
            else:
                print(f"[safe_send] Attempt {attempt+1} failed API error: {e}")
                time.sleep(2)
        except Exception as e:
            print(f"[safe_send] Attempt {attempt+1} failed: {e}")
            time.sleep(2)
    return None

def safe_edit(chat_id, msg_id, text, **kwargs):
    for attempt in range(3):
        try:
            return bot.edit_message_text(text, chat_id, msg_id, **kwargs)
        except telebot.apihelper.ApiTelegramException as e:
            if "Too Many Requests" in str(e):
                delay = 3
                try:
                    if "retry after" in str(e):
                        delay = float(str(e).split("retry after ")[-1]) + 0.5
                except:
                    pass
                time.sleep(delay)
            elif "message is not modified" in str(e):
                return None
            else:
                print(f"[safe_edit] Attempt {attempt+1} failed API error: {e}")
                time.sleep(2)
        except Exception as e:
            print(f"[safe_edit] Attempt {attempt+1} failed: {e}")
            time.sleep(2)
    return None

# ══════════════════════════════════════════════
#  KEYBOARD MARKUP  (persistent bottom menu)
# ══════════════════════════════════════════════
def main_keyboard():
    kb = ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    kb.add(
        KeyboardButton("💰 Balance"),
        KeyboardButton("📲 Buy Number"),
    )
    kb.add(
        KeyboardButton("📋 My Orders"),
        KeyboardButton("📜 History"),
    )
    kb.add(
        KeyboardButton("⚙️ Checker Settings"),
        KeyboardButton("🔑 Change API Key"),
    )
    kb.add(
        KeyboardButton("❌ Logout"),
    )
    return kb

def main_inline():
    m = InlineKeyboardMarkup(row_width=2)
    m.add(
        InlineKeyboardButton(" Buy Number", callback_data="menu_buy"),
    )
    return m

# ══════════════════════════════════════════════
#  API HELPERS
# ══════════════════════════════════════════════
def fetch_balance(api_key):
    try:
        r = requests.get("https://api.smsotps.com/api/balance",
                         headers={"Accept":"application/json","X-API-KEY":api_key},
                         timeout=10)
        if r.status_code == 200:
            return r.json().get("balance", "N/A"), None
        return None, f"HTTP Status {r.status_code}"
    except Exception as e:
        print(f"[fetch_balance] {e}")
        return None, str(e)

def fetch_services(short):
    try:
        r = requests.get(f"https://smsotps.com/provider_{short}_services.json", timeout=10)
        if r.status_code == 200:
            return r.json(), None
        return {}, f"HTTP Status {r.status_code}"
    except Exception as e:
        print(f"[fetch_services] {e}")
        return {}, str(e)

def fetch_countries(short):
    try:
        r = requests.get(f"https://smsotps.com/provider_{short}_countries.json", timeout=10)
        if r.status_code == 200:
            return r.json(), None
        return {}, f"HTTP Status {r.status_code}"
    except Exception as e:
        print(f"[fetch_countries] {e}")
        return {}, str(e)

# ══════════════════════════════════════════════
#  /start + MAIN MENU
# ══════════════════════════════════════════════
@bot.message_handler(commands=["start"])
def cmd_start(msg):
    chat_id = msg.chat.id
    user = ensure_user(chat_id)
    if not user.get("api_key"):
        m = safe_send(chat_id,
            "👋 *Welcome to SMS OTPS Bot!* 🚀\n\nPlease enter your *smsotps.com API Key:*",
            parse_mode="Markdown")
        bot.register_next_step_handler(m, process_api_key)
    else:
        show_main_menu(chat_id)

def show_main_menu(chat_id, message_id=None):
    text = "🏠 *Main Menu*\n\nUse the buttons below to navigate:"
    # Always send a fresh message with the keyboard — never inline buttons here
    safe_send(chat_id, text, reply_markup=main_keyboard(), parse_mode="Markdown")

def check_menu_click(message):
    buttons = ["💰 Balance", "📲 Buy Number", "📋 My Orders", "📜 History", "⚙️ Checker Settings", "🔑 Change API Key", "❌ Logout"]
    if message.text in buttons:
        keyboard_handler(message)
        return True
    return False

def process_api_key(message):
    chat_id = message.chat.id
    if check_menu_click(message):
        return
    api_key  = message.text.strip()
    safe_send(chat_id, "⏳ Verifying API Key...")
    try:
        r = requests.get("https://api.smsotps.com/api/balance",
                         headers={"Accept":"application/json","X-API-KEY":api_key},
                         timeout=10)
        if r.status_code == 200 and "balance" in r.json():
            ensure_user(chat_id)["api_key"] = api_key
            save_db()
            safe_send(chat_id,
                f"✅ *API Key linked!*\n💰 Balance: `${r.json()['balance']}`",
                parse_mode="Markdown")
            show_main_menu(chat_id)
        else:
            m = safe_send(chat_id, "❌ Invalid API Key. Please try again:")
            bot.register_next_step_handler(m, process_api_key)
    except Exception as e:
        m = safe_send(chat_id, f"❌ Network error:\n`{e}`\n\nTry again:", parse_mode="Markdown")
        bot.register_next_step_handler(m, process_api_key)

# ── Keyboard text handlers ─────────────────────
@bot.message_handler(func=lambda m: m.text in [
    "💰 Balance","📲 Buy Number","📋 My Orders",
    "📜 History","⚙️ Checker Settings","🔑 Change API Key","❌ Logout"])
def keyboard_handler(msg):
    t = msg.text
    if   t == "💰 Balance":      _show_balance_msg(msg.chat.id)
    elif t == "📲 Buy Number":   _start_buy_flow(msg.chat.id)
    elif t == "📋 My Orders":    _show_orders_msg(msg.chat.id)
    elif t == "📜 History":      _show_history_msg(msg.chat.id)
    elif t == "⚙️ Checker Settings": _show_checker_settings(msg.chat.id)
    elif t == "🔑 Change API Key":
        m = safe_send(msg.chat.id, "🔑 Enter your new API Key:")
        bot.register_next_step_handler(m, process_api_key)
    elif t == "❌ Logout":       _do_logout(msg.chat.id)

@bot.message_handler(commands=["stop"])
def cmd_stop(msg):
    get_session(msg.chat.id)["stop"] = True
    safe_send(msg.chat.id, "🛑 Stopping sniper...")

# ── Inline callbacks: menu ─────────────────────
@bot.callback_query_handler(func=lambda c: c.data == "menu_balance")
def cb_balance(call):
    bot.answer_callback_query(call.id)
    _show_balance_inline(call.message.chat.id, call.message.message_id)

@bot.callback_query_handler(func=lambda c: c.data == "menu_buy")
def cb_buy(call):
    bot.answer_callback_query(call.id)
    _pick_provider(call.message.chat.id, call.message.message_id)

@bot.callback_query_handler(func=lambda c: c.data == "menu_orders")
def cb_orders(call):
    bot.answer_callback_query(call.id, "Fetching…")
    _show_orders_inline(call.message.chat.id, call.message.message_id)

@bot.callback_query_handler(func=lambda c: c.data == "menu_history")
def cb_history(call):
    bot.answer_callback_query(call.id)
    _show_history_inline(call.message.chat.id, call.message.message_id)

@bot.callback_query_handler(func=lambda c: c.data == "change_api")
def cb_change_api(call):
    bot.answer_callback_query(call.id)
    m = safe_send(call.message.chat.id, "🔑 Enter your new API Key:")
    bot.register_next_step_handler(m, process_api_key)

@bot.callback_query_handler(func=lambda c: c.data == "menu_logout")
def cb_logout(call):
    bot.answer_callback_query(call.id)
    mk = InlineKeyboardMarkup(row_width=2)
    mk.add(
        InlineKeyboardButton("✅ Yes, Logout",  callback_data="confirm_logout"),
        InlineKeyboardButton("🔙 Cancel", callback_data="back_main"),
    )
    safe_edit(call.message.chat.id, call.message.message_id,
              "⚠️ *Are you sure you want to logout?*",
              reply_markup=mk, parse_mode="Markdown")

@bot.callback_query_handler(func=lambda c: c.data == "confirm_logout")
def cb_confirm_logout(call):
    cid = str(call.message.chat.id)
    if cid in users_db:
        users_db[cid]["api_key"] = None
        save_db()
    safe_edit(call.message.chat.id, call.message.message_id,
              "✅ Logged out successfully.")
    m = safe_send(call.message.chat.id, "Please enter your API Key to login again:")
    bot.register_next_step_handler(m, process_api_key)

@bot.callback_query_handler(func=lambda c: c.data == "back_main")
def cb_back_main(call):
    bot.answer_callback_query(call.id)
    # Delete the old inline message and send fresh main menu
    try:
        bot.delete_message(call.message.chat.id, call.message.message_id)
    except: pass
    show_main_menu(call.message.chat.id)

# ── Balance helpers ────────────────────────────
def _show_balance_msg(chat_id):
    user = ensure_user(chat_id)
    bal, err = fetch_balance(user.get("api_key",""))
    mk = InlineKeyboardMarkup()
    mk.add(InlineKeyboardButton("🔙 Back", callback_data="back_main"))
    if bal is not None:
        text = f"💰 *Your Balance*\n\n`$ {bal}`"
    else:
        text = f"💰 *Your Balance*\n\n❌ *Error:* `{err}`"
    safe_send(chat_id, text, reply_markup=mk, parse_mode="Markdown")

def _show_balance_inline(chat_id, msg_id):
    user = ensure_user(chat_id)
    bal, err = fetch_balance(user.get("api_key",""))
    mk = InlineKeyboardMarkup()
    mk.add(InlineKeyboardButton("🔙 Back", callback_data="back_main"))
    if bal is not None:
        text = f"💰 *Your Balance*\n\n`$ {bal}`"
    else:
        text = f"💰 *Your Balance*\n\n❌ *Error:* `{err}`"
    safe_edit(chat_id, msg_id, text, reply_markup=mk, parse_mode="Markdown")

# ── Orders helpers ─────────────────────────────
def _orders_text(chat_id):
    user = ensure_user(chat_id)
    api_key = user.get("api_key","")
    try:
        r = requests.get("https://api.smsotps.com/api/orders",
                         headers={"Accept":"application/json","X-API-KEY":api_key},
                         timeout=10)
        if r.status_code == 200:
            orders = r.json()
            if isinstance(orders, list) and orders:
                lines = []
                for o in orders[:15]:
                    num    = o.get("number", o.get("phone","N/A"))
                    srv    = o.get("service","")
                    status = o.get("status","")
                    otp    = o.get("sms_code", o.get("code",""))
                    icon   = "✅" if otp else ("❌" if "cancel" in status.lower() else "⏳")
                    line   = f"{icon} `{num}` _{srv}_"
                    if otp: line += f"\n     🔑 OTP: `{otp}`"
                    lines.append(line)
                return "📋 *Active Orders:*\n\n" + "\n".join(lines)
            return "📋 *My Orders*\n\nNo active orders."
        return "❌ Failed to fetch orders."
    except Exception as e:
        return f"❌ Error: `{e}`"

def _show_orders_msg(chat_id):
    mk = InlineKeyboardMarkup()
    mk.add(InlineKeyboardButton("🔙 Back", callback_data="back_main"))
    safe_send(chat_id, _orders_text(chat_id), reply_markup=mk, parse_mode="Markdown")

def _show_orders_inline(chat_id, msg_id):
    mk = InlineKeyboardMarkup()
    mk.add(InlineKeyboardButton("🔙 Back", callback_data="back_main"))
    safe_edit(chat_id, msg_id, _orders_text(chat_id), reply_markup=mk, parse_mode="Markdown")

# ── History helpers ────────────────────────────
def _history_text(chat_id):
    hist = ensure_user(chat_id).get("history",[])
    if not hist:
        return "📜 *History*\n\nNo history yet."
    lines = []
    for h in hist[-20:][::-1]:
        icon = "✅" if h.get("otp") else "❌"
        num  = h.get("number","N/A")
        srv  = h.get("service","")
        otp  = h.get("otp","")
        line = f"{icon} `{num}` _{srv}_"
        if otp: line += f"\n     🔑 OTP: `{otp}`"
        lines.append(line)
    return "📜 *Recent History:*\n\n" + "\n".join(lines)

def _show_history_msg(chat_id):
    mk = InlineKeyboardMarkup()
    mk.add(InlineKeyboardButton("🔙 Back", callback_data="back_main"))
    safe_send(chat_id, _history_text(chat_id), reply_markup=mk, parse_mode="Markdown")

def _show_history_inline(chat_id, msg_id):
    mk = InlineKeyboardMarkup()
    mk.add(InlineKeyboardButton("🔙 Back", callback_data="back_main"))
    safe_edit(chat_id, msg_id, _history_text(chat_id), reply_markup=mk, parse_mode="Markdown")

# ── Logout helper ──────────────────────────────
def _do_logout(chat_id):
    cid = str(chat_id)
    if cid in users_db:
        users_db[cid]["api_key"] = None
        save_db()
    safe_send(chat_id, "✅ Logged out.")
    m = safe_send(chat_id, "Please enter your API Key to login again:")
    bot.register_next_step_handler(m, process_api_key)

# ══════════════════════════════════════════════
#  BUY FLOW – Provider → Service → Country →
#             Order Details → Confirm → Sniper
# ══════════════════════════════════════════════
def _start_buy_flow(chat_id):
    _pick_provider(chat_id, None)

def _pick_provider(chat_id, msg_id):
    text = "📲 *Select a Provider:*"
    mk = InlineKeyboardMarkup(row_width=2)
    mk.add(
        InlineKeyboardButton("Provider A", callback_data="prov_a"),
        InlineKeyboardButton("Provider B", callback_data="prov_b"),
    )
    mk.add(
        InlineKeyboardButton("Provider C", callback_data="prov_c"),
        InlineKeyboardButton("Provider D", callback_data="prov_d"),
    )
    mk.add(InlineKeyboardButton("🔙 Back", callback_data="back_main"))
    if msg_id:
        safe_edit(chat_id, msg_id, text, reply_markup=mk, parse_mode="Markdown")
    else:
        safe_send(chat_id, text, reply_markup=mk, parse_mode="Markdown")

@bot.callback_query_handler(func=lambda c: c.data.startswith("prov_"))
def cb_provider(call):
    chat_id  = call.message.chat.id
    short    = call.data.split("_")[1]
    sess     = get_session(chat_id)
    sess["provider"] = short
    srvs, err = fetch_services(short)
    if not srvs:
        mk = InlineKeyboardMarkup()
        mk.add(InlineKeyboardButton("🔙 Back", callback_data="menu_buy"))
        err_msg = f"❌ *No services available.*\n\n⚠️ *Reason:* `{err}`" if err else "❌ *No services available.*"
        safe_edit(chat_id, call.message.message_id, err_msg, reply_markup=mk, parse_mode="Markdown")
        return
    sess["services_cache"] = srvs
    sess["srv_page"]  = 0
    sess["srv_search"]= ""
    _show_services(chat_id, call.message.message_id)

def _show_services(chat_id, msg_id):
    sess = get_session(chat_id)
    user = ensure_user(chat_id)
    all_s  = sess["services_cache"]
    q      = sess["srv_search"].lower()
    filt   = {k:v for k,v in all_s.items() if q in v.lower() or q in k.lower()}
    favs   = set(user.get("fav_services",[]))
    items  = sorted(filt.items(), key=lambda x:(x[0] not in favs, x[1].lower()))
    pg, pp = sess["srv_page"], 30
    total  = len(items); tp = max(1,(total+pp-1)//pp)
    chunk  = items[pg*pp:(pg+1)*pp]
    mk = InlineKeyboardMarkup(row_width=2)
    btns = []
    for code,name in chunk:
        lbl = ("⭐ " if code in favs else "") + name.capitalize()[:20]
        btns.append(InlineKeyboardButton(lbl, callback_data=f"selsrv_{code}"))
    for i in range(0,len(btns),2):
        mk.add(*btns[i:i+2])
    nav=[]
    if pg>0:    nav.append(InlineKeyboardButton("⬅️ Prev", callback_data="srvprev"))
    if pg<tp-1: nav.append(InlineKeyboardButton("Next ➡️", callback_data="srvnext"))
    if nav: mk.add(*nav)
    mk.add(InlineKeyboardButton("🔍 Search", callback_data="srv_search"))
    if q: mk.add(InlineKeyboardButton("🔄 Clear", callback_data="srv_clr"))
    mk.add(InlineKeyboardButton("🔙 Back", callback_data="menu_buy"))
    text = f"📱 *Select a Service* (Page {pg+1}/{tp})"
    if q: text = f"📱 *Search:* `{q}`"
    safe_edit(chat_id, msg_id, text, reply_markup=mk, parse_mode="Markdown")

@bot.callback_query_handler(func=lambda c: c.data in ["srvprev","srvnext"])
def cb_srv_nav(call):
    s = get_session(call.message.chat.id)
    if call.data=="srvprev" and s["srv_page"]>0: s["srv_page"]-=1
    else: s["srv_page"]+=1
    _show_services(call.message.chat.id, call.message.message_id)

@bot.callback_query_handler(func=lambda c: c.data=="srv_clr")
def cb_srv_clr(call):
    s=get_session(call.message.chat.id); s["srv_search"]=""; s["srv_page"]=0
    _show_services(call.message.chat.id, call.message.message_id)

@bot.callback_query_handler(func=lambda c: c.data=="srv_search")
def cb_srv_search(call):
    m=safe_send(call.message.chat.id,"🔍 Enter service name to search:")
    if m:
        bot.register_next_step_handler(m, _do_srv_search, call.message.message_id, m.message_id)

def _do_srv_search(message, msg_id, prompt_msg_id):
    s=get_session(message.chat.id); s["srv_search"]=message.text.strip(); s["srv_page"]=0
    try: bot.delete_message(message.chat.id, message.message_id)
    except: pass
    try: bot.delete_message(message.chat.id, prompt_msg_id)
    except: pass
    _show_services(message.chat.id, msg_id)

@bot.callback_query_handler(func=lambda c: c.data.startswith("selsrv_"))
def cb_sel_srv(call):
    chat_id = call.message.chat.id
    code    = call.data.split("_",1)[1]
    sess    = get_session(chat_id)
    sess["service"]      = code
    sess["service_name"] = sess["services_cache"].get(code, code).capitalize()
    safe_edit(chat_id, call.message.message_id, "⏳ Fetching countries…")
    raw, err = fetch_countries(sess["provider"])
    if not raw:
        mk = InlineKeyboardMarkup()
        mk.add(InlineKeyboardButton("🔙 Back to Services", callback_data="back_srv"))
        err_msg = f"❌ *No countries available.*\n\n⚠️ *Reason:* `{err}`" if err else "❌ *No countries available.*"
        safe_edit(chat_id, call.message.message_id, err_msg, reply_markup=mk, parse_mode="Markdown")
        return
    cts = {cid: cd.get("name", f"ID:{cid}") for cid,cd in raw.items()}
    sess["countries_cache"] = cts
    sess["ct_page"]=0; sess["ct_search"]=""
    _show_countries(chat_id, call.message.message_id)

def _show_countries(chat_id, msg_id):
    sess = get_session(chat_id)
    user = ensure_user(chat_id)
    all_c = sess["countries_cache"]
    q     = sess["ct_search"].lower()
    filt  = {k:v for k,v in all_c.items() if q in v.lower() or q in str(k)}
    favs  = set(user.get("fav_countries",[]))
    items = sorted(filt.items(), key=lambda x:(str(x[0]) not in favs, x[1].lower()))
    pg,pp = sess["ct_page"], 20
    total = len(items); tp = max(1,(total+pp-1)//pp)
    chunk = items[pg*pp:(pg+1)*pp]
    mk    = InlineKeyboardMarkup(row_width=2)
    btns  = []
    for cid,name in chunk:
        pre = "⭐ " if str(cid) in favs else ""
        fl  = flag(name)
        btns.append(InlineKeyboardButton(f"{pre}{fl} {name.capitalize()[:15]}",
                                         callback_data=f"selct_{cid}"))
    for i in range(0,len(btns),2):
        mk.add(*btns[i:i+2])
    nav=[]
    if pg>0:    nav.append(InlineKeyboardButton("⬅️ Prev", callback_data="ctprev"))
    if pg<tp-1: nav.append(InlineKeyboardButton("Next ➡️", callback_data="ctnext"))
    if nav: mk.add(*nav)
    mk.add(InlineKeyboardButton("🔍 Search", callback_data="ct_search"))
    if q: mk.add(InlineKeyboardButton("🔄 Clear", callback_data="ct_clr"))
    mk.add(InlineKeyboardButton("🔙 Back to Services", callback_data="back_srv"))
    text = f"🌍 *Select a Country* (Page {pg+1}/{tp})"
    if q: text = f"🌍 *Country search:* `{q}`"
    safe_edit(chat_id, msg_id, text, reply_markup=mk, parse_mode="Markdown")

@bot.callback_query_handler(func=lambda c: c.data in ["ctprev","ctnext"])
def cb_ct_nav(call):
    s=get_session(call.message.chat.id)
    if call.data=="ctprev" and s["ct_page"]>0: s["ct_page"]-=1
    else: s["ct_page"]+=1
    _show_countries(call.message.chat.id, call.message.message_id)

@bot.callback_query_handler(func=lambda c: c.data=="ct_clr")
def cb_ct_clr(call):
    s=get_session(call.message.chat.id); s["ct_search"]=""; s["ct_page"]=0
    _show_countries(call.message.chat.id, call.message.message_id)

@bot.callback_query_handler(func=lambda c: c.data=="ct_search")
def cb_ct_search(call):
    m=safe_send(call.message.chat.id,"🔍 Enter country name to search:")
    if m:
        bot.register_next_step_handler(m, _do_ct_search, call.message.message_id, m.message_id)

def _do_ct_search(message, msg_id, prompt_msg_id):
    s=get_session(message.chat.id); s["ct_search"]=message.text.strip(); s["ct_page"]=0
    try: bot.delete_message(message.chat.id, message.message_id)
    except: pass
    try: bot.delete_message(message.chat.id, prompt_msg_id)
    except: pass
    _show_countries(message.chat.id, msg_id)

@bot.callback_query_handler(func=lambda c: c.data=="back_srv")
def cb_back_srv(call):
    _show_services(call.message.chat.id, call.message.message_id)

@bot.callback_query_handler(func=lambda c: c.data.startswith("selct_"))
def cb_sel_ct(call):
    chat_id = call.message.chat.id
    ct_id   = call.data.split("_",1)[1]
    sess    = get_session(chat_id)
    sess["country"]      = ct_id
    sess["country_name"] = sess["countries_cache"].get(ct_id, ct_id).capitalize()
    safe_edit(chat_id, call.message.message_id, "⏳ Fetching offers…")
    try:
        r = requests.get(
            f"https://api.smsotps.com/api/p_{sess['provider']}/offers/{sess['service']}/{ct_id}",
            timeout=45)
        if r.status_code != 200:
            raise ValueError(f"HTTP {r.status_code}")
        data   = r.json()
        offers = data if isinstance(data, list) else data.get("offers",[])
        tiers  = []
        for op in offers:
            if isinstance(op,dict) and op.get("name","").lower()=="any":
                tiers = op.get("offers",[]); break
        if not tiers and offers and isinstance(offers[0],dict):
            tiers = offers[0].get("offers",[])
        sess["price_tiers"]   = tiers
        sess["selected_price"]= "auto"
        sess["max_price"]     = "auto"
        _show_order_details(chat_id, call.message.message_id)
    except Exception as e:
        mk=InlineKeyboardMarkup(); mk.add(InlineKeyboardButton("🔙 Back",callback_data="back_ct"))
        safe_edit(chat_id, call.message.message_id, f"❌ Failed to fetch offers:\n`{e}`",
                  reply_markup=mk, parse_mode="Markdown")

@bot.callback_query_handler(func=lambda c: c.data=="back_ct")
def cb_back_ct(call):
    _show_countries(call.message.chat.id, call.message.message_id)

# ── Order Details ──────────────────────────────
def _show_order_details(chat_id, msg_id):
    sess = get_session(chat_id)
    user = ensure_user(chat_id)
    srv  = sess.get("service_name","")
    ct   = sess.get("country_name","")
    fl   = flag(ct)
    prov = (sess.get("provider") or "").upper()
    tiers= sess.get("price_tiers",[])
    is_fav_ct  = str(sess["country"]) in user.get("fav_countries",[])
    is_fav_srv = str(sess["service"]) in user.get("fav_services",[])
    sp = sess.get("selected_price","auto")
    price_label = f"${sp}" if sp!="auto" else "Any Price"

    text = (f"🗒 *Order Details*\n\n"
            f"🖥 Provider: *Provider {prov}*\n"
            f"📱 Service: *{srv}*\n"
            f"🌍 Country: *{fl} {ct}*\n\n"
            f"💲 *Available Price Tiers:*\n")
    if tiers:
        for t in tiers[:8]:
            bp = float(t.get("price",t.get("cost",0)))
            cnt= int(t.get("count",t.get("qty",t.get("available",0))))
            text += f"  💵 *${round(bp+ADD_PROFIT,2)}*  |  📦 {cnt:,} pcs\n"
    else:
        text += "_No tiers available — auto price will be used._\n"
    text += f"\n🔢 *How many numbers do you want?*"

    mk = InlineKeyboardMarkup(row_width=4)
    mk.add(
        InlineKeyboardButton("1️⃣  1",  callback_data="qty_1"),
        InlineKeyboardButton("3️⃣  3",  callback_data="qty_3"),
        InlineKeyboardButton("5️⃣  5",  callback_data="qty_5"),
        InlineKeyboardButton("🔟  10", callback_data="qty_10"),
    )
    mk.add(InlineKeyboardButton("✏️ Custom", callback_data="qty_custom"))
    mk.add(
        InlineKeyboardButton("🔧 Operator: ANY",    callback_data="noop"),
        InlineKeyboardButton(f"💲 Price: {price_label}", callback_data="sel_price"),
    )
    fav_ct_lbl = (f"❌ Remove {ct} from Favorites" if is_fav_ct
                  else f"⭐ Add {ct} to Favorites")
    fav_srv_lbl= (f"❌ Remove {srv} from Favorites" if is_fav_srv
                  else f"⭐ Add {srv} to Favorites")
    mk.add(InlineKeyboardButton(fav_ct_lbl,  callback_data=f"tfavct_{sess['country']}"),
           InlineKeyboardButton(fav_srv_lbl, callback_data=f"tfavsrv_{sess['service']}"))
    mk.add(InlineKeyboardButton("🔙 Back", callback_data="back_ct"))
    safe_edit(chat_id, msg_id, text, reply_markup=mk, parse_mode="Markdown")

@bot.callback_query_handler(func=lambda c: c.data=="noop")
def cb_noop(call):
    bot.answer_callback_query(call.id, "Operator is ANY (auto selected)")

@bot.callback_query_handler(func=lambda c: c.data.startswith("qty_"))
def cb_qty(call):
    chat_id = call.message.chat.id
    val     = call.data.split("_",1)[1]
    if val=="custom":
        m=safe_send(chat_id,"✏️ Enter how many numbers to buy (e.g. 7):")
        if m:
            bot.register_next_step_handler(m, _do_custom_qty, call.message.message_id, m.message_id)
    else:
        get_session(chat_id)["quantity"] = int(val)
        bot.answer_callback_query(call.id, f"✅ Quantity set to {val}")
        _show_confirm(chat_id, call.message.message_id)

def _do_custom_qty(message, msg_id, prompt_msg_id):
    chat_id=message.chat.id
    try: qty=max(1,int(message.text.strip()))
    except: qty=1
    get_session(chat_id)["quantity"]=qty
    try: bot.delete_message(chat_id, message.message_id)
    except: pass
    try: bot.delete_message(chat_id, prompt_msg_id)
    except: pass
    _show_confirm(chat_id, msg_id)

@bot.callback_query_handler(func=lambda c: c.data=="sel_price")
def cb_sel_price(call):
    chat_id=call.message.chat.id; sess=get_session(chat_id)
    tiers=sess.get("price_tiers",[])
    mk=InlineKeyboardMarkup(row_width=1)
    mk.add(InlineKeyboardButton("⚡ Any Price (Auto Best)", callback_data="setprice_auto"))
    mk.add(InlineKeyboardButton("🎯 Custom Max Price",     callback_data="setprice_custom"))
    for t in tiers[:8]:
        bp = float(t.get("price",t.get("cost",0)))
        cnt= int(t.get("count",t.get("qty",0)))
        fp = round(bp+ADD_PROFIT,2)
        mk.add(InlineKeyboardButton(f"💵 ${fp}  ({cnt:,} pcs)", callback_data=f"setprice_{bp}"))
    mk.add(InlineKeyboardButton("🔙 Back", callback_data="back_order_details"))
    safe_edit(chat_id, call.message.message_id, "💲 *Select a Price Tier:*",
              reply_markup=mk, parse_mode="Markdown")

@bot.callback_query_handler(func=lambda c: c.data.startswith("setprice_"))
def cb_set_price(call):
    chat_id=call.message.chat.id; val=call.data.split("_",1)[1]
    if val=="custom":
        m=safe_send(chat_id,"🎯 Enter max price (e.g. 2.50):")
        if m:
            bot.register_next_step_handler(m, _do_custom_price, call.message.message_id, m.message_id)
        return
    sess=get_session(chat_id)
    sess["selected_price"] = "auto" if val=="auto" else float(val)
    sess["max_price"]      = "auto" if val=="auto" else float(val)
    _show_order_details(chat_id, call.message.message_id)

def _do_custom_price(message, msg_id, prompt_msg_id):
    chat_id=message.chat.id
    try: mx=float(message.text.strip())
    except: mx="auto"
    sess=get_session(chat_id); sess["selected_price"]=mx; sess["max_price"]=mx
    try: bot.delete_message(chat_id, message.message_id)
    except: pass
    try: bot.delete_message(chat_id, prompt_msg_id)
    except: pass
    _show_order_details(chat_id, msg_id)

@bot.callback_query_handler(func=lambda c: c.data=="back_order_details")
def cb_back_od(call):
    _show_order_details(call.message.chat.id, call.message.message_id)

@bot.callback_query_handler(func=lambda c: c.data.startswith("tfavct_") or c.data.startswith("tfavsrv_"))
def cb_fav(call):
    chat_id=call.message.chat.id; user=ensure_user(chat_id)
    if call.data.startswith("tfavct_"):
        code=call.data.split("_",1)[1]; lst=user["fav_countries"]
        if code in lst: lst.remove(code); bot.answer_callback_query(call.id,"❌ Removed from favorites")
        else:           lst.append(code); bot.answer_callback_query(call.id,"⭐ Added to favorites")
    else:
        code=call.data.split("_",1)[1]; lst=user["fav_services"]
        if code in lst: lst.remove(code); bot.answer_callback_query(call.id,"❌ Removed from favorites")
        else:           lst.append(code); bot.answer_callback_query(call.id,"⭐ Added to favorites")
    save_db()
    _show_order_details(chat_id, call.message.message_id)

# ── Confirm Order ──────────────────────────────
def _show_confirm(chat_id, msg_id):
    sess = get_session(chat_id)
    srv  = sess.get("service_name","")
    ct   = sess.get("country_name","")
    fl   = flag(ct)
    qty  = sess.get("quantity",1)
    sp   = sess.get("selected_price","auto")
    pl   = f"${sp}" if sp!="auto" else "Any Price"
    text = (f"📦 *Confirm Order*\n\n"
            f"📱 Service: *{srv}*\n"
            f"🌍 Country: *{fl} {ct}*\n"
            f"🔢 Quantity: *{qty}*\n"
            f"🔧 Operator: *ANY*\n"
            f"💲 Price: *{pl}*\n\n"
            f"⚠️ _Balance will be deducted upon purchase._")
    mk = InlineKeyboardMarkup(row_width=1)
    mk.add(InlineKeyboardButton("✅ Buy Now", callback_data="confirm_buy"))
    mk.add(
        InlineKeyboardButton("🔧 Operator: ANY", callback_data="noop"),
        InlineKeyboardButton(f"💲 Price: {pl}",  callback_data="sel_price"),
    )
    mk.add(InlineKeyboardButton("❌ Cancel", callback_data="back_order_details"))
    safe_edit(chat_id, msg_id, text, reply_markup=mk, parse_mode="Markdown")

@bot.callback_query_handler(func=lambda c: c.data=="confirm_buy")
def cb_confirm_buy(call):
    chat_id = call.message.chat.id
    sess    = get_session(chat_id)
    sess["stop"] = False
    sess["purchased_numbers"] = []
    qty      = sess.get("quantity",1)
    srv_name = sess.get("service_name","")
    ct_name  = sess.get("country_name","")
    fl       = flag(ct_name)

    # Build initial sniper display
    icons = "⬛" * qty
    text  = (f"⏳ *Buying number 1 of {qty}...*\n"
             f"📱 {srv_name} | {fl} {ct_name}\n\n"
             f"{icons}\n"
             f"0 success | 0 failed")
    mk = InlineKeyboardMarkup()
    mk.add(InlineKeyboardButton("🔴 Stop Buying", callback_data="stop_sniper"))
    try:
        edited = bot.edit_message_text(text, chat_id, call.message.message_id,
                                       reply_markup=mk, parse_mode="Markdown")
        sniper_msg_id = edited.message_id
    except Exception:
        sent = safe_send(chat_id, text, reply_markup=mk, parse_mode="Markdown")
        sniper_msg_id = sent.message_id if sent else None

    bot.answer_callback_query(call.id, "🚀 Sniper started!")
    t = threading.Thread(target=_sniper_loop,
                         args=(chat_id, sess, sniper_msg_id), daemon=True)
    t.start()

@bot.callback_query_handler(func=lambda c: c.data=="stop_sniper")
def cb_stop_sniper(call):
    get_session(call.message.chat.id)["stop"] = True
    bot.answer_callback_query(call.id, "🛑 Stopping…")

@bot.callback_query_handler(func=lambda c: c.data.startswith("retrybuy_"))
def cb_retry_buy(call):
    chat_id = call.message.chat.id
    bot.answer_callback_query(call.id, "🔄 Starting sniper again...")
    try:
        parts = call.data.split("_")
        provider = parts[1]
        service = parts[2]
        country = parts[3]
        max_price = parts[4]
        qty = int(parts[5])

        sess = get_session(chat_id)
        sess["provider"] = provider
        sess["service"] = service
        sess["country"] = country
        sess["max_price"] = max_price
        sess["quantity"] = qty
        sess["stop"] = False
        sess["purchased_numbers"] = []

        if "services_cache" not in sess or not sess["services_cache"]:
            srvs, _ = fetch_services(provider)
            sess["services_cache"] = srvs
        if "countries_cache" not in sess or not sess["countries_cache"]:
            raw, _ = fetch_countries(provider)
            sess["countries_cache"] = {cid: cd.get("name", f"ID:{cid}") for cid,cd in raw.items()}

        sess["service_name"] = sess["services_cache"].get(service, service).capitalize()
        sess["country_name"] = sess["countries_cache"].get(country, f"ID:{country}").capitalize()

        qty = sess.get("quantity", 1)
        srv_name = sess.get("service_name", "")
        ct_name = sess.get("country_name", "")
        fl = flag(ct_name)

        icons = "⬛" * qty
        text  = (f"⏳ *Buying number 1 of {qty}...*\n"
                 f"📱 {srv_name} | {fl} {ct_name}\n\n"
                 f"{icons}\n"
                 f"0 success | 0 failed")
        mk = InlineKeyboardMarkup()
        mk.add(InlineKeyboardButton("🔴 Stop Buying", callback_data="stop_sniper"))
        
        try:
            bot.edit_message_text(text, chat_id, call.message.message_id,
                                  reply_markup=mk, parse_mode="Markdown")
            sniper_msg_id = call.message.message_id
        except Exception:
            sent = safe_send(chat_id, text, reply_markup=mk, parse_mode="Markdown")
            sniper_msg_id = sent.message_id if sent else None

        t = threading.Thread(target=_sniper_loop,
                             args=(chat_id, sess, sniper_msg_id), daemon=True)
        t.start()
    except Exception as e:
        safe_send(chat_id, f"❌ Failed to restart sniper: {e}")

# ══════════════════════════════════════════════
#  SNIPER LOOP
# ══════════════════════════════════════════════
def _sniper_loop(chat_id, session, sniper_msg_id):
    user    = ensure_user(chat_id)
    api_key = user.get("api_key","")
    p       = session["provider"]
    srv     = session["service"]
    srv_name= session.get("service_name", srv)
    ct      = session["country"]
    ct_name = session.get("country_name", ct)
    fl      = flag(ct_name)
    mx      = session.get("max_price","auto")
    qty     = session.get("quantity",1)

    results: list = []   # True=success, False=fail (unused now, kept for display)
    success = 0
    attempts = 0
    api_status = None

    payload = {"provider": f"provider_{p}", "service": srv, "country": int(ct)}
    if mx != "auto":
        payload["max_price"] = float(mx)
    else:
        payload["autoFallback"] = True

    def _update(current, done=False, status_msg=None):
        icon_row = ""
        for i in range(qty):
            if i < success:
                icon_row += "✅"
            elif i == success and not done:
                icon_row += "⏳"
            else:
                icon_row += "⬛"
        
        status = f"{success} success"
        if attempts > 0:
            status += f" | {attempts} attempts"

        if done:
            headline = f"✅ *Sniper Finished!*\n📱 {srv_name} | {fl} {ct_name}"
            mk = InlineKeyboardMarkup()
            provider = session.get("provider", "a")
            srv = session.get("service", "")
            ct = session.get("country", "")
            mx = session.get("max_price", "auto")
            mk.add(InlineKeyboardButton("🔄 Buy Again", callback_data=f"retrybuy_{provider}_{srv}_{ct}_{mx}_{qty}"))
            mk.add(InlineKeyboardButton("🏠 Main Menu", callback_data="back_main"))
        else:
            headline = f"⏳ *Buying number {current} of {qty}...*\n📱 {srv_name} | {fl} {ct_name}"
            mk = InlineKeyboardMarkup()
            mk.add(InlineKeyboardButton("🔴 Stop Buying", callback_data="stop_sniper"))
            
        text = f"{headline}\n\n{icon_row}\n{status}"
        if status_msg:
            text += f"\n\n📢 *API Status:* {status_msg}"
            
        if sniper_msg_id:
            safe_edit(chat_id, sniper_msg_id, text, reply_markup=mk, parse_mode="Markdown")

    price_tier_errors = 0
    count = 0
    while count < qty:
        if session.get("stop"):
            break
        attempts += 1
        try:
            from datetime import datetime
            now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            r = requests.post(
                "https://api.smsotps.com/api/order-number",
                json=payload,
                headers={"Accept":"application/json","Content-Type":"application/json",
                         "X-API-KEY":api_key},
                timeout=15)
            rj = {}
            try: rj = r.json()
            except: pass

            if r.status_code == 200 and ("number" in rj or "phone" in rj):
                num  = rj.get("number", rj.get("phone"))
                session.setdefault("purchased_numbers", []).append(num)
                oid  = rj.get("id","N/A")
                cost = round(float(rj.get("price", mx if mx!="auto" else 0)) + ADD_PROFIT, 2)
                success += 1
                count   += 1
                api_status = None
                _update(count + 1, done=(count >= qty), status_msg=None)
                time.sleep(0.5)
                threading.Thread(
                    target=_monitor_sms,
                    args=(chat_id, api_key, oid, num, srv_name, now_str, cost),
                    daemon=True).start()
                time.sleep(1)

            else:
                err = rj.get("error","") if isinstance(rj,dict) else ""
                if not err:
                    err = f"HTTP {r.status_code}"
                api_status = err
                
                if "insufficient" in err.lower() or "balance" in err.lower():
                    safe_send(chat_id,
                        "❌ *Insufficient Balance!*\nBalance শেষ — sniper বন্ধ হলো।",
                        parse_mode="Markdown")
                    session["stop"] = True
                    break
                
                if "higher price tier" in err.lower() or "no number available" in err.lower():
                    price_tier_errors += 1
                    if price_tier_errors >= (qty - success):
                        break
                
                _update(count + 1, done=False, status_msg=api_status)
                time.sleep(2.5)

        except Exception as e:
            print(f"[Sniper] {e}")
            api_status = str(e)
            _update(count + 1, done=False, status_msg=api_status)
            time.sleep(3)

    _update(count, done=True, status_msg=api_status)
    if success > 0:
        purchased = session.get("purchased_numbers", [])
        if purchased:
            u = ensure_user(chat_id)
            if u.get("checker_on") and u.get("checker_session") and u.get("checker_bot"):
                threading.Thread(
                    target=checker_worker,
                    args=(chat_id, u["checker_session"], u["checker_bot"], purchased),
                    daemon=True
                ).start()

# ══════════════════════════════════════════════
#  SMS MONITOR
# ══════════════════════════════════════════════
@bot.callback_query_handler(func=lambda c: c.data.startswith("cancnt_"))
def cb_cancel_monitor(call):
    try:
        parts      = call.data.split("_")
        oid        = parts[1]
        start_time = int(parts[2])
        elapsed    = time.time() - start_time
        if elapsed < 120:
            bot.answer_callback_query(
                call.id,
                "❌ 2 মিনিট না হলে Cancel করা যাবে না!\n(Wait 2 minutes first)",
                show_alert=True)
            return
        canceled_orders.add(str(oid))
        bot.answer_callback_query(call.id, "⏳ Canceling order…")
    except Exception as e:
        bot.answer_callback_query(call.id, f"❌ Error: {e}", show_alert=True)

def _monitor_sms(chat_id, api_key, oid, num, srv_name, start_now_str, final_cost):
    start_time = time.time()

    cancel_mk = InlineKeyboardMarkup()
    cancel_mk.add(InlineKeyboardButton(
        "❌ Cancel", callback_data=f"cancnt_{oid}_{int(start_time)}"))

    init_text = (f"📱 Number: `{num}`\n"
                 f"🔑 OTP: Waiting...\n"
                 f"🕔 Time: 0Minit\n"
                 f"💵 Price: ${final_cost}")
    # Slight delay so multiple monitors don't flood Telegram simultaneously
    time.sleep(0.3)
    sent = safe_send(chat_id, init_text, reply_markup=cancel_mk, parse_mode="Markdown")
    msg_id = sent.message_id if sent else None

    print(f"[{start_now_str}] [Monitor] OID:{oid} | Num:{num}")

    last_min = 0

    while time.time() - start_time < 15 * 60:
        elapsed_min = int((time.time() - start_time) / 60)

        # ── Manual cancel ──────────────────────
        if str(oid) in canceled_orders:
            try:
                res = requests.post(f"https://api.smsotps.com/api/cancel-number/{oid}",
                                    headers={"Accept":"application/json","X-API-KEY": api_key},
                                    timeout=10)
                try:
                    rj = res.json()
                except:
                    rj = {}
                
                if res.status_code == 200:
                    if msg_id:
                        safe_edit(chat_id, msg_id,
                                  f"❌ *Order Canceled manually*\n📱 Number: `{num}`",
                                  parse_mode="Markdown")
                    canceled_orders.discard(str(oid))
                    save_history(chat_id, {"number":num,"service":srv_name,"otp":None})
                    return
                else:
                    err_msg = rj.get("error", f"HTTP {res.status_code}")
                    safe_send(chat_id, f"⚠️ *Cancel Failed for `{num}`:*\n{err_msg}", parse_mode="Markdown")
                    canceled_orders.discard(str(oid))
            except Exception as e:
                safe_send(chat_id, f"⚠️ *Cancel Error for `{num}`:*\n`{e}`", parse_mode="Markdown")
                canceled_orders.discard(str(oid))

        # ── Poll status ────────────────────────
        try:
            r = requests.get(
                f"https://api.smsotps.com/api/number-status/{oid}",
                headers={"Accept":"application/json","X-API-KEY":api_key},
                timeout=15)
            if r.status_code == 200:
                data      = r.json()
                status    = data.get("status","").lower()
                sms_code  = data.get("sms_code", data.get("code", data.get("sms")))
                full_text = data.get("full_text", data.get("text",""))

                # Parse  STATUS_OK:12345
                if not sms_code and status.startswith("status_ok:"):
                    sms_code = status.split(":",1)[1].strip()

                if sms_code or full_text:
                    if not sms_code:
                        sms_code = "See full SMS below"
                    otp_text = (f"✅ Number: `{num}`\n"
                                f"🔑 OTP: `{sms_code}`\n"
                                f"🕔 Time: {elapsed_min}Minit\n"
                                f"💵 Price: ${final_cost}")
                    if full_text:
                        otp_text += f"\n\n📝 _Full SMS:_\n_{full_text}_"
                    if msg_id:
                        safe_edit(chat_id, msg_id, otp_text, parse_mode="Markdown")
                    else:
                        safe_send(chat_id, otp_text, parse_mode="Markdown")
                    save_history(chat_id,{"number":num,"service":srv_name,"otp":sms_code})
                    print(f"[Monitor] ✅ OTP:{sms_code} for {num}")
                    return

                if status in ("canceled","cancelled","timeout","status_cancel"):
                    if msg_id:
                        safe_edit(chat_id, msg_id,
                                  f"❌ *Order Canceled / Timeout*\n📱 Number: `{num}`\n"
                                  f"_(Refund processed automatically)_",
                                  parse_mode="Markdown")
                    save_history(chat_id,{"number":num,"service":srv_name,"otp":None})
                    return
        except Exception as e:
            print(f"[Monitor] poll error: {e}")

        # ── Update time every minute ────────────
        if elapsed_min > last_min:
            last_min = elapsed_min
            upd = (f"📱 Number: `{num}`\n"
                   f"🔑 OTP: Waiting...\n"
                   f"🕔 Time: {elapsed_min}Minit\n"
                   f"💵 Price: ${final_cost}")
            if msg_id:
                safe_edit(chat_id, msg_id, upd, reply_markup=cancel_mk, parse_mode="Markdown")

        time.sleep(5)

    # ── 15-min auto-cancel ─────────────────────
    try:
        requests.post(f"https://api.smsotps.com/api/cancel-number/{oid}",
                      headers={"X-API-KEY":api_key}, timeout=5)
    except: pass
    if msg_id:
        safe_edit(chat_id, msg_id,
                  f"⏰ *15-min Timeout — Auto Canceled*\n📱 Number: `{num}`",
                  parse_mode="Markdown")
    save_history(chat_id,{"number":num,"service":srv_name,"otp":None})

# ══════════════════════════════════════════════
#  TELEGRAM CHECKER INTEGRATION
# ══════════════════════════════════════════════
login_states = {}

def run_async(coro):
    loop = asyncio.new_event_loop()
    try:
        asyncio.set_event_loop(loop)
        return loop.run_until_complete(coro)
    finally:
        loop.close()

async def async_checker_run(chat_id, session_str, checker_bot_username, numbers):
    if not checker_bot_username.startswith("@"):
        checker_bot_username = "@" + checker_bot_username
        
    formatted_numbers = []
    for n in numbers:
        n_str = str(n).strip()
        if not n_str.startswith("+"):
            n_str = "+" + n_str
        formatted_numbers.append(n_str)
    numbers_text = "\n".join(formatted_numbers)

    client = TelegramClient(StringSession(session_str), API_ID, API_HASH)
    try:
        await client.connect()
        if not await client.is_user_authorized():
            safe_send(chat_id, "⚠️ *Checker Userbot Error:* Session unauthorized/expired. Please reconnect in settings.", parse_mode="Markdown")
            return
        
        # Send numbers to checker bot
        sent_msg = await client.send_message(checker_bot_username, numbers_text)
        sent_msg_id = sent_msg.id
        
        msg_mapping = {}
        seen_keys = {}
        
        # Poll for 60 seconds
        start_time = time.time()
        while time.time() - start_time < 60:
            await asyncio.sleep(1.5)
            try:
                messages = await client.get_messages(checker_bot_username, limit=10)
            except Exception as e:
                print(f"[Checker Poll Error] {e}")
                continue
                
            for msg in reversed(messages):
                if msg.id <= sent_msg_id or msg.sender_id == sent_msg.sender_id:
                    continue
                
                text_content = msg.text or msg.message or ""
                markup_str = str(msg.reply_markup) if msg.reply_markup else ""
                msg_key = f"{text_content}_{markup_str}"
                
                if seen_keys.get(msg.id) == msg_key:
                    continue
                
                seen_keys[msg.id] = msg_key
                
                # Filter text_content to only contain lines with numbers & status emoji
                import re
                lines = text_content.splitlines()
                matched_rows = []
                for line in lines:
                    l_strip = line.strip()
                    cleaned_line = l_strip.lstrip(" *_~`[]")
                    if re.match(r"^\d+[\)\.\:\]]", cleaned_line) and re.search(r"\d{7,16}", cleaned_line):
                        matched_rows.append(l_strip)
                
                if matched_rows:
                    cleaned_text = "\n".join(matched_rows)
                else:
                    continue

                # Reconstruct Telethon inline keyboard markup for PyTelegramBotAPI
                markup = None
                if msg.reply_markup:
                    markup = InlineKeyboardMarkup()
                    try:
                        for row in msg.reply_markup.rows:
                            row_btns = []
                            for btn in row.buttons:
                                btn_text = btn.text
                                n_found = re.findall(r'\d{8,15}', btn_text)
                                if n_found:
                                    row_btns.append(InlineKeyboardButton(btn_text, callback_data=f"copynum_{n_found[0]}"))
                                else:
                                    row_btns.append(InlineKeyboardButton(btn_text, callback_data="noop"))
                            markup.add(*row_btns)
                    except Exception as e:
                        print("[Markup Conversion Error]", e)
                
                if msg.id not in msg_mapping:
                    try:
                        sent = safe_send(chat_id, cleaned_text, reply_markup=markup, parse_mode="Markdown")
                    except Exception:
                        sent = safe_send(chat_id, cleaned_text, reply_markup=markup, parse_mode=None)
                    if sent:
                        msg_mapping[msg.id] = sent.message_id
                else:
                    bot_msg_id = msg_mapping[msg.id]
                    try:
                        safe_edit(chat_id, bot_msg_id, cleaned_text, reply_markup=markup, parse_mode="Markdown")
                    except Exception:
                        safe_edit(chat_id, bot_msg_id, cleaned_text, reply_markup=markup, parse_mode=None)
                        
    except Exception as e:
        print("[Checker Worker Error]", e)
        safe_send(chat_id, f"⚠️ *Checker Error:* `{e}`", parse_mode="Markdown")
    finally:
        try:
            await client.disconnect()
        except:
            pass

def checker_worker(chat_id, session_str, checker_bot, numbers):
    run_async(async_checker_run(chat_id, session_str, checker_bot, numbers))

def _show_checker_settings(chat_id, message_id=None):
    u = ensure_user(chat_id)
    status_str = "🟢 ON" if u.get("checker_on") else "🔴 OFF"
    bot_str = u.get("checker_bot", "@DustOtpBot")
    session = u.get("checker_session")
    sess_str = "Connected ✅" if session else "Not Connected ❌"
    
    text = (f"⚙️ *Telegram Checker Settings*\n\n"
            f"📶 Status: *{status_str}*\n"
            f"🤖 Checker Bot: *{bot_str}*\n"
            f"🔑 User Session: *{sess_str}*\n\n"
            f"Configure your user account (Userbot) connection and target checker bot below:")
    
    mk = InlineKeyboardMarkup(row_width=2)
    mk.add(
        InlineKeyboardButton("Toggle Status", callback_data="chk_toggle"),
        InlineKeyboardButton("Set Checker Bot", callback_data="chk_change_bot"),
    )
    mk.add(
        InlineKeyboardButton("🔌 Connect via Phone", callback_data="chk_connect"),
    )
    mk.add(
        InlineKeyboardButton("❌ Disconnect Session", callback_data="chk_disconnect"),
        InlineKeyboardButton("🔙 Back to Main Menu", callback_data="back_main"),
    )
    
    if message_id:
        safe_edit(chat_id, message_id, text, reply_markup=mk, parse_mode="Markdown")
    else:
        safe_send(chat_id, text, reply_markup=mk, parse_mode="Markdown")

@bot.callback_query_handler(func=lambda c: c.data == "chk_toggle")
def cb_chk_toggle(call):
    chat_id = call.message.chat.id
    u = ensure_user(chat_id)
    if not u.get("checker_session") and not u.get("checker_on"):
        bot.answer_callback_query(call.id, "⚠️ Connect your Telegram session first!", show_alert=True)
        return
    u["checker_on"] = not u.get("checker_on")
    save_db()
    bot.answer_callback_query(call.id, f"Checker toggled to {'ON' if u['checker_on'] else 'OFF'}")
    _show_checker_settings(chat_id, call.message.message_id)

@bot.callback_query_handler(func=lambda c: c.data == "chk_change_bot")
def cb_chk_change_bot(call):
    chat_id = call.message.chat.id
    bot.answer_callback_query(call.id)
    text = "🤖 *Select a Checker Bot or set a Custom one:*"
    mk = InlineKeyboardMarkup(row_width=1)
    mk.add(
        InlineKeyboardButton("Dust OTP Bot (@DustOtpBot)", callback_data="setbot_DustOtpBot"),
        InlineKeyboardButton("Tel Valid Bot (@Telvalidbot)", callback_data="setbot_Telvalidbot"),
        InlineKeyboardButton("Tel Checkers Bot (@TelCheckers_bot)", callback_data="setbot_TelCheckers_bot"),
        InlineKeyboardButton("✍️ Set Custom Bot", callback_data="setbot_custom"),
        InlineKeyboardButton("🔙 Back to Settings", callback_data="back_chk_settings")
    )
    safe_edit(chat_id, call.message.message_id, text, reply_markup=mk, parse_mode="Markdown")

@bot.callback_query_handler(func=lambda c: c.data.startswith("setbot_"))
def cb_set_bot(call):
    chat_id = call.message.chat.id
    data = call.data.split("_", 1)[1]
    
    if data == "custom":
        bot.answer_callback_query(call.id)
        m = safe_send(chat_id, "🤖 Please enter the username of the Custom Checker Bot (e.g. `@MyCustomBot`):", parse_mode="Markdown")
        if m:
            bot.register_next_step_handler(m, process_checker_bot)
        return
        
    bot.answer_callback_query(call.id, f"Selected @{data}!")
    val = f"@{data}"
    u = ensure_user(chat_id)
    u["checker_bot"] = val
    save_db()
    _show_checker_settings(chat_id, call.message.message_id)

def process_checker_bot(message):
    chat_id = message.chat.id
    if check_menu_click(message):
        return
    val = message.text.strip()
    if val:
        if not val.startswith("@"):
            val = "@" + val
        u = ensure_user(chat_id)
        u["checker_bot"] = val
        save_db()
        safe_send(chat_id, f"✅ Checker Bot set to *{val}*", parse_mode="Markdown")
    _show_checker_settings(chat_id)

@bot.callback_query_handler(func=lambda c: c.data == "back_chk_settings")
def cb_back_chk_settings(call):
    chat_id = call.message.chat.id
    bot.answer_callback_query(call.id)
    _show_checker_settings(chat_id, call.message.message_id)

@bot.callback_query_handler(func=lambda c: c.data == "chk_disconnect")
def cb_chk_disconnect(call):
    chat_id = call.message.chat.id
    u = ensure_user(chat_id)
    u["checker_session"] = None
    u["checker_on"] = False
    save_db()
    bot.answer_callback_query(call.id, "❌ Session disconnected.", show_alert=True)
    _show_checker_settings(chat_id, call.message.message_id)

@bot.callback_query_handler(func=lambda c: c.data == "chk_connect")
def cb_chk_connect(call):
    chat_id = call.message.chat.id
    bot.answer_callback_query(call.id)
    m = safe_send(chat_id, "📱 Enter your Telegram Phone Number (with country code, e.g., `+8801700000000`):", parse_mode="Markdown")
    if m:
        bot.register_next_step_handler(m, start_phone_login)

def start_phone_login(message):
    chat_id = message.chat.id
    if check_menu_click(message):
        return
    phone = message.text.strip()
    if not phone:
        safe_send(chat_id, "❌ Phone number cannot be empty.")
        _show_checker_settings(chat_id)
        return
    
    threading.Thread(target=login_thread_worker, args=(chat_id, phone), daemon=True).start()

def login_thread_worker(chat_id, phone):
    loop = asyncio.new_event_loop()
    try:
        asyncio.set_event_loop(loop)
        loop.run_until_complete(async_login_flow(chat_id, phone))
    finally:
        loop.close()

async def async_login_flow(chat_id, phone):
    safe_send(chat_id, f"⏳ Connecting Userbot to Telethon for *{phone}*...", parse_mode="Markdown")
    client = TelegramClient(StringSession(), API_ID, API_HASH)
    try:
        await client.connect()
        
        event = asyncio.Event()
        login_states[chat_id] = {"event": event, "input": None}
        
        try:
            sent_code = await client.send_code_request(phone)
            phone_code_hash = sent_code.phone_code_hash
        except Exception as e:
            safe_send(chat_id, f"❌ *Connection Error:* {e}", parse_mode="Markdown")
            _show_checker_settings(chat_id)
            return

        m = safe_send(chat_id, "💬 Enter the Telegram login verification code (OTP) sent to your app:")
        if m:
            bot.register_next_step_handler(m, process_login_input)
        
        # Wait for OTP input
        try:
            await asyncio.wait_for(event.wait(), timeout=120)
        except asyncio.TimeoutError:
            safe_send(chat_id, "⏰ Login timeout. Please try again.")
            _show_checker_settings(chat_id)
            return
            
        code = login_states[chat_id]["input"]
        event.clear()
        login_states[chat_id]["input"] = None
        
        try:
            await client.sign_in(phone, code, phone_code_hash=phone_code_hash)
        except SessionPasswordNeededError:
            m = safe_send(chat_id, "🔒 *This account has 2FA enabled.*\nEnter your Cloud Password:", parse_mode="Markdown")
            if m:
                bot.register_next_step_handler(m, process_login_input)
                
            try:
                await asyncio.wait_for(event.wait(), timeout=120)
            except asyncio.TimeoutError:
                safe_send(chat_id, "⏰ Login timeout. Please try again.")
                _show_checker_settings(chat_id)
                return
                
            password = login_states[chat_id]["input"]
            try:
                await client.sign_in(password=password)
            except Exception as e2fa:
                safe_send(chat_id, f"❌ 2FA login failed: {e2fa}")
                _show_checker_settings(chat_id)
                return
        except Exception as e:
            safe_send(chat_id, f"❌ Sign-in failed: {e}")
            _show_checker_settings(chat_id)
            return

        sess_str = client.session.save()
        u = ensure_user(chat_id)
        u["checker_session"] = sess_str
        u["checker_on"] = True
        save_db()
        safe_send(chat_id, "✅ *User session linked successfully!* Checker turned ON.", parse_mode="Markdown")
        _show_checker_settings(chat_id)

    except Exception as general_err:
        safe_send(chat_id, f"❌ Login error: {general_err}")
        _show_checker_settings(chat_id)
    finally:
        login_states.pop(chat_id, None)
        try:
            await client.disconnect()
        except:
            pass

def process_login_input(message):
    chat_id = message.chat.id
    if check_menu_click(message):
        login_states.pop(chat_id, None)
        return
    text = message.text.strip()
    if chat_id in login_states:
        login_states[chat_id]["input"] = text
        login_states[chat_id]["event"].set()

@bot.callback_query_handler(func=lambda c: c.data.startswith("copynum_"))
def cb_copynum(call):
    num = call.data.split("_", 1)[1]
    bot.answer_callback_query(call.id, f"Copied: +{num}", show_alert=False)

@bot.callback_query_handler(func=lambda c: c.data == "chk_noop")
def cb_chk_noop_fallback(call):
    bot.answer_callback_query(call.id)

@bot.callback_query_handler(func=lambda c: c.data == "back_main")
def cb_back_main(call):
    chat_id = call.message.chat.id
    try:
        bot.delete_message(chat_id, call.message.message_id)
    except:
        pass
    show_main_menu(chat_id)

# ══════════════════════════════════════════════
#  START
# ══════════════════════════════════════════════
if __name__ == "__main__":
    print("✅ Bot is running...")
    while True:
        try:
            bot.polling(none_stop=True, timeout=60, long_polling_timeout=60)
        except Exception as e:
            print(f"[Polling Error] {e} — restarting in 5s")
            time.sleep(5)
