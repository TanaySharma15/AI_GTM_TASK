#!/usr/bin/env python3
"""
Helpline (Outbound-call-first) — Full feature script with required Vector DB and improved neural voice.

Important:
- This script REQUIRES sentence-transformers and chromadb to be installed and available.
  Install with: pip install sentence-transformers chromadb

- Configure .env with:
    TWILIO_ACCOUNT_SID=...
    TWILIO_AUTH_TOKEN=...
    TWILIO_PHONE_NUMBER=+1...
    DISCORD_WEBHOOK_URL=...
    GROQ_API_KEY=...       # optional
    GEMINI_API_KEY=...     # optional
    TTS_VOICE=Polly.Matthew-Neural    # optional, default set to a natural neural voice
    PORT=5000

Usage:
  python helpline_outbound.py
  ngrok http 5000 (for local dev) and open https://<ngrok>/request_call_page
"""

import os
import re
import sys
import json
import sqlite3
import requests
from datetime import datetime
from pathlib import Path
from dotenv import load_dotenv
from flask import Flask, request, jsonify, render_template_string, redirect
from twilio.rest import Client
from twilio.twiml.voice_response import VoiceResponse, Gather

# -------------------------
# Vector DB MUST be available
# -------------------------
try:
    from sentence_transformers import SentenceTransformer
    import chromadb
    from chromadb.config import Settings
    VECTOR_DB_AVAILABLE = True
except Exception as e:
    VECTOR_DB_AVAILABLE = False
    VECTOR_DB_ERROR = e

# Optional AI providers
try:
    from groq import Groq
    GROQ_AVAILABLE = True
except Exception:
    GROQ_AVAILABLE = False

try:
    import google.generativeai as genai
    GENAI_AVAILABLE = True
except Exception:
    GENAI_AVAILABLE = False

# Load environment
load_dotenv()
TWILIO_ACCOUNT_SID = os.getenv("TWILIO_ACCOUNT_SID")
TWILIO_AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN")
TWILIO_PHONE_NUMBER = os.getenv("TWILIO_PHONE_NUMBER")
DISCORD_WEBHOOK_URL = os.getenv("DISCORD_WEBHOOK_URL")
GROQ_API_KEY = os.getenv("GROQ_API_KEY")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

# Neural TTS voice (configurable)
# Examples: Polly.Matthew-Neural, Polly.Joanna-Neural, Polly.Amy-Neural
# For Indian-sounding voice consider Polly.Aditi-Neural (if available in your Twilio/Polly region)
TTS_VOICE = os.getenv("TTS_VOICE", "Polly.Matthew-Neural")
TTS_LANGUAGE = os.getenv("TTS_LANGUAGE", "en-US")  # keep en-US or change to en-IN if supported

# Enforce Vector DB dependency (user requested vector DB usage)
if not VECTOR_DB_AVAILABLE:
    print("ERROR: Vector DB packages are missing. This script requires sentence-transformers and chromadb.")
    print("Install with: pip install sentence-transformers chromadb")
    print(f"Original import error: {VECTOR_DB_ERROR}")
    sys.exit(1)

# Directories
OUTPUT_DIR = Path("outputs")
TRANSCRIPTS_DIR = OUTPUT_DIR / "support_transcripts"
TICKETS_DIR = OUTPUT_DIR / "tickets"
KNOWLEDGE_DIR = Path("knowledge_base")
for d in [OUTPUT_DIR, TRANSCRIPTS_DIR, TICKETS_DIR, KNOWLEDGE_DIR]:
    d.mkdir(parents=True, exist_ok=True)

DB_FILE = "helpline_database.db"

app = Flask(__name__)
twilio_client = Client(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN) if TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN else None

# -------------------------
# Create sample KB if missing
# -------------------------
def create_default_knowledge():
    f = KNOWLEDGE_DIR / "support_docs.txt"
    if not f.exists():
        content = """AUTONOMIS - SUPPORT DOCUMENTATION

Q: How do I reset my password?
A: Go to autonomis.ai/login -> Forgot Password -> follow the link.

Q: My CRM integration is not working.
A: Reconnect via Settings > Integrations and ensure permissions granted.
"""
        f.write_text(content, encoding="utf-8")
        print("Created default knowledge base.")
create_default_knowledge()

# -------------------------
# Knowledge base (vector index required)
# -------------------------
class SupportKnowledgeBase:
    def __init__(self, model_name="all-MiniLM-L6-v2"):
        self.documents = []
        self.knowledge_text = ""
        self.model_name = model_name

        for p in sorted(KNOWLEDGE_DIR.glob("*.txt")):
            try:
                txt = p.read_text(encoding="utf-8")
                self.knowledge_text += "\n\n" + txt
                secs = [s.strip() for s in txt.split("\n\n") if s.strip()]
                for i, s in enumerate(secs):
                    self.documents.append({'id': f"{p.stem}_{i}", 'text': s, 'source': p.name})
            except Exception:
                pass

        # Vector DB is enforced earlier; attempt setup
        self.use_vector_db = True
        self.setup_vector_db()

        print(f"Knowledge loaded: docs={len(self.documents)}, vector_db={self.use_vector_db}, model={self.model_name}")

    def setup_vector_db(self):
        try:
            # Load embedder
            print("Loading embedding model:", self.model_name)
            self.embedder = SentenceTransformer(self.model_name)

            # Setup chromadb client and collection
            self.chroma_client = chromadb.Client(Settings(anonymized_telemetry=False, allow_reset=True))

            try:
                self.collection = self.chroma_client.get_collection("support_knowledge")
                existing_count = self.collection.count()
                print(f"Found existing collection 'support_knowledge' with {existing_count} items")
            except Exception:
                # Create and populate collection
                self.collection = self.chroma_client.create_collection("support_knowledge")
                ids = [d['id'] for d in self.documents]
                texts = [d['text'] for d in self.documents]
                metadatas = [{'source': d['source']} for d in self.documents]
                print(f"Encoding {len(texts)} documents...")
                embeddings = self.embedder.encode(texts, show_progress_bar=True)
                # chroma expects list of lists
                self.collection.add(ids=ids, embeddings=[e.tolist() if hasattr(e, "tolist") else e for e in embeddings], documents=texts, metadatas=metadatas)
                print(f"Indexed {len(ids)} support documents into 'support_knowledge' collection")
        except Exception as e:
            print("Vector DB setup error:", e)
            self.use_vector_db = False

    def search(self, query, top_n=3):
        if not query:
            return self.knowledge_text[:1500]
        if self.use_vector_db and hasattr(self, "collection"):
            try:
                emb = self.embedder.encode(query)
                res = self.collection.query(query_embeddings=[emb.tolist() if hasattr(emb, "tolist") else emb], n_results=top_n)
                docs = res.get('documents', [[]])[0]
                if docs:
                    return "\n\n".join(docs)
            except Exception as e:
                print("Vector search failed:", e)
        # fallback substring search (shouldn't be used unless vector failed)
        secs = [s for s in self.knowledge_text.split("\n\n") if s.strip()]
        matches = [s for s in secs if query.lower() in s.lower()]
        return "\n\n".join(matches[:top_n]) if matches else self.knowledge_text[:1500]

kb = SupportKnowledgeBase()

# -------------------------
# AI client setup (unchanged)
# -------------------------
def setup_ai():
    if GROQ_AVAILABLE and GROQ_API_KEY:
        try:
            client = Groq(api_key=GROQ_API_KEY)
            return ("groq", client)
        except Exception as e:
            print("Groq init failed:", e)
    if GENAI_AVAILABLE and GEMINI_API_KEY:
        try:
            genai.configure(api_key=GEMINI_API_KEY)
            return ("gemini", genai)
        except Exception as e:
            print("Gemini init failed:", e)
    return (None, None)

AI_TYPE, ai_client = setup_ai()

# -------------------------
# DB init
# -------------------------
def init_db():
    conn = sqlite3.connect(DB_FILE, check_same_thread=False)
    c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS support_calls (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        call_sid TEXT UNIQUE,
        caller_phone TEXT,
        caller_name TEXT,
        call_date TEXT,
        call_status TEXT,
        resolved INTEGER DEFAULT 0,
        escalated INTEGER DEFAULT 0,
        ticket_id TEXT,
        transcript_file TEXT,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    )''')
    c.execute('''CREATE TABLE IF NOT EXISTS conversation_turns (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        call_sid TEXT,
        turn_number INTEGER,
        speaker TEXT,
        message TEXT,
        can_answer INTEGER,
        timestamp TEXT DEFAULT CURRENT_TIMESTAMP
    )''')
    c.execute('''CREATE TABLE IF NOT EXISTS active_support_calls (
        call_sid TEXT PRIMARY KEY,
        caller_phone TEXT,
        caller_name TEXT,
        turn_count INTEGER DEFAULT 0,
        needs_escalation INTEGER DEFAULT 0,
        issue_summary TEXT,
        transcript_file TEXT,
        started_at TEXT DEFAULT CURRENT_TIMESTAMP
    )''')
    conn.commit()
    return conn

db_conn = init_db()

# -------------------------
# Discord ticket creation (unchanged)
# -------------------------
def create_discord_ticket(caller_name, caller_phone, issue, conversation_transcript, call_sid):
    if not DISCORD_WEBHOOK_URL:
        print("No DISCORD_WEBHOOK_URL configured.")
        return None
    ticket_id = f"TICKET-{datetime.utcnow().strftime('%Y%m%d%H%M%S')}"
    embed = {
        "title": f"New Support Ticket: {ticket_id}",
        "color": 15548997,
        "fields": [
            {"name": "Customer", "value": caller_name or "Unknown", "inline": True},
            {"name": "Phone", "value": caller_phone or "Unknown", "inline": True},
            {"name": "Ticket ID", "value": ticket_id, "inline": True},
            {"name": "Issue", "value": (issue or "No issue")[:1000], "inline": False},
            {"name": "Transcript", "value": (conversation_transcript or "No transcript")[:1000], "inline": False},
            {"name": "Call SID", "value": call_sid or "Unknown", "inline": False}
        ],
        "footer": {"text": "Autonomis AI Support"},
        "timestamp": datetime.utcnow().isoformat()
    }
    payload = {"content": "@here New support ticket", "embeds": [embed]}
    try:
        resp = requests.post(DISCORD_WEBHOOK_URL, json=payload, timeout=10)
        if resp.status_code in (200, 204):
            ticket_file = TICKETS_DIR / f"{ticket_id}.txt"
            with open(ticket_file, 'w', encoding='utf-8') as f:
                f.write(f"TICKET {ticket_id}\nDATE: {datetime.utcnow().isoformat()}\nCALL SID: {call_sid}\nCUSTOMER: {caller_name}\nPHONE: {caller_phone}\n\nISSUE:\n{issue}\n\nTRANSCRIPT:\n{conversation_transcript}\n")
            print("Discord ticket created:", ticket_id)
            return ticket_id
        else:
            print("Discord webhook error:", resp.status_code, resp.text)
            return None
    except Exception as e:
        print("Error posting to Discord:", e)
        return None

# -------------------------
# AI support logic (uses kb.search -> vector DB)
# -------------------------
def generate_support_response(user_question, caller_name, call_sid, is_first=False):
    if is_first:
        greeting = ("Hello, this is Autonomis support. I'm Alex, your AI assistant. "
                    "I can help with account, billing and technical issues. What would you like help with today?")
        return {'response': greeting, 'can_answer': True, 'needs_escalation': False}

    if not user_question or user_question.strip() == "":
        return {'response': "I didn't catch that. Could you please repeat your question?", 'can_answer': True, 'needs_escalation': False}

    # Vector search over KB (primary)
    docs = kb.search(user_question, top_n=3)
    system_prompt = ("You are Alex, an AI support agent. Answer only based on the SUPPORT DOCUMENTATION provided. "
                     "If you do not have an answer in the documentation, reply: 'I don't have information on that specific issue in my documentation.'")
    user_prompt = f'QUESTION: "{user_question}"\n\nDOCUMENTS:\n{docs}\n\nRespond:'

    try:
        if AI_TYPE == "groq":
            resp = ai_client.chat.completions.create(
                model="llama-3.3-70b-versatile",
                messages=[{"role":"system","content":system_prompt},{"role":"user","content":user_prompt}],
                max_tokens=300, temperature=0.0
            )
            ai_text = resp.choices[0].message.content.strip()
        elif AI_TYPE == "gemini":
            full = f"{system_prompt}\n\n{user_prompt}"
            r = ai_client.generate_text(full) if hasattr(ai_client, "generate_text") else ai_client.generate_content(full)
            ai_text = getattr(r, "text", str(r)).strip()
        else:
            # Simple heuristic fallback — but vector search should be primary.
            if any(k in docs.lower() for k in ["password", "reset", "billing", "subscription", "integration"]):
                ai_text = docs.split("\n\n")[0][:800]
            else:
                ai_text = "I don't have information on that specific issue in my documentation."

        negative_phrases = ["don't have information", "not in my documentation", "i don't know", "no information"]
        can_answer = not any(p in ai_text.lower() for p in negative_phrases)
        return {'response': ai_text, 'can_answer': can_answer, 'needs_escalation': not can_answer}
    except Exception as e:
        print("AI error:", e)
        return {'response': "I'm experiencing technical difficulties. Let me escalate this to a human agent.", 'can_answer': False, 'needs_escalation': True}

# -------------------------
# Conversation recording functions (unchanged)
# -------------------------
def save_support_turn(call_sid, speaker, message, can_answer=True):
    try:
        conn = sqlite3.connect(DB_FILE)
        c = conn.cursor()
        c.execute('SELECT turn_count, transcript_file, caller_phone, caller_name FROM active_support_calls WHERE call_sid = ?', (call_sid,))
        row = c.fetchone()
        if not row:
            conn.close()
            return
        turn_count, transcript_file, phone, name = row
        c.execute('INSERT INTO conversation_turns (call_sid, turn_number, speaker, message, can_answer) VALUES (?, ?, ?, ?, ?)',
                  (call_sid, turn_count + 1, speaker, message, int(bool(can_answer))))
        c.execute('UPDATE active_support_calls SET turn_count = turn_count + 1 WHERE call_sid = ?', (call_sid,))
        conn.commit()
        conn.close()

        if not transcript_file:
            ts = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
            safe_name = (name or "Unknown").replace(" ", "_")
            transcript_path = TRANSCRIPTS_DIR / f"support_{safe_name}_{(phone or 'unknown')[-6:]}_{ts}.txt"
            transcript_file = str(transcript_path)
            conn = sqlite3.connect(DB_FILE)
            c = conn.cursor()
            c.execute('UPDATE active_support_calls SET transcript_file = ? WHERE call_sid = ?', (transcript_file, call_sid))
            conn.commit()
            conn.close()
            with open(transcript_file, 'w', encoding='utf-8') as f:
                f.write("="*60 + "\n")
                f.write("AUTONOMIS SUPPORT CALL TRANSCRIPT\n")
                f.write(f"CALL SID: {call_sid}\n")
                f.write(f"Caller: {name}\n")
                f.write(f"Phone: {phone}\n")
                f.write(f"Started: {datetime.utcnow().isoformat()}\n")
                f.write("="*60 + "\n\n")

        with open(transcript_file, 'a', encoding='utf-8') as f:
            f.write(f"[{datetime.utcnow().strftime('%H:%M:%S')}] {speaker}:\n{message}\n")
            if speaker == "AI" and not can_answer:
                f.write("[!] AI could not answer - escalation needed\n")
            f.write("\n")
        print("Logged turn:", Path(transcript_file).name)
    except Exception as e:
        print("Error saving turn:", e)

def finalize_support_call(call_sid, call_status="Completed", auto_escalate=False):
    try:
        conn = sqlite3.connect(DB_FILE)
        c = conn.cursor()
        c.execute('SELECT caller_phone, caller_name, transcript_file, issue_summary FROM active_support_calls WHERE call_sid = ?', (call_sid,))
        row = c.fetchone()
        if not row:
            conn.close()
            return None
        phone, name, transcript_file, issue_summary = row
        transcript_text = ""
        if transcript_file and Path(transcript_file).exists():
            transcript_text = Path(transcript_file).read_text(encoding='utf-8')

        created_at = datetime.utcnow().isoformat()
        c.execute('INSERT OR IGNORE INTO support_calls (call_sid, caller_phone, caller_name, call_date, call_status, escalated, transcript_file, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                  (call_sid, phone, name, created_at, call_status, int(bool(auto_escalate)), transcript_file, created_at))
        if auto_escalate or (issue_summary and issue_summary.strip()):
            ticket_id = create_discord_ticket(name, phone, issue_summary or transcript_text[:1000], transcript_text[:3000], call_sid)
            if ticket_id:
                c.execute('UPDATE support_calls SET ticket_id = ?, escalated = 1 WHERE call_sid = ?', (ticket_id, call_sid))
        c.execute('DELETE FROM active_support_calls WHERE call_sid = ?', (call_sid,))
        conn.commit()
        conn.close()
        print("Finalized call:", call_sid)
    except Exception as e:
        print("Error finalizing call:", e)

# -------------------------
# Twilio / Flask endpoints (use configurable TTS_VOICE)
# -------------------------
REQUEST_PAGE_HTML = """
<!doctype html>
<html>
  <head>
    <meta charset="utf-8" />
    <title>Request a Callback</title>
    <style>
      body{font-family:Arial;padding:2rem;max-width:640px;margin:auto}
      input,button{font-size:1rem;padding:.6rem;width:100%;box-sizing:border-box;margin-top:.5rem}
      .note{font-size:.9rem;color:#555;margin-top:.4rem}
      .success{color:green}.error{color:red}
    </style>
  </head>
  <body>
    <h2>Request a Call</h2>
    <p>Enter your phone number in international E.164 format (e.g. +91xxxxxxxxxx)</p>
    <input id="phone" placeholder="+919876543210"/>
    <button id="request">Request Call</button>
    <p id="status"></p>
    <script>
      document.getElementById('request').onclick = async function(){
        const phone = document.getElementById('phone').value.trim();
        document.getElementById('status').textContent = 'Requesting...';
        try{
          const res = await fetch('/request_call', {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({phone})});
          const data = await res.json();
          if(res.ok){document.getElementById('status').textContent = data.message; document.getElementById('status').className='success';}
          else {document.getElementById('status').textContent = data.error||'Failed'; document.getElementById('status').className='error';}
        }catch(e){document.getElementById('status').textContent='Network error'; document.getElementById('status').className='error';}
      }
    </script>
  </body>
</html>
"""

@app.route("/", methods=["GET"])
def index():
    return redirect("/request_call_page")

@app.route("/request_call_page", methods=["GET"])
def request_call_page():
    return render_template_string(REQUEST_PAGE_HTML)

# E.164 validator
E164_RE = re.compile(r'^\+\d{7,15}$')
def normalize_phone(phone: str):
    if not phone:
        return None
    p = phone.strip()
    if not p.startswith('+'):
        return None
    return p if E164_RE.match(p) else None

@app.route("/request_call", methods=["POST"])
def request_call():
    if not twilio_client:
        return jsonify({"error":"Twilio client not configured"}), 500
    data = request.get_json() or {}
    phone = data.get("phone","").strip()
    phone_norm = normalize_phone(phone)
    if not phone_norm:
        return jsonify({"error":"Invalid phone. Use E.164 like +919876543210"}), 400

    base = request.url_root.rstrip('/')
    answer_url = f"{base}/outbound/answer"
    try:
        call = twilio_client.calls.create(
            to=phone_norm,
            from_=TWILIO_PHONE_NUMBER,
            url=answer_url,
            method="POST"
        )
        print("Outbound call created:", call.sid, "to", phone_norm)
        return jsonify({"message":"Call requested. You will receive a call shortly.","call_sid":call.sid}), 200
    except Exception as e:
        print("Twilio create call error:", e)
        return jsonify({"error":f"Failed to create call: {str(e)}"}), 500

@app.route("/outbound/answer", methods=["GET", "POST"])
def outbound_answer():
    call_sid = request.values.get('CallSid','')
    from_number = request.values.get('From','')
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute('INSERT OR REPLACE INTO active_support_calls (call_sid, caller_phone, caller_name, turn_count, needs_escalation) VALUES (?, ?, ?, 0, 0)', (call_sid, from_number, "Caller"))
    conn.commit()
    conn.close()
    greeting = generate_support_response("", "Caller", call_sid, is_first=True)['response']
    save_support_turn(call_sid, "AI", greeting, True)
    resp = VoiceResponse()
    gather = Gather(input='speech', timeout=6, action='/support/handle', speech_timeout='auto', language=TTS_LANGUAGE)
    gather.say(greeting, voice=TTS_VOICE, language=TTS_LANGUAGE)
    resp.append(gather)
    resp.redirect('/support/handle')
    print("Outbound call answered:", call_sid, "from", from_number)
    return str(resp)

@app.route("/support/handle", methods=["GET", "POST"])
def support_handle():
    call_sid = request.values.get('CallSid','')
    speech_result = (request.values.get('SpeechResult') or request.values.get('TranscriptionText') or '').strip()
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute('SELECT caller_phone, caller_name, turn_count, needs_escalation, transcript_file FROM active_support_calls WHERE call_sid = ?', (call_sid,))
    row = c.fetchone()
    conn.close()
    if not row:
        resp = VoiceResponse()
        resp.say("Thank you for calling Autonomis support. Goodbye.", voice=TTS_VOICE, language=TTS_LANGUAGE)
        resp.hangup()
        return str(resp)
    phone, name, turn_count, needs_escalation, transcript_file = row
    if speech_result:
        save_support_turn(call_sid, "Customer", speech_result, True)
    if needs_escalation:
        return handle_escalation_response(call_sid, speech_result, phone, name)
    if turn_count >= 12:
        r = VoiceResponse()
        r.say("This conversation is taking longer than expected. Creating a support ticket and transferring to a human. Goodbye.", voice=TTS_VOICE, language=TTS_LANGUAGE)
        r.hangup()
        finalize_support_call(call_sid, "Max turns - auto escalated", auto_escalate=True)
        return str(r)
    ai_result = generate_support_response(speech_result, name, call_sid)
    ai_text = ai_result['response']
    can_answer = ai_result['can_answer']
    needs_escalation = ai_result['needs_escalation']
    save_support_turn(call_sid, "AI", ai_text, can_answer)
    print("AI reply:", ai_text, "can_answer:", can_answer)
    resp = VoiceResponse()
    if needs_escalation:
        conn = sqlite3.connect(DB_FILE)
        c = conn.cursor()
        c.execute('UPDATE active_support_calls SET needs_escalation = 1, issue_summary = ? WHERE call_sid = ?', (speech_result, call_sid))
        conn.commit()
        conn.close()
        offer = f"{ai_text} Would you like me to create a support ticket and have a human agent contact you?"
        gather = Gather(input='speech', timeout=6, action='/support/handle', speech_timeout='auto', language=TTS_LANGUAGE)
        gather.say(offer, voice=TTS_VOICE, language=TTS_LANGUAGE)
        resp.append(gather)
        resp.redirect('/support/handle')
        return str(resp)
    # AI answered normally
    gather = Gather(input='speech', timeout=6, action='/support/handle', speech_timeout='auto', language=TTS_LANGUAGE)
    gather.say(ai_text, voice=TTS_VOICE, language=TTS_LANGUAGE)
    resp.append(gather)
    resp.say("Thank you for calling Autonomis support. Goodbye.", voice=TTS_VOICE, language=TTS_LANGUAGE)
    resp.hangup()
    finalize_support_call(call_sid, "Answered - automated", auto_escalate=False)
    return str(resp)

def handle_escalation_response(call_sid, speech_result, phone, name):
    if not speech_result or speech_result.strip() == "":
        resp = VoiceResponse()
        resp.say("I'll create a ticket for you. Someone will contact you soon. Goodbye.", voice=TTS_VOICE, language=TTS_LANGUAGE)
        resp.hangup()
        finalize_support_call(call_sid, "Escalated - No response", auto_escalate=True)
        return str(resp)
    lowered = speech_result.lower()
    affirmative = ['yes','yeah','sure','okay','ok','please','yep','yup','definitely']
    negative = ['no','nah','nope',"don't","do not"]
    wants_ticket = any(w in lowered for w in affirmative) and not any(n in lowered for n in negative)
    if wants_ticket:
        resp = VoiceResponse()
        resp.say("Perfect. I'm creating a support ticket now. Please describe any extra details to include.", voice=TTS_VOICE, language=TTS_LANGUAGE)
        gather = Gather(input='speech', timeout=8, action='/support/finalize', speech_timeout='auto', language=TTS_LANGUAGE)
        resp.append(gather)
        resp.redirect('/support/finalize')
        return str(resp)
    else:
        resp = VoiceResponse()
        resp.say("No problem. If you need more help later, call again or email support@autonomis.ai. Goodbye.", voice=TTS_VOICE, language=TTS_LANGUAGE)
        resp.hangup()
        finalize_support_call(call_sid, "User declined escalation", auto_escalate=False)
        return str(resp)

@app.route("/support/finalize", methods=["GET","POST"])
def support_finalize():
    call_sid = request.values.get('CallSid','')
    extra = (request.values.get('SpeechResult') or '').strip()
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute('SELECT caller_phone, caller_name, issue_summary, transcript_file FROM active_support_calls WHERE call_sid = ?', (call_sid,))
    row = c.fetchone()
    if not row:
        conn.close()
        r = VoiceResponse()
        r.say("Error creating ticket. Please email support@autonomis.ai", voice=TTS_VOICE, language=TTS_LANGUAGE)
        r.hangup()
        return str(r)
    phone, name, issue_summary, transcript_file = row
    combined = (issue_summary or "") + ("\n\nAdditional: " + extra if extra else "")
    c.execute('UPDATE active_support_calls SET issue_summary = ? WHERE call_sid = ?', (combined, call_sid))
    conn.commit()
    conn.close()
    transcript_text = ""
    if transcript_file and Path(transcript_file).exists():
        transcript_text = Path(transcript_file).read_text(encoding='utf-8')
    ticket_id = create_discord_ticket(name, phone, combined, transcript_text, call_sid)
    finalize_support_call(call_sid, "Escalated - user requested", auto_escalate=True)
    resp = VoiceResponse()
    if ticket_id:
        resp.say(f"Your ticket has been created. Our team will contact you within 24 hours. Goodbye.", voice=TTS_VOICE, language=TTS_LANGUAGE)
    else:
        resp.say("There was a problem creating the ticket. Please email support@autonomis.ai. Goodbye.", voice=TTS_VOICE, language=TTS_LANGUAGE)
    resp.hangup()
    return str(resp)

@app.route("/support/status", methods=["GET"])
def support_status():
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute('SELECT call_sid, caller_phone, caller_name, turn_count, needs_escalation, transcript_file FROM active_support_calls')
    rows = c.fetchall()
    conn.close()
    data = [{"call_sid":r[0],"phone":r[1],"name":r[2],"turns":r[3],"needs_escalation":bool(r[4]),"transcript_file":r[5]} for r in rows]
    return jsonify({"active_calls": data})

# -------------------------
# Run
# -------------------------
if __name__ == "__main__":
    print("Starting Helpline Outbound App")
    print("Twilio configured:", bool(twilio_client))
    print("Discord webhook configured:", bool(DISCORD_WEBHOOK_URL))
    print("Vector DB required and enabled (sentence-transformers + chromadb).")
    print("TTS voice:", TTS_VOICE, "language:", TTS_LANGUAGE)
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=True)
