from playwright.sync_api import sync_playwright
from dotenv import load_dotenv
from flask import Flask
import os
import requests
import time
import json
import threading
import tempfile

load_dotenv()

TARGET_CHATS = [
    "Максим",
    "Артём",
    "Бригада 2",
    "Владимир Асташкин",
]

TOKEN = os.getenv("TOKEN")
CHAT_ID = os.getenv("CHAT_ID")

chat_previews = {}
seen = set()
tg_offset = None
selected_chat = None


def send_text(text):
    requests.post(
        f"https://api.telegram.org/bot{TOKEN}/sendMessage",
        data={
            "chat_id": CHAT_ID,
            "text": text,
        },
    )


def send_photo(photo_url, caption=""):
    requests.post(
        f"https://api.telegram.org/bot{TOKEN}/sendPhoto",
        data={
            "chat_id": CHAT_ID,
            "photo": photo_url,
            "caption": caption,
        },
    )

def go_home(page):
    back_btn = page.locator('button.backBtn[aria-label="Перейти назад"]').first

    if back_btn.count() > 0:
        back_btn.click()
        time.sleep(0.7)
    else:
        page.keyboard.press("Escape")
        time.sleep(0.5)

def send_chat_selector():
    keyboard = []

    for chat in TARGET_CHATS:
        keyboard.append([
            {
                "text": chat,
                "callback_data": f"select_chat:{chat}"
            }
        ])

    requests.post(
        f"https://api.telegram.org/bot{TOKEN}/sendMessage",
        data={
            "chat_id": CHAT_ID,
            "text": "Выбери чат для отправки:",
            "reply_markup": json.dumps({
                "inline_keyboard": keyboard
            })
        }
    )

def check_chat_list(page):
    for chat_name in TARGET_CHATS:
        chat = page.locator("span.name").filter(has_text=chat_name).first

        if chat.count() == 0:
            print(f"Чат не найден на главном экране: {chat_name}")
            continue

        # Берём весь текст рядом с названием чата
        chat_block = chat.locator("xpath=ancestor::*[contains(@class, 'item')][1]")
        preview_text = chat_block.inner_text().strip()

        old_preview = chat_previews.get(chat_name)

        if old_preview is None:
            chat_previews[chat_name] = preview_text
            continue

        if preview_text != old_preview:
            print(f"Новое сообщение в чате: {chat_name}")

            chat_previews[chat_name] = preview_text

            chat.click()
            time.sleep(1.5)

            read_latest_message(page, chat_name)

            go_home(page)

def read_latest_message(page, chat_name):
    items = page.locator("div.item").all()

    new_messages = []

    # Берём последние 10 сообщений и ищем новые
    for item in items[-10:]:
        data = get_message_data(item, chat_name)

        if not data:
            continue

        if data["fingerprint"] in seen:
            continue

        seen.add(data["fingerprint"])
        new_messages.append(data)

    # Отправляем в нормальном порядке: старое → новое
    for data in new_messages:
        if data["text"]:
            send_text(
                f"📨 MAX\n"
                f"💬 Чат: {data['chat']}\n"
                f"🕒 Время: {data['time']}\n\n"
                f"{data['text']}"
            )

        for image_url in data["images"]:
            send_photo(
                image_url,
                caption=f"📨 MAX\n💬 Чат: {data['chat']}\n🕒 {data['time']}"
            )

        for sticker in data.get("stickers", []):
            try:
                path = f"/tmp/sticker_{int(time.time() * 1000)}.png"

                time.sleep(0.3)
                sticker.screenshot(path=path)

                with open(path, "rb") as file:
                    requests.post(
                        f"https://api.telegram.org/bot{TOKEN}/sendPhoto",
                        data={
                            "chat_id": CHAT_ID,
                            "caption": (
                                f"📨 MAX\n"
                                f"💬 Чат: {data['chat']}\n"
                                f"🕒 {data['time']}\n"
                                f"🧩 Стикер"
                            )
                        },
                        files={
                            "photo": file
                        }
                    )

            except Exception as e:
                print("Ошибка отправки стикера:", e)

def get_message_data(item, chat_name):
    variant_el = item.locator("[data-bubbles-variant]").first
    variant = ""

    if variant_el.count() > 0:
        variant = variant_el.get_attribute("data-bubbles-variant") or ""

    # Берём только входящие сообщения
    if variant != "incoming":
        return None

    text = ""

    for el in item.locator("div.bubble > span.text").all():
        try:
            t = el.inner_text().strip()
            if t:
                text += t + "\n"
        except:
            pass

    images = []

    for img in item.locator("div.bubble img").all():
        try:
            src = img.get_attribute("src")
            if src:
                images.append(src)
        except:
            pass

    stickers = []

    for canvas in item.locator("div.emojis canvas").all():
        try:
            stickers.append(canvas)
        except:
            pass

    time_text = ""

    meta = item.locator("span.meta").first
    if meta.count() > 0:
        try:
            time_text = meta.inner_text().strip()
        except:
            pass

    if not text and not images and not stickers:
        return None

    fingerprint = f"{chat_name}|{time_text}|{text.strip()}|{'|'.join(images)}|stickers:{len(stickers)}"

    return {
        "chat": chat_name,
        "time": time_text,
        "text": text.strip(),
        "images": images,
        "fingerprint": fingerprint,
        "stickers": stickers,
    }

def send_to_max(page, chat_name, text):
    chat = page.locator("span.name").filter(has_text=chat_name).first

    if chat.count() == 0:
        print(f"Чат не найден: {chat_name}")
        return False

    chat.click()
    time.sleep(1)

    box = page.locator('div.contenteditable[role="textbox"]').first
    box.click()

    try:
        box.fill(text)
    except:
        page.keyboard.type(text)

    page.keyboard.press("Enter")

    time.sleep(0.5)
    go_home(page)
    time.sleep(0.5)

    chat = page.locator("span.name").filter(has_text=chat_name).first
    chat_block = chat.locator("xpath=ancestor::*[contains(@class, 'item')][1]")
    chat_previews[chat_name] = chat_block.inner_text().strip()

    print(f"Отправлено в {chat_name}: {text}")
    return True

def get_telegram_updates():
    global tg_offset

    params = {
        "timeout": 1,
    }

    if tg_offset:
        params["offset"] = tg_offset

    try:
        response = requests.get(
            f"https://api.telegram.org/bot{TOKEN}/getUpdates",
            params=params,
            timeout=5
        )

        data = response.json()

        if not data.get("ok"):
            return []

        updates = data.get("result", [])

        if updates:
            tg_offset = updates[-1]["update_id"] + 1

        return updates

    except Exception as e:
        print("Ошибка Telegram getUpdates:", e)
        return []


def handle_telegram_commands(page):
    global selected_chat

    updates = get_telegram_updates()

    for update in updates:
        # Обработка нажатия кнопки
        if "callback_query" in update:
            callback = update["callback_query"]
            data = callback.get("data", "")

            if data.startswith("select_chat:"):
                selected_chat = data.replace("select_chat:", "", 1)

                send_text(f"✅ Выбран чат: {selected_chat}\nТеперь просто напиши сообщение.")

            continue

        message = update.get("message")
        if not message:
            continue

        chat_id = str(message["chat"]["id"])

        if chat_id != str(CHAT_ID):
            continue

        text = message.get("text", "").strip()

        if not text:
            continue

        if text == "/chat":
            send_chat_selector()
            continue

        if text == "/chats":
            chats = "\n".join(TARGET_CHATS)
            send_text(f"Доступные чаты:\n{chats}")
            continue

        if text.startswith("/send "):
            command_text = text.replace("/send ", "", 1)
            parts = command_text.split(" ", 1)

            if len(parts) < 2:
                send_text("Формат: /send Чат сообщение")
                continue

            chat_name = parts[0]
            max_text = parts[1]

            result = send_to_max(page, chat_name, max_text)

            if result:
                send_text(f"✅ Отправлено в MAX: {chat_name}")
            else:
                send_text(f"❌ Не смог найти чат: {chat_name}")

            continue

        if selected_chat:
            result = send_to_max(page, selected_chat, text)

            if result:
                send_text(f"✅ Отправлено в MAX: {selected_chat}")
            else:
                send_text(f"❌ Не смог найти чат: {selected_chat}")

            continue

        send_text(
            "Сначала выбери чат командой /chat\n"
            "Или используй /send Чат сообщение"
        )

app = Flask(__name__)

@app.route("/")
def home():
    return "MAX Monitor is running"


def run_web():
    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port)

threading.Thread(
    target=run_web,
    daemon=True
).start()

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True,
    args=[
        "--no-sandbox",
        "--disable-dev-shm-usage"
    ]
)

    context = browser.new_context(
        storage_state="max_session.json"
    )

    page = context.new_page()
    page.goto("https://web.max.ru")

    print("Инициализация: запоминаю текущие сообщения...")

    for chat_name in TARGET_CHATS:
        chat = page.locator("span.name").filter(has_text=chat_name).first

        if chat.count() == 0:
            continue

        chat.click()
        time.sleep(1.5)

        items = page.locator("div.item").all()

        for item in items[-20:]:
            data = get_message_data(item, chat_name)

            if data:
                seen.add(data["fingerprint"])

        go_home(page)

    print("Готово. Старые сообщения не отправляю.")

    while True:
        try:
            handle_telegram_commands(page)

            check_chat_list(page)

            time.sleep(2)

        except Exception as e:
            print("Ошибка:", e)
            time.sleep(5)