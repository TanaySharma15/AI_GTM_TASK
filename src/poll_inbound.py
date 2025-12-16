import time
import requests
from db import get_conn

WAHA_API_KEY = "0d0f90ba8e43417c8e9449495abce83b"
SESSION = "default"
BASE_URL = f"http://localhost:3000/api/{SESSION}"

HEADERS = {
    "X-API-Key": WAHA_API_KEY
}

seen_message_ids = set()

def detect_intent(text):
    t = text.strip().lower()
    if t == "1":
        return "schedule_call"
    if t == "2":
        return "remind_later"
    return None

def extract_list(payload, possible_keys):
    """
    WAHA may return:
    - list
    - dict with 'data'
    - dict with 'chats'
    - dict with 'messages'
    """
    if isinstance(payload, list):
        return payload

    if isinstance(payload, dict):
        for key in possible_keys:
            if key in payload and isinstance(payload[key], list):
                return payload[key]

    return []

def poll():
    print("Polling inbound messages (WAHA WEBJS)…")

    while True:
        try:
            # 1️⃣ Fetch chats
            chats_resp = requests.get(
                f"{BASE_URL}/chats",
                headers=HEADERS,
                timeout=10
            )
            chats_json = chats_resp.json()
            chats = extract_list(chats_json, ["chats", "data"])

            if not chats:
                # Nothing to poll yet
                time.sleep(5)
                continue

            for chat in chats:
                if not isinstance(chat, dict):
                    continue

                chat_id = chat.get("id")
                if not chat_id:
                    continue

                # 2️⃣ Fetch messages for chat
                msgs_resp = requests.get(
                    f"{BASE_URL}/messages/{chat_id}",
                    headers=HEADERS,
                    params={"limit": 10},
                    timeout=10
                )
                msgs_json = msgs_resp.json()
                messages = extract_list(msgs_json, ["messages", "data"])

                for m in messages:
                    if not isinstance(m, dict):
                        continue

                    msg_id = m.get("id")
                    if not msg_id or msg_id in seen_message_ids:
                        continue

                    seen_message_ids.add(msg_id)

                    # Ignore our own messages
                    if m.get("fromMe"):
                        continue

                    phone = m.get("from", "").replace("@c.us", "")
                    text = m.get("body", "").strip()

                    if not phone or not text:
                        continue

                    print(f"[INBOUND] {phone}: {text}")

                    conn = get_conn()
                    cur = conn.cursor()

                    cur.execute("SELECT id FROM users WHERE phone=?", (phone,))
                    row = cur.fetchone()
                    if not row:
                        conn.close()
                        continue

                    user_id = row[0]
                    intent = detect_intent(text)

                    cur.execute("""
                        INSERT INTO conversations (user_id, direction, message, intent)
                        VALUES (?, 'inbound', ?, ?)
                    """, (user_id, text, intent))

                    if intent:
                        cur.execute("""
                            UPDATE user_state
                            SET last_intent=?
                            WHERE user_id=?
                        """, (intent, user_id))

                    conn.commit()
                    conn.close()

                    print(f"[STORED] intent={intent}")

        except Exception as e:
            print("Polling error:", repr(e))

        time.sleep(5)

if __name__ == "__main__":
    poll()
