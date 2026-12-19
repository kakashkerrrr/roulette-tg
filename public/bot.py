"""Telegram roulette game bot. Standard library only, no dependencies.

Currency: dollars ($). Starting balance: $100.
Bets: red/black/green, even/odd, 1-18/19-36, dozens, exact number (0-36),
      any custom bet amount.
Storage: SQLite (roulette.db) - users, progress, bet history, promo codes.
Admins: set ADMIN_IDS env var (comma separated) or put IDs into admins.txt.
        Find your ID with /myid.
"""

import html
import json
import os
import random
import re
import sqlite3
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DB_FILE = BASE_DIR / "roulette.db"
OLD_JSON_FILE = BASE_DIR / "data.json"  # migrated automatically if present
TOKEN_FILE = BASE_DIR / "token.txt"
ADMINS_FILE = BASE_DIR / "admins.txt"

START_BALANCE = 100
TOPUP_AMOUNT = 100
TOP_SIZE = 10
MAX_BET_DIGITS = 12

PROMO_RE = re.compile(r"^[A-Z0-9_-]{3,20}$")

# European roulette layout
RED = {1, 3, 5, 7, 9, 12, 14, 16, 18, 19, 21, 23, 25, 27, 30, 32, 34, 36}
BLACK = {2, 4, 6, 8, 10, 11, 13, 15, 17, 20, 22, 24, 26, 28, 29, 31, 33, 35}

# bet key -> (label, multiplier, win-check)
BETS = {
    "red": ("🔴 Красное", 2, lambda n: n in RED),
    "black": ("⚫ Чёрное", 2, lambda n: n in BLACK),
    "green": ("🟢 Зелёное (0)", 14, lambda n: n == 0),
    "even": ("🎲 Чётное", 2, lambda n: n != 0 and n % 2 == 0),
    "odd": ("🎲 Нечётное", 2, lambda n: n != 0 and n % 2 == 1),
    "low": ("1–18", 2, lambda n: 1 <= n <= 18),
    "high": ("19–36", 2, lambda n: 19 <= n <= 36),
    "dozen1": ("Дюжина 1–12", 3, lambda n: 1 <= n <= 12),
    "dozen2": ("Дюжина 13–24", 3, lambda n: 13 <= n <= 24),
    "dozen3": ("Дюжина 25–36", 3, lambda n: 25 <= n <= 36),
}

HELP_TEXT = (
    "📖 <b>Правила игры</b>\n\n"
    "🎰 Европейская рулетка: числа от 0 до 36.\n"
    "0 — зелёное, остальные — 18 красных и 18 чёрных.\n\n"
    "<b>Выплаты:</b>\n"
    "🔴/⚫ Красное или чёрное — x2\n"
    "🟢 Зелёное (0) — x14\n"
    "🎲 Чётное или нечётное — x2\n"
    "1–18 или 19–36 — x2\n"
    "Дюжины (1–12, 13–24, 25–36) — x3\n"
    "🔢 Конкретное число — x36\n\n"
    "✏️ Сумму ставки можно ввести вручную (любая, до размера баланса).\n"
    "🎁 Промокод можно активировать один раз на аккаунт.\n\n"
    f"💰 Стартовый баланс: ${START_BALANCE}.\n"
    f"Если баланс ниже ${START_BALANCE}, жмите «💵 Пополнить».\n\n"
    "<b>Команды:</b>\n"
    "/start — главное меню\n"
    "/play — играть\n"
    "/balance — баланс\n"
    "/stats — статистика\n"
    "/top — топ игроков по деньгам\n"
    "/promo КОД — активировать промокод\n"
    "/topup — пополнить\n"
    "/reset — сбросить прогресс\n"
    "/myid — узнать свой ID\n"
    "/help — помощь"
)

ADMIN_HELP = (
    "🛠 <b>Админ-панель</b>\n\n"
    "Создать промокод: кнопка ниже или команда\n"
    "<code>/newpromo КОД СУММА ЛИМИТ</code>\n"
    "Пример: <code>/newpromo NEWYEAR 500 50</code>\n"
    "(500$ за активацию, максимум 50 активаций)\n\n"
    "/promos — список промокодов\n"
    "/delpromo КОД — удалить промокод"
)

PENDING = {}  # user_id -> {"bet": key, "stage": "amount"|"custom_amount"|"confirm", "amount": int}
AWAIT = {}    # user_id -> "promo" | "admin_new"  (next text message is input)
ADMINS = set()
DB = None


# ---------------------------------------------------------------- database

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id          INTEGER PRIMARY KEY,
    username    TEXT,
    name        TEXT,
    balance     INTEGER NOT NULL,
    games       INTEGER NOT NULL DEFAULT 0,
    wins        INTEGER NOT NULL DEFAULT 0,
    losses      INTEGER NOT NULL DEFAULT 0,
    profit      INTEGER NOT NULL DEFAULT 0,
    best_win    INTEGER NOT NULL DEFAULT 0,
    created_at  INTEGER NOT NULL,
    last_seen   INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_users_balance ON users(balance DESC);

CREATE TABLE IF NOT EXISTS history (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id  INTEGER NOT NULL,
    bet      TEXT NOT NULL,
    amount   INTEGER NOT NULL,
    number   INTEGER NOT NULL,
    won      INTEGER NOT NULL,
    delta    INTEGER NOT NULL,
    ts       INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_history_user ON history(user_id);

CREATE TABLE IF NOT EXISTS promos (
    code        TEXT PRIMARY KEY,
    amount      INTEGER NOT NULL,
    max_uses    INTEGER NOT NULL,
    uses        INTEGER NOT NULL DEFAULT 0,
    created_by  INTEGER,
    created_at  INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS promo_uses (
    code     TEXT NOT NULL,
    user_id  INTEGER NOT NULL,
    used_at  INTEGER NOT NULL,
    PRIMARY KEY (code, user_id)
);
"""


def init_db():
    conn = sqlite3.connect(str(DB_FILE))
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    conn.commit()
    migrate_old_json(conn)
    return conn


def migrate_old_json(conn):
    """Import users from the old data.json once, if the DB is still empty."""
    if not OLD_JSON_FILE.exists():
        return
    if conn.execute("SELECT 1 FROM users LIMIT 1").fetchone():
        return
    try:
        old = json.loads(OLD_JSON_FILE.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return
    now = int(time.time())
    with conn:
        for uid, u in old.items():
            try:
                conn.execute(
                    "INSERT OR IGNORE INTO users "
                    "(id, balance, games, wins, losses, profit, created_at, last_seen) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (int(uid), int(u.get("balance", START_BALANCE)),
                     int(u.get("games", 0)), int(u.get("wins", 0)),
                     int(u.get("losses", 0)), int(u.get("profit", 0)), now, now),
                )
            except (ValueError, TypeError):
                continue
    print("Migrated {0} users from data.json".format(len(old)))


def ensure_user(sender):
    """Create the user if new, refresh name/username/last_seen. Returns dict."""
    uid = sender["id"]
    username = sender.get("username")
    name = " ".join(
        p for p in (sender.get("first_name"), sender.get("last_name")) if p
    ) or None
    now = int(time.time())
    with DB:
        DB.execute(
            "INSERT OR IGNORE INTO users "
            "(id, username, name, balance, created_at, last_seen) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (uid, username, name, START_BALANCE, now, now),
        )
        DB.execute(
            "UPDATE users SET username = ?, name = ?, last_seen = ? WHERE id = ?",
            (username, name, now, uid),
        )
    return get_user(uid)


def get_user(uid):
    row = DB.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
    return dict(row)


def display_name(user):
    if user.get("username"):
        return "@" + user["username"]
    return user.get("name") or "Игрок {0}".format(user["id"])


def reset_user(uid):
    with DB:
        DB.execute(
            "UPDATE users SET balance = ?, games = 0, wins = 0, losses = 0, "
            "profit = 0, best_win = 0 WHERE id = ?",
            (START_BALANCE, uid),
        )
        DB.execute("DELETE FROM history WHERE user_id = ?", (uid,))


def record_spin(uid, bet_key, amount, number, won, delta):
    """Apply the result of a spin atomically."""
    with DB:
        DB.execute(
            "UPDATE users SET balance = balance + ?, games = games + 1, "
            "wins = wins + ?, losses = losses + ?, profit = profit + ?, "
            "best_win = MAX(best_win, ?) WHERE id = ?",
            (delta, 1 if won else 0, 0 if won else 1, delta,
             delta if won else 0, uid),
        )
        DB.execute(
            "INSERT INTO history (user_id, bet, amount, number, won, delta, ts) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (uid, bet_key, amount, number, 1 if won else 0, delta, int(time.time())),
        )


def add_balance(uid, amount):
    with DB:
        DB.execute("UPDATE users SET balance = balance + ? WHERE id = ?", (amount, uid))


def top_users(limit=TOP_SIZE):
    rows = DB.execute(
        "SELECT * FROM users ORDER BY balance DESC, profit DESC, id ASC LIMIT ?",
        (limit,),
    ).fetchall()
    return [dict(r) for r in rows]


def user_rank(uid, balance):
    row = DB.execute(
        "SELECT COUNT(*) + 1 AS rank FROM users WHERE balance > ?", (balance,)
    ).fetchone()
    return row["rank"]


def users_count():
    return DB.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"]


# -------- promo codes

def create_promo(code, amount, max_uses, admin_id):
    """Returns (ok, message)."""
    code = code.strip().upper()
    if not PROMO_RE.match(code):
        return False, "Код: 3–20 символов, только A–Z, 0–9, _ и -."
    if amount <= 0 or max_uses <= 0:
        return False, "Сумма и лимит должны быть больше нуля."
    try:
        with DB:
            DB.execute(
                "INSERT INTO promos (code, amount, max_uses, created_by, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (code, amount, max_uses, admin_id, int(time.time())),
            )
    except sqlite3.IntegrityError:
        return False, "Промокод <code>{0}</code> уже существует.".format(code)
    return True, (
        "✅ Промокод создан: <code>{0}</code>\n"
        "Награда: <b>${1}</b>\nЛимит активаций: <b>{2}</b>"
    ).format(code, amount, max_uses)


def delete_promo(code):
    code = code.strip().upper()
    with DB:
        cur = DB.execute("DELETE FROM promos WHERE code = ?", (code,))
        DB.execute("DELETE FROM promo_uses WHERE code = ?", (code,))
    return cur.rowcount > 0


def list_promos():
    rows = DB.execute(
        "SELECT * FROM promos ORDER BY created_at DESC LIMIT 30"
    ).fetchall()
    return [dict(r) for r in rows]


def redeem_promo(uid, code):
    """Returns (status, amount). status: ok|not_found|exhausted|used|bad."""
    code = code.strip().upper()
    if not PROMO_RE.match(code):
        return "bad", 0
    row = DB.execute("SELECT * FROM promos WHERE code = ?", (code,)).fetchone()
    if not row:
        return "not_found", 0
    if row["uses"] >= row["max_uses"]:
        return "exhausted", 0
    if DB.execute(
        "SELECT 1 FROM promo_uses WHERE code = ? AND user_id = ?", (code, uid)
    ).fetchone():
        return "used", 0
    with DB:
        DB.execute(
            "INSERT INTO promo_uses (code, user_id, used_at) VALUES (?, ?, ?)",
            (code, uid, int(time.time())),
        )
        DB.execute("UPDATE promos SET uses = uses + 1 WHERE code = ?", (code,))
        DB.execute(
            "UPDATE users SET balance = balance + ? WHERE id = ?", (row["amount"], uid)
        )
    return "ok", row["amount"]


# ---------------------------------------------------------------- telegram api

def api(token, method, **params):
    url = "https://api.telegram.org/bot{0}/{1}".format(token, method)
    body = urllib.parse.urlencode(
        {k: str(v) for k, v in params.items() if v is not None}
    ).encode("utf-8")
    req = urllib.request.Request(
        url, data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    with urllib.request.urlopen(req, timeout=95) as resp:
        return json.loads(resp.read().decode("utf-8"))


def get_updates(token, offset):
    return api(
        token, "getUpdates", offset=offset, timeout=50,
        allowed_updates=json.dumps(["message", "callback_query"]),
    )


def send_message(token, chat_id, text, keyboard=None):
    params = {
        "chat_id": chat_id, "text": text,
        "parse_mode": "HTML", "disable_web_page_preview": 1,
    }
    if keyboard is not None:
        params["reply_markup"] = json.dumps(keyboard, ensure_ascii=False)
    api(token, "sendMessage", **params)


def edit_message(token, chat_id, message_id, text, keyboard=None):
    params = {
        "chat_id": chat_id, "message_id": message_id,
        "text": text, "parse_mode": "HTML",
    }
    if keyboard is not None:
        params["reply_markup"] = json.dumps(keyboard, ensure_ascii=False)
    api(token, "editMessageText", **params)


def safe_edit(token, chat_id, message_id, text, keyboard=None):
    """Edit a message; on failure send a new one instead."""
    try:
        edit_message(token, chat_id, message_id, text, keyboard)
    except urllib.error.HTTPError as exc:
        try:
            detail = json.loads(exc.read().decode("utf-8"))
            if "not modified" in detail.get("description", ""):
                return
        except Exception:
            pass
        send_message(token, chat_id, text, keyboard)
    except Exception:
        send_message(token, chat_id, text, keyboard)


def answer_callback(token, callback_query_id):
    try:
        api(token, "answerCallbackQuery", callback_query_id=callback_query_id)
    except Exception:
        pass


def kb(rows):
    return {
        "inline_keyboard": [
            [{"text": text, "callback_data": data} for text, data in row]
            for row in rows
        ]
    }


# ---------------------------------------------------------------- game helpers

def is_admin(uid):
    return uid in ADMINS


def color_of(n):
    if n == 0:
        return "🟢"
    return "🔴" if n in RED else "⚫"


def bet_label(key):
    if key in BETS:
        return BETS[key][0]
    if key.startswith("num"):
        return "🔢 Число " + key[3:]
    return key


def bet_mult(key):
    return BETS[key][1] if key in BETS else 36


def bet_wins(key, n):
    if key in BETS:
        return BETS[key][2](n)
    return int(key[3:]) == n


def fmt_date(ts):
    return time.strftime("%d.%m.%Y", time.localtime(ts))


# ---------------------------------------------------------------- screens

def menu_screen(balance, admin=False):
    text = (
        "🎰 <b>Рулетка</b>\n"
        "Ваш баланс: <b>${0}</b>\n\n"
        "Выберите действие:".format(balance)
    )
    rows = [
        [("🎰 Играть", "play")],
        [("💰 Баланс", "balance"), ("📊 Статистика", "stats")],
        [("🏆 Топ игроков", "top"), ("🎁 Промокод", "promo")],
        [("💵 Пополнить (+$100)", "topup"), ("❓ Помощь", "help")],
    ]
    if admin:
        rows.append([("🛠 Админ-панель", "admin")])
    return text, kb(rows)


def bet_type_screen(balance):
    text = "🎯 На что ставим?\nБаланс: ${0}".format(balance)
    keyboard = kb([
        [("🔴 Красное (x2)", "bet_red"), ("⚫ Чёрное (x2)", "bet_black")],
        [("🟢 Зелёное — 0 (x14)", "bet_green")],
        [("Чётное (x2)", "bet_even"), ("Нечётное (x2)", "bet_odd")],
        [("1–18 (x2)", "bet_low"), ("19–36 (x2)", "bet_high")],
        [
            ("Дюжина 1–12 (x3)", "bet_dozen1"),
            ("Дюжина 13–24 (x3)", "bet_dozen2"),
            ("Дюжина 25–36 (x3)", "bet_dozen3"),
        ],
        [("🔢 Конкретное число (x36)", "bet_number")],
        [("◀️ Назад", "menu")],
    ])
    return text, keyboard


def number_screen(balance):
    text = "🔢 Выберите число (0–36):\nБаланс: ${0}".format(balance)
    rows = [[("0 🟢", "bet_num0")]]
    for start in range(1, 37, 6):
        rows.append([
            ("{0} {1}".format(i, color_of(i)), "bet_num" + str(i))
            for i in range(start, start + 6)
        ])
    rows.append([("◀️ Назад", "play")])
    return text, kb(rows)


def amount_screen(balance, bet_key):
    text = (
        "💰 Ставка: {0}\n"
        "Ваш баланс: ${1}\n\n"
        "Выберите сумму или введите свою:".format(bet_label(bet_key), balance)
    )
    back = "bet_number" if bet_key.startswith("num") else "play"
    rows = [
        [("$5", "amt_5"), ("$10", "amt_10"), ("$25", "amt_25")],
        [("$50", "amt_50"), ("$100", "amt_100")],
        [("✏️ Своя сумма", "amt_custom")],
        [("Всё (${0})".format(balance), "amt_all")],
        [("◀️ Назад", back)],
    ]
    return text, kb(rows)


def custom_amount_screen(balance, bet_key):
    text = (
        "✏️ Ставка: {0}\n"
        "Ваш баланс: ${1}\n\n"
        "Отправьте сообщением сумму ставки (целое число от 1 до {1}):"
        .format(bet_label(bet_key), balance)
    )
    return text, kb([[("◀️ Назад", "back_to_amount")]])


def confirm_screen(bet_key, amount):
    win = amount * (bet_mult(bet_key) - 1)
    text = (
        "🎰 Ставка: {0}\n"
        "Сумма: <b>${1}</b>\n"
        "Возможный выигрыш: <b>+${2}</b>\n\n"
        "Крутим?".format(bet_label(bet_key), amount, win)
    )
    keyboard = kb([
        [("🎰 Крутить", "spin"), ("◀️ Назад", "back_to_amount")],
    ])
    return text, keyboard


def stats_text(user):
    profit = user["profit"]
    if profit >= 0:
        line = "📈 Прибыль: <b>+${0}</b>".format(profit)
    else:
        line = "📉 Убыток: <b>-${0}</b>".format(-profit)
    rank = user_rank(user["id"], user["balance"])
    return (
        "📊 <b>Статистика</b>\n\n"
        "🎮 Игр сыграно: {games}\n"
        "✅ Побед: {wins}\n"
        "❌ Поражений: {losses}\n"
        "{line}\n"
        "🏅 Лучший выигрыш: ${best_win}\n"
        "💰 Баланс: <b>${balance}</b>\n"
        "🏆 Место в топе: <b>{rank}</b> из {total}\n"
        "📅 В игре с {since}"
    ).format(line=line, rank=rank, total=users_count(),
             since=fmt_date(user["created_at"]), **user)


def top_text(uid):
    rows = top_users()
    medals = ["🥇", "🥈", "🥉"]
    lines = ["🏆 <b>Топ игроков по балансу</b>\n"]
    in_top = False
    for i, r in enumerate(rows):
        mark = medals[i] if i < 3 else "{0}.".format(i + 1)
        you = " ← вы" if r["id"] == uid else ""
        in_top = in_top or r["id"] == uid
        lines.append("{0} {1} — <b>${2}</b>{3}".format(
            mark, html.escape(display_name(r)), r["balance"], you))
    if not in_top:
        me = get_user(uid)
        lines.append("\n…\n{0}. Вы — <b>${1}</b>".format(
            user_rank(uid, me["balance"]), me["balance"]))
    return "\n".join(lines)


def back_kb(label="◀️ Назад", data="menu"):
    return kb([[(label, data)]])


def admin_screen():
    text = ADMIN_HELP + "\n\n👥 Игроков в базе: <b>{0}</b>".format(users_count())
    keyboard = kb([
        [("➕ Создать промокод", "admin_new")],
        [("📋 Список промокодов", "admin_list")],
        [("🏠 Меню", "menu")],
    ])
    return text, keyboard


def promos_screen():
    promos = list_promos()
    if not promos:
        return "📋 Промокодов пока нет.", kb([
            [("➕ Создать", "admin_new")], [("◀️ Назад", "admin")]])
    lines = ["📋 <b>Промокоды</b>\n"]
    rows = []
    for p in promos:
        left = p["max_uses"] - p["uses"]
        lines.append("<code>{0}</code> — ${1}, использовано {2}/{3} (осталось {4})"
                     .format(p["code"], p["amount"], p["uses"], p["max_uses"], left))
        rows.append([("🗑 " + p["code"], "admin_del_" + p["code"])])
    rows.append([("◀️ Назад", "admin")])
    return "\n".join(lines), kb(rows)


# ---------------------------------------------------------------- handlers

def do_topup(token, uid, chat_id, message_id=None, reply=False):
    user = get_user(uid)
    if user["balance"] < START_BALANCE:
        add_balance(uid, TOPUP_AMOUNT)
        text = (
            "💵 Вам начислено <b>+${0}</b>!\n"
            "💰 Баланс: <b>${1}</b>".format(TOPUP_AMOUNT, user["balance"] + TOPUP_AMOUNT)
        )
    else:
        text = (
            "Пополнение доступно, только если баланс ниже ${0}."
            .format(START_BALANCE)
        )
    if reply:
        send_message(token, chat_id, text)
    else:
        safe_edit(token, chat_id, message_id, text, back_kb())


def promo_result_text(status, amount, uid):
    if status == "ok":
        return "🎁 Промокод активирован! Начислено <b>+${0}</b>\n💰 Баланс: <b>${1}</b>".format(
            amount, get_user(uid)["balance"])
    return {
        "bad": "❌ Неверный формат промокода.",
        "not_found": "❌ Такого промокода не существует.",
        "exhausted": "😕 Лимит активаций этого промокода исчерпан.",
        "used": "⚠️ Вы уже активировали этот промокод.",
    }[status]


def do_spin(token, uid, chat_id, message_id):
    pending = PENDING.pop(uid, None)
    user = get_user(uid)
    admin = is_admin(uid)
    if not pending or pending.get("stage") != "confirm":
        text, keyboard = menu_screen(user["balance"], admin)
        safe_edit(token, chat_id, message_id,
                  "Сессия сброшена — начните заново.", keyboard)
        return

    bet_key, amount = pending["bet"], pending["amount"]
    if amount > user["balance"]:
        text, keyboard = menu_screen(user["balance"], admin)
        safe_edit(token, chat_id, message_id, "❌ Недостаточно средств.", keyboard)
        return

    for frame in ("🎰", "🎡", "🎲"):
        try:
            edit_message(token, chat_id, message_id, frame + " Крутим рулетку...")
        except Exception:
            pass
        time.sleep(0.6)

    number = random.randint(0, 36)
    mult = bet_mult(bet_key)
    won = bet_wins(bet_key, number)

    if won:
        delta = amount * (mult - 1)
        result_line = "🎉 Вы выиграли <b>+${0}</b>!".format(delta)
    else:
        delta = -amount
        result_line = "😢 Вы проиграли <b>${0}</b>.".format(amount)
    record_spin(uid, bet_key, amount, number, won, delta)
    balance = get_user(uid)["balance"]

    text = (
        "🎰 Выпало число: <b>{0}</b> {1}\n"
        "Ставка: {2} — ${3} (x{4})\n"
        "{5}\n\n"
        "💰 Баланс: <b>${6}</b>"
    ).format(number, color_of(number), bet_label(bet_key), amount, mult,
             result_line, balance)
    keyboard = kb([
        [("🎰 Играть снова", "play"), ("🏠 Меню", "menu")],
    ])
    safe_edit(token, chat_id, message_id, text, keyboard)


def handle_callback(token, uid, chat_id, message_id, callback_data):
    user = get_user(uid)
    balance = user["balance"]
    admin = is_admin(uid)

    # Any button press cancels pending text input (promo / admin form / custom amount)
    AWAIT.pop(uid, None)
    pending = PENDING.get(uid)
    if pending and pending.get("stage") == "custom_amount" and callback_data != "amt_custom":
        pending["stage"] = "amount"

    if callback_data == "menu":
        text, keyboard = menu_screen(balance, admin)
        safe_edit(token, chat_id, message_id, text, keyboard)
    elif callback_data == "play":
        text, keyboard = bet_type_screen(balance)
        safe_edit(token, chat_id, message_id, text, keyboard)
    elif callback_data == "bet_number":
        text, keyboard = number_screen(balance)
        safe_edit(token, chat_id, message_id, text, keyboard)
    elif callback_data.startswith("bet_num"):
        bet_key = "num" + callback_data[len("bet_num"):]
        PENDING[uid] = {"bet": bet_key, "stage": "amount"}
        text, keyboard = amount_screen(balance, bet_key)
        safe_edit(token, chat_id, message_id, text, keyboard)
    elif callback_data.startswith("bet_"):
        bet_key = callback_data[4:]
        if bet_key not in BETS:
            return
        PENDING[uid] = {"bet": bet_key, "stage": "amount"}
        text, keyboard = amount_screen(balance, bet_key)
        safe_edit(token, chat_id, message_id, text, keyboard)
    elif callback_data == "amt_custom":
        if not pending:
            text, keyboard = menu_screen(balance, admin)
            safe_edit(token, chat_id, message_id,
                      "Сессия сброшена — начните заново.", keyboard)
            return
        if balance <= 0:
            safe_edit(
                token, chat_id, message_id,
                "💸 Баланс пуст! Нажмите «💵 Пополнить».",
                kb([[("💵 Пополнить", "topup"), ("🏠 Меню", "menu")]]),
            )
            return
        pending["stage"] = "custom_amount"
        text, keyboard = custom_amount_screen(balance, pending["bet"])
        safe_edit(token, chat_id, message_id, text, keyboard)
    elif callback_data.startswith("amt_"):
        if not pending:
            text, keyboard = menu_screen(balance, admin)
            safe_edit(token, chat_id, message_id,
                      "Сессия сброшена — начните заново.", keyboard)
            return
        bet_key = pending["bet"]
        if callback_data == "amt_all":
            amount = balance
        else:
            try:
                amount = int(callback_data[4:])
            except ValueError:
                return
        if amount <= 0:
            safe_edit(
                token, chat_id, message_id,
                "💸 Баланс пуст! Нажмите «💵 Пополнить».",
                kb([[("💵 Пополнить", "topup"), ("🏠 Меню", "menu")]]),
            )
        elif amount > balance:
            text, keyboard = amount_screen(balance, bet_key)
            safe_edit(token, chat_id, message_id,
                      "❌ Недостаточно средств (баланс: ${0}).".format(balance),
                      keyboard)
        else:
            PENDING[uid] = {"bet": bet_key, "stage": "confirm", "amount": amount}
            text, keyboard = confirm_screen(bet_key, amount)
            safe_edit(token, chat_id, message_id, text, keyboard)
    elif callback_data == "back_to_amount":
        if pending and pending.get("bet"):
            pending["stage"] = "amount"
            text, keyboard = amount_screen(balance, pending["bet"])
            safe_edit(token, chat_id, message_id, text, keyboard)
        else:
            text, keyboard = menu_screen(balance, admin)
            safe_edit(token, chat_id, message_id,
                      "Сессия сброшена — начните заново.", keyboard)
    elif callback_data == "spin":
        do_spin(token, uid, chat_id, message_id)
    elif callback_data == "balance":
        safe_edit(token, chat_id, message_id,
                  "💰 Ваш баланс: <b>${0}</b>".format(balance), back_kb())
    elif callback_data == "stats":
        safe_edit(token, chat_id, message_id, stats_text(user), back_kb())
    elif callback_data == "top":
        safe_edit(token, chat_id, message_id, top_text(uid), back_kb())
    elif callback_data == "topup":
        do_topup(token, uid, chat_id, message_id)
    elif callback_data == "help":
        safe_edit(token, chat_id, message_id, HELP_TEXT, back_kb())
    elif callback_data == "promo":
        AWAIT[uid] = "promo"
        safe_edit(token, chat_id, message_id,
                  "🎁 Отправьте промокод сообщением:", back_kb())
    # ---- admin
    elif callback_data == "admin":
        if not admin:
            return
        text, keyboard = admin_screen()
        safe_edit(token, chat_id, message_id, text, keyboard)
    elif callback_data == "admin_new":
        if not admin:
            return
        AWAIT[uid] = "admin_new"
        safe_edit(
            token, chat_id, message_id,
            "➕ <b>Новый промокод</b>\n\n"
            "Отправьте сообщением: <code>КОД СУММА ЛИМИТ</code>\n"
            "Например: <code>NEWYEAR 500 50</code>",
            back_kb(data="admin"),
        )
    elif callback_data == "admin_list":
        if not admin:
            return
        text, keyboard = promos_screen()
        safe_edit(token, chat_id, message_id, text, keyboard)
    elif callback_data.startswith("admin_del_"):
        if not admin:
            return
        delete_promo(callback_data[len("admin_del_"):])
        text, keyboard = promos_screen()
        safe_edit(token, chat_id, message_id, text, keyboard)


def parse_int(s):
    s = s.strip().lstrip("$").replace(" ", "").replace(",", "")
    if not s.isdigit() or len(s) > MAX_BET_DIGITS:
        return None
    return int(s)


def handle_newpromo(token, uid, chat_id, args):
    if len(args) != 3:
        send_message(token, chat_id,
                     "Формат: <code>КОД СУММА ЛИМИТ</code>\n"
                     "Например: <code>NEWYEAR 500 50</code>")
        return False
    amount, limit = parse_int(args[1]), parse_int(args[2])
    if amount is None or limit is None:
        send_message(token, chat_id, "Сумма и лимит должны быть целыми числами.")
        return False
    ok, msg = create_promo(args[0], amount, limit, uid)
    send_message(token, chat_id, msg)
    return ok


def handle_message(token, uid, chat_id, text):
    user = get_user(uid)
    admin = is_admin(uid)
    is_command = text.startswith("/")

    # ---- plain text while the bot expects input
    if not is_command:
        mode = AWAIT.get(uid)
        if mode == "promo":
            AWAIT.pop(uid, None)
            status, amount = redeem_promo(uid, text)
            send_message(token, chat_id, promo_result_text(status, amount, uid),
                         menu_screen(get_user(uid)["balance"], admin)[1])
            return
        if mode == "admin_new" and admin:
            if handle_newpromo(token, uid, chat_id, text.split()):
                AWAIT.pop(uid, None)
            return
        pending = PENDING.get(uid)
        if pending and pending.get("stage") == "custom_amount":
            amount = parse_int(text)
            balance = user["balance"]
            if amount is None or amount <= 0:
                send_message(token, chat_id,
                             "❌ Введите целое положительное число.",
                             back_kb(data="back_to_amount"))
            elif amount > balance:
                send_message(token, chat_id,
                             "❌ Недостаточно средств (баланс: ${0}). "
                             "Введите сумму поменьше:".format(balance),
                             back_kb(data="back_to_amount"))
            else:
                PENDING[uid] = {"bet": pending["bet"], "stage": "confirm",
                                "amount": amount}
                t, keyboard = confirm_screen(pending["bet"], amount)
                send_message(token, chat_id, t, keyboard)
            return
        send_message(
            token, chat_id,
            "Используйте кнопки или команды. Список команд — /help",
            menu_screen(user["balance"], admin)[1],
        )
        return

    # ---- commands
    parts = text.split()
    cmd = parts[0].split("@")[0].lower()
    args = parts[1:]
    AWAIT.pop(uid, None)
    pending = PENDING.get(uid)
    if pending and pending.get("stage") == "custom_amount":
        pending["stage"] = "amount"

    if cmd == "/start":
        send_message(
            token, chat_id,
            "🎰 Добро пожаловать в игру <b>Рулетка</b>!\n"
            "Валюта — доллары ($).\n"
            "Стартовый баланс: <b>${0}</b>.\n"
            "Подробности — в /help".format(START_BALANCE),
            menu_screen(user["balance"], admin)[1],
        )
    elif cmd == "/play":
        t, keyboard = bet_type_screen(user["balance"])
        send_message(token, chat_id, t, keyboard)
    elif cmd == "/balance":
        send_message(token, chat_id,
                     "💰 Ваш баланс: <b>${0}</b>".format(user["balance"]))
    elif cmd == "/stats":
        send_message(token, chat_id, stats_text(user))
    elif cmd == "/top":
        send_message(token, chat_id, top_text(uid))
    elif cmd == "/topup":
        do_topup(token, uid, chat_id, reply=True)
    elif cmd == "/promo":
        if args:
            status, amount = redeem_promo(uid, args[0])
            send_message(token, chat_id, promo_result_text(status, amount, uid))
        else:
            AWAIT[uid] = "promo"
            send_message(token, chat_id, "🎁 Отправьте промокод сообщением:")
    elif cmd == "/reset":
        reset_user(uid)
        send_message(
            token, chat_id,
            "🔄 Прогресс сброшен. Новый баланс: <b>${0}</b>".format(START_BALANCE),
            menu_screen(START_BALANCE, admin)[1],
        )
    elif cmd == "/myid":
        send_message(token, chat_id, "Ваш ID: <code>{0}</code>".format(uid))
    elif cmd == "/help":
        send_message(token, chat_id, HELP_TEXT)
    elif cmd == "/admin" and admin:
        t, keyboard = admin_screen()
        send_message(token, chat_id, t, keyboard)
    elif cmd == "/newpromo" and admin:
        handle_newpromo(token, uid, chat_id, args)
    elif cmd == "/promos" and admin:
        t, keyboard = promos_screen()
        send_message(token, chat_id, t, keyboard)
    elif cmd == "/delpromo" and admin:
        if not args:
            send_message(token, chat_id, "Формат: <code>/delpromo КОД</code>")
        elif delete_promo(args[0]):
            send_message(token, chat_id, "🗑 Промокод удалён.")
        else:
            send_message(token, chat_id, "Такого промокода нет.")
    else:
        send_message(
            token, chat_id,
            "Используйте кнопки или команды. Список команд — /help",
            menu_screen(user["balance"], admin)[1],
        )


def handle_update(token, update):
    if "callback_query" in update:
        query = update["callback_query"]
        message = query.get("message") or {}
        chat = message.get("chat") or {}
        answer_callback(token, query["id"])
        if not chat.get("id"):
            return
        ensure_user(query["from"])
        handle_callback(
            token,
            query["from"]["id"],
            chat["id"],
            message["message_id"],
            query.get("data", ""),
        )
    elif "message" in update:
        message = update["message"]
        if "text" not in message or "from" not in message:
            return
        ensure_user(message["from"])
        handle_message(
            token,
            message["from"]["id"],
            message["chat"]["id"],
            message["text"].strip(),
        )


# ---------------------------------------------------------------- main

def load_token():
    token = os.environ.get("BOT_TOKEN", "").strip()
    if token:
        return token
    if TOKEN_FILE.exists():
        for line in TOKEN_FILE.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                return line
    print("ERROR: no bot token found.")
    print("Put your token into token.txt (next to bot.py)")
    print("or set the BOT_TOKEN environment variable.")
    sys.exit(1)


def load_admins():
    ids = set()
    raw = os.environ.get("ADMIN_IDS", "")
    chunks = raw.replace(";", ",").split(",")
    if ADMINS_FILE.exists():
        for line in ADMINS_FILE.read_text(encoding="utf-8").splitlines():
            line = line.split("#")[0].strip()
            if line:
                chunks.extend(line.replace(";", ",").split(","))
    for chunk in chunks:
        chunk = chunk.strip()
        if chunk.lstrip("-").isdigit():
            ids.add(int(chunk))
    return ids


def main():
    global DB
    token = load_token()
    try:
        me = api(token, "getMe")
        print("Bot started: @{0}".format(me["result"]["username"]))
    except urllib.error.HTTPError as exc:
        print("ERROR: token rejected by Telegram (HTTP {0}).".format(exc.code))
        sys.exit(1)
    except Exception as exc:
        print("ERROR: cannot reach Telegram API: {0}".format(exc))
        sys.exit(1)

    DB = init_db()
    ADMINS.update(load_admins())
    if ADMINS:
        print("Admins: {0}".format(", ".join(str(a) for a in sorted(ADMINS))))
    else:
        print("WARNING: no admins configured. Send /myid to the bot, then put "
              "your ID into admins.txt (or ADMIN_IDS env var) and restart.")

    offset = 0
    print("Polling for updates... (Ctrl+C to stop)")
    while True:
        try:
            updates = get_updates(token, offset)
            for update in updates.get("result", []):
                offset = update["update_id"] + 1
                try:
                    handle_update(token, update)
                except Exception as exc:
                    print("Update error: {0!r}".format(exc))
        except KeyboardInterrupt:
            print("Stopped.")
            break
        except Exception as exc:
            print("Poll error: {0}. Retrying in 5s...".format(exc))
            time.sleep(5)


if __name__ == "__main__":
    main()
