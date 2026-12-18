"""Neoro MM Bot. pip install -U aiogram "qrcode[pil]"
Copy .env.example to .env and fill it. Put the group photo next to this file as GCpfp.jpg (or .png)."""
import asyncio, glob, html, io, json, logging, os, re, sqlite3
import qrcode
from urllib.parse import quote
from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import BufferedInputFile, CallbackQuery, FSInputFile, Message
from aiogram.types import InlineKeyboardButton as Btn, InlineKeyboardMarkup as Markup

if os.path.exists(".env"):
    for ln in open(".env", encoding="utf-8"):
        if "=" in ln and not ln.lstrip().startswith("#"):
            k, v = ln.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"'))
env = lambda k, d="": os.environ.get(k, d)
OWNER = int(env("OWNER_ID"))
ADMINS = {OWNER} | {int(x) for x in env("ADMINS").replace(" ", "").split(",") if x}
FEES = sorted(((float(a), f) for a, f in (p.split(":") for p in env("FEES").split(",") if ":" in p)), reverse=True)
COLORS = env("COLORED_BUTTONS", "1") == "1"
bot = Bot(env("BOT_TOKEN"), default=DefaultBotProperties(parse_mode="HTML"))
dp = Dispatcher()
GROUP = F.chat.type.in_({"group", "supergroup"})
DONE = ("COMPLETED", "REFUNDED", "CANCELLED")
EMO = {"deal": "📋", "buyer": "🛒", "seller": "💼", "mm": "🤝", "pay": "💳", "lock": "🔒", "ok": "✅", "no": "✖️",
       "warn": "⚠️", "proof": "📎", "done": "🏁", "tos": "📜", "money": "💰", "back": "↩️", "star": "⭐", "qr": "📥"}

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
tag = lambda p: f'<a href="tg://user?id={p[0]}">{esc(p[1])}</a>' if p else "—"
rs = lambda x: f"₹{x:,.2f}"
def e(k):
    i = kvget("e:" + k)
    return f'<tg-emoji emoji-id="{i}">{EMO[k]}</tg-emoji>' if i else EMO[k]
def btn(t, data, style=None, ek=None):
    i = kvget("e:" + ek) if ek else None
    return Btn(text=t if i or not ek else f"{EMO[ek]} {t}", callback_data=data,
               style=style if COLORS else None, icon_custom_emoji_id=i)
kb = lambda *rows: Markup(inline_keyboard=list(rows))

def fee_for(a):
    for low, f in FEES:
        if a >= low:
            return round(a * float(f[:-1]) / 100 if f.endswith("%") else float(f), 2)
    return 0.0

async def kill(chat, mid):
    try: await bot.delete_message(chat, mid)
    except Exception: pass

async def say(d, text, markup=None, keep=False, photo=None):
    """Sends one message and removes the previous temporary one, so the chat stays clean."""
    if t := load("id", d["id"]).get("tmp"):
        await kill(d["chat"], t)
    m = (await bot.send_photo(d["chat"], photo, caption=text, reply_markup=markup) if photo
         else await bot.send_message(d["chat"], text, reply_markup=markup))
    upd(d["id"], tmp=None if keep else m.message_id)
    return m

# ---------- private chat ----------
class Emo(StatesGroup):
    wait = State()

@dp.message(Command("start", "manage"), F.chat.type == "private")
async def start(m: Message):
    if m.from_user.id not in ADMINS:
        return await visitor(m)
    me = await bot.me()
    url = (f"https://t.me/{me.username}?startgroup=true&admin=change_info+pin_messages+delete_messages"
           "+invite_users+manage_tags")
    await m.answer(f"<b>MM Panel</b>\n<blockquote>{esc(env('SERVICE_NAME'))}</blockquote>",
                   reply_markup=kb([Btn(text="➕ Add to group", url=url, style="success" if COLORS else None)],
                                   [btn("Manage Bot", "manage", "primary", "star")]))

async def visitor(m):
    await m.answer(f"Thank you for visiting <b>{esc(env('SERVICE_NAME'))}</b>.\n"
                   "We provide assistance with secure GC creation.\n"
                   "For further details, please reach out through the contact below.\n\nHave a pleasant day!",
                   reply_markup=kb([Btn(text="📞 Contact MM", url="https://t.me/" + env("CONTACT").lstrip("@"),
                                        style="primary" if COLORS else None)]))

@dp.callback_query(F.data == "manage")
async def manage(c: CallbackQuery):
    if c.from_user.id != OWNER:
        return await c.answer("Owner only", show_alert=True)
    b = [btn(k, f"emo:{k}", None, k) for k in EMO]
    await c.message.edit_text("<b>Premium emojis</b>\n<blockquote>Pick a slot, then send a message "
                              "with a premium emoji.</blockquote>", reply_markup=kb(*[b[i:i + 3] for i in range(0, len(b), 3)]))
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
    ids = [x.custom_emoji_id for x in m.entities or [] if x.type == "custom_emoji"]
    with db:
        if ids: db.execute("INSERT OR REPLACE INTO kv VALUES(?,?)", ("e:" + k, ids[0]))
        elif (m.text or "").lower() == "reset": db.execute("DELETE FROM kv WHERE k=?", ("e:" + k,))
        else: return await m.answer("No premium emoji found. Try again.")
    await state.clear()
    await m.answer("✅ Saved")

@dp.message(F.chat.type == "private")
async def anything(m: Message):
    if m.from_user.id not in ADMINS:
        await visitor(m)

# ---------- form card ----------
def card(d):
    a, miss = d.get("amount"), not (d.get("about") and d.get("amount"))
    t = f"<b>{e('deal')} DEAL FORM · #{d['id']:04}</b>\n\n"
    if miss:
        t += "<b>Send the form like this</b>\n<pre>Deal is about: \nDeal amount: \nAny condition: </pre>\n"
    t += (f"<b>Deal is about</b>\n<blockquote>{esc(d.get('about'))}</blockquote>\n"
          f"<b>Deal amount</b>  <code>{rs(a) if a else '—'}</code>\n"
          f"<b>Any condition</b>\n<blockquote>{esc(d.get('cond'))}</blockquote>\n"
          f"{e('buyer')} <b>Buyer</b>  {tag(d.get('buyer'))}\n{e('seller')} <b>Seller</b>  {tag(d.get('seller'))}")
    return t

def form_kb(d):
    i = d["id"]
    return kb([btn("Buyer", f"role:buyer:{i}", "primary", "buyer"), btn("Seller", f"role:seller:{i}", "success", "seller")],
              [btn("TOS", f"tos:{i}", None, "tos")])

async def show(d):
    if d.get("card") and d["status"] == "OPEN":
        try: await bot.edit_message_text(card(d), chat_id=d["chat"], message_id=d["card"], reply_markup=form_kb(d))
        except Exception: pass

async def send_form(d):
    """Posts a fresh form once 4 people are in the group, replacing the old one."""
    if d["status"] != "OPEN" or await bot.get_chat_member_count(d["chat"]) < 4:
        return
    if d.get("card"): await kill(d["chat"], d["card"])
    m = await bot.send_message(d["chat"], card(d), reply_markup=form_kb(d))
    upd(d["id"], card=m.message_id)

async def rename(d):
    head = "✅ COMPLETED" if d["status"] == "COMPLETED" else "DEAL"
    try: await bot.set_chat_title(d["chat"], f"{head} #{d['id']:04} | {d.get('short') or 'MM Service'}"[:128])
    except Exception as x: logging.warning("title: %s", x)

async def set_tag(chat, uid, t):
    try: await bot.set_chat_member_tag(chat, uid, t)
    except Exception as x: logging.info("tag %s: %s", t, x)

async def new_deal(chat, mm_id):
    with db:
        i = db.execute("INSERT INTO deals(chat, data) VALUES(?,?)", (chat, '{"status": "OPEN"}')).lastrowid
    d = load("id", i)
    await rename(d)
    if pic := glob.glob("GCpfp.*"):
        try: await bot.set_chat_photo(chat, FSInputFile(pic[0]))
        except Exception as x: logging.warning("photo: %s", x)
    await set_tag(chat, mm_id, "Middle Man")
    await set_tag(chat, (await bot.me()).id, "MM Bot")
    await send_form(d)

# ---------- group events ----------
@dp.my_chat_member(GROUP)
async def added(ev):
    new, old = ev.new_chat_member.status, ev.old_chat_member.status
    if new not in ("member", "administrator"):
        return
    if ev.from_user.id not in ADMINS:
        if old in ("left", "kicked"): await bot.leave_chat(ev.chat.id)
        return
    if new == "member":
        return await bot.send_message(ev.chat.id, "⚠️ <b>Make me admin</b>\n<blockquote>Needed: change group info, "
                                      "delete and pin messages, manage tags.</blockquote>")
    if not load("chat", ev.chat.id):
        await new_deal(ev.chat.id, ev.from_user.id)

@dp.message(GROUP, F.new_chat_title | F.new_chat_photo | F.delete_chat_photo | F.pinned_message | F.left_chat_member)
async def clean_service(m: Message): await kill(m.chat.id, m.message_id)

@dp.message(GROUP, F.new_chat_members)
async def joined(m: Message):
    await kill(m.chat.id, m.message_id)
    if d := load("chat", m.chat.id): await send_form(d)

@dp.message(F.migrate_to_chat_id)
async def migrated(m: Message):
    with db: db.execute("UPDATE deals SET chat=? WHERE chat=?", (m.migrate_to_chat_id, m.chat.id))

@dp.callback_query(F.data.startswith("tos:"))
async def tos(c: CallbackQuery):
    t = env("TOS").replace("\\n", "\n")
    if len(t) <= 190: return await c.answer(t, show_alert=True)
    await c.answer()
    await say(load("id", int(c.data[4:])), f"<b>{e('tos')} TOS</b>\n<blockquote expandable>{esc(t)}</blockquote>")

@dp.callback_query(F.data.startswith("role:"))
async def role(c: CallbackQuery):
    _, r, i = c.data.split(":")
    d, u = load("id", int(i)), c.from_user
    other = d.get("seller" if r == "buyer" else "buyer")
    if d["status"] != "OPEN": return await c.answer("The form is closed.", show_alert=True)
    if d.get(r): return await c.answer(f"The {r} is already registered.", show_alert=True)
    if other and other[0] == u.id: return await c.answer("You already took the other role.", show_alert=True)
    d = upd(d["id"], **{r: [u.id, u.full_name]})
    await c.answer(f"Registered as {r.title()}")
    await set_tag(d["chat"], u.id, r.title())
    await show(d)

# ---------- dot commands (admins only) ----------
def upi_qr(total, i):
    uri = f"upi://pay?pa={quote(env('UPI_ID'), safe='@')}&pn={quote(env('PAYEE'))}&am={total:.2f}&cu=INR&tn=Deal{i}"
    buf = io.BytesIO()
    qrcode.make(uri).save(buf, "PNG")
    return BufferedInputFile(buf.getvalue(), "pay.png")

@dp.message(GROUP, F.text.regexp(r"^\.(pay|rcv|rcvd|received|qr|cancel|reset|newdeal)\b", flags=re.I))
async def dot(m: Message):
    d = load("chat", m.chat.id)
    if not d or m.from_user.id not in ADMINS: return
    cmd, i = m.text[1:].split()[0].lower(), d["id"]
    await kill(m.chat.id, m.message_id)
    if cmd == "newdeal" and d["status"] in DONE:
        await new_deal(m.chat.id, m.from_user.id)
    elif cmd == "reset" and d["status"] == "OPEN":
        await show(upd(i, buyer=None, seller=None))
    elif cmd == "cancel" and move(i, "CANCELLED", "OPEN", "PAY"):
        await say(d, f"<b>{e('no')} DEAL #{i:04} CANCELLED</b>", keep=True)
    elif cmd == "pay":
        if not all(d.get(k) for k in ("buyer", "seller", "amount", "about")):
            return await say(d, f"{e('warn')} <b>Form or roles missing.</b>")
        fee = d["fee"] if d["status"] == "PAY" else fee_for(d["amount"])
        if not move(i, "PAY", "OPEN", "PAY", fee=fee): return
        total = d["amount"] + fee
        await say(d, (f"<b>{e('pay')} PAYMENT · #{i:04}</b>\n\nAmount  <code>{rs(d['amount'])}</code>\n"
                      f"MM fee  <code>{rs(fee)}</code>\n<b>Total  <code>{rs(total)}</code></b>\n\n"
                      f"Pay to <b>{esc(env('PAYEE'))}</b>\n<code>{esc(env('UPI_ID'))}</code>\n\n"
                      f"<b>{e('tos')} TOS</b>\n<blockquote expandable>{esc(env('TOS'))}</blockquote>"),
                  photo=upi_qr(total, i))
    elif cmd in ("rcv", "rcvd", "received") and (d := move(i, "HOLD", "PAY")):
        m2 = await say(d, (f"<b>{e('lock')} PAYMENT ON HOLD</b>\n<blockquote>{rs(d['amount'])} · deal #{i:04}</blockquote>\n"
                           f"You can continue the deal in DM.\n{e('buyer')} {tag(d['buyer'])}  {e('seller')} {tag(d['seller'])}"),
                       kb([btn("Release", f"act:release:{i}", "success", "ok"), btn("Refund", f"act:refund:{i}", "danger", "back")]),
                       keep=True)
        try: await m2.pin(disable_notification=True)
        except Exception as x: logging.warning("pin: %s", x)
    elif cmd == "qr" and d["status"] == "PAYOUT":
        upd(i, asked=True)
        await say(d, f"<b>{e('qr')} SEND YOUR QR</b>\n{tag(d[d['to']])}, send your UPI QR or UPI ID here.")

# ---------- buyer / seller / MM buttons ----------
@dp.callback_query(F.data.startswith("act:"))
async def act(c: CallbackQuery):
    _, a, i = c.data.split(":")
    d, u = load("id", int(i)), c.from_user.id
    no = lambda t: c.answer(t, show_alert=True)
    if not d: return await no("Deal not found.")
    ids = {r: (d.get(r) or [0])[0] for r in ("buyer", "seller")}
    st, i = d["status"], d["id"]
    if a in ("release", "refund"):
        if u != ids["buyer"]: return await no("Only the buyer can use this.")
        if not (d := move(i, "ASK", "HOLD", choice=a)): return await no(f"Not available now ({st}).")
        text = f"<b>{e('buyer')} BUYER ASKS: {a.upper()}</b>\n{tag(d['seller'])}, do you agree?"
        markup = kb([btn("Confirm", f"act:confirm:{i}", "success", "ok")], [btn("Refuse", f"act:refuse:{i}", "danger", "no")])
    elif a in ("confirm", "refuse"):
        if u != ids["seller"]: return await no("Only the seller can use this.")
        if st != "ASK": return await no(f"Not available now ({st}).")
        if a == "confirm":
            d = move(i, "PAYOUT", "ASK", to="seller" if d["choice"] == "release" else "buyer")
            text, markup = f"<b>{e('ok')} {d['choice'].upper()} CONFIRMED</b>\nMM: send <code>.qr</code>", None
        else:
            d = move(i, "DISPUTE", "ASK", proofs=0)
            text = (f"<b>{e('warn')} REFUSED</b>\n{tag(d['seller'])}, send your proofs here.\n"
                    "<blockquote>MM decides after checking.</blockquote>")
            markup = kb([btn("Protected", f"act:protect:{i}", "primary", "lock")], [btn("Refund buyer", f"act:back:{i}", "danger", "back")])
    elif a in ("protect", "back"):
        if u not in ADMINS: return await no("Only the middleman can use this.")
        if st != "DISPUTE": return await no(f"Not available now ({st}).")
        if a == "protect" and not d.get("proofs"): return await no("No proof from the seller yet.")
        to = "seller" if a == "protect" else "buyer"
        d = move(i, "PAYOUT", "DISPUTE", to=to)
        text, markup = f"<b>{e('lock')} MM DECIDED FOR THE {to.upper()}</b>\nMM: send <code>.qr</code>", None
    else:
        if u not in ADMINS: return await no("Only the middleman can use this.")
        final = "COMPLETED" if d.get("to") == "seller" else "REFUNDED"
        if not d.get("got_qr") or not (d := move(i, final, "PAYOUT")): return await no("Not available now.")
        await c.answer("Done")
        await kill(d["chat"], c.message.message_id)
        await say(d, f"<b>{e('done')} DEAL #{i:04} {final}</b>\n<blockquote>{rs(d['amount'])} · {esc(d['about'])}</blockquote>", keep=True)
        return await finish(d)
    await c.answer()
    if st == "HOLD":
        await c.message.edit_reply_markup(reply_markup=None)
    await say(d, text, markup)

async def finish(d):
    await rename(d)
    try:
        if d["status"] == "COMPLETED" and env("VOUCH_CHANNEL"):
            await bot.send_message(env("VOUCH_CHANNEL"), (
                f"<b>{e('star')} DEAL COMPLETED</b>\n\nI vouch for <b>{esc(env('SERVICE_NAME'))}</b>\n"
                f"<blockquote>{esc(d['about'])}</blockquote>\n{e('money')} <code>{rs(d['amount'])}</code>\n"
                f"{e('buyer')} {tag(d['buyer'])}  {e('seller')} {tag(d['seller'])}\n<code>#{d['id']:04}</code>"))
        if env("BACKUP_CHANNEL"):
            await bot.send_message(env("BACKUP_CHANNEL"), f"{card(d)}\n\n<b>Status</b> {d['status']} · fee <code>{rs(d['fee'])}</code>")
    except Exception as x:
        await bot.send_message(OWNER, f"⚠️ Channel post failed: {esc(x)}")

# ---------- reading the form, proofs and QR ----------
SEP = r"\s*[:=\->–.]*\s*"
KEYS = {"about": r"(?:deal\s*)?(?:is\s*)?(?:about|abt|abut)|item|product",
        "amount": r"(?:deal\s*)?(?:amount|amt|amnt|ammount|price)",
        "cond": r"(?:any\s*)?(?:conditions?|conditon|condtion|terms?)"}

def parse(text):
    pat = "|".join(f"(?P<{k}>\\b(?:{v})\\b)" for k, v in KEYS.items())
    hits, out = list(re.finditer(pat, text, re.I)), {}
    for n, h in enumerate(hits):
        end = hits[n + 1].start() if n + 1 < len(hits) else len(text)
        if v := re.sub("^" + SEP, "", text[h.end():end]).strip(" \n,;|*_"):
            out.setdefault(h.lastgroup, v[:200])
    return out

def shorten(text):
    skip = {"i", "am", "is", "a", "an", "the", "my", "selling", "sell", "sale", "buy", "buying", "of", "for",
            "deal", "want", "to", "with", "and", "this"}
    w = [x for x in re.findall(r"\w+", text) if x.lower() not in skip]
    return " ".join(w[:4])[:32].title() or "MM Service"

@dp.message(GROUP)
async def group_msg(m: Message):
    d = load("chat", m.chat.id)
    if not d or not m.from_user or m.from_user.is_bot: return
    i, u, text = d["id"], m.from_user.id, m.text or m.caption or ""
    ids = {r: (d.get(r) or [0])[0] for r in ("buyer", "seller")}
    if d["status"] == "OPEN":
        f = parse(text)
        if not f or (all(ids.values()) and u not in ids.values() and u not in ADMINS): return
        if "amount" in f:
            raw = f.pop("amount")
            n = re.search(r"(\d[\d,]*(?:\.\d+)?)\s*(k\b)?", raw, re.I)
            if re.search(r"\$|usd|€|eur|£|usdt", raw, re.I):
                await say(d, f"{e('warn')} <b>Please give the amount in INR.</b>")
            elif n and 0 < (v := float(n[1].replace(",", "")) * (1000 if n[2] else 1)) < 1e9:
                f["amount"] = v
        if "about" in f: f["short"] = shorten(f["about"])
        d = upd(i, **f)
        await kill(m.chat.id, m.message_id)
        await show(d)
        if "short" in f: await rename(d)
    elif d["status"] == "DISPUTE" and u == ids["seller"]:
        if not d.get("proofs"): await say(d, f"{e('proof')} <b>Proof noted.</b> Waiting for MM.")
        upd(i, proofs=d.get("proofs", 0) + 1)
    elif d["status"] == "PAYOUT" and d.get("asked") and u == ids[d["to"]]:
        if m.photo or m.document or re.search(r"[\w.\-]+@\w+", text):
            upd(i, got_qr=True)
            await say(d, f"<b>{e('ok')} QR RECEIVED</b>\nMM, check it and pay.",
                      kb([btn("Paid", f"act:paid:{i}", "success", "money")]))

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
    task = asyncio.create_task(backups())
    await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())

if __name__ == "__main__":
    asyncio.run(main())