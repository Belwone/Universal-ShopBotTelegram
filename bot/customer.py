import json
import logging
import smtplib
from email.message import EmailMessage

from aiogram import Bot, Dispatcher, types
from aiogram.contrib.fsm_storage.memory import MemoryStorage
from aiogram.dispatcher import FSMContext
from aiogram.dispatcher.filters.state import State, StatesGroup
from aiogram.utils import executor

from . import db
from .config import (CUSTOMER_BOT_TOKEN, CURRENCY_LABEL, DELIVERY_PRICE, PAGE_SIZE,
    MAX_CART_QUANTITY, PICKUP_ADDRESS, PICKUP_HOURS, SUPPORT_PHONE, SHOP_NAME,
    YOOKASSA_SHOP_ID, YOOKASSA_SECRET_KEY, PAYMENT_RETURN_URL,
    ORDER_EMAIL_TO, SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD, SMTP_FROM)

bot = Bot(token=CUSTOMER_BOT_TOKEN)
dp = Dispatcher(bot, storage=MemoryStorage())

class Checkout(StatesGroup):
    name = State()
    phone = State()
    method = State()
    address = State()
    postcard = State()

def money(value):
    return f"{int(value):,}".replace(",", " ") + f" {CURRENCY_LABEL}"

def catalog_keyboard(page=0, category_id=None):
    products=db.list_products(category_id=category_id,limit=PAGE_SIZE,offset=page*PAGE_SIZE)
    total=db.count_products(category_id=category_id)
    kb=types.InlineKeyboardMarkup(row_width=1)
    for p in products:
        kb.add(types.InlineKeyboardButton(
            f"{p['name']} — {money(p['price'])}", callback_data=f"product:{p['id']}"))
    nav=[]
    if page>0: nav.append(types.InlineKeyboardButton("⬅️ Назад",callback_data=f"catalog:{page-1}:{category_id or 0}"))
    if (page+1)*PAGE_SIZE<total: nav.append(types.InlineKeyboardButton("Далее ➡️",callback_data=f"catalog:{page+1}:{category_id or 0}"))
    if nav: kb.row(*nav)
    if db.list_categories():
        kb.add(types.InlineKeyboardButton("🗂 Категории",callback_data="categories"))
    if category_id is not None:
        kb.add(types.InlineKeyboardButton("Все товары",callback_data="catalog:0:0"))
    kb.add(types.InlineKeyboardButton("🛒 Корзина",callback_data="cart"))
    return kb

async def show_catalog(message, page=0, edit=False, category_id=None):
    products=db.list_products(category_id=category_id,limit=PAGE_SIZE,offset=page*PAGE_SIZE)
    if not products:
        text=f"🛍 {SHOP_NAME}\n\nКаталог пока пуст. Загляните позже."
    else:
        text=f"🛍 {SHOP_NAME}\n\nВыберите товар:"
    if edit:
        try: await message.edit_text(text,reply_markup=catalog_keyboard(page,category_id))
        except Exception: await message.answer(text,reply_markup=catalog_keyboard(page,category_id))
    else:
        await message.answer(text,reply_markup=catalog_keyboard(page,category_id))

def cart_text(user_id):
    items=db.cart(user_id)
    if not items: return "🛒 Корзина пуста.",[],0
    lines=["🛒 <b>Ваша корзина</b>",""]
    total=0
    for p in items:
        line=p["price"]*p["quantity"]; total+=line
        lines.append(f"• {p['name']} × {p['quantity']} — {money(line)}")
    lines += ["",f"<b>Итого: {money(total)}</b>"]
    return "\n".join(lines),items,total

async def show_cart(message, edit=False):
    text,items,total=cart_text(message.chat.id)
    kb=types.InlineKeyboardMarkup(row_width=2)
    if items:
        for p in items:
            kb.row(types.InlineKeyboardButton("➖",callback_data=f"qty:{p['id']}:-1"),
                   types.InlineKeyboardButton(f"{p['quantity']} шт.",callback_data="noop"),
                   types.InlineKeyboardButton("➕",callback_data=f"qty:{p['id']}:1"))
        kb.add(types.InlineKeyboardButton("Оформить заказ",callback_data="checkout"))
        kb.add(types.InlineKeyboardButton("Очистить корзину",callback_data="clear_cart"))
    kb.add(types.InlineKeyboardButton("← В каталог",callback_data="catalog:0"))
    if edit:
        try: await message.edit_text(text,parse_mode="HTML",reply_markup=kb)
        except Exception: await message.answer(text,parse_mode="HTML",reply_markup=kb)
    else: await message.answer(text,parse_mode="HTML",reply_markup=kb)

@dp.message_handler(commands=["start","catalog"])
async def start(message: types.Message):
    db.ensure_customer(message.from_user.id)
    await show_catalog(message)

@dp.message_handler(commands=["cart"])
async def cart_command(message: types.Message):
    await show_cart(message)

@dp.callback_query_handler(lambda c: c.data=="noop")
async def noop(call): await call.answer()

@dp.callback_query_handler(lambda c: c.data.startswith("catalog:"))
async def catalog_page(call):
    parts=call.data.split(":")
    page=int(parts[1]); category_id=int(parts[2]) if len(parts)>2 else 0
    await call.answer()
    await show_catalog(call.message,page,True,category_id or None)

@dp.callback_query_handler(lambda c:c.data=="categories")
async def customer_categories(call):
    await call.answer()
    categories=db.list_categories()
    kb=types.InlineKeyboardMarkup(row_width=1)
    kb.add(types.InlineKeyboardButton("Все товары",callback_data="catalog:0:0"))
    for category in categories:
        kb.add(types.InlineKeyboardButton(category["name"],callback_data=f"catalog:0:{category['id']}"))
    kb.add(types.InlineKeyboardButton("🛒 Корзина",callback_data="cart"))
    await call.message.answer("Выберите категорию:",reply_markup=kb)

@dp.callback_query_handler(lambda c: c.data.startswith("product:"))
async def product_detail(call):
    product_id=int(call.data.split(":")[1]); p=db.get_product(product_id)
    await call.answer()
    if not p or not p["is_active"]:
        return await call.message.answer("Товар больше недоступен.")
    text=f"<b>{p['name']}</b>\n\n{p['description'] or 'Описание не добавлено.'}\n\nЦена: <b>{money(p['price'])}</b>"
    kb=types.InlineKeyboardMarkup().add(types.InlineKeyboardButton("➕ В корзину",callback_data=f"add:{product_id}"))
    kb.add(types.InlineKeyboardButton("← Каталог",callback_data="catalog:0"))
    if p["image_file"]:
        try: await bot.send_photo(call.message.chat.id,types.InputFile(p["image_file"]),caption=text,parse_mode="HTML",reply_markup=kb)
        except Exception: await call.message.answer(text,parse_mode="HTML",reply_markup=kb)
    else: await call.message.answer(text,parse_mode="HTML",reply_markup=kb)

@dp.callback_query_handler(lambda c: c.data.startswith("add:"))
async def add_product(call):
    product_id=int(call.data.split(":")[1]); p=db.get_product(product_id)
    if not p or not p["is_active"]:
        await call.answer("Товар недоступен",show_alert=True); return
    db.add_to_cart(call.from_user.id,product_id)
    await call.answer("Добавлено в корзину")
    await show_cart(call.message)

@dp.callback_query_handler(lambda c: c.data.startswith("qty:"))
async def change_quantity(call):
    _,pid,delta=call.data.split(":")
    items=db.cart(call.from_user.id)
    current=next((x["quantity"] for x in items if x["id"]==int(pid)),0)
    if delta=="1" and current>=MAX_CART_QUANTITY:
        await call.answer(f"Максимум: {MAX_CART_QUANTITY}",show_alert=True); return
    db.add_to_cart(call.from_user.id,int(pid),int(delta))
    await call.answer()
    await show_cart(call.message,True)

@dp.callback_query_handler(lambda c: c.data=="cart")
async def cart_callback(call):
    await call.answer(); await show_cart(call.message)

@dp.callback_query_handler(lambda c: c.data=="clear_cart")
async def clear_cart(call):
    db.clear_cart(call.from_user.id); await call.answer("Корзина очищена")
    await show_cart(call.message,True)

@dp.callback_query_handler(lambda c: c.data=="checkout")
async def checkout(call):
    items=db.cart(call.from_user.id)
    if not items: await call.answer("Корзина пуста",show_alert=True); return
    customer=db.get_customer(call.from_user.id)
    await call.answer()
    if customer and customer["full_name"]:
        await call.message.answer(f"Ваше имя: <b>{customer['full_name']}</b>\nОтправьте новое имя или нажмите /skip, чтобы оставить.",parse_mode="HTML")
    else:
        await call.message.answer("Как вас зовут?")
    await Checkout.name.set()

@dp.message_handler(commands=["skip"],state=Checkout.name)
async def skip_name(message,state):
    customer=db.get_customer(message.from_user.id)
    await state.update_data(name=customer["full_name"] if customer else "")
    await message.answer("Укажите номер телефона:")
    await Checkout.phone.set()

@dp.message_handler(state=Checkout.name)
async def checkout_name(message,state):
    name=(message.text or "").strip()
    if not 2<=len(name)<=120:
        await message.answer("Введите корректное имя (2–120 символов)."); return
    await state.update_data(name=name)
    await message.answer("Укажите номер телефона:")
    await Checkout.phone.set()

@dp.message_handler(state=Checkout.phone)
async def checkout_phone(message,state):
    phone=(message.text or "").strip()
    if len(phone)<5 or len(phone)>40:
        await message.answer("Введите корректный номер телефона."); return
    data=await state.get_data(); name=data.get("name")
    if not name:
        customer=db.get_customer(message.from_user.id); name=customer["full_name"] if customer else "Клиент"
    await state.update_data(name=name,phone=phone)
    kb=types.InlineKeyboardMarkup(row_width=1)
    kb.add(types.InlineKeyboardButton(f"Доставка (+{money(DELIVERY_PRICE)})",callback_data="method:delivery"))
    kb.add(types.InlineKeyboardButton("Самовывоз",callback_data="method:pickup"))
    await message.answer("Выберите способ получения:",reply_markup=kb)
    await Checkout.method.set()

@dp.callback_query_handler(lambda c:c.data.startswith("method:"),state=Checkout.method)
async def checkout_method(call,state):
    method=call.data.split(":")[1]; await call.answer()
    await state.update_data(method=method)
    if method=="delivery":
        await call.message.answer("Введите адрес доставки:")
        await Checkout.address.set()
    else:
        await state.update_data(address=PICKUP_ADDRESS)
        kb=types.InlineKeyboardMarkup().add(types.InlineKeyboardButton("Добавить открытку",callback_data="postcard:yes"),
                                              types.InlineKeyboardButton("Без открытки",callback_data="postcard:no"))
        await call.message.answer(f"Самовывоз: {PICKUP_ADDRESS}\n{PICKUP_HOURS}\n\nДобавить открытку?",reply_markup=kb)
        await Checkout.postcard.set()

@dp.message_handler(state=Checkout.address)
async def checkout_address(message,state):
    address=(message.text or "").strip()
    if len(address)<5 or len(address)>300:
        await message.answer("Укажите корректный адрес."); return
    await state.update_data(address=address)
    kb=types.InlineKeyboardMarkup().add(types.InlineKeyboardButton("Добавить открытку",callback_data="postcard:yes"),
                                          types.InlineKeyboardButton("Без открытки",callback_data="postcard:no"))
    await message.answer("Добавить открытку к заказу?",reply_markup=kb)
    await Checkout.postcard.set()

@dp.callback_query_handler(lambda c:c.data.startswith("postcard:"),state=Checkout.postcard)
async def postcard_choice(call,state):
    await call.answer()
    if call.data.endswith(":yes"):
        await call.message.answer("Напишите текст открытки или /skip:")
        return
    await finish_order(call.message,call.from_user.id,state,"")

@dp.message_handler(commands=["skip"],state=Checkout.postcard)
async def postcard_skip(message,state):
    await finish_order(message,message.from_user.id,state,"")

@dp.message_handler(state=Checkout.postcard)
async def postcard_text(message,state):
    await finish_order(message,message.from_user.id,state,(message.text or "").strip()[:1000])

async def notify_email(order,items):
    if not (ORDER_EMAIL_TO and SMTP_USER and SMTP_PASSWORD): return
    body=[f"Заказ №{order}: {SHOP_NAME}",f"Клиент: {items['name']}",f"Телефон: {items['phone']}",
          f"Получение: {items['method']}",f"Адрес: {items['address']}",f"Открытка: {items['postcard'] or 'нет'}",
          "Состав:"]
    body += [f"{p['name']} × {p['quantity']} — {money(p['price']*p['quantity'])}" for p in items["cart"]]
    body += [f"Итого: {money(items['total'])}"]
    msg=EmailMessage(); msg["Subject"]=f"Новый заказ №{order}"; msg["From"]=SMTP_FROM; msg["To"]=ORDER_EMAIL_TO
    msg.set_content("\n".join(body))
    try:
        with smtplib.SMTP(SMTP_HOST,SMTP_PORT,timeout=20) as server:
            server.starttls(); server.login(SMTP_USER,SMTP_PASSWORD); server.send_message(msg)
    except Exception: logging.exception("Не удалось отправить email заказа №%s",order)

async def finish_order(message,user_id,state,postcard):
    data=await state.get_data(); rows=db.cart(user_id)
    if not rows:
        await state.finish(); await message.answer("Корзина пуста."); return
    cart=[{"id":r["id"],"name":r["name"],"price":r["price"],"quantity":r["quantity"]} for r in rows]
    subtotal=sum(x["price"]*x["quantity"] for x in cart)
    total=subtotal+(DELIVERY_PRICE if data["method"]=="delivery" else 0)
    db.save_customer(user_id,data["name"],data["phone"])
    order_id=db.create_order(user_id,data["name"],data["phone"],data["method"],data.get("address",""),postcard,cart,total)
    db.clear_cart(user_id); await state.finish()
    await notify_email(order_id,{"name":data["name"],"phone":data["phone"],"method":data["method"],"address":data.get("address",""),"postcard":postcard,"cart":cart,"total":total})
    text=f"Заказ №{order_id} создан.\n\nСумма: {money(total)}\n"
    if data["method"]=="pickup": text+=f"\nСамовывоз: {PICKUP_ADDRESS}\n{PICKUP_HOURS}\n"
    if YOOKASSA_SHOP_ID and YOOKASSA_SECRET_KEY:
        try:
            from yookassa import Configuration, Payment
            Configuration.account_id=YOOKASSA_SHOP_ID; Configuration.secret_key=YOOKASSA_SECRET_KEY
            payment=Payment.create({"amount":{"value":f"{total:.2f}","currency":"RUB"},
                "confirmation":{"type":"redirect","return_url":PAYMENT_RETURN_URL},
                "capture":True,"description":f"Заказ №{order_id}"},
                str(order_id))
            db.set_payment(order_id,"Ожидает оплаты",str(payment.id),payment.confirmation.confirmation_url)
            kb=types.InlineKeyboardMarkup().add(types.InlineKeyboardButton("Оплатить заказ",url=payment.confirmation.confirmation_url))
            kb.add(types.InlineKeyboardButton("Проверить оплату",callback_data=f"checkpay:{order_id}"))
            kb.add(types.InlineKeyboardButton("Связаться с оператором",callback_data=f"operator:{order_id}"))
            await message.answer(text+"\nОплатите заказ по кнопке ниже.",reply_markup=kb); return
        except Exception:
            logging.exception("Ошибка создания платежа для заказа %s",order_id)
    kb=types.InlineKeyboardMarkup().add(types.InlineKeyboardButton("Связаться с оператором",callback_data=f"operator:{order_id}"))
    await message.answer(text+"\nОператор свяжется с вами для подтверждения заказа.",reply_markup=kb)

@dp.callback_query_handler(lambda c:c.data.startswith("checkpay:"))
async def check_payment(call):
    order_id=int(call.data.split(":")[1]); order=db.get_order(order_id)
    if not order or order["telegram_id"]!=call.from_user.id:
        await call.answer("Заказ не найден",show_alert=True); return
    if not (YOOKASSA_SHOP_ID and YOOKASSA_SECRET_KEY and order["payment_id"]):
        await call.answer("Для этого заказа нет онлайн-платежа",show_alert=True); return
    try:
        from yookassa import Configuration, Payment
        Configuration.account_id=YOOKASSA_SHOP_ID; Configuration.secret_key=YOOKASSA_SECRET_KEY
        payment=Payment.find_one(order["payment_id"])
        if payment.status=="succeeded":
            db.set_payment(order_id,"Оплачен")
            await call.answer("Оплата подтверждена",show_alert=True)
            await call.message.answer(f"Оплата заказа №{order_id} подтверждена. Спасибо!")
        elif payment.status=="canceled":
            db.set_payment(order_id,"Отменён")
            await call.answer("Платёж отменён",show_alert=True)
        else:
            await call.answer("Платёж пока не подтверждён",show_alert=True)
    except Exception:
        logging.exception("Ошибка проверки платежа №%s",order_id)
        await call.answer("Не удалось проверить платёж. Попробуйте позже.",show_alert=True)

@dp.callback_query_handler(lambda c:c.data.startswith("operator:"))
async def operator_callback(call):
    order_id=int(call.data.split(":")[1]); order=db.get_order(order_id)
    if not order or order["telegram_id"]!=call.from_user.id:
        await call.answer("Заказ не найден",show_alert=True); return
    text=f"Запрос по заказу №{order_id}\nКлиент: {order['customer_name']}\nТелефон: {order['phone']}\nСумма: {money(order['total'])}"
    from .config import ADMIN_IDS
    for admin_id in ADMIN_IDS:
        try: await bot.send_message(admin_id,text)
        except Exception: logging.exception("Не удалось уведомить администратора %s",admin_id)
    await call.answer("Запрос отправлен оператору",show_alert=True)

@dp.message_handler(commands=["help"])
async def help_command(message):
    support=f"\nПоддержка: {SUPPORT_PHONE}" if SUPPORT_PHONE else ""
    await message.answer(f"/start — каталог\n/cart — корзина\n\n{SHOP_NAME}{support}")

def run():
    executor.start_polling(dp,skip_updates=True)
