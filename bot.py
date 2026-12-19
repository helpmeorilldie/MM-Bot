"""Neoro MM Bot. pip install -U aiogram
Copy .env.example to .env and fill it. Next to this file put: GCpfp.jpg (group photo) and QR.jpg (payment QR)."""
import asyncio, glob, html, json, logging, os, re, sqlite3
from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.filters import Command, CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (BotCommand, BotCommandScopeAllChatAdministrators, BotCommandScopeAllPrivateChats, CallbackQuery,
                           ChatAdministratorRights, ChatPermissions, FSInputFile, Message)
from aiogram.types import InlineKeyboardButton as Btn, InlineKeyboardMarkup as Markup

if os.path.exists(".env"):
    for ln in open(".env", encoding="utf-8"):
        if "=" in ln and not ln.lstrip().startswith("#"):
            k, v = ln.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"'))
env = lambda k, d="": os.environ.get(k, d)
OWNER = int(env("OWNER_ID"))
ADMINS = {OWNER} | {int(x) for x in env("ADMINS").replace(" ", "").split(",") if x}
FEES = sorted(((float(a), f) for a, f in (p.split(":") for p in env("FEES", "0:10,200:20,400:30").split(",") if ":" in p)), reverse=True)
COLORS = env("COLORED_BUTTONS", "0") == "1"
bot = Bot(env("BOT_TOKEN"), default=DefaultBotProperties(parse_mode="HTML"))
dp = Dispatcher()
GROUP = F.chat.type.in_({"group", "supergroup"})
DONE = ("COMPLETED", "REFUNDED", "CANCELLED", "INCOMPLETE")
PRE = ("OPEN", "AGREE1", "COUNTER", "AGREE2", "PAY")
EMO = {"deal": "📋", "buyer": "🛒", "seller": "💼", "mm": "🤝", "pay": "💳", "lock": "🔒", "ok": "✅", "no": "✖️",
       "warn": "⚠️", "proof": "📎", "done": "🏁", "tos": "📜", "money": "💰", "back": "↩️", "star": "⭐", "qr": "📥"}
CMDS = [("form", "Send the deal form"), ("pay", "Reply to the terms: ask the other side, then QR"),
        ("buyer", "Reply to a user: set as buyer"), ("seller", "Reply to a user: set as seller"),
        ("rcv", "Payment received, put on hold"), ("cancel", "Cancel the deal"), ("reset", "Clear buyer and seller"),
        ("lock", "Lock the chat"), ("newdeal", "Start a new deal")]

db = sqlite3.connect("mm2.db")
db.execute("CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT)")
db.execute("CREATE TABLE IF NOT EXISTS deals(id INTEGER PRIMARY KEY AUTOINCREMENT, chat INTEGER, data TEXT)")

def kvget(k):
    r = db.execute("SELECT v FROM kv WHERE k=?", (k,)).fetchone()
    return r[0] if r else None
def load(col, val):
    r = db.execute(f"SELECT id, chat, data FROM deals WHERE {col}=? ORDER BY id DESC", (val,)).fetchone()
    return {**json.loads(r[2]), "id": r[0], "chat": r[1]} if r else None
def upd(i, **kw):
    d = load("id", i)
    d.update(kw)
    with db: db.execute("UPDATE deals SET data=? WHERE id=?", (json.dumps(d), i))
    return d
def move(i, new, *old, **kw):
    return upd(i, status=new, **kw) if load("id", i)["status"] in old else None

esc = lambda x: html.escape(str(x or "—"))
tag = lambda p: (f'<a href="tg://user?id={p[0]}">{esc(p[1])}</a>' + (f" (@{p[2]})" if len(p) > 2 and p[2] else "")) if p else "—"
rs = lambda x: f"₹{x:,.2f}"
at = lambda: "@" + env("CONTACT").lstrip("@")
def ids(d): return {r: (d.get(r) or [0])[0] for r in ("buyer", "seller")}
def e(k):
    i = kvget("e:" + k)
    return f'<tg-emoji emoji-id="{i}">{EMO[k]}</tg-emoji>' if i else EMO[k]
def box(title, body, ek="deal", foot=False):
    return f"<b>{e(ek)} {title}</b>\n\n{body}" + (f"\n\n<i>{esc(env('GC_NAME'))}</i>" if foot and env("FOOTER", "1") == "1" else "")
def btn(t, data, style=None, ek=None):
    i = kvget("e:" + ek) if ek else None
    return Btn(text=t if i or not ek else f"{EMO[ek]} {t}", callback_data=data, style=style if COLORS else None, icon_custom_emoji_id=i)
kb = lambda *rows: Markup(inline_keyboard=list(rows))
def fee_for(a):
    for low, f in FEES:
        if a >= low: return round(a * float(f[:-1]) / 100 if f.endswith("%") else float(f), 2)
    return 0.0

def number(s, strict):
    p = (r"(?:₹|rs\.?|inr)\s*(\d[\d,]*(?:\.\d+)?)\s*(k\b)?|(\d[\d,]*(?:\.\d+)?)\s*(k\b)?\s*(?:₹|rs\b|inr\b|/-)"
         if strict else r"(\d[\d,]*(?:\.\d+)?)\s*(k\b)?")
    n = re.search(p, s or "", re.I)
    if not n: return None
    g = [x for x in n.groups() if x]
    v = float(g[0].replace(",", "")) * (1000 if len(g) > 1 else 1)
    return v if 0 < v < 1e9 else None

def pick_amount(text, arg=""):
    """Argument first, then a ₹ amount, else the biggest round number (20 300 -> 300)."""
    if n := number(arg, False) or number(text, True): return n
    nums = [float(x.replace(",", "")) for x in re.findall(r"\d[\d,]*(?:\.\d+)?", text) if len(re.sub(r"\D", "", x)) < 7]
    nums = [n for n in nums if n > 0]
    return max([n for n in nums if n % 10 == 0] or nums) if nums else None

async def kill(chat, mid):
    try: await bot.delete_message(chat, mid)
    except Exception: pass

async def say(d, text, markup=None, keep=False, file=None, kind="photo"):
    """One message at a time: the previous temporary message is removed."""
    if t := load("id", d["id"]).get("tmp"): await kill(d["chat"], t)
    m = (await {"photo": bot.send_photo, "document": bot.send_document, "video": bot.send_video}[kind](d["chat"], file, caption=text, reply_markup=markup)
         if file else await bot.send_message(d["chat"], text, reply_markup=markup))
    upd(d["id"], tmp=None if keep else m.message_id)
    return m

# ---------- private chat and Manage Bot ----------
class Emo(StatesGroup):
    wait = State()

@dp.message(Command("start", "manage"), F.chat.type == "private")
async def start(m: Message):
    if m.from_user.id not in ADMINS: return await visitor(m)
    me = await bot.me()
    url = (f"https://t.me/{me.username}?startgroup=true&admin=change_info+delete_messages+restrict_members"
           "+invite_users+pin_messages+manage_tags")
    await m.answer(box("MM PANEL", f"<blockquote>{esc(env('SERVICE_NAME'))}</blockquote>Tap <b>Create deal group</b>, then choose "
                       "<i>New Group</i> in Telegram's list.", "mm"),
                   reply_markup=kb([Btn(text="➕ Create deal group", url=url, style="success" if COLORS else None)],
                                   [btn("Manage Bot", "mg:home", "primary", "star")]))

async def visitor(m):
    await m.answer(f"Thank you for visiting <b>{esc(env('SERVICE_NAME'))}</b>.\n"
                   "We provide assistance with secure GC creation.\n"
                   "For further details, please reach out through the contact below.\n\nHave a pleasant day!",
                   reply_markup=kb([Btn(text="📞 Contact MM", url="https://t.me/" + env("CONTACT").lstrip("@"),
                                        style="primary" if COLORS else None)]))

@dp.callback_query(F.data.startswith("mg:"))
async def manage(c: CallbackQuery):
    if c.from_user.id != OWNER: return await c.answer("Owner only", show_alert=True)
    page, back = c.data[3:], [btn("Back", "mg:home", None, "back")]
    rows = [[btn("Stats", "mg:stats", None, "deal"), btn("Setup check", "mg:check", None, "ok")],
            [btn("Premium emojis", "mg:emoji", None, "star"), btn("Commands", "mg:cmds", None, "mm")]]
    text = box("MANAGE BOT", "<blockquote>Choose a section.</blockquote>", "star")
    if page == "stats":
        n = {}
        for (data,) in db.execute("SELECT data FROM deals"):
            s = json.loads(data)["status"]
            n[s] = n.get(s, 0) + 1
        text, rows = box("STATS", f"Deals  <code>{sum(n.values())}</code>\n" + "\n".join(f"{k.title()}  <code>{v}</code>" for k, v in n.items()), "deal"), [back]
    elif page == "check":
        ok = lambda x: "✅" if x else "❌"
        items = [("Bot token", env("BOT_TOKEN")), ("UPI ID", env("UPI_ID")), ("Payee", env("PAYEE")), ("QR image", glob.glob("QR.*")),
                 ("Group photo", glob.glob("GCpfp.*")), ("Vouch channel", env("VOUCH_CHANNEL")), ("Record channel", env("BACKUP_CHANNEL")),
                 ("TOS link", env("TOS_URL"))]
        fees = " · ".join(f"{int(a)}+ ₹{f}" for a, f in sorted(FEES))
        text, rows = box("SETUP CHECK", "\n".join(f"{ok(v)} {k}" for k, v in items) + f"\n\n<b>Fees</b>\n<code>{fees}</code>", "ok"), [back]
    elif page == "emoji":
        b = [btn(k, f"emo:{k}", None, k) for k in EMO]
        text, rows = box("PREMIUM EMOJIS", "<blockquote>Pick a slot, then send a message with a premium emoji.</blockquote>", "star"), [b[i:i + 3] for i in range(0, len(b), 3)] + [back]
    elif page == "cmds":
        text, rows = box("COMMANDS", "\n".join(f"<code>/{c}</code>  {t}" for c, t in CMDS), "mm"), [back]
    await c.message.edit_text(text, reply_markup=kb(*rows))
    await c.answer()

@dp.callback_query(F.data.startswith("emo:"))
async def emo_pick(c: CallbackQuery, state: FSMContext):
    await state.set_state(Emo.wait)
    await state.update_data(key=c.data[4:])
    await c.message.answer(f"Send the premium emoji for <b>{c.data[4:]}</b>, or <code>reset</code>.")
    await c.answer()

@dp.message(Emo.wait, F.chat.type == "private")
async def emo_save(m: Message, state: FSMContext):
    k = (await state.get_data())["key"]
    got = [x.custom_emoji_id for x in m.entities or [] if x.type == "custom_emoji"]
    with db:
        if got: db.execute("INSERT OR REPLACE INTO kv VALUES(?,?)", ("e:" + k, got[0]))
        elif (m.text or "").lower() == "reset": db.execute("DELETE FROM kv WHERE k=?", ("e:" + k,))
        else: return await m.answer("No premium emoji found. Try again.")
    await state.clear()
    await m.answer("✅ Saved", reply_markup=kb([btn("Back to panel", "mg:emoji", None, "back")]))

@dp.message(F.chat.type == "private")
async def anything(m: Message):
    if m.from_user.id not in ADMINS: await visitor(m)

# ---------- group setup ----------
def card(d):
    return ("<b>Hey. Please state the terms of the deal.</b>\n\n• What is the deal?\n• Who is the buyer/seller?\n"
            "• What is the agreed price?\n• Include any other relevant information\n\n"
            f"{e('buyer')} <b>Buyer</b>   {tag(d.get('buyer'))}\n{e('seller')} <b>Seller</b>   {tag(d.get('seller'))}")

def form_kb(d):
    i = d["id"]
    t = Btn(text=f"{EMO['tos']} TOS", url=env("TOS_URL")) if env("TOS_URL") else btn("TOS", f"tos:{i}", None, "tos")
    return kb([btn("Buyer", f"role:buyer:{i}", "primary", "buyer"), btn("Seller", f"role:seller:{i}", "success", "seller")], [t])

async def show(d):
    if d.get("card") and d["status"] == "OPEN":
        try: await bot.edit_message_text(card(d), chat_id=d["chat"], message_id=d["card"], reply_markup=form_kb(d))
        except Exception: pass

async def send_form(d):
    if d.get("card"): await kill(d["chat"], d["card"])
    m = await bot.send_message(d["chat"], card(d), reply_markup=form_kb(d))
    upd(d["id"], card=m.message_id)

async def rename(d):
    head = {"COMPLETED": "✅ COMPLETED", "INCOMPLETE": "⏸ INCOMPLETE"}.get(d["status"], "DEAL")
    if d["status"] in ("HOLD", "ASK", "DISPUTE"): head = f"🔒 HOLDING (₹{d['amount']:,.0f})"
    try: await bot.set_chat_title(d["chat"], f"{head} #{d['id']:04} | {env('GC_NAME', 'MM Service')}"[:128])
    except Exception as x: logging.warning("title: %s", x)

async def lock(d, on):
    names = ("send_messages send_audios send_documents send_photos send_videos send_video_notes send_voice_notes "
             "send_polls send_other_messages add_web_page_previews").split()
    try: await bot.set_chat_permissions(d["chat"], ChatPermissions(**{f"can_{n}": not on for n in names}))
    except Exception as x: logging.warning("lock: %s", x)

async def set_tag(chat, uid, t):
    try: await bot.set_chat_member_tag(chat, uid, t)
    except Exception:
        try: await bot.set_chat_administrator_custom_title(chat, uid, t)
        except Exception as x: logging.info("tag %s: %s", t, x)

async def new_deal(chat, mm_id):
    with db:
        i = db.execute("INSERT INTO deals(chat, data) VALUES(?,?)", (chat, '{"status": "OPEN"}')).lastrowid
    d = load("id", i)
    await lock(d, False)
    await rename(d)
    if pic := glob.glob("GCpfp.*"):
        try: await bot.set_chat_photo(chat, FSInputFile(pic[0]))
        except Exception as x: logging.warning("photo: %s", x)
    await set_tag(chat, mm_id, "Middle Man")
    await set_tag(chat, (await bot.me()).id, "MM Bot")

@dp.my_chat_member(GROUP)
async def added(ev):
    new, old = ev.new_chat_member.status, ev.old_chat_member.status
    if new not in ("member", "administrator"): return
    if ev.from_user.id not in ADMINS:
        if old in ("left", "kicked"): await bot.leave_chat(ev.chat.id)
        return
    if new == "member":
        return await bot.send_message(ev.chat.id, box("MAKE ME ADMIN", "<blockquote>Needed: change info, delete and pin messages, "
                                                    "restrict members, manage tags.</blockquote>", "warn"))
    if not load("chat", ev.chat.id):
        await new_deal(ev.chat.id, ev.from_user.id)
        try:
            link = await bot.export_chat_invite_link(ev.chat.id)
            await bot.send_message(ev.from_user.id, box("GC READY", f"<b>{esc(ev.chat.title)}</b>\n<code>{link}</code>\n"
                                                      "Copy it and send it to the buyer and seller.", "mm"))
        except Exception as x: logging.warning("link: %s", x)

@dp.message(GROUP, F.pinned_message)
async def pinned(m: Message):
    d = load("chat", m.chat.id)
    if d and d["status"] == "HOLD": upd(d["id"], pin_sig=m.message_id)  # kept until release or refund is chosen
    else: await kill(m.chat.id, m.message_id)

@dp.message(GROUP, F.new_chat_title | F.new_chat_photo | F.delete_chat_photo | F.left_chat_member)
async def clean_service(m: Message): await kill(m.chat.id, m.message_id)

@dp.message(GROUP, F.new_chat_members)
async def joined(m: Message):
    await kill(m.chat.id, m.message_id)
    d = load("chat", m.chat.id)
    if not d or d.get("full") or await bot.get_chat_member_count(m.chat.id) < 4: return
    upd(d["id"], full=True)
    try: await bot.export_chat_invite_link(m.chat.id)  # new link, the old one stops working
    except Exception as x: logging.warning("link: %s", x)
    url = env("TOS_URL")
    await say(d, box("WELCOME", f"<b>{esc(env('SERVICE_NAME'))}</b>\n{esc(env('ABOUT'))}\n\n"
                     "<blockquote>The invite link is now closed. Nobody else can join.</blockquote>", "mm", True),
              kb([Btn(text=f"{EMO['tos']} Deal TOS", url=url)]) if url else None, keep=True)

@dp.message(F.migrate_to_chat_id)
async def migrated(m: Message):
    with db: db.execute("UPDATE deals SET chat=? WHERE chat=?", (m.migrate_to_chat_id, m.chat.id))

@dp.callback_query(F.data.startswith("tos:"))
async def tos(c: CallbackQuery):
    t = env("TOS").replace("\\n", "\n")
    if len(t) <= 190: return await c.answer(t, show_alert=True)
    await c.answer()
    await say(load("id", int(c.data[4:])), box("TOS", f"<blockquote expandable>{esc(t)}</blockquote>", "tos"))

# ---------- roles ----------
async def assign(d, r, u):
    """Sets a role. If the person held the other role, the two roles swap."""
    o = "seller" if r == "buyer" else "buyer"
    d = load("id", d["id"])
    ch = {r: list(u)}
    if d.get(o) and d[o][0] == u[0]: ch[o] = d.get(r)
    d = upd(d["id"], **ch)
    for k in (r, o):
        if d.get(k): await set_tag(d["chat"], d[k][0], k.title())
    await show(d)

async def register(d, r, user):
    o = "seller" if r == "buyer" else "buyer"
    if user.id in ADMINS: return "Admins cannot take a role. Reply to a member with /buyer or /seller."
    if d["status"] != "OPEN": return "The form is closed."
    if d.get(r) and d[r][0] == user.id: return f"You are already the {r}."
    if d.get(o) and d[o][0] == user.id:
        return await say(d, box("CHANGE ROLE", f"{tag((user.id, user.full_name, user.username))}, switch to <b>{r}</b>?", "warn"),
                         kb([btn("Yes", f"sw:{r}:{user.id}:{d['id']}", "success", "ok"), btn("No", f"sw:no:{user.id}:{d['id']}", "danger", "no")])) and None
    if d.get(r): return f"The {r} is already registered."
    await assign(d, r, (user.id, user.full_name, user.username))

@dp.callback_query(F.data.startswith("role:"))
async def role(c: CallbackQuery):
    _, r, i = c.data.split(":")
    if err := await register(load("id", int(i)), r, c.from_user): return await c.answer(err, show_alert=True)
    await c.answer()

@dp.callback_query(F.data.startswith("sw:"))
async def swap(c: CallbackQuery):
    _, r, uid, i = c.data.split(":")
    d = load("id", int(i))
    if c.from_user.id != int(uid): return await c.answer("This is not for you.", show_alert=True)
    await c.answer()
    await kill(d["chat"], c.message.message_id)
    if r != "no" and d["status"] == "OPEN": await assign(d, r, (c.from_user.id, c.from_user.full_name, c.from_user.username))

@dp.message(GROUP, Command("buyer", "seller", prefix="/.", ignore_case=True))
async def role_cmd(m: Message, command: CommandObject):
    d, p = load("chat", m.chat.id), m.reply_to_message
    if not d or not m.from_user: return
    await kill(m.chat.id, m.message_id)
    if m.from_user.id in ADMINS and p and p.from_user and not p.from_user.is_bot:
        if d["status"] == "OPEN": await assign(d, command.command.lower(), (p.from_user.id, p.from_user.full_name, p.from_user.username))
    elif err := await register(d, command.command.lower(), m.from_user):
        await say(d, box("NOTE", err, "warn"))

# ---------- admin commands ----------
def qr_file(): return (glob.glob("QR.*") or [None])[0]

async def send_pay(d):
    i = d["id"]
    if not qr_file(): return await say(d, box("NOTE", "Put your QR image next to bot.py as <code>QR.jpg</code> or <code>QR.png</code>.", "warn"))
    d = upd(i, status="PAY", fee=fee_for(d["amount"]))  # always recalculated, so a new /pay changes the price
    total = d["amount"] + d["fee"]
    await say(d, box(f"PAYMENT INSTRUCTIONS · #{i:04}", (
        f"<blockquote>{esc(d['terms'])}</blockquote>\n{e('buyer')} {tag(d['buyer'])}  {e('seller')} {tag(d['seller'])}\n\n"
        f"Amount  <code>{rs(d['amount'])}</code>\nMM fee  <code>{rs(d['fee'])}</code>\n<b>Total  <code>{rs(total)}</code></b>\n\n"
        f"Pay to <b>{esc(env('PAYEE'))}</b>\nUPI  <code>{esc(env('UPI_ID'))}</code>\n\n"
        f"<b>{e('tos')} TOS</b>\n<blockquote expandable>{esc(env('TOS'))}</blockquote>"), "pay", True), file=FSInputFile(qr_file()))

def agree_kb(i): return kb([btn("Agree", f"ag:yes:{i}", "success", "ok"), btn("Refuse", f"ag:no:{i}", "danger", "no")])

@dp.message(GROUP, Command("pay", "form", "rcv", "rcvd", "received", "cancel", "reset", "newdeal", "lock", prefix="/.", ignore_case=True))
async def admin_cmd(m: Message, command: CommandObject):
    d = load("chat", m.chat.id)
    if not d or not m.from_user or m.from_user.id not in ADMINS: return
    cmd, arg, i, r, st = command.command.lower(), command.args or "", d["id"], m.reply_to_message, d["status"]
    await kill(m.chat.id, m.message_id)
    warn = lambda t: say(d, box("NOTE", t, "warn"))
    if cmd == "newdeal" and st in DONE: await new_deal(m.chat.id, m.from_user.id)
    elif cmd == "lock": await lock(d, True)
    elif cmd == "form" and st == "OPEN": await send_form(d)
    elif cmd == "reset" and st == "OPEN": await show(upd(i, buyer=None, seller=None))
    elif cmd == "cancel" and move(i, "CANCELLED", *PRE):
        await say(d, box(f"DEAL #{i:04} CANCELLED", "No payment is expected.", "no"), keep=True)
    elif cmd == "pay" and st in PRE:
        if not r and not arg and st == "PAY": return await send_pay(d)
        src = r if r and (r.text or r.caption) else None
        text = (src.text or src.caption) if src else d.get("terms")
        if not text: return await warn("Reply to the filled form with <code>/pay</code>")
        if not (d.get("buyer") and d.get("seller")): return await warn("Set the buyer and seller first (<code>/buyer</code>, <code>/seller</code>).")
        who = ({v: k for k, v in ids(d).items()}.get(src.from_user.id) if src else d.get("who1"))
        if not who: return await warn("That message is not from the buyer or seller.")
        if re.search(r"\$|usd|usdt|€|eur|£", text, re.I) and not arg: return await warn("INR only. Use <code>/pay 1500</code>")
        if not (amount := pick_amount(text, arg)): return await warn("Amount not found. Use <code>/pay 1500</code>")
        o = "seller" if who == "buyer" else "buyer"
        d = upd(i, status="AGREE1", terms=text[:400], amount=amount, who1=who, who2=o)
        await say(d, box("DO YOU AGREE?", f"{tag(d[o])}, {tag(d[who])} stated:\n<blockquote>{esc(d['terms'])}</blockquote>"
                         f"Price  <code>{rs(amount)}</code>", "deal"), agree_kb(i))
    elif cmd in ("rcv", "rcvd", "received") and (d := move(i, "HOLD", "PAY")):
        file = kind = None
        note = ""
        if r:
            kind, file = ("photo", r.photo[-1].file_id) if r.photo else ("document", r.document.file_id) if r.document else (None, None)
            if r.text or r.caption: note = f"\n<b>Reference</b>\n<blockquote>{esc((r.text or r.caption)[:300])}</blockquote>"
            await kill(m.chat.id, r.message_id)
        m2 = await say(d, box("PAYMENT ON HOLD", (
            f"<blockquote>{rs(d['amount'])} · {esc(d['terms'][:120])}</blockquote>Payment received and held securely by the middleman.\nContinue the deal in DM, then the buyer chooses below.\n"
            f"{e('buyer')} {tag(d['buyer'])}  {e('seller')} {tag(d['seller'])}{note}"), "lock", True),
            kb([btn("Release", f"act:release:{i}", "success", "ok"), btn("Refund", f"act:refund:{i}", "danger", "back")]),
            keep=True, file=file, kind=kind or "photo")
        upd(i, hold=m2.message_id)
        await rename(d)
        try:
            await bot.unpin_all_chat_messages(m.chat.id)
            await m2.pin(disable_notification=True)
        except Exception as x: logging.warning("pin: %s", x)

@dp.callback_query(F.data.startswith("ag:"))
async def agree(c: CallbackQuery):
    _, a, i = c.data.split(":")
    d = load("id", int(i))
    if d["status"] not in ("AGREE1", "AGREE2"): return await c.answer("Not available now.", show_alert=True)
    who = d["who2"] if d["status"] == "AGREE1" else d["who1"]
    if c.from_user.id != ids(d)[who]: return await c.answer(f"Only the {who} can answer.", show_alert=True)
    await c.answer()
    await kill(d["chat"], c.message.message_id)
    if a == "yes": return await send_pay(d)
    if d["status"] == "AGREE1":
        d = upd(d["id"], status="COUNTER")
        return await say(d, box("YOUR CONDITION", f"{tag(d[who])}, please send your condition here.", "proof"))
    d = upd(d["id"], status="INCOMPLETE")
    await rename(d)
    await lock(d, True)
    await say(d, box("NO AGREEMENT", "Please decide in DM and agree on a mutual condition first.\nThis chat is locked as incomplete.", "warn", True), keep=True)

# ---------- hold, release, refund, dispute ----------
def qr_ask(d, extra=""):
    upd(d["id"], asked=True)
    return box("SEND YOUR QR", f"{extra}{tag(d[d['to']])}, send your UPI QR or UPI ID here.", "qr")

@dp.callback_query(F.data.startswith("act:"))
async def act(c: CallbackQuery):
    _, a, i = c.data.split(":")
    d, u = load("id", int(i)), c.from_user.id
    no = lambda t: c.answer(t, show_alert=True)
    if not d: return await no("Deal not found.")
    pid, st, i, markup = ids(d), d["status"], d["id"], None
    if a in ("release", "refund"):
        if u != pid["buyer"]: return await no("Only the buyer can use this.")
        if not (d := move(i, "ASK", "HOLD", choice=a)): return await no(f"Not available now ({st}).")
        if d.get("pin_sig"): await kill(d["chat"], d["pin_sig"])  # pinned notice goes now
        try: await bot.unpin_chat_message(d["chat"], d.get("hold"))
        except Exception: pass
        text = box(f"BUYER ASKS: {a.upper()}", f"{tag(d['seller'])}, do you agree?", "buyer")
        markup = kb([btn("Confirm", f"act:confirm:{i}", "success", "ok")], [btn("Refuse", f"act:refuse:{i}", "danger", "no")])
    elif a in ("confirm", "refuse"):
        if u != pid["seller"]: return await no("Only the seller can use this.")
        if st != "ASK": return await no(f"Not available now ({st}).")
        if a == "confirm":
            d = move(i, "PAYOUT", "ASK", to="seller" if d["choice"] == "release" else "buyer")
            text = qr_ask(d)
        else:
            d = move(i, "DISPUTE", "ASK", proofs=0)
            text = box("REFUSED", f"{tag(d['seller'])}, send your proofs here.\n<blockquote>MM decides after checking.</blockquote>", "warn")
            markup = kb([btn("Refund buyer", f"act:back:{i}", "danger", "back")])
    elif a in ("protect", "back"):
        if u not in ADMINS: return await no("Only the middleman can use this.")
        if st != "DISPUTE": return await no(f"Not available now ({st}).")
        if a == "protect" and not d.get("proofs"): return await no("No proof from the seller yet.")
        d = move(i, "PAYOUT", "DISPUTE", to="seller" if a == "protect" else "buyer")
        text = qr_ask(d, f"MM decided for the {d['to']}.\n")
    else:
        if u not in ADMINS: return await no("Only the middleman can use this.")
        final = "COMPLETED" if d.get("to") == "seller" else "REFUNDED"
        if not d.get("got_qr"): return await no("The receiver has not sent a QR yet.")
        if not (d := move(i, final, "PAYOUT")): return await no("Not available now.")
        await c.answer("Done")
        await kill(d["chat"], c.message.message_id)
        await rename(d)
        await say(d, box(f"DEAL #{i:04} {final}", f"<blockquote>{rs(d['amount'])} · {esc(d['terms'][:120])}</blockquote>", "done", True), keep=True)
        if env("BACKUP_CHANNEL"):
            try: await bot.send_message(env("BACKUP_CHANNEL"), box(f"RECORD #{i:04}", f"{final} · <code>{rs(d['amount'])}</code> · fee <code>{rs(d['fee'])}</code>\n{tag(d['buyer'])} → {tag(d['seller'])}"))
            except Exception as x: logging.warning("record: %s", x)
        if final == "REFUNDED": return await lock(d, True)
        return await say(d, box("VOUCH TIME", f"{tag(d['buyer'])} {tag(d['seller'])}\nBoth of you, please send this message:\n"
                                f"<code>Vouch {at()} MM'd{vouch_usd(d)}</code>", "star"), keep=True)
    await c.answer()
    if st in ("HOLD", "DISPUTE"): await c.message.edit_reply_markup(reply_markup=None)
    await rename(d)
    await say(d, text, markup)

def vouch_usd(d): return f" ${d['amount'] / 100:g}" if d["amount"] > 300 else ""  # 1 dollar = 100 INR

# ---------- messages: counter terms, proofs, QR, vouches ----------
@dp.message(GROUP)
async def group_msg(m: Message):
    d = load("chat", m.chat.id)
    if not d or not m.from_user or m.from_user.is_bot: return
    i, u, text, p, st = d["id"], m.from_user.id, m.text or m.caption or "", ids(d), d["status"]
    if st == "COUNTER" and text and u == p[d["who2"]]:
        d = upd(i, status="AGREE2", terms=text[:400], amount=pick_amount(text) or d["amount"])
        await say(d, box("DO YOU AGREE?", f"{tag(d[d['who1']])}, {tag(d[d['who2']])} answered:\n<blockquote>{esc(d['terms'])}</blockquote>"
                         f"Price  <code>{rs(d['amount'])}</code>", "deal"), agree_kb(i))
    elif st == "DISPUTE" and u == p["seller"] and (text or m.photo or m.document or m.video):
        if d.get("proof_msg"):  # older proof loses its buttons
            try: await bot.edit_message_reply_markup(chat_id=m.chat.id, message_id=d["proof_msg"], reply_markup=None)
            except Exception: pass
        note = f"\n<blockquote>{esc(text[:600])}</blockquote>" if text else ""
        file, kind = ((m.photo[-1].file_id, "photo") if m.photo else (m.document.file_id, "document") if m.document
                      else (m.video.file_id, "video") if m.video else (None, "photo"))
        m2 = await say(d, box("SELLER'S PROOF", f"{tag(d['seller'])}{note}\n\nMM, please review and decide.", "proof"),
                       kb([btn("Protected", f"act:protect:{i}", "primary", "lock")], [btn("Refund buyer", f"act:back:{i}", "danger", "back")]),
                       keep=True, file=file, kind=kind)
        upd(i, proofs=d.get("proofs", 0) + 1, proof_msg=m2.message_id)
        await kill(m.chat.id, m.message_id)
    elif st == "PAYOUT" and d.get("asked") and not d.get("got_qr") and u == p[d["to"]]:
        upi = re.search(r"[\w.\-]+@\w+", text)
        if not (m.photo or m.document or upi): return
        upd(i, got_qr=True)
        body = box("PAYOUT", f"Pay {tag(d[d['to']])}  <code>{rs(d['amount'])}</code>\n<i>{d['to'].title()} · deal #{i:04}</i>"
                   + (f"\nUPI  <code>{esc(upi[0])}</code>" if upi and not (m.photo or m.document) else ""), "money", True)
        file, kind = (m.photo[-1].file_id, "photo") if m.photo else (m.document.file_id, "document") if m.document else (None, "photo")
        await say(d, body, kb([btn("Paid", f"act:paid:{i}", "success", "money")]), keep=True, file=file, kind=kind)
        await kill(m.chat.id, m.message_id)
    elif st == "COMPLETED" and not d.get("locked") and u in p.values() and "vouch" in text.lower():
        r = "buyer" if u == p["buyer"] else "seller"
        if at().lower() not in text.lower() or (vouch_usd(d) and "$" not in text):
            return await say(d, box("CHECK YOUR VOUCH", f"Please send exactly:\n<code>Vouch {at()} MM'd{vouch_usd(d)}</code>", "warn"))
        d = upd(i, vouches={**d.get("vouches", {}), r: m.message_id})
        if len(d["vouches"]) < 2: return
        upd(i, locked=True)
        try:  # forwarded as they are, with the sender's name visible
            for mid in d["vouches"].values(): await bot.forward_message(env("VOUCH_CHANNEL"), m.chat.id, mid)
        except Exception as x: await bot.send_message(OWNER, f"⚠️ Vouch forward failed: {esc(x)}")
        await say(d, box("THANK YOU", "Vouches are posted. This chat is now locked.", "lock", True), keep=True)
        await lock(d, True)

async def backups():
    while True:
        await asyncio.sleep(3 * 3600)
        if env("BACKUP_CHANNEL"):
            try:
                copy = sqlite3.connect("backup.db")
                db.backup(copy)
                copy.close()
                await bot.send_document(env("BACKUP_CHANNEL"), FSInputFile("backup.db"))
            except Exception as x: logging.warning("backup: %s", x)

async def main():
    logging.basicConfig(level=logging.INFO)
    try:
        await bot.set_my_default_administrator_rights(ChatAdministratorRights(
            is_anonymous=False, can_manage_chat=True, can_delete_messages=True, can_manage_video_chats=False,
            can_restrict_members=True, can_promote_members=False, can_change_info=True, can_invite_users=True,
            can_post_stories=False, can_edit_stories=False, can_delete_stories=False, can_pin_messages=True,
            can_manage_tags=True), for_channels=False)
        await bot.set_my_commands([BotCommand(command=c, description=t) for c, t in CMDS], scope=BotCommandScopeAllChatAdministrators())
        await bot.set_my_commands([BotCommand(command="start", description="Open the panel"),
                                   BotCommand(command="manage", description="Manage the bot")], scope=BotCommandScopeAllPrivateChats())
    except Exception as x: logging.warning("setup: %s", x)
    task = asyncio.create_task(backups())
    await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())

if __name__ == "__main__":
    asyncio.run(main())
