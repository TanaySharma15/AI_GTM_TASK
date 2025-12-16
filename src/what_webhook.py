from flask import Flask, request, jsonify
import os
import sqlite3
from datetime import datetime
import requests

from dotenv import load_dotenv
load_dotenv()

from google import genai

app = Flask(__name__)

# ================= CONFIG =================

VERIFY_TOKEN = os.getenv("WEBHOOK_VERIFY_TOKEN")
WHATSAPP_ACCESS_TOKEN = os.getenv("WHATSAPP_ACCESS_TOKEN")
WHATSAPP_PHONE_NUMBER_ID = os.getenv("WHATSAPP_PHONE_NUMBER_ID")
GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY")
CALCOM_SCHEDULING_URL = "https://cal.com/webtanaydev-5eif95/15min"

assert VERIFY_TOKEN
assert WHATSAPP_ACCESS_TOKEN
assert WHATSAPP_PHONE_NUMBER_ID
assert GOOGLE_API_KEY

WHATSAPP_API_URL = "https://graph.facebook.com/v18.0/{PHONE_NUMBER_ID}/messages"

# ================= GEMINI CLIENT =================

client = genai.Client()

# ================= DATABASE HELPERS =================

def get_db():
    return sqlite3.connect("gtm_system.db")

def init_intent_table():
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS user_intent (
            phone TEXT PRIMARY KEY,
            intent TEXT,
            updated_at TEXT
        )
    """)
    conn.commit()
    conn.close()

init_intent_table()

def set_intent(phone: str, intent: str):
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        INSERT OR REPLACE INTO user_intent (phone, intent, updated_at)
        VALUES (?, ?, ?)
    """, (phone, intent, datetime.now().isoformat()))
    conn.commit()
    conn.close()

def get_intent(phone: str):
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT intent FROM user_intent WHERE phone=?", (phone,))
    row = cur.fetchone()
    conn.close()
    return row[0] if row else None

# ================= WHATSAPP HELPERS =================

def send_whatsapp_message(phone: str, message: str):
    url = WHATSAPP_API_URL.replace("{PHONE_NUMBER_ID}", WHATSAPP_PHONE_NUMBER_ID)

    headers = {
        "Authorization": f"Bearer {WHATSAPP_ACCESS_TOKEN}",
        "Content-Type": "application/json"
    }

    payload = {
        "messaging_product": "whatsapp",
        "to": phone,
        "type": "text",
        "text": {"body": message}
    }

    try:
        r = requests.post(url, headers=headers, json=payload)
        r.raise_for_status()
        return r.json()
    except Exception as e:
        print("WhatsApp send error:", e)
        return None

def mark_message_read(message_id: str):
    url = WHATSAPP_API_URL.replace("{PHONE_NUMBER_ID}", WHATSAPP_PHONE_NUMBER_ID)

    headers = {
        "Authorization": f"Bearer {WHATSAPP_ACCESS_TOKEN}",
        "Content-Type": "application/json"
    }

    payload = {
        "messaging_product": "whatsapp",
        "status": "read",
        "message_id": message_id
    }

    try:
        requests.post(url, headers=headers, json=payload)
    except:
        pass

# ================= CONVERSATION STORAGE =================

def save_conversation(phone, message, sender, message_id=None):
    conn = get_db()
    cur = conn.cursor()

    cur.execute("""
        INSERT INTO conversations (lead_phone, message, sender, message_id, timestamp)
        VALUES (?, ?, ?, ?, ?)
    """, (phone, message, sender, message_id, datetime.now().strftime("%Y-%m-%d %H:%M:%S")))

    cur.execute("""
        UPDATE leads
        SET last_contact_date=?, last_message=?
        WHERE phone=?
    """, (datetime.now().strftime("%Y-%m-%d"), message, phone))

    conn.commit()
    conn.close()

# ================= KNOWLEDGE BASE =================

def search_knowledge_base(query: str):
    conn = get_db()
    cur = conn.cursor()

    q = query.lower()
    cur.execute("SELECT answer, keywords FROM knowledge_base")
    rows = cur.fetchall()
    conn.close()

    best_score = 0
    best_answer = None

    for answer, keywords in rows:
        score = sum(1 for k in keywords.split(",") if k.strip() in q)
        if score > best_score:
            best_score = score
            best_answer = answer

    return best_answer  # None if not found

# ================= INTENT LOGIC =================

def is_question(text: str) -> bool:
    triggers = [
        "?", "how", "what", "when", "where", "why",
        "price", "pricing", "cost", "feature", "integration"
    ]
    text = text.lower()
    return any(t in text for t in triggers)

# ================= CORE HANDLER =================

def handle_message(phone: str, text: str, message_id: str):
    text_clean = text.strip().lower()

    save_conversation(phone, text, "lead", message_id)

    intent = get_intent(phone)

    # ---------- CASE 1: Waiting for Yes / No ----------
    if intent == "awaiting_schedule_confirmation":
        if text_clean in ["yes", "y", "ok", "sure"]:
            reply = (
                 "Perfect 👍\n\n"
            "You can book a time that works best for you using the link below:\n\n"
            f"📅 Schedule your call: {CALCOM_SCHEDULING_URL}\n\n"
            "Once booked, our team will be ready to speak with you."
            )
            send_whatsapp_message(phone, reply)
            save_conversation(phone, reply, "agent")
            set_intent(phone, "scheduled")
            return

        if text_clean in ["no", "n", "not now"]:
            reply = (
                "No problem at all 🙂\n"
                "Feel free to message anytime if you need help."
            )
            send_whatsapp_message(phone, reply)
            save_conversation(phone, reply, "agent")
            set_intent(phone, "declined")
            return

        reply = "Please reply with *Yes* or *No* 🙂"
        send_whatsapp_message(phone, reply)
        save_conversation(phone, reply, "agent")
        return

    # ---------- CASE 2: Question ----------
    if is_question(text):
        kb_answer = search_knowledge_base(text)

        if kb_answer:
            send_whatsapp_message(phone, kb_answer)
            save_conversation(phone, kb_answer, "agent")
            return

        # KB miss → scheduling offer
        fallback = (
            "I don’t have the exact answer to that right now 🤔\n\n"
            "Would you like me to schedule a quick call for you?\n\n"
            "Reply with:\n"
            "👉 Yes\n"
            "👉 No"
        )
        send_whatsapp_message(phone, fallback)
        save_conversation(phone, fallback, "agent")
        set_intent(phone, "awaiting_schedule_confirmation")
        return

    # ---------- CASE 3: Normal message ----------
    reply = "Thanks for your message! Let me know how I can help 🙂"
    send_whatsapp_message(phone, reply)
    save_conversation(phone, reply, "agent")

# ================= WEBHOOK ROUTES =================

@app.route("/webhook", methods=["GET"])
def webhook_verify():
    mode = request.args.get("hub.mode")
    token = request.args.get("hub.verify_token")
    challenge = request.args.get("hub.challenge")

    if mode == "subscribe" and token == VERIFY_TOKEN:
        print("✅ Webhook verified")
        return challenge, 200

    return "Forbidden", 403

@app.route("/webhook", methods=["POST"])
def webhook_receive():
    data = request.get_json()
    print("Received webhook:", data)

    if data.get("object") == "whatsapp_business_account":
        for entry in data.get("entry", []):
            for change in entry.get("changes", []):
                value = change.get("value", {})
                for msg in value.get("messages", []):
                    phone = msg.get("from")
                    message_id = msg.get("id")
                    if msg.get("type") == "text":
                        text = msg.get("text", {}).get("body", "")
                        handle_message(phone, text, message_id)
                        mark_message_read(message_id)

    return jsonify({"status": "ok"}), 200

# ================= HEALTH =================

@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "ok", "time": datetime.now().isoformat()})

# ================= START =================

if __name__ == "__main__":
    print("🚀 WhatsApp Webhook Server running")
    app.run(host="0.0.0.0", port=5000, debug=True)
