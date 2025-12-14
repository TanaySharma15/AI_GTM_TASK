#!/usr/bin/env python3
"""
Exotel-converted GTM system (voice calls via Exotel) + local Autonomis JSON knowledge.
- Uses Exotel REST API to initiate calls
- Keeps original conversational flow and DB schema
- Loads autonomis_knowledge.json and includes it in AI prompts
- Falls back to QUICK_RESPONSES if Gemini not available
- Exposes /knowledge to download the JSON
"""
import os
import sys
import json
import time
import sqlite3
import asyncio
from datetime import datetime
from pathlib import Path
from dotenv import load_dotenv
import pandas as pd
from flask import Flask, request, send_file, jsonify
from concurrent.futures import ThreadPoolExecutor
import hashlib
import requests

try:
    import google.generativeai as genai
except:
    genai = None

load_dotenv()

# ---------- Config ----------
EXOTEL_SID = os.getenv("EXOTEL_SID")
EXOTEL_TOKEN = os.getenv("EXOTEL_TOKEN")
EXOTEL_SUBDOMAIN = os.getenv("EXOTEL_SUBDOMAIN")  # e.g. "api" or account-specific like "mum1"
EXOTEL_VIRTUAL_NUMBER = os.getenv("EXOTEL_VIRTUAL_NUMBER")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

# ---------- Directories & DB ----------
OUTPUT_DIR = Path("outputs")
LOGS_DIR = OUTPUT_DIR / "logs"
CACHE_DIR = OUTPUT_DIR / "cache"
KNOW_DIR = OUTPUT_DIR / "knowledge"

for d in [OUTPUT_DIR, LOGS_DIR, CACHE_DIR, KNOW_DIR]:
    d.mkdir(parents=True, exist_ok=True)

DB_FILE = "gtm_database.db"
KNOW_FILE = KNOW_DIR / "autonomis_knowledge.json"

# ---------- Create default knowledge JSON (if missing) ----------
DEFAULT_KNOW = {
  "about": "Autonomis ek AI-powered automation platform hai jo lead follow-up, WhatsApp outreach aur workflow automation karta hai.",
  "how_it_works": "Autonomis aapke leads ko call/WhatsApp kar ke unke responses ko samajhta hai aur AI ke through unhe handle karta hai. CRM se data fetch karke automatic follow-ups bhejta hai.",
  "features": [
    "AI voice calls",
    "WhatsApp automation",
    "Lead follow-up",
    "CRM integrations (HubSpot, Salesforce)",
    "Automated reply handling",
    "Call transcripts aur AI summaries"
  ],
  "pricing": "Autonomis ka price $99/month se start hota hai. 14-day free trial available hai.",
  "integrations": "HubSpot, Salesforce, Gmail, Slack, Zapier.",
  "benefits": "Businesses 15 hours per week save karte hain aur lead conversion 40% badhta hai."
}

if not KNOW_FILE.exists():
    with open(KNOW_FILE, "w", encoding="utf-8") as f:
        json.dump(DEFAULT_KNOW, f, indent=2)

# ---------- Flask app ----------
app = Flask(__name__)

# ---------- Thread pool ----------
executor = ThreadPoolExecutor(max_workers=4)

# ---------- Quick responses ----------
QUICK_RESPONSES = {
    "price|cost|pricing|expensive|affordable|budget":
        "We start at just $99 per month with a 14-day free trial. No credit card needed to start. Want me to set that up?",
    "features|what does|capabilities|can it|does it do":
        "Autonomis automates repetitive tasks - lead follow-ups, data entry, email campaigns. It works with HubSpot and Slack. Which workflow interest you?",
    "integrate|integration|connect|work with|compatible":
        "Yes! We integrate with HubSpot, Salesforce, Slack, Gmail, and 45+ other tools. Which tool do you primarily use?",
    "save|benefit|roi|worth it|help":
        "Our customers save an average of 15 hours per week and see higher lead conversion. Interested in a demo?",
    "demo|trial|try|test|show me":
        "Great! I can set up your free 14-day trial. What's your email address?",
    "not interested|no thanks|busy|later|stop|goodbye":
        "No problem at all! I'll send you some info and you can reach out when ready. Have a great day!",
    "yes|interested|sure|okay|sounds good":
        "Awesome! What's your biggest time-consuming task you'd like to automate?",
    "more info|tell me more|explain|details":
        "Autonomis uses AI to handle routine tasks automatically. Which area interests you most - sales, marketing, or support?",
    "zapier|alternatives|competitors|compare":
        "Unlike Zapier, we focus on AI-powered conversations rather than only data triggers. We complement Zapier well.",
    "support|help|training|difficult":
        "We provide 24/7 chat support and personalized onboarding. Most users are up in under 10 minutes."
}

# ---------- Response cache ----------
class ResponseCache:
    def __init__(self):
        self.cache_file = CACHE_DIR / "response_cache.json"
        self.cache = self._load_cache()

    def _load_cache(self):
        if self.cache_file.exists():
            try:
                with open(self.cache_file, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except:
                return {}
        return {}

    def _save_cache(self):
        with open(self.cache_file, 'w', encoding='utf-8') as f:
            json.dump(self.cache, f, indent=2)

    def get_key(self, text):
        return hashlib.md5(text.lower().strip().encode()).hexdigest()[:16]

    def get(self, text):
        key = self.get_key(text)
        return self.cache.get(key)

    def set(self, text, response):
        key = self.get_key(text)
        self.cache[key] = {
            'response': response,
            'timestamp': datetime.now().isoformat(),
            'original_text': text[:200]
        }
        if len(self.cache) > 100:
            oldest = min(self.cache.items(), key=lambda x: x[1]['timestamp'])
            del self.cache[oldest[0]]
        self._save_cache()

response_cache = ResponseCache()

# ---------- Fast pattern match ----------
def get_quick_response(user_input):
    if not user_input:
        return None
    user_lower = user_input.lower()
    for pattern, response in QUICK_RESPONSES.items():
        if any(keyword in user_lower for keyword in pattern.split('|')):
            print(f"   ⚡ INSTANT MATCH: {pattern.split('|')[0]}")
            return response
    return None

# ---------- DB setup ----------
def init_db():
    conn = sqlite3.connect(DB_FILE, check_same_thread=False)
    c = conn.cursor()
    c.execute('''
        CREATE TABLE IF NOT EXISTS leads (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            phone_number TEXT UNIQUE NOT NULL,
            lead_name TEXT,
            company TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    c.execute('''
        CREATE TABLE IF NOT EXISTS contact_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            lead_id INTEGER,
            phone_number TEXT,
            contact_date TEXT,
            contact_type TEXT,
            status TEXT,
            call_sid TEXT,
            full_transcript TEXT,
            ai_summary TEXT,
            recording_url TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    c.execute('''
        CREATE TABLE IF NOT EXISTS conversation_turns (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            contact_history_id INTEGER,
            phone_number TEXT,
            turn_number INTEGER,
            speaker TEXT,
            message TEXT,
            response_time_ms INTEGER,
            timestamp TEXT DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    c.execute('''
        CREATE TABLE IF NOT EXISTS active_calls (
            call_sid TEXT PRIMARY KEY,
            phone_number TEXT,
            lead_name TEXT,
            contact_history_id INTEGER,
            turn_count INTEGER DEFAULT 0,
            started_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    c.execute('CREATE INDEX IF NOT EXISTS idx_phone ON leads(phone_number)')
    c.execute('CREATE INDEX IF NOT EXISTS idx_call_sid ON active_calls(call_sid)')
    conn.commit()
    return conn

# ---------- Gemini setup ----------
def setup_gemini():
    if GEMINI_API_KEY and genai is not None:
        try:
            genai.configure(api_key=GEMINI_API_KEY)
            print("🤖 Gemini AI ready (streaming mode)")
            return True
        except Exception as e:
            print(f"⚠️  Gemini init failed: {e}")
            return False
    print("ℹ️  No Gemini - using templates and local knowledge only")
    return False

GEMINI_AVAILABLE = setup_gemini()

# ---------- Load company knowledge ----------
def load_company_knowledge(limit_chars=3000):
    try:
        with open(KNOW_FILE, 'r', encoding='utf-8') as f:
            data = json.load(f)
        joined = ""
        if isinstance(data, dict):
            for k, v in data.items():
                if isinstance(v, list):
                    joined += f"{k}:\n - " + "\n - ".join(v) + "\n\n"
                else:
                    joined += f"{k}:\n{v}\n\n"
        else:
            joined = str(data)
        return joined[:limit_chars]
    except Exception as e:
        print("   ⚠️ load_company_knowledge error:", e)
        return ""

COMPANY_KNOWLEDGE_SNIPPET = load_company_knowledge()

# ---------- AI generation (uses company knowledge snippet) ----------
async def generate_ai_response_async(user_input, phone_number, lead_name, call_sid, is_first=False):
    if not GEMINI_AVAILABLE:
        # Use company knowledge + quick response fallback
        quick = get_quick_response(user_input)
        if quick:
            return quick
        # simple canned answer referencing knowledge
        return f"{COMPANY_KNOWLEDGE_SNIPPET.splitlines()[0]}\n\n(For more details please ask specific question.)"

    # Build prompt with company knowledge
    if is_first:
        prompt_user = f"You're calling {lead_name} about Autonomis (AI automation). Create a 15-second warm opening. Ask if they have a minute."
    else:
        prompt_user = f"User said: '{user_input}'\n\nRespond in 10-15 seconds using Autonomis knowledge below."

    prompt = f"""
Company knowledge:
{COMPANY_KNOWLEDGE_SNIPPET}

{prompt_user}

Answer concisely and only using the company knowledge above. If info not present, say 'I don't have that information right now, would you like me to connect you with sales?'
"""

    try:
        model = genai.GenerativeModel('gemini-1.5-flash')
        response = await asyncio.to_thread(
            model.generate_content,
            prompt,
            generation_config=genai.types.GenerationConfig(
                max_output_tokens=150,
                temperature=0.6,
            )
        )
        return response.text.strip().replace('**', '').replace('*', '')
    except Exception as e:
        print(f"   ⚠️  Gemini error: {e}")
        # fallback to quick responses
        quick = get_quick_response(user_input)
        if quick:
            return quick
        return "I understand. Would you like more details about Autonomis?"

def generate_ai_response(user_input, phone_number, lead_name, call_sid, is_first=False):
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    result = loop.run_until_complete(
        generate_ai_response_async(user_input, phone_number, lead_name, call_sid, is_first)
    )
    loop.close()
    return result

# ---------- DB save ----------
def save_conversation_turn(call_sid, speaker, message, response_time_ms=0):
    try:
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute('SELECT contact_history_id, turn_count FROM active_calls WHERE call_sid = ?', (call_sid,))
        result = cursor.fetchone()
        if not result:
            conn.close()
            return
        contact_id, turn_count = result
        cursor.execute('''
            INSERT INTO conversation_turns
            (contact_history_id, phone_number, turn_number, speaker, message, response_time_ms)
            SELECT ?, phone_number, ?, ?, ?, ?
            FROM active_calls WHERE call_sid = ?
        ''', (contact_id, turn_count + 1, speaker, message, response_time_ms, call_sid))
        cursor.execute('UPDATE active_calls SET turn_count = turn_count + 1 WHERE call_sid = ?', (call_sid,))
        conn.commit()
        conn.close()
    except Exception as e:
        print(f"   ⚠️  DB save error: {e}")

# ---------- Twilio-like endpoints (keeps same logic) ----------
@app.route("/voice/start", methods=['POST'])
def voice_start():
    start_time = time.time()
    call_sid = request.values.get('CallSid', '') or request.args.get('CallSid', '')
    to_phone = request.values.get('To', '') or request.args.get('To', '')
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute("SELECT lead_name, id FROM leads WHERE phone_number = ?", (to_phone,))
    result = cursor.fetchone()
    if result:
        lead_name, lead_id = result
    else:
        lead_name = "there"
        cursor.execute("INSERT INTO leads (phone_number, lead_name) VALUES (?, ?)", (to_phone, "Unknown"))
        lead_id = cursor.lastrowid
    cursor.execute('''
        INSERT INTO contact_history
        (lead_id, phone_number, contact_date, contact_type, status, call_sid)
        VALUES (?, ?, ?, ?, ?, ?)
    ''', (lead_id, to_phone, datetime.now().isoformat(), "Voice", "In Progress", call_sid))
    contact_history_id = cursor.lastrowid
    cursor.execute('''
        INSERT INTO active_calls (call_sid, phone_number, lead_name, contact_history_id)
        VALUES (?, ?, ?, ?)
    ''', (call_sid, to_phone, lead_name, contact_history_id))
    conn.commit()
    conn.close()

    opening = f"Hey {lead_name}, hope I'm catching you at a good time! I'm calling from Autonomis. We help businesses automate their workflows and save time. Do you have a quick minute?"
    save_conversation_turn(call_sid, "AI", opening, int((time.time() - start_time) * 1000))

    # Return a simple JSON that Exotel / Passthru can use if needed.
    # Exotel will not interpret TwiML; your Exotel flow should call /voice/respond with speech result when available.
    return jsonify({"message": opening}), 200

@app.route("/voice/respond", methods=['POST'])
def voice_respond():
    start_time = time.time()
    call_sid = request.values.get('CallSid', '') or request.args.get('CallSid', '')
    speech_result = request.values.get('SpeechResult', '') or request.args.get('SpeechResult', '')
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute('SELECT phone_number, lead_name, turn_count FROM active_calls WHERE call_sid = ?', (call_sid,))
    result = cursor.fetchone()
    if not result:
        conn.close()
        response = {"message": "Thank you for your time. Goodbye!"}
        return jsonify(response), 200
    phone_number, lead_name, turn_count = result
    conn.close()

    # Save user's text (speech_result) always (text-only mode)
    save_conversation_turn(call_sid, "User", speech_result or "")

    if turn_count >= 6:
        finalize_call(call_sid, "Completed - Max turns")
        return jsonify({"message": f"Thank you {lead_name} for your time. I'll send you more details. Have a great day!"}), 200

    quick_response = get_quick_response(speech_result)
    if quick_response:
        ai_response = quick_response
    else:
        cached = response_cache.get(speech_result or "")
        if cached:
            ai_response = cached['response']
        else:
            ai_response = generate_ai_response(speech_result, phone_number, lead_name, call_sid)
            if speech_result:
                response_cache.set(speech_result, ai_response)

    response_time = int((time.time() - start_time) * 1000)
    save_conversation_turn(call_sid, "AI", ai_response, response_time)

    end_phrases = ["not interested", "no thanks", "busy", "call back", "goodbye", "bye", "stop"]
    if any(phrase in (speech_result or "").lower() for phrase in end_phrases):
        finalize_call(call_sid, "User declined")
        return jsonify({"message": f"No problem {lead_name}. I'll reach out another time. Have a great day!"}), 200

    # Return AI response as JSON so Exotel Passthru or any caller can consume it.
    return jsonify({"message": ai_response}), 200

def finalize_call(call_sid, final_status):
    try:
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute('''
            SELECT ct.speaker, ct.message
            FROM conversation_turns ct
            JOIN active_calls ac ON ct.contact_history_id = ac.contact_history_id
            WHERE ac.call_sid = ?
            ORDER BY ct.turn_number
        ''', (call_sid,))
        turns = cursor.fetchall()
        transcript = "\n".join([f"{speaker}: {msg}" for speaker, msg in turns])
        summary = final_status
        cursor.execute('''
            UPDATE contact_history
            SET status = ?, full_transcript = ?, ai_summary = ?
            WHERE call_sid = ?
        ''', (final_status, transcript, summary, call_sid))
        cursor.execute('DELETE FROM active_calls WHERE call_sid = ?', (call_sid,))
        conn.commit()
        conn.close()
    except Exception as e:
        print(f"   ⚠️  Finalize error: {e}")

@app.route("/voice/status", methods=['POST'])
def voice_status():
    # Exotel posts status and RecordingUrl to this endpoint
    call_sid = request.values.get('CallSid') or request.args.get('CallSid') or request.values.get('CallSid')
    call_status = request.values.get('Status') or request.values.get('CallStatus') or request.args.get('Status')
    recording_url = request.values.get('RecordingUrl') or request.args.get('RecordingUrl')
    if recording_url and call_sid:
        try:
            conn = sqlite3.connect(DB_FILE)
            cur = conn.cursor()
            cur.execute("UPDATE contact_history SET recording_url = ? WHERE call_sid = ?", (recording_url, call_sid))
            conn.commit()
            conn.close()
        except Exception as e:
            print("   ⚠️  Could not save recording url:", e)
    if call_status and call_status.lower() in ['completed', 'busy', 'failed', 'no-answer', 'terminated']:
        finalize_call(call_sid, f"Call {call_status}")
    return '', 200

# ---------- Phone normalization ----------
def normalize_phone(phone):
    if not phone:
        return None
    raw = "".join(filter(str.isdigit, str(phone)))
    if len(raw) == 10:
        return f"+91{raw}"
    elif raw.startswith("91") and len(raw) == 12:
        return f"+{raw}"
    elif str(phone).startswith("+"):
        return str(phone)
    return f"+{raw}"

# ---------- Campaign processor (Exotel) ----------
def process_campaign(csv_path, public_url):
    conn = init_db()
    cursor = conn.cursor()
    if not all([EXOTEL_SID, EXOTEL_TOKEN, EXOTEL_SUBDOMAIN, EXOTEL_VIRTUAL_NUMBER]):
        print("❌ Missing Exotel credentials (EXOTEL_SID, EXOTEL_TOKEN, EXOTEL_SUBDOMAIN, EXOTEL_VIRTUAL_NUMBER)")
        sys.exit(1)
    df = pd.read_csv(csv_path, dtype=str)
    df.columns = [c.strip() for c in df.columns]
    print(f"✅ Loaded {len(df)} leads")
    base_url = f"https://{EXOTEL_SUBDOMAIN}.exotel.com/v1/Accounts/{EXOTEL_SID}/Calls/connect"
    auth = (EXOTEL_SID, EXOTEL_TOKEN)
    for idx, row in df.iterrows():
        lead = row.to_dict()
        lead_name = lead.get("Lead Name") or lead.get("First Name") or "Unknown"
        phone_raw = lead.get("Phone Number") or lead.get("phone") or ""
        phone = normalize_phone(phone_raw)
        if not phone:
            continue
        print(f"\n📊 Lead #{idx+1}: {lead_name} - {phone}")
        cursor.execute("SELECT contact_date FROM contact_history WHERE phone_number = ? ORDER BY contact_date DESC LIMIT 1", (phone,))
        last = cursor.fetchone()
        if last:
            last_dt = datetime.fromisoformat(last[0])
            days_since = (datetime.now() - last_dt).days
            if days_since < 3:
                print(f"   ⏭️  SKIP: Contacted {days_since} days ago")
                continue
        cursor.execute("SELECT id FROM leads WHERE phone_number=?", (phone,))
        if not cursor.fetchone():
            cursor.execute("INSERT INTO leads (phone_number, lead_name, company) VALUES (?, ?, ?)", (phone, lead_name, lead.get("Company") or ""))
            conn.commit()
        try:
            # Prepare payload: Exotel will execute your configured app/flow, and you must ensure that your Exotel Flow
            # calls your public_url/voice/start and later sends speech results to /voice/respond (via Passthru or other integration).
            payload = {
                "From": EXOTEL_VIRTUAL_NUMBER,
                "To": phone,
                "CallerId": EXOTEL_VIRTUAL_NUMBER,
                "Record": "true",
                "StatusCallback": f"{public_url}/voice/status",
                "StatusCallbackEvents[]": "terminal"
            }
            r = requests.post(base_url, data=payload, auth=auth, timeout=20)
            if r.status_code in (200, 201):
                print(f"   ✅ Exotel call initiated: {r.text[:200]}")
            else:
                print(f"   ❌ Exotel call failed: {r.status_code} {r.text}")
        except Exception as e:
            print(f"   ❌ Call failed: {e}")
        time.sleep(2)
    conn.close()
    print("\n✅ Campaign complete!")

# ---------- Stats ----------
@app.route("/stats", methods=['GET'])
def show_stats():
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute('''
        SELECT AVG(response_time_ms), MIN(response_time_ms), MAX(response_time_ms)
        FROM conversation_turns
        WHERE speaker = 'AI' AND response_time_ms > 0
    ''')
    avg, min_time, max_time = cursor.fetchone()
    stats = {
        "average_response_ms": int(avg) if avg else 0,
        "fastest_response_ms": int(min_time) if min_time else 0,
        "slowest_response_ms": int(max_time) if max_time else 0,
        "cache_size": len(response_cache.cache),
        "quick_responses": len(QUICK_RESPONSES)
    }
    conn.close()
    return json.dumps(stats, indent=2)

# ---------- Serve knowledge JSON ----------
@app.route("/knowledge", methods=['GET'])
def serve_knowledge():
    return send_file(str(KNOW_FILE), mimetype="application/json", as_attachment=True, download_name="autonomis_knowledge.json")

# ---------- Main ----------
if __name__ == "__main__":
    print("""
╔══════════════════════════════════════════════════════════════════╗
║     EXOTEL GTM SYSTEM (voice via Exotel)                         ║
║     Uses Autonomis knowledge JSON for AI answers                 ║
╚══════════════════════════════════════════════════════════════════╝
    """)
    print("\n⚠️  SETUP REQUIRED:")
    print("   1. Start: ngrok http 5000  (or use a public URL)")
    print("   2. Copy the HTTPS URL and paste when prompted\n")

    public_url = input("Enter your public HTTPS URL (ngrok): ").strip()
    if not public_url.startswith("https://"):
        print("❌ Must be HTTPS URL")
        sys.exit(1)

    csv_file = input("CSV file path (default: hubspot-data.csv): ").strip() or "hubspot-data.csv"
    if not os.path.exists(csv_file):
        print(f"❌ File not found: {csv_file}")
        sys.exit(1)

    # Start Flask server in background thread
    from threading import Thread
    server = Thread(target=lambda: app.run(port=5000, debug=False, threaded=True))
    server.daemon = True
    server.start()

    print("\n🚀 Flask server running on port 5000")
    print(f"   Webhook start endpoint (for Exotel flow): {public_url}/voice/start")
    print(f"   Stats: http://localhost:5000/stats")
    print(f"   Download knowledge JSON: {public_url}/knowledge\n")

    time.sleep(2)

    try:
        process_campaign(csv_file, public_url)
        print("\n📊 View performance stats at: http://localhost:5000/stats")
        input("\nPress Enter to stop server...")
    except KeyboardInterrupt:
        print("\n\n⏹️  Campaign stopped")
    except Exception as e:
        print(f"\n❌ Error: {e}")
        import traceback
        traceback.print_exc()
