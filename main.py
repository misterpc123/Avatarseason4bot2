import json
import threading
import time
from datetime import datetime, timedelta, timezone
import telebot
from telebot import types

# 🔑 Токен бота
BOT_TOKEN = "8405673770:AAEMpm2wI-nJGuWb7Ape89EU7fr3EKmB6d4"

# 👑 ID администратора
ADMIN_ID = 8311951950

# 📂 Файлы данных
PREDICTIONS_FILE = "predictions.json"
SCORES_FILE = "scores.json"
USERS_FILE = "users.json"
STATE_FILE = "state.json"
SCHEDULE_FILE = "schedule.json"
USER_STATE_FILE = "user_state.json"

# 📅 Настройки
START_DATE = datetime(2025, 11, 9, tzinfo=timezone.utc)
TOTAL_EPISODES = 10

bot = telebot.TeleBot(BOT_TOKEN, parse_mode="HTML")


# ---------- ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ ----------

def load_data(file, default):
    try:
        with open(file, "r", encoding="utf-8") as f:
            return json.load(f)
    except:
        return default


def save_data(file, data):
    with open(file, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def get_moscow_time():
    return datetime.now(timezone.utc) + timedelta(hours=3)


def get_current_episode():
    now = get_moscow_time()
    monday_after_start = START_DATE + timedelta(days=1)
    if now < monday_after_start:
        return 1
    weeks_passed = ((now - monday_after_start).days // 7) + 1
    return min(TOTAL_EPISODES, weeks_passed)


def is_predictions_open():
    state = load_data(STATE_FILE, {"open": False})
    return state.get("open", False)


def set_predictions_state(open_state: bool):
    save_data(STATE_FILE, {"open": open_state})


# ---------- СОСТОЯНИЕ ПОЛЬЗОВАТЕЛЕЙ ----------

def get_user_state(uid):
    state = load_data(USER_STATE_FILE, {})
    return state.get(str(uid))


def set_user_state(uid, data):
    state = load_data(USER_STATE_FILE, {})
    state[str(uid)] = data
    save_data(USER_STATE_FILE, state)


def clear_user_state(uid):
    state = load_data(USER_STATE_FILE, {})
    if str(uid) in state:
        del state[str(uid)]
        save_data(USER_STATE_FILE, state)


# ---------- ГЛАВНОЕ МЕНЮ ----------

@bot.message_handler(commands=["start"])
def start_handler(message):
    clear_user_state(message.from_user.id)
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True)
    markup.add("🎯 Сделать прогноз", "🏆 Таблица", "📅 Сколько серий осталось")
    if message.from_user.id == ADMIN_ID:
        markup.add("⚙️ Админ-панель")
    bot.send_message(message.chat.id, "🎯 Конкурс прогнозов «Аватар 4 сезон»", reply_markup=markup)


# ---------- ПРОГНОЗЫ ----------

@bot.message_handler(func=lambda m: m.text == "🎯 Сделать прогноз")
def choose_episode(message):
    if not is_predictions_open() and message.from_user.id != ADMIN_ID:
        bot.send_message(message.chat.id, "⛔ Прогнозы сейчас закрыты. Откроются в назначенное время.")
        return

    current = get_current_episode()
    markup = types.InlineKeyboardMarkup(row_width=2)
    for i in range(1, TOTAL_EPISODES + 1):
        if i <= current:
            markup.add(types.InlineKeyboardButton(f"📺 {i} выпуск", callback_data=f"episode_{i}"))
        else:
            markup.add(types.InlineKeyboardButton(f"🔒 {i} выпуск (ещё не открыт)", callback_data="locked"))
    bot.send_message(message.chat.id, "📅 Выбери выпуск:", reply_markup=markup)


@bot.callback_query_handler(func=lambda c: c.data.startswith("episode_"))
def episode_selected(call):
    if not is_predictions_open() and call.from_user.id != ADMIN_ID:
        bot.answer_callback_query(call.id, "⛔ Прогнозы закрыты.")
        return
    ep = int(call.data.split("_")[1])
    msg = bot.send_message(
        call.message.chat.id,
        f"✏️ Введи прогноз для {ep}-го выпуска:\n"
        "• Кто 3 аватара попадут в номинацию?\n"
        "• Кто, по твоему мнению, вылетит?"
    )
    set_user_state(call.from_user.id, {"state": "predicting", "episode": ep})
    bot.register_next_step_handler(msg, save_prediction)


@bot.message_handler(func=lambda m: get_user_state(m.from_user.id) and get_user_state(m.from_user.id).get("state") == "predicting")
def save_prediction(message):
    if message.text in ["🏆 Таблица", "⚙️ Админ-панель", "📅 Сколько серий осталось", "🎯 Сделать прогноз"]:
        bot.send_message(message.chat.id, "❗ Заверши ввод прогноза перед переходом в другое меню.")
        return

    state = get_user_state(message.from_user.id)
    ep = state["episode"]
    text = message.text.strip()

    if len(text) < 5:
        bot.send_message(message.chat.id, "❗ Прогноз слишком короткий. Напиши подробнее.")
        return

    # Сохраняем прогноз во временное состояние
    state["temp_prediction"] = text
    set_user_state(message.from_user.id, state)

    markup = types.InlineKeyboardMarkup()
    markup.add(
        types.InlineKeyboardButton("✅ Подтвердить", callback_data=f"confirm_{ep}"),
        types.InlineKeyboardButton("❌ Отменить", callback_data=f"cancel_{ep}")
    )

    bot.send_message(
        message.chat.id,
        f"📋 Твой прогноз на {ep}-й выпуск:\n\n{text}\n\nПодтверждаешь?",
        reply_markup=markup
    )


@bot.callback_query_handler(func=lambda c: c.data.startswith("confirm_"))
def confirm_prediction(call):
    ep = int(call.data.split("_")[1])
    state = get_user_state(call.from_user.id)
    if not state or "temp_prediction" not in state:
        bot.answer_callback_query(call.id, "❗ Нет прогноза для подтверждения.")
        return

    text = state["temp_prediction"]
    user = call.from_user.full_name
    preds = load_data(PREDICTIONS_FILE, {})
    preds.setdefault(user, {})[str(ep)] = text
    save_data(PREDICTIONS_FILE, preds)
    clear_user_state(call.from_user.id)

    markup = types.ReplyKeyboardMarkup(resize_keyboard=True)
    markup.add("⬅️ Назад")

    bot.edit_message_text(
        f"✅ Прогноз на {ep}-й выпуск сохранён!\n\n📋 {text}",
        chat_id=call.message.chat.id,
        message_id=call.message.message_id
    )
    bot.send_message(call.message.chat.id, "Возврат в меню:", reply_markup=markup)


@bot.callback_query_handler(func=lambda c: c.data.startswith("cancel_"))
def cancel_prediction(call):
    clear_user_state(call.from_user.id)
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True)
    markup.add("⬅️ Назад")
    bot.edit_message_text("❌ Прогноз отменён. Возврат в меню.", chat_id=call.message.chat.id,
                          message_id=call.message.message_id)
    bot.send_message(call.message.chat.id, "Вы в меню:", reply_markup=markup)


# ---------- ТУРНИРНАЯ ТАБЛИЦА ----------

@bot.message_handler(func=lambda m: m.text == "🏆 Таблица")
def show_table(message):
    clear_user_state(message.from_user.id)
    scores = load_data(SCORES_FILE, {})
    if not scores:
        bot.send_message(message.chat.id, "📊 Таблица пуста.")
        return
    text = "🏆 <b>Турнирная таблица</b>\n\n"
    for i, (user, pts) in enumerate(sorted(scores.items(), key=lambda x: x[1], reverse=True), 1):
        text += f"{i}. {user} — {pts} баллов\n"
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True)
    markup.add("⬅️ Назад")
    bot.send_message(message.chat.id, text, reply_markup=markup)


# ---------- ОСТАЛОСЬ СЕРИЙ ----------

@bot.message_handler(func=lambda m: m.text == "📅 Сколько серий осталось")
def episodes_info(message):
    clear_user_state(message.from_user.id)
    cur = get_current_episode()
    left = TOTAL_EPISODES - cur
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True)
    markup.add("⬅️ Назад")
    bot.send_message(message.chat.id, f"📅 Сейчас {cur}-й выпуск. Осталось {left}/10.", reply_markup=markup)


# ---------- АДМИН-ПАНЕЛЬ ----------

@bot.message_handler(func=lambda m: m.text == "⚙️ Админ-панель")
def admin_panel(message):
    if message.from_user.id != ADMIN_ID:
        return
    clear_user_state(message.from_user.id)
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True)
    markup.add("📂 Просмотреть прогнозы", "📈 Начислить баллы")
    markup.add("🟢 Открыть прогнозы", "🔴 Закрыть прогнозы")
    markup.add("📅 Назначить дату открытия", "⬅️ Назад")
    bot.send_message(message.chat.id, "⚙️ Админ-панель", reply_markup=markup)


@bot.message_handler(func=lambda m: m.text == "📅 Назначить дату открытия")
def set_opening_time(message):
    if message.from_user.id != ADMIN_ID:
        return
    msg = bot.send_message(message.chat.id, "📆 Введи дату и время открытия (формат: 2025-11-10 00:00)")
    bot.register_next_step_handler(msg, save_schedule)


def save_schedule(message):
    try:
        dt = datetime.strptime(message.text, "%Y-%m-%d %H:%M")
        save_data(SCHEDULE_FILE, {"open_time": dt.strftime("%Y-%m-%d %H:%M")})
        bot.send_message(message.chat.id, f"✅ Выпуск откроется {message.text} (МСК).")
    except:
        bot.send_message(message.chat.id, "❌ Неверный формат. Пример: 2025-11-10 00:00")


@bot.message_handler(func=lambda m: m.text == "📂 Просмотреть прогнозы")
def view_predictions(message):
    if message.from_user.id != ADMIN_ID:
        return
    preds = load_data(PREDICTIONS_FILE, {})
    if not preds:
        bot.send_message(message.chat.id, "📁 Пока никто не оставил прогноз.")
        return
    text = "📋 <b>Прогнозы пользователей:</b>\n\n"
    for user, eps in preds.items():
        text += f"<b>{user}</b>:\n"
        for ep, val in eps.items():
            text += f"  • {ep} выпуск — {val}\n"
        text += "\n"
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True)
    markup.add("⬅️ Назад")
    bot.send_message(message.chat.id, text, reply_markup=markup)


@bot.message_handler(func=lambda m: m.text == "📈 Начислить баллы")
def add_points(message):
    if message.from_user.id != ADMIN_ID:
        return
    msg = bot.send_message(message.chat.id, "⚙️ Введи: Имя баллы (через пробел)\nНапр.: Иван 15")
    bot.register_next_step_handler(msg, process_points)


def process_points(message):
    try:
        name, pts = message.text.rsplit(" ", 1)
        pts = int(pts)
    except:
        bot.send_message(message.chat.id, "❗ Ошибка формата. Попробуй ещё раз.")
        return
    scores = load_data(SCORES_FILE, {})
    scores[name] = scores.get(name, 0) + pts
    save_data(SCORES_FILE, scores)
    bot.send_message(message.chat.id, f"✅ Добавлено {pts} баллов для {name}")


@bot.message_handler(func=lambda m: m.text == "⬅️ Назад")
def back_to_menu(message):
    clear_user_state(message.from_user.id)
    start_handler(message)


# ---------- АВТОМАТИЧЕСКИЙ КОНТРОЛЛЕР ----------

def scheduler():
    while True:
        now = get_moscow_time()
        schedule = load_data(SCHEDULE_FILE, {})
        if "open_time" in schedule:
            open_time = datetime.strptime(schedule["open_time"], "%Y-%m-%d %H:%M")
            if now.replace(tzinfo=None) >= open_time and not is_predictions_open():
                set_predictions_state(True)
                print("🟢 Прогнозы открыты по расписанию.")

        # закрытие каждое воскресенье 12:00
        if now.weekday() == 6 and now.hour == 12 and now.minute == 0:
            set_predictions_state(False)
            print("🔴 Прогнозы закрыты автоматически (вс 12:00).")

        time.sleep(60)


def run_scheduler():
    threading.Thread(target=scheduler, daemon=True).start()


# ---------- ЗАПУСК ЧЕРЕЗ FLASK (для Render) ----------

from flask import Flask, request

app = Flask(__name__)

@app.route('/')
def home():
    return "Бот работает на Render!"

@app.route(f'/{BOT_TOKEN}', methods=['POST'])
def webhook():
    json_str = request.get_data().decode('utf-8')
    update = telebot.types.Update.de_json(json_str)
    bot.process_new_updates([update])
    return "!", 200

if __name__ == "__main__":
    import os
    print("🤖 Бот запущен через Flask и ждёт вебхуков...")
    run_scheduler()
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
