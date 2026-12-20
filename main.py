
import os
import sqlite3
import logging
import math

from telegram import (
    Update,
    ReplyKeyboardMarkup,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
)
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ContextTypes,
    filters,
)

# ================= SOZLAMALAR =================

BOT_TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = 8945192631
SUPPORT = "@gg_SHADY"

GOLD_PRICE = 110

PROMO_CODES = {
    "ANIZIP": 100,
    "MARSH": 100,
    "SHADY": 100,
}
PROMO_DISCOUNT = 5

DB_NAME = "shop.db"

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

# ================= DATABASE =================

def db():
    return sqlite3.connect(DB_NAME)


def init_db():
    con = db()
    cur = con.cursor()

    cur.execute("""
        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            username TEXT,
            product TEXT,
            amount INTEGER DEFAULT 0,
            total INTEGER,
            promo TEXT,
            status TEXT,
            game_info TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS promo_claims (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            code TEXT,
            order_id INTEGER,
            status TEXT DEFAULT 'reserved'
        )
    """)

    con.commit()
    con.close()


def create_order(user_id, username, product, amount, total, promo=None):
    con = db()
    cur = con.cursor()
    cur.execute("""
        INSERT INTO orders
        (user_id, username, product, amount, total, promo, status)
        VALUES (?, ?, ?, ?, ?, ?, 'waiting_receipt')
    """, (user_id, username, product, amount, total, promo))
    order_id = cur.lastrowid
    con.commit()
    con.close()
    return order_id


def get_order(order_id):
    con = db()
    cur = con.cursor()
    cur.execute("SELECT * FROM orders WHERE id=?", (order_id,))
    result = cur.fetchone()
    con.close()
    return result


def set_status(order_id, status):
    con = db()
    cur = con.cursor()
    cur.execute(
        "UPDATE orders SET status=? WHERE id=?",
        (status, order_id)
    )
    con.commit()
    con.close()


def reserve_promo(user_id, code, order_id):
    con = db()
    cur = con.cursor()

    cur.execute("""
        SELECT COUNT(*) FROM promo_claims
        WHERE code=? AND status IN ('reserved', 'completed')
    """, (code,))
    used = cur.fetchone()[0]

    if used >= PROMO_CODES[code]:
        con.close()
        return False, "limit"

    cur.execute("""
        SELECT COUNT(*) FROM promo_claims
        WHERE user_id=? AND code=? AND status IN ('reserved', 'completed')
    """, (user_id, code))

    if cur.fetchone()[0] > 0:
        con.close()
        return False, "used"

    cur.execute("""
        INSERT INTO promo_claims (user_id, code, order_id, status)
        VALUES (?, ?, ?, 'reserved')
    """, (user_id, code, order_id))

    con.commit()
    con.close()
    return True, "ok"


def release_promo(order_id):
    con = db()
    cur = con.cursor()
    cur.execute("""
        DELETE FROM promo_claims
        WHERE order_id=? AND status='reserved'
    """, (order_id,))
    con.commit()
    con.close()


def complete_promo(order_id):
    con = db()
    cur = con.cursor()
    cur.execute("""
        UPDATE promo_claims SET status='completed'
        WHERE order_id=? AND status='reserved'
    """, (order_id,))
    con.commit()
    con.close()


def cancel_order(order_id):
    set_status(order_id, "cancelled")
    release_promo(order_id)


# ================= MENYU =================

MAIN_MENU = ReplyKeyboardMarkup(
    [
        ["🪙 Gold xarid qilish"],
        ["🎟️ Gold Pass sotib olish"],
    ],
    resize_keyboard=True,
)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()

    await update.message.reply_text(
        "👋 Salom! SHADY GOLD SHOP botiga xush kelibsiz!\n\n"
        f"🆘 Support: {SUPPORT}",
        reply_markup=MAIN_MENU,
    )


# ================= BUYURTMA =================

async def show_gold(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    context.user_data["step"] = "gold_amount"

    await update.message.reply_text(
        "🪙 Gold xarid qilish\n\n"
        f"Kurs: 1 G = {GOLD_PRICE:,} so‘m\n\n"
        "Qancha Gold olmoqchisiz?\n\n"
        "Bekor qilish uchun /bekor ni bosing."
    )


async def gold_amount(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if context.user_data.get("step") != "gold_amount":
        return

    try:
        amount = int(update.message.text.replace(" ", ""))
        if amount <= 0 or amount > 1000000:
            raise ValueError
    except ValueError:
        await update.message.reply_text("❌ Gold miqdorini to‘g‘ri kiriting.")
        return

    context.user_data["amount"] = amount
    context.user_data["original_total"] = amount * GOLD_PRICE
    context.user_data["total"] = amount * GOLD_PRICE
    context.user_data["promo"] = None
    context.user_data["step"] = "gold_confirm"

    await show_gold_total(update, context)


async def show_gold_total(update, context):
    total = context.user_data["total"]
    original = context.user_data["original_total"]

    text = (
        f"🪙 Gold miqdori: {context.user_data['amount']:,} G\n"
        f"💰 Narxi: {original:,} so‘m\n"
    )

    if context.user_data.get("promo"):
        text += (
            f"🎟 Chegirma: 5%\n"
            f"✅ To‘lov: {total:,} so‘m\n"
        )
    else:
        text += f"💳 Jami: {total:,} so‘m\n"

    keyboard = [
        [InlineKeyboardButton("🎟 Promokod kiritish", callback_data="promo")],
        [InlineKeyboardButton("💳 To‘lov qilish", callback_data="pay")],
        [InlineKeyboardButton("❌ Bekor qilish", callback_data="cancel")],
    ]

    await update.message.reply_text(
        text,
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


# ================= PROMOKOD =================

async def promo_callback(update, context):
    query = update.callback_query
    await query.answer()

    if context.user_data.get("step") != "gold_confirm":
        return

    context.user_data["step"] = "promo_input"

    await query.message.reply_text(
        "🎟 Promokodingizni kiriting:"
    )


async def promo_input(update, context):
    if context.user_data.get("step") != "promo_input":
        return

    code = update.message.text.strip().upper()

    if code not in PROMO_CODES:
        await update.message.reply_text(
            "❌ Promokod noto'g'ri yoki mavjud emas. Qaytadan urinib ko'ring."
        )
        return

    if context.user_data.get("promo"):
        await update.message.reply_text(
            "❌ Bu buyurtmaga promokod allaqachon qo‘shilgan."
        )
        return

    context.user_data["promo"] = code
    context.user_data["total"] = (
        context.user_data["original_total"] * 95 + 50
    ) // 100

    context.user_data["step"] = "gold_confirm"
    await show_gold_total(update, context)


# ================= TO‘LOV =================

async def pay_callback(update, context):
    query = update.callback_query
    await query.answer()

    if context.user_data.get("step") != "gold_confirm":
        return

    user = query.from_user
    order_id = create_order(
        user.id,
        user.username or "",
        "Gold",
        context.user_data["amount"],
        context.user_data["total"],
        context.user_data.get("promo"),
    )

    code = context.user_data.get("promo")

    if code:
        ok, reason = reserve_promo(user.id, code, order_id)
        if not ok:
            cancel_order(order_id)
            context.user_data["promo"] = None
            context.user_data["total"] = context.user_data["original_total"]
            context.user_data["step"] = "gold_confirm"

            await query.message.reply_text(
                "❌ Promokod limiti tugagan yoki siz bu koddan oldin foydalangansiz."
            )
            await show_gold_total(query, context)
            return

    context.user_data["step"] = "receipt"
    context.user_data["order_id"] = order_id

    card = os.getenv("UZCARD_NUMBER", "KARTA RAQAMI SOZLANMAGAN")
    holder = os.getenv("CARD_HOLDER", "KARTA EGASI")

    await query.message.reply_text(
        f"🧾 Buyurtma: #{order_id}\n"
        f"🪙 Gold: {context.user_data['amount']:,} G\n"
        f"💰 To‘lov: {context.user_data['total']:,} so‘m\n\n"
        f"💳 Karta: {card}\n"
        f"👤 Karta egasi: {holder}\n\n"
        "To‘lovni amalga oshirib, chek rasmini yuboring.\n"
        "❌ Bekor qilish: /bekor"
    )


# ================= PASS MENYU =================

PASS_PRODUCTS = {
    "pass": ("GOLD PASS", 139999),
    "passplus": ("GOLD PASS+", 229999),
    "lvl1": ("LVL PASS +1", 19000),
    "lvl10": ("LVL PASS +10", 135000),
    "lvl20": ("LVL PASS +20", 259000),
    "lvl45": ("LVL PASS +45", 449000),
}


async def show_pass(update, context):
    context.user_data.clear()

    keyboard = [
        [InlineKeyboardButton("🎟️ GOLD PASS — 139 999 so‘m", callback_data="product_pass")],
        [InlineKeyboardButton("🎟️ GOLD PASS+ — 229 999 so‘m", callback_data="product_passplus")],
        [InlineKeyboardButton("⭐ LVL PASS", callback_data="lvl_menu")],
    ]

    await update.message.reply_text(
        "🎟️ GOLD PASS xarid qilish\n\nKerakli mahsulotni tanlang:",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


async def product_callback(update, context):
    query = update.callback_query
    await query.answer()

    if query.data == "lvl_menu":
        keyboard = [
            [InlineKeyboardButton("+1 LVL — 19 000 so‘m", callback_data="product_lvl1")],
            [InlineKeyboardButton("+10 LVL — 135 000 so‘m", callback_data="product_lvl10")],
            [InlineKeyboardButton("+20 LVL — 259 000 so‘m", callback_data="product_lvl20")],
            [InlineKeyboardButton("+45 LVL — 449 000 so‘m", callback_data="product_lvl45")],
        ]
        await query.message.reply_text(
            "⭐ LVL PASS tanlang:",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
        return

    key = query.data.replace("product_", "")
    if key not in PASS_PRODUCTS:
        return

    name, price = PASS_PRODUCTS[key]
    user = query.from_user

    order_id = create_order(
        user.id,
        user.username or "",
        name,
        0,
        price,
    )

    context.user_data["step"] = "receipt"
    context.user_data["order_id"] = order_id

    card = os.getenv("UZCARD_NUMBER", "KARTA RAQAMI SOZLANMAGAN")
    holder = os.getenv("CARD_HOLDER", "KARTA EGASI")

    await query.message.reply_text(
        f"🧾 Buyurtma: #{order_id}\n"
        f"🎟️ Mahsulot: {name}\n"
        f"💰 To‘lov: {price:,} so‘m\n\n"
        f"💳 Karta: {card}\n"
        f"👤 Karta egasi: {holder}\n\n"
        "To‘lovdan keyin chek rasmini yuboring."
    )


# ================= CHEK VA RASMLAR =================

async def photo_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    photo = update.message.photo[-1]

    # Admin skin yetkazib berishi
    if user.id == ADMIN_ID and context.user_data.get("admin_deliver"):
        order_id = context.user_data.pop("admin_deliver")
        order = get_order(order_id)

        if not order:
            await update.message.reply_text("Buyurtma topilmadi.")
            return

        client_id = order[1]

        try:
            await context.bot.send_photo(
                chat_id=client_id,
                photo=photo.file_id,
                caption="🎉 Buyurtmangiz muvaffaqiyatli yetkazib berildi!\n\nXaridingiz uchun rahmat! ❤️"
            )

            set_status(order_id, "delivered")
            if order[3] == "Gold":
                complete_promo(order_id)

            await update.message.reply_text(
                f"✅ #{order_id} buyurtma mijozga yuborildi."
            )
        except Exception as e:
            await update.message.reply_text(f"Yuborishda xatolik: {e}")
        return

    # Mijoz chek yuborishi
    if context.user_data.get("step") != "receipt":
        return

    order_id = context.user_data.get("order_id")
    order = get_order(order_id)

    if not order:
        await update.message.reply_text("Buyurtma topilmadi.")
        return

    set_status(order_id, "receipt_sent")

    keyboard = [
        [
            InlineKeyboardButton("✅ To‘lovni tasdiqlash", callback_data=f"approve_{order_id}"),
            InlineKeyboardButton("❌ Rad etish", callback_data=f"reject_{order_id}"),
        ]
    ]

    await context.bot.send_photo(
        chat_id=ADMIN_ID,
        photo=photo.file_id,
        caption=(
            f"🆕 Yangi to‘lov cheki\n\n"
            f"Buyurtma: #{order_id}\n"
            f"Mahsulot: {order[3]}\n"
            f"Miqdor: {order[4]}\n"
            f"Summa: {order[5]:,} so‘m\n"
            f"Promokod: {'Bor' if order[6] else 'Yo‘q'}\n"
            f"Mijoz ID: {order[1]}\n"
            f"Username: @{order[2] if order[2] else 'yo‘q'}"
        ),
        reply_markup=InlineKeyboardMarkup(keyboard)
    )

    context.user_data["step"] = None

    await update.message.reply_text(
        "✅ Chekingiz adminga yuborildi.\n"
        "To‘lov tekshirilgach, sizga xabar beriladi."
    )


# ================= ADMIN TUGMALARI =================

async def admin_callback(update, context):
    query = update.callback_query
    await query.answer()

    if query.from_user.id != ADMIN_ID:
        return

    data = query.data
    parts = data.split("_")
    action = parts[0]
    order_id = int(parts[1])

    order = get_order(order_id)
    if not order:
        await query.message.reply_text("Buyurtma topilmadi.")
        return

    client_id = order[1]

    if action == "approve":
        set_status(order_id, "approved")

        if order[3] == "Gold":
            price = order[4] * 1.25 + 0.33

            await context.bot.send_message(
                client_id,
                "✅ To‘lovingiz tasdiqlandi!\n\n"
                "🎮 Iltimos, Marketga G22 Adam (Nakleykali) skinini "
                f"{price:.2f} narxda joylang.\n\n"
                "Keyin screenshot yuboring."
            )

            set_status(order_id, "market_review")

        else:
            await context.bot.send_message(
                client_id,
                "✅ To‘lovingiz tasdiqlandi!\n\n"
                "🎮 Iltimos, o‘yindagi hisob ID raqamingiz va nikingizni "
                "bitta xabarda yuboring."
            )
            set_status(order_id, "waiting_game_info")

        await query.message.reply_text("✅ To‘lov tasdiqlandi.")

    elif action == "reject":
        cancel_order(order_id)

        await context.bot.send_message(
            client_id,
            "❌ To‘lov cheki tasdiqlanmadi. "
            "Iltimos, Support bilan bog‘laning: @gg_SHADY"
        )

        await query.message.reply_text("❌ Buyurtma rad etildi.")


# ================= MIJOZ MA'LUMOTI =================

async def text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    text = update.message.text.strip()

    if text == "🪙 Gold xarid qilish":
        await show_gold(update, context)
        return

    if text == "🎟️ Gold Pass sotib olish":
        await show_pass(update, context)
        return

    if context.user_data.get("step") == "gold_amount":
        await gold_amount(update, context)
        return

    if context.user_data.get("step") == "promo_input":
        await promo_input(update, context)
        return

    if user.id == ADMIN_ID:
        return

    # Pass uchun ID va nickname
    if context.user_data.get("step") == "receipt":
        return

    con = db()
    cur = con.cursor()
    cur.execute("""
        SELECT id, product FROM orders
        WHERE user_id=? AND status='waiting_game_info'
        ORDER BY id DESC LIMIT 1
    """, (user.id,))
    order = cur.fetchone()
    con.close()

    if order:
        order_id, product = order
        con = db()
        cur = con.cursor()
        cur.execute(
            "UPDATE orders SET game_info=? WHERE id=?",
            (text, order_id)
        )
        con.commit()
        con.close()

        set_status(order_id, "waiting_delivery")

        await context.bot.send_message(
            ADMIN_ID,
            f"🎟️ Pass buyurtmasi #{order_id}\n"
            f"Mahsulot: {product}\n"
            f"Mijoz ID: {user.id}\n"
            f"Hisob ID va nickname:\n{text}",
            reply_markup=InlineKeyboardMarkup([[
                InlineKeyboardButton(
                    "📤 Yetkazib berish",
                    callback_data=f"deliver_{order_id}"
                )
            ]])
        )

        await update.message.reply_text(
            "✅ Ma’lumotlaringiz adminga yuborildi."
        )
        return

    # Market screenshotdan keyingi matn emas, faqat ID/nickname holati yuqorida.
    await update.message.reply_text(
        f"Kerakli bo‘limni tanlang yoki Supportga yozing: {SUPPORT}",
        reply_markup=MAIN_MENU
    )


# ================= CALLBACK =================

async def callback_handler(update, context):
    query = update.callback_query
    data = query.data

    if data == "promo":
        await promo_callback(update, context)
        return

    if data == "pay":
        await pay_callback(update, context)
        return

    if data == "cancel":
        order_id = context.user_data.get("order_id")
        if order_id:
            cancel_order(order_id)
        context.user_data.clear()
        await query.answer("Buyurtma bekor qilindi.")
        await query.message.reply_text(
            "❌ Buyurtma bekor qilindi.",
            reply_markup=MAIN_MENU
        )
        return

    if data.startswith("product_") or data == "lvl_menu":
        await product_callback(update, context)
        return

    if data.startswith("deliver_"):
        if query.from_user.id != ADMIN_ID:
            await query.answer("Ruxsat yo‘q.", show_alert=True)
            return

        order_id = int(data.split("_")[1])
        context.user_data["admin_deliver"] = order_id
        await query.message.reply_text(
            f"📸 #{order_id} buyurtma uchun yetkazib berish rasmini yuboring."
        )
        await query.answer()
        return

    if data.startswith("approve_") or data.startswith("reject_"):
        await admin_callback(update, context)
        return

    await query.answer()


# ================= BEKOR QILISH =================

async def bekor(update, context):
    order_id = context.user_data.get("order_id")

    if order_id:
        cancel_order(order_id)

    context.user_data.clear()

    await update.message.reply_text(
        "❌ Buyurtma bekor qilindi.",
        reply_markup=MAIN_MENU
    )


# ================= ADMIN PROMOLAR =================

async def promolar(update, context):
    if update.effective_user.id != ADMIN_ID:
        return

    con = db()
    cur = con.cursor()

    text = "🎟️ PROMOKODLAR HISOBOTI\n\n"

    for code, limit in PROMO_CODES.items():
        cur.execute("""
            SELECT COUNT(*) FROM promo_claims
            WHERE code=? AND status='completed'
        """, (code,))
        used = cur.fetchone()[0]

        cur.execute("""
            SELECT COUNT(*) FROM promo_claims
            WHERE code=? AND status='reserved'
        """, (code,))
        reserved = cur.fetchone()[0]

        text += (
            f"🔑 {code}\n"
            f"✅ Ishlatilgan: {used}/{limit}\n"
            f"⏳ Band: {reserved}\n"
            f"🟢 Qolgan: {max(0, limit-used-reserved)}\n\n"
        )

    con.close()
    await update.message.reply_text(text)


# ================= XATOLIK =================

async def error_handler(update, context):
    logger.exception("Botda xatolik yuz berdi", exc_info=context.error)


# ================= ISHGA TUSHIRISH =================

def main():
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN FadeHost Environment Variables ichida yo‘q!")

    init_db()

    app = Application.builder().token(BOT_TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("bekor", bekor))
    app.add_handler(CommandHandler("promolar", promolar))

    app.add_handler(CallbackQueryHandler(callback_handler))

    app.add_handler(
        MessageHandler(filters.PHOTO, photo_handler)
    )

    app.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND, text_handler)
    )

    app.add_error_handler(error_handler)

    logger.info("SHADY GOLD SHOP bot ishga tushmoqda...")
    app.run_polling()


if __name__ == "__main__":
    main()
