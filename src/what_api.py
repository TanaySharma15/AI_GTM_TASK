import os
import csv
import json
import sqlite3
from datetime import datetime, timedelta
import requests
from typing import List, Dict, Optional
import time

from dotenv import load_dotenv
load_dotenv()

# ================= CONFIGURATION =================

WHATSAPP_PHONE_NUMBER_ID = os.getenv("WHATSAPP_PHONE_NUMBER_ID")
WHATSAPP_ACCESS_TOKEN = os.getenv("WHATSAPP_ACCESS_TOKEN")
GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY")

assert WHATSAPP_PHONE_NUMBER_ID, "WHATSAPP_PHONE_NUMBER_ID not set"
assert WHATSAPP_ACCESS_TOKEN, "WHATSAPP_ACCESS_TOKEN not set"
assert GOOGLE_API_KEY, "GOOGLE_API_KEY not set"

WHATSAPP_API_URL = "https://graph.facebook.com/v18.0/{PHONE_NUMBER_ID}/messages"

# ================= GEMINI SETUP (FIXED) =================

from google import genai
client = genai.Client()

# ================= DATABASE SETUP =================

def init_database():
    conn = sqlite3.connect('gtm_system.db')
    cursor = conn.cursor()

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS leads (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            company TEXT,
            phone TEXT UNIQUE NOT NULL,
            last_contact_date TEXT,
            last_message TEXT,
            status TEXT DEFAULT 'active',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS conversations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            lead_phone TEXT NOT NULL,
            message TEXT NOT NULL,
            sender TEXT NOT NULL,
            timestamp TEXT DEFAULT CURRENT_TIMESTAMP,
            message_id TEXT
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS knowledge_base (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            question TEXT NOT NULL,
            answer TEXT NOT NULL,
            keywords TEXT,
            category TEXT
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS outreach_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            lead_phone TEXT NOT NULL,
            channel TEXT DEFAULT 'WhatsApp',
            status TEXT NOT NULL,
            timestamp TEXT DEFAULT CURRENT_TIMESTAMP,
            error_message TEXT
        )
    ''')

    conn.commit()
    conn.close()
    print("✅ Database initialized successfully")

# ================= CSV IMPORT =================

def import_leads_from_csv(csv_file_path: str):
    conn = sqlite3.connect('gtm_system.db')
    cursor = conn.cursor()

    imported, skipped = 0, 0

    with open(csv_file_path, encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            phone = (row.get("phone") or "").replace(" ", "").replace("-", "")
            if not phone:
                skipped += 1
                continue

            cursor.execute('''
                INSERT OR IGNORE INTO leads
                (name, company, phone, last_contact_date, last_message)
                VALUES (?, ?, ?, ?, ?)
            ''', (
                row.get("name", "Unknown"),
                row.get("company", ""),
                phone,
                row.get("last_contact_date", ""),
                row.get("last_message", "")
            ))

            imported += cursor.rowcount

    conn.commit()
    conn.close()
    print(f"✅ Imported {imported} leads, skipped {skipped} duplicates")

# ================= KNOWLEDGE BASE =================

def setup_knowledge_base():
    conn = sqlite3.connect('gtm_system.db')
    cursor = conn.cursor()

    entries = [
        ("What are your pricing plans?",
         "We offer Basic ($29/mo), Pro ($99/mo), and Enterprise (custom).",
         "price,pricing,cost,plan",
         "pricing"),

        ("What features do you offer?",
         "CRM integration, automated follow-ups, AI messaging, analytics.",
         "features,offer,include",
         "features"),
    ]

    for q, a, k, c in entries:
        cursor.execute('''
            INSERT OR IGNORE INTO knowledge_base
            (question, answer, keywords, category)
            VALUES (?, ?, ?, ?)
        ''', (q, a, k, c))

    conn.commit()
    conn.close()
    print("✅ Knowledge base setup complete")

# ================= WHATSAPP SEND =================

def send_whatsapp_message(phone: str, message: str) -> Dict:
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
        return {"success": True, "data": r.json()}
    except Exception as e:
        return {"success": False, "error": str(e)}

# ================= GEMINI MESSAGE =================

def generate_followup_message(lead_name, company, history, reason):
    context = ""
    for h in history[-5:]:
        who = "User" if h["sender"] == "lead" else "Agent"
        context += f"{who}: {h['message']}\n"

    prompt = f"""
You are a professional WhatsApp follow-up assistant.

Conversation:
{context}

Name: {lead_name}
Company: {company}
Reason: {reason}

Write a polite, short follow-up (2–3 sentences).
"""

    resp = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=prompt
    )
    return resp.text.strip()

# ================= HELPERS =================

def get_conversation_history(phone):
    conn = sqlite3.connect("gtm_system.db")
    cur = conn.cursor()
    cur.execute(
        "SELECT message, sender, timestamp FROM conversations WHERE lead_phone=? ORDER BY timestamp",
        (phone,)
    )
    rows = cur.fetchall()
    conn.close()
    return [{"message": m, "sender": s, "timestamp": t} for m, s, t in rows]

def save_conversation(phone, msg, sender, msg_id=None):
    conn = sqlite3.connect("gtm_system.db")
    cur = conn.cursor()

    cur.execute(
        "INSERT INTO conversations (lead_phone, message, sender, message_id) VALUES (?, ?, ?, ?)",
        (phone, msg, sender, msg_id)
    )

    cur.execute(
        "UPDATE leads SET last_contact_date=?, last_message=? WHERE phone=?",
        (datetime.now().strftime("%Y-%m-%d"), msg, phone)
    )

    conn.commit()
    conn.close()

# ================= MAIN FLOW =================

def process_leads():
    conn = sqlite3.connect("gtm_system.db")
    cur = conn.cursor()
    cur.execute("SELECT name, company, phone, last_contact_date FROM leads WHERE status='active'")
    leads = cur.fetchall()
    conn.close()

    for name, company, phone, last in leads:
        try:
            if last:
                days = (datetime.now() - datetime.strptime(last, "%Y-%m-%d")).days
                if days < 3:
                    continue

            history = get_conversation_history(phone)
            reason = "Initial outreach" if not history else "Follow-up"

            msg = (
                f"Hi {name}! 👋 Would you like to explore how we help teams streamline GTM?"
                if not history
                else generate_followup_message(name, company, history, reason)
            )

            result = send_whatsapp_message(phone, msg)
            if result["success"]:
                save_conversation(phone, msg, "agent")
                print(f"✅ Sent message to {name}")
            else:
                print(f"❌ Failed to send to {name}: {result['error']}")

            time.sleep(1)

        except Exception as e:
            print(f"❌ Error processing lead {name}: {e}")

# ================= ENTRY =================

if __name__ == "__main__":
    print("🚀 Starting Agentic GTM System\n")

    init_database()
    setup_knowledge_base()
    import_leads_from_csv("leads.csv")
    process_leads()

    print("\n✅ System execution completed!")
