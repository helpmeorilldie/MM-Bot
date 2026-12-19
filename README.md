# Neoro MM Bot

A Telegram bot that runs middleman (MM) deals inside a group chat. The admin controls the flow with `/` commands. Buyer and seller only use buttons and normal messages.

## 1. What it does

- Welcomes visitors in private chat with a **Contact MM** button.
- Gives admins a panel to add the bot to a group and manage settings.
- Sets up each deal group: name, photo, tags and a private invite link.
- Posts the deal form, asks both sides to agree to the terms, then sends your payment QR with the total (amount + MM fee).
- Holds the payment, then handles release, refund, proofs and disputes.
- Collects QR or UPI from the receiver and lets the admin mark the payout as paid.
- Collects vouches from buyer and seller, forwards them to the vouch channel and locks the chat.
- Saves deal records and a database backup every 3 hours.

## 2. Requirements

- Python 3.10 or newer
- A bot token from [@BotFather](https://t.me/BotFather)
- Your numeric Telegram ID (get it from any "ID bot")
- A server or PC that stays online while the bot runs

Install:

```
pip install -r requirements.txt
```

## 3. Setup

### Step 1: Create the bot
1. In @BotFather send `/newbot` and copy the token.
2. Optional: in BotFather open **Bot Settings → Group Privacy** and turn it **off**. (Admin bots already see all messages, so this is only a backup.)

### Step 2: Fill `.env`
1. Copy `.env.example` to `.env`.
2. Fill in every value (see the table in section 4). Never share this file.

### Step 3: Add your files
Put these next to `bot.py`:

| File | Use |
|---|---|
| `QR.jpg` or `QR.png` | Your payment QR. Sent when payment is requested. |
| `GCpfp.jpg` or `GCpfp.png` | Group photo set on every new deal group. |

### Step 4: Channels
- Create a **vouch channel** and a **record/backup channel** (both private or public as you like).
- Add the bot as **admin** in both, with permission to post messages.
- Put their IDs (`-100...`) or `@username` in `.env`.

### Step 5: Run
```
python bot.py
```
Keep one copy running. Two copies with the same token will conflict.

## 4. `.env` reference

| Key | Meaning |
|---|---|
| `BOT_TOKEN` | Token from BotFather |
| `OWNER_ID` | Your Telegram ID. Full control, including Manage Bot |
| `ADMINS` | Other middleman IDs, comma separated |
| `SERVICE_NAME` | Name shown to visitors and in the welcome message |
| `GC_NAME` | Name used in group titles, e.g. `DEAL #0001 \| Neoro MM Service` |
| `CONTACT` | Your username for the Contact button and the vouch text |
| `UPI_ID` | Shown under the QR |
| `PAYEE` | Name of the account holder, shown under the QR |
| `TOS` | Short terms text shown with the payment (use `\n` for new lines) |
| `TOS_URL` | Link opened by the TOS buttons (channel post, page, etc.) |
| `ABOUT` | Text in the welcome message when the group reaches 4 members |
| `VOUCH_CHANNEL` | Where vouches are forwarded |
| `BACKUP_CHANNEL` | Where deal records and backups are posted |
| `FEES` | MM fee tiers, `minimum:fee`. Default `0:10,200:20,400:30`. A fee can also be a percent, e.g. `1000:3%` |
| `COLORED_BUTTONS` | `1` for colored buttons, `0` for plain (default) |
| `FOOTER` | `1` shows the service name at the bottom of messages, `0` hides it |

### Fee tiers
The fee is added on top of the deal amount.

| Deal amount | MM fee | Buyer pays |
|---|---|---|
| ₹0 to ₹199 | ₹10 | amount + ₹10 |
| ₹200 to ₹399 | ₹20 | amount + ₹20 |
| ₹400 and above | ₹30 | amount + ₹30 |

## 5. Creating a deal group

1. Send `/start` to the bot and tap **Create deal group**.
2. In Telegram's list choose **New Group**, pick a name, and confirm the admin rights.
3. The bot then renames the group, sets the photo and sends you the invite link in the bot chat. Forward it to the buyer and seller.
4. When the group has **4 members** (you, the bot, buyer, seller) the bot creates a new invite link, so the old one stops working. It also posts the welcome message with the TOS button.

Telegram does not let a bot create groups or preset their name, so the bot renames the group after you add it.

The admin rights the bot needs: change group info, delete messages, restrict members (for locking), invite users (for links), pin messages, manage tags.

## 6. Deal flow

1. **Form.** Admin sends `/form`. Buyer and seller tap **Buyer** and **Seller** (or an admin replies to a member with `/buyer` or `/seller`).
2. **Terms.** Either side writes the deal in their own words (what, price, conditions).
3. **Agreement.** Admin replies to that message with `/pay`.
   - The bot asks the other side to **Agree** or **Refuse**.
   - On Agree, the payment QR is sent.
   - On Refuse, that person sends their own condition, and the first person is asked to agree.
   - If both refuse, the chat is locked and the group is renamed `⏸ INCOMPLETE`. They must agree in DM first. Use `/newdeal` to open a fresh deal.
4. **Payment.** The bot sends your QR with terms, amount, fee, total, UPI ID and TOS. Check that the money really arrived.
5. **Hold.** Admin sends `/rcv`. If you reply to a screenshot or message with `/rcv`, the bot deletes it and attaches it to the hold message. The group is renamed `🔒 HOLDING (₹amount)` and only the hold message is pinned.
6. **Release or refund.** Only the buyer can tap **Release** or **Refund**. The pinned notice is removed at that point. The seller then gets **Confirm** and **Refuse**.
   - **Confirm:** the receiver (seller for release, buyer for refund) is asked for a QR or UPI ID.
   - **Refuse:** the seller sends proofs. The bot reposts each proof with **Protected** and **Refund buyer** buttons for the admin.
7. **Payout.** The receiver's QR or UPI is reposted by the bot with a **Paid** button. The admin pays and taps **Paid**.
8. **Vouches** (completed deals only). Buyer and seller each send:
   `Vouch @Neoro MM'd`
   If the deal is above ₹300, add the dollar amount (₹100 = $1), e.g. `Vouch @Neoro MM'd $5`.
   When both have sent theirs, the bot forwards both original messages to the vouch channel (sender names visible) and locks the chat. A refunded deal locks straight away.

Roles can be changed before payment: if someone taps the other role they get a Yes/No question, and the roles swap on Yes. Admins cannot take a role.

## 7. Commands

Admin commands in the group (the `/` menu shows them to admins). The `.` prefix also works, e.g. `.pay`.

| Command | Use |
|---|---|
| `/form` | Post the deal form |
| `/buyer`, `/seller` | Reply to a member to set or change their role |
| `/pay` | Reply to the terms message: start the agreement and send the QR. `/pay 1500` sets the amount by hand. Sent again, it recalculates |
| `/rcv` (also `/rcvd`, `/received`) | Payment received, put on hold. Reply to a photo or message to attach it |
| `/cancel` | Cancel the deal before it is on hold |
| `/reset` | Clear buyer and seller (before terms are agreed) |
| `/lock` | Lock the chat by hand |
| `/newdeal` | Start a new deal in a finished or cancelled group (also unlocks it) |

Private chat: `/start` (panel), `/manage`.

### How the amount is found
1. The amount you type after `/pay`.
2. A ₹ amount in the message (`₹1500`, `Rs 1.5k`, `1500/-`).
3. Otherwise the biggest round number in the message (`20 300` gives 300).

Only INR is supported. If the message mentions dollars or other currencies, the bot asks for an INR amount.

## 8. Manage Bot (owner only)

Open it from `/start` → **Manage Bot**.

- **Stats:** deal counts by status.
- **Setup check:** ✅/❌ for token, UPI, payee, QR image, group photo, channels, TOS link, and your fee tiers.
- **Premium emojis:** pick a slot, then send a message with a premium emoji. Send `reset` to go back to the normal emoji. Telegram only allows this for some bots, so test it.
- **Commands:** the command list.

## 9. Data and backups

- Everything is stored in `mm2.db` (SQLite) next to the bot.
- Every 3 hours the bot posts a copy (`backup.db`) to `BACKUP_CHANNEL`.
- A short record is posted to the same channel when a deal is paid out.
- Keep your own copy of `mm2.db` and `.env` somewhere safe as well.
- To restore, stop the bot and replace `mm2.db` with a backup file renamed to `mm2.db`.

## 10. Limits to know

- The bot does not move money. "Hold" is a status. Always check that the payment has arrived before you send `/rcv`.
- The QR is a static image, so the payer must type the exact total.
- Member tags: Buyer and Seller tags work for regular members. Telegram does not let a bot change the group owner's tag or title, so set your own tag by hand once.
- Colored buttons are off by default because some desktop apps do not draw them. The bot works the same without them.
- Groups cannot be created by the bot. Only the button and Telegram's New Group list are possible.
- Only INR deals are supported.

## 11. Troubleshooting

| Problem | Check |
|---|---|
| Bot ignores commands | You must be in `OWNER_ID` or `ADMINS`. Turn off "remain anonymous" for your admin account in the group |
| Group name, photo or tags do not change | Bot is not admin or is missing a right (change info, manage tags) |
| Chat does not lock | Bot needs the "restrict members" right |
| Invite link not sent | Open the bot in private chat and press `/start` once so it can message you |
| "Put your QR image next to bot.py" | Add `QR.jpg` or `QR.png` next to `bot.py` |
| Vouches not forwarded | Bot must be admin in the vouch channel with post rights |
| Buttons missing on desktop | Update Telegram Desktop and keep `COLORED_BUTTONS=0` |
| `Conflict: terminated by other getUpdates` | Another copy of the bot is running |

## 12. Files

```
bot.py            the bot
.env              your settings (private)
.env.example      template for .env
requirements.txt  Python packages
QR.jpg / QR.png   payment QR
GCpfp.jpg / .png  group photo
mm2.db            data (created on first run)
```
