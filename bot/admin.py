import logging
import os
import uuid
from pathlib import Path
from aiogram import Bot,Dispatcher,types
from aiogram.contrib.fsm_storage.memory import MemoryStorage
from aiogram.dispatcher import FSMContext
from aiogram.dispatcher.filters.state import State,StatesGroup
from aiogram.utils import executor
from . import db
from .config import ADMIN_BOT_TOKEN,ADMIN_IDS,UPLOAD_DIR,PAGE_SIZE,CURRENCY_LABEL

bot=Bot(token=ADMIN_BOT_TOKEN)
dp=Dispatcher(bot,storage=MemoryStorage())

class ProductForm(StatesGroup):
    name=State(); price=State(); description=State(); category=State(); image=State()
class CategoryForm(StatesGroup):
    name=State()

def admin(user_id): return user_id in ADMIN_IDS
def money(v): return f"{int(v):,}".replace(",", " ")+f" {CURRENCY_LABEL}"

def menu():
    kb=types.InlineKeyboardMarkup(row_width=1)
    kb.add(types.InlineKeyboardButton("📦 Товары",callback_data="products:0"))
    kb.add(types.InlineKeyboardButton("➕ Добавить товар",callback_data="new_product"))
    kb.add(types.InlineKeyboardButton("🗂 Категории",callback_data="categories"))
    kb.add(types.InlineKeyboardButton("🧾 Последние заказы",callback_data="orders"))
    return kb

@dp.message_handler(commands=["start"])
async def start(message):
    if not admin(message.from_user.id): return await message.answer("Нет доступа.")
    await message.answer("Панель управления магазином",reply_markup=menu())

@dp.message_handler(commands=["cancel"],state="*")
async def cancel(message,state):
    await state.finish(); await message.answer("Действие отменено.",reply_markup=menu())

@dp.callback_query_handler(lambda c:c.data.startswith("products:"))
async def products_page(call):
    if not admin(call.from_user.id): return await call.answer("Нет доступа",show_alert=True)
    page=int(call.data.split(":")[1]); rows=db.list_products(active_only=False,limit=PAGE_SIZE,offset=page*PAGE_SIZE)
    total=db.count_products(active_only=False)
    kb=types.InlineKeyboardMarkup(row_width=1)
    for p in rows:
        status="🟢" if p["is_active"] else "⚪"
        kb.add(types.InlineKeyboardButton(f"{status} {p['name']} — {money(p['price'])}",callback_data=f"product:{p['id']}"))
    nav=[]
    if page: nav.append(types.InlineKeyboardButton("⬅️",callback_data=f"products:{page-1}"))
    if (page+1)*PAGE_SIZE<total: nav.append(types.InlineKeyboardButton("➡️",callback_data=f"products:{page+1}"))
    if nav: kb.row(*nav)
    kb.add(types.InlineKeyboardButton("➕ Добавить товар",callback_data="new_product"))
    kb.add(types.InlineKeyboardButton("Главное меню",callback_data="home"))
    await call.answer()
    try: await call.message.edit_text(f"Товары: {total}\nВыберите товар:",reply_markup=kb)
    except Exception: await call.message.answer(f"Товары: {total}\nВыберите товар:",reply_markup=kb)

@dp.callback_query_handler(lambda c:c.data=="home")
async def home(call):
    if not admin(call.from_user.id): return await call.answer("Нет доступа",show_alert=True)
    await call.answer(); await call.message.answer("Панель управления",reply_markup=menu())

@dp.callback_query_handler(lambda c:c.data.startswith("product:"))
async def product_card(call):
    if not admin(call.from_user.id): return await call.answer("Нет доступа",show_alert=True)
    p=db.get_product(int(call.data.split(":")[1]))
    await call.answer()
    if not p: return await call.message.answer("Товар не найден.")
    kb=types.InlineKeyboardMarkup(row_width=1)
    kb.add(types.InlineKeyboardButton("Изменить название/цену/описание",callback_data=f"edit:{p['id']}"))
    kb.add(types.InlineKeyboardButton("Активировать/скрыть",callback_data=f"toggle:{p['id']}"))
    kb.add(types.InlineKeyboardButton("Удалить товар",callback_data=f"delete:{p['id']}"))
    kb.add(types.InlineKeyboardButton("← К товарам",callback_data="products:0"))
    text=f"<b>{p['name']}</b>\nЦена: {money(p['price'])}\nКатегория: {p['category_id'] or 'Без категории'}\nОписание: {p['description'] or '—'}"
    await call.message.answer(text,parse_mode="HTML",reply_markup=kb)

@dp.callback_query_handler(lambda c:c.data.startswith("toggle:"))
async def toggle(call):
    if not admin(call.from_user.id): return await call.answer("Нет доступа",show_alert=True)
    pid=int(call.data.split(":")[1]); p=db.get_product(pid)
    if p:
        with db.connection() as con: con.execute("UPDATE products SET is_active=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",(0 if p["is_active"] else 1,pid))
    await call.answer("Статус изменён"); await call.message.answer("Статус товара изменён.",reply_markup=menu())

@dp.callback_query_handler(lambda c:c.data.startswith("edit:"))
async def edit_product(call):
    if not admin(call.from_user.id): return await call.answer("Нет доступа",show_alert=True)
    pid=int(call.data.split(":")[1]); p=db.get_product(pid)
    if not p: return await call.answer("Товар не найден",show_alert=True)
    await call.answer()
    state=dp.current_state(user=call.from_user.id,chat=call.message.chat.id)
    await state.update_data(product_id=pid)
    await call.message.answer(f"Новое название (сейчас: {p['name']}):")
    await state.set_state(EditForm.name.state)

@dp.message_handler(state=EditForm.name)
async def edit_name(message,state):
    name=(message.text or "").strip()
    if not name or len(name)>180: return await message.answer("Название: от 1 до 180 символов.")
    await state.update_data(name=name); await message.answer("Новая цена (целое число):"); await EditForm.price.set()

@dp.message_handler(state=EditForm.price)
async def edit_price(message,state):
    try: price=int((message.text or "").replace(" ",""))
    except ValueError: return await message.answer("Введите целое число.")
    if price<0: return await message.answer("Цена не может быть отрицательной.")
    await state.update_data(price=price); await message.answer("Новое описание или /skip:"); await EditForm.description.set()

@dp.message_handler(commands=["skip"],state=EditForm.description)
async def edit_skip(message,state):
    d=await state.get_data(); p=db.get_product(d["product_id"])
    db.save_product(d["product_id"],d["name"],d["price"],p["description"],p["category_id"])
    await state.finish(); await message.answer("Товар обновлён.",reply_markup=menu())

@dp.message_handler(state=EditForm.description)
async def edit_description(message,state):
    d=await state.get_data(); p=db.get_product(d["product_id"])
    db.save_product(d["product_id"],d["name"],d["price"],(message.text or "")[:2000],p["category_id"])
    await state.finish(); await message.answer("Товар обновлён.",reply_markup=menu())

@dp.callback_query_handler(lambda c:c.data.startswith("delete:"))
async def delete_product(call):
    if not admin(call.from_user.id): return await call.answer("Нет доступа",show_alert=True)
    pid=int(call.data.split(":")[1]); p=db.get_product(pid)
    if p and p["image_file"]:
        try: os.remove(p["image_file"])
        except OSError: pass
    db.delete_product(pid); await call.answer("Товар удалён",show_alert=True)
    await call.message.answer("Товар удалён.",reply_markup=menu())

@dp.callback_query_handler(lambda c:c.data=="new_product")
async def new_product(call):
    if not admin(call.from_user.id): return await call.answer("Нет доступа",show_alert=True)
    await call.answer(); await call.message.answer("Введите название товара:"); await ProductForm.name.set()

@dp.message_handler(state=ProductForm.name)
async def product_name(message,state):
    name=(message.text or "").strip()
    if not 1<=len(name)<=180: return await message.answer("Название: от 1 до 180 символов.")
    await state.update_data(name=name); await message.answer("Введите цену целым числом (например 1250):"); await ProductForm.price.set()

@dp.message_handler(state=ProductForm.price)
async def product_price(message,state):
    try: price=int((message.text or "").replace(" ",""))
    except ValueError: return await message.answer("Цена должна быть целым числом.")
    if price<0: return await message.answer("Цена не может быть отрицательной.")
    await state.update_data(price=price); await message.answer("Введите описание товара или /skip:"); await ProductForm.description.set()

@dp.message_handler(commands=["skip"],state=ProductForm.description)
async def skip_description(message,state):
    await state.update_data(description=""); await choose_category(message,state)

@dp.message_handler(state=ProductForm.description)
async def product_description(message,state):
    await state.update_data(description=(message.text or "")[:2000]); await choose_category(message,state)

async def choose_category(message,state):
    categories=db.list_categories()
    kb=types.InlineKeyboardMarkup(row_width=1)
    kb.add(types.InlineKeyboardButton("Без категории",callback_data="cat:0"))
    for c in categories: kb.add(types.InlineKeyboardButton(c["name"],callback_data=f"cat:{c['id']}"))
    await message.answer("Выберите категорию:",reply_markup=kb); await ProductForm.category.set()

@dp.callback_query_handler(lambda c:c.data.startswith("cat:"),state=ProductForm.category)
async def product_category(call,state):
    await call.answer(); cid=int(call.data.split(":")[1]) or None
    await state.update_data(category_id=cid); await call.message.answer("Пришлите фото товара или /skip:")
    await ProductForm.image.set()

@dp.message_handler(commands=["skip"],state=ProductForm.image)
async def skip_image(message,state):
    await state.update_data(image_file=None); await save_new_product(message,state)

@dp.message_handler(content_types=types.ContentType.PHOTO,state=ProductForm.image)
async def product_image(message,state):
    UPLOAD_DIR.mkdir(parents=True,exist_ok=True)
    photo=message.photo[-1]
    file=await bot.get_file(photo.file_id)
    path=UPLOAD_DIR/f"{uuid.uuid4().hex}.jpg"
    await bot.download_file(file.file_path,destination=path)
    await state.update_data(image_file=str(path)); await save_new_product(message,state)

@dp.message_handler(state=ProductForm.image)
async def image_invalid(message):
    await message.answer("Пришлите изображение или /skip.")

async def save_new_product(message,state):
    d=await state.get_data()
    pid=db.save_product(name=d["name"],price=d["price"],description=d.get("description",""),
        category_id=d.get("category_id"),image_file=d.get("image_file"))
    await state.finish(); await message.answer(f"Товар «{d['name']}» добавлен (ID {pid}).",reply_markup=menu())

@dp.callback_query_handler(lambda c:c.data=="categories")
async def categories(call):
    if not admin(call.from_user.id): return await call.answer("Нет доступа",show_alert=True)
    rows=db.list_categories(); kb=types.InlineKeyboardMarkup(row_width=1)
    for c in rows: kb.add(types.InlineKeyboardButton("🗑 "+c["name"],callback_data=f"catdel:{c['id']}"))
    kb.add(types.InlineKeyboardButton("➕ Добавить категорию",callback_data="catnew"))
    kb.add(types.InlineKeyboardButton("Главное меню",callback_data="home"))
    await call.answer(); await call.message.answer("Категории (нажмите для удаления):",reply_markup=kb)

@dp.callback_query_handler(lambda c:c.data=="catnew")
async def catnew(call):
    if not admin(call.from_user.id): return await call.answer("Нет доступа",show_alert=True)
    await call.answer(); await call.message.answer("Название новой категории:"); await CategoryForm.name.set()

@dp.message_handler(state=CategoryForm.name)
async def catname(message,state):
    name=(message.text or "").strip()
    if not name or len(name)>100: return await message.answer("Название должно быть от 1 до 100 символов.")
    db.save_category(name); await state.finish(); await message.answer("Категория сохранена.",reply_markup=menu())

@dp.callback_query_handler(lambda c:c.data.startswith("catdel:"))
async def catdelete(call):
    if not admin(call.from_user.id): return await call.answer("Нет доступа",show_alert=True)
    db.delete_category(int(call.data.split(":")[1])); await call.answer("Категория удалена")
    await call.message.answer("Категория удалена. Товары останутся без категории.")

@dp.callback_query_handler(lambda c:c.data=="orders")
async def orders(call):
    if not admin(call.from_user.id): return await call.answer("Нет доступа",show_alert=True)
    rows=db.recent_orders(20); await call.answer()
    if not rows: return await call.message.answer("Заказов пока нет.")
    for o in rows:
        text=(f"Заказ №{o['id']} · {o['created_at']}\n{o['customer_name']} · {o['phone']}\n"
              f"{o['delivery_method']} · {money(o['total'])}\nОплата: {o['payment_status']}\nСтатус: {o['order_status']}")
        await call.message.answer(text)

@dp.message_handler(commands=["help"])
async def help_cmd(message):
    if admin(message.from_user.id): await message.answer("/start — панель\n/cancel — отмена текущего действия")

def run(): executor.start_polling(dp,skip_updates=True)
