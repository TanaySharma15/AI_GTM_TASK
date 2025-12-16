import time
import requests
import pandas as pd
from datetime import datetime
from google import genai
from db import init_db, get_conn

# ================= CONFIG =================

GEMINI_API_KEY = "AIzaSyCibt03SYOOuyfXwY2NLZujBFALj61zifs"
WAHA_API_KEY = "7f70c0f63cfa44429aaa8df8501369c8"
SESSION = "default"
WAHA_SEND_URL = f"http://localhost:3000/api/sendText"

client = genai.Client(api_key=GEMINI_API_KEY)

init_db()

# ================= HELPERS =================

def days_since(ts):
    if not ts:
        return 999
    last = datetime.strptime(ts, "%Y-%m-%d %H:%M:%S")
    return (datetime.now() - last).days

def get_context(user_id):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("""
        SELECT direction, message
        FROM conversations
        WHERE user_id=?
        ORDER BY timestamp DESC
        LIMIT 10
    """, (user_id,))
    rows = cur.fetchall()
    conn.close()

    history = []
    for d, m in reversed(rows):
        who = "User" if d == "inbound" else "Agent"
        history.append(f"{who}: {m}")
    return "\n".join(history)

def generate_message(name, company, context):
    prompt = f"""
You are a WhatsApp follow-up assistant.

Conversation history:
{context}

User:
Name: {name}
Company: {company}

Rules:
- Be polite and short
- Max 3 lines
- End with options:
  1. Schedule a call
  2. Remind me later
"""

    resp = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=prompt
    )
    return resp.text.strip()

def send_whatsapp(phone, text):
    payload = {
        "session": SESSION,
        "chatId": f"{phone}@c.us",
        "text": text
    }
    headers = {
        "X-API-Key": WAHA_API_KEY,
        "Content-Type": "application/json"
    }
    return requests.post(WAHA_SEND_URL, json=payload, headers=headers).status_code

# ================= MAIN =================

def run_agent():
    conn = get_conn()
    cur = conn.cursor()

    leads = pd.read_csv("leads.csv")

    for _, row in leads.iterrows():
        name, phone, company = row["name"], str(row["phone"]), row["company"]

        cur.execute(
            "INSERT OR IGNORE INTO users (name, phone, company) VALUES (?, ?, ?)",
            (name, phone, company)
        )
        cur.execute("SELECT id FROM users WHERE phone=?", (phone,))
        user_id = cur.fetchone()[0]

        cur.execute("SELECT last_contacted FROM user_state WHERE user_id=?", (user_id,))
        st = cur.fetchone()
        if st and days_since(st[0]) < 3:
            continue

        context = get_context(user_id)
        msg = generate_message(name, company, context)

        status = send_whatsapp(phone, msg)
        if status == 201:
            cur.execute("""
                INSERT INTO conversations (user_id, direction, message)
                VALUES (?, 'outbound', ?)
            """, (user_id, msg))

            cur.execute("""
                INSERT OR REPLACE INTO user_state (user_id, last_contacted)
                VALUES (?, ?)
            """, (user_id, datetime.now().strftime("%Y-%m-%d %H:%M:%S")))

            conn.commit()
            time.sleep(10)

    conn.close()

if __name__ == "__main__":
    run_agent()
