#!/usr/bin/env python3
"""
FINAL PRODUCTION GTM SYSTEM WITH RAG
✅ AI reads from YOUR knowledge base documents
✅ Groq API (FREE & 5x faster)
✅ Conversation recording (text files)
✅ Database viewer included
✅ Answers based on YOUR company data ONLY
"""

import os
import sys
import json
import time
import sqlite3
from datetime import datetime
from pathlib import Path
from dotenv import load_dotenv
import pandas as pd
from flask import Flask, request, jsonify, render_template_string
from twilio.rest import Client
from twilio.twiml.voice_response import VoiceResponse, Gather
# Vector database imports
try:
    from sentence_transformers import SentenceTransformer
    import chromadb
    from chromadb.config import Settings
    VECTOR_DB_AVAILABLE = True
except ImportError:
    print("⚠️  Vector DB not available. Install: pip install sentence-transformers chromadb")
    VECTOR_DB_AVAILABLE = False
try:
    from groq import Groq
    GROQ_AVAILABLE = True
except ImportError:
    GROQ_AVAILABLE = False

try:
    import google.generativeai as genai
    GENAI_AVAILABLE = True
except ImportError:
    GENAI_AVAILABLE = False

if not GROQ_AVAILABLE and not GENAI_AVAILABLE:
    print("❌ Install: pip install groq OR pip install google-generativeai")
    sys.exit(1)

load_dotenv()

# Config
TWILIO_ACCOUNT_SID = os.getenv("TWILIO_ACCOUNT_SID")
TWILIO_AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN")
TWILIO_PHONE_NUMBER = os.getenv("TWILIO_PHONE_NUMBER")
GROQ_API_KEY = os.getenv("GROQ_API_KEY")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

# Directories
OUTPUT_DIR = Path("outputs")
TRANSCRIPTS_DIR = OUTPUT_DIR / "transcripts"
KNOWLEDGE_DIR = Path("knowledge_base")

for d in [OUTPUT_DIR, TRANSCRIPTS_DIR, KNOWLEDGE_DIR]:
    d.mkdir(parents=True, exist_ok=True)

DB_FILE = "gtm_database.db"

# Flask app
app = Flask(__name__)

# ===========================
# KNOWLEDGE BASE SETUP
# ===========================
def create_sample_knowledge_base():
    """Create sample knowledge base files"""
    
    company_file = KNOWLEDGE_DIR / "company_info.txt"
    if not company_file.exists():
        content = """AUTONOMIS - AI AUTOMATION PLATFORM

## WHAT IS AUTONOMIS?
Autonomis is an AI-powered automation platform that helps businesses streamline their workflows, 
automate repetitive tasks, and boost team productivity by up to 40%.

## KEY FEATURES:
1. Smart Lead Management - Automatically qualify, score, and follow up with leads using AI
2. Multi-Channel Automation - Automate Email, WhatsApp, Voice calls, and SMS campaigns
3. CRM Integration - Works seamlessly with HubSpot, Salesforce, Pipedrive, and 50+ tools
4. No-Code Builder - Drag-and-drop workflow designer, no coding skills needed
5. AI Conversations - Natural language interactions with leads and customers
6. Analytics Dashboard - Track ROI, conversion rates, and team performance in real-time

## PRICING PLANS:
- Starter Plan: $99/month
  * Up to 1,000 contacts
  * 500 AI conversations/month
  * Basic integrations
  * Email support
  
- Professional Plan: $299/month
  * Up to 10,000 contacts
  * Unlimited AI conversations
  * All integrations
  * Priority support
  * Custom workflows
  
- Enterprise Plan: Custom pricing
  * Unlimited contacts
  * Unlimited everything
  * Dedicated account manager
  * Custom integrations
  * SLA guarantee

FREE TRIAL: All plans include 14-day free trial. No credit card required.

## HOW IT WORKS:
1. Connect Your Tools - Link your CRM, email, and other tools in 2 minutes
2. Set Up Workflows - Use our templates or build custom automation flows
3. Train the AI - Customize responses and behaviors for your brand
4. Go Live - AI starts handling conversations and tasks automatically
5. Monitor Results - Track performance and optimize based on analytics

## BENEFITS:
- Save 15+ hours per week on manual tasks
- Increase lead conversion rate by 40%
- Reduce response time from hours to seconds
- Scale your team without hiring more people
- 24/7 automated follow-ups, never miss a lead
- Consistent messaging across all channels

## USE CASES:
Sales Teams: Automated lead nurturing, follow-ups, meeting scheduling
Marketing: Multi-channel campaign management, lead scoring
Customer Success: Proactive outreach, support ticket automation
Recruiting: Candidate screening, interview scheduling
E-commerce: Order updates, cart recovery, customer engagement

## INTEGRATIONS:
We integrate with 50+ popular tools including:
- CRMs: HubSpot, Salesforce, Pipedrive, Zoho
- Communication: Slack, Microsoft Teams, Gmail, Outlook
- Meetings: Zoom, Google Meet, Calendly
- E-commerce: Shopify, WooCommerce, Stripe
- And many more...

## SECURITY & COMPLIANCE:
- Enterprise-grade encryption (AES-256)
- SOC 2 Type II certified
- GDPR and CCPA compliant
- 99.9% uptime SLA
- Data backup every 6 hours
- Two-factor authentication
- Role-based access control

## CUSTOMER SUPPORT:
- 24/7 chat support for all plans
- Dedicated success manager (Pro & Enterprise)
- Free onboarding and training sessions
- Knowledge base with 200+ articles
- Weekly webinars and training
- Community forum access

## WHY CHOOSE AUTONOMIS?
Unlike other automation tools like Zapier that only connect apps, Autonomis uses AI to have 
intelligent conversations with your leads and customers. We don't just move data - we engage, 
qualify, and convert leads automatically while sounding completely natural.

## GETTING STARTED:
1. Sign up at autonomis.ai
2. Book a free demo call
3. Start your 14-day trial
4. Get onboarding support from our team
"""
        with open(company_file, 'w', encoding='utf-8') as f:
            f.write(content)
        print(f"✅ Created: {company_file}")
    
    faq_file = KNOWLEDGE_DIR / "faq.txt"
    if not faq_file.exists():
        content = """AUTONOMIS - FREQUENTLY ASKED QUESTIONS

Q: How long does setup take?
A: Most customers are up and running in under 10 minutes. We provide guided onboarding, 
pre-built templates, and step-by-step tutorials. No technical knowledge required.

Q: Do I need coding skills?
A: Not at all! Autonomis has a drag-and-drop interface. If you can use Gmail or WhatsApp, 
you can use Autonomis.

Q: Can I cancel anytime?
A: Yes, absolutely. No long-term contracts or cancellation fees. Cancel with one click anytime. 
We'll help you export all your data if needed.

Q: How is Autonomis different from Zapier?
A: Great question! Zapier focuses on connecting apps and moving data. Autonomis specializes 
in AI-powered conversations - having natural, intelligent interactions with leads. Many customers 
use both together: Zapier for data transfers, Autonomis for customer conversations.

Q: What if I need help?
A: We provide 24/7 chat support, comprehensive knowledge base, video tutorials, and weekly 
live training sessions. Professional and Enterprise plans include a dedicated success manager.

Q: Is my data secure?
A: Yes! We use bank-level AES-256 encryption, are SOC 2 Type II certified, and comply with 
GDPR and CCPA. Your data is backed up every 6 hours and stored in secure data centers.

Q: Can I try before buying?
A: Absolutely! We offer a 14-day free trial with full access to all features. 
No credit card required to start the trial.

Q: Does it work with my CRM?
A: We integrate with 50+ tools including HubSpot, Salesforce, Pipedrive, Zoho, Monday.com, 
and more. If we don't have a native integration, we have a REST API and webhooks.

Q: What happens to my data if I cancel?
A: You can export all your data anytime in CSV, JSON, or via API. After cancellation, 
we keep your data for 30 days in case you change your mind, then it's permanently deleted.

Q: Do you offer training?
A: Yes! All plans include free onboarding, self-paced video courses, knowledge base access, 
and weekly webinars. Pro and Enterprise plans get personalized training sessions with our team.

Q: Can I customize the AI responses?
A: Yes! You can train the AI with your brand voice, add custom response templates, create 
specific workflows for different scenarios, and set conversation rules.

Q: What's your uptime guarantee?
A: We guarantee 99.9% uptime with our SLA (for Pro and Enterprise plans). 
We've maintained 99.97% actual uptime over the past 12 months.

Q: How many team members can I have?
A: Unlimited! All plans include unlimited team members and users. You only pay based on 
contact volume and AI conversation usage.

Q: Can I upgrade or downgrade my plan?
A: Yes, anytime. Plan changes take effect immediately and we prorate the difference. 
You'll never be charged extra for mid-month changes.

Q: Do you offer discounts?
A: Yes! Annual plans get 20% off. Non-profits and educational institutions get 30% off. 
We also have special startup pricing for companies under 2 years old (50% off for 6 months).

Q: How accurate is the AI?
A: Our AI has a 95% accuracy rate in understanding user intent and providing relevant responses. 
It gets smarter over time as it learns from your conversations and feedback.

Q: Can the AI handle complex questions?
A: Yes! The AI can handle multi-turn conversations, remember context, ask clarifying questions, 
and escalate to a human agent when needed. You can also set custom escalation rules.

Q: What languages do you support?
A: Currently we support English, Spanish, French, German, Portuguese, Hindi, and Mandarin. 
More languages are being added regularly.

Q: How do I measure ROI?
A: Our analytics dashboard shows: time saved, lead conversion rates, response times, 
conversation quality scores, revenue attributed to AI conversations, and more. Most customers 
see positive ROI within the first month.
"""
        with open(faq_file, 'w', encoding='utf-8') as f:
            f.write(content)
        print(f"✅ Created: {faq_file}")

# Create knowledge base on startup
create_sample_knowledge_base()

# ===========================
# RAG - Knowledge Base Loader
# ===========================
class KnowledgeBase:
    def __init__(self):
        self.knowledge = self.load_all_docs()
        print(f"✅ Loaded knowledge base: {len(self.knowledge)} characters")
        
        # Initialize vector database if available
        self.use_vector_db = VECTOR_DB_AVAILABLE
        if self.use_vector_db:
            self.setup_vector_db()
        else:
            print("⚠️  Using keyword search (install sentence-transformers for better results)")
    
    def load_all_docs(self):
        """Load all text files from knowledge_base folder"""
        all_content = ""
        self.documents = []  # Store individual documents for vector DB
        
        for file_path in KNOWLEDGE_DIR.glob("*.txt"):
            try:
                with open(file_path, 'r', encoding='utf-8') as f:
                    content = f.read()
                    all_content += f"\n\n=== {file_path.name} ===\n{content}"
                    
                    # Split into chunks for vector DB
                    sections = content.split('\n\n')
                    for i, section in enumerate(sections):
                        if section.strip() and len(section.strip()) > 50:
                            self.documents.append({
                                'id': f"{file_path.stem}_section_{i}",
                                'text': section.strip(),
                                'source': file_path.name
                            })
            except Exception as e:
                print(f"⚠️  Could not load {file_path}: {e}")
        
        return all_content
    
    def setup_vector_db(self):
        """Setup ChromaDB with sentence transformers"""
        try:
            # Initialize embedding model (small, runs locally)
            print("📥 Loading embedding model (one-time download)...")
            self.embedder = SentenceTransformer('all-MiniLM-L6-v2')  # 80MB, very fast
            
            # Initialize ChromaDB
            self.chroma_client = chromadb.Client(Settings(
                anonymized_telemetry=False,
                allow_reset=True
            ))
            
            # Create or get collection
            try:
                self.collection = self.chroma_client.get_collection("autonomis_knowledge")
                print(f"✅ Loaded existing vector DB with {self.collection.count()} documents")
            except:
                # Create new collection
                self.collection = self.chroma_client.create_collection(
                    name="autonomis_knowledge",
                    metadata={"description": "Autonomis company knowledge base"}
                )
                
                # Add documents to vector DB
                print(f"📊 Indexing {len(self.documents)} documents...")
                
                ids = [doc['id'] for doc in self.documents]
                texts = [doc['text'] for doc in self.documents]
                metadatas = [{'source': doc['source']} for doc in self.documents]
                
                # Generate embeddings
                embeddings = self.embedder.encode(texts, show_progress_bar=True)
                
                # Add to ChromaDB
                self.collection.add(
                    ids=ids,
                    embeddings=embeddings.tolist(),
                    documents=texts,
                    metadatas=metadatas
                )
                
                print(f"✅ Indexed {len(self.documents)} documents in vector DB")
        
        except Exception as e:
            print(f"⚠️  Vector DB setup failed: {e}")
            self.use_vector_db = False
    
    def search(self, query):
        """Search using vector similarity (semantic) or fallback to keyword"""
        if not query:
            return self.knowledge[:2000]
        
        # Use vector search if available
        if self.use_vector_db and hasattr(self, 'collection'):
            try:
                # Generate query embedding
                query_embedding = self.embedder.encode(query)
                
                # Search for similar documents
                results = self.collection.query(
                    query_embeddings=[query_embedding.tolist()],
                    n_results=3  # Top 3 most relevant
                )
                
                if results['documents'] and results['documents'][0]:
                    relevant_docs = results['documents'][0]
                    print(f"   🔍 Vector search found {len(relevant_docs)} relevant sections")
                    return '\n\n'.join(relevant_docs)
            
            except Exception as e:
                print(f"   ⚠️  Vector search failed: {e}, falling back to keyword search")
        
        # Fallback to keyword search
        query_lower = query.lower()
        query_words = set(query_lower.split())
        
        sections = self.knowledge.split('\n\n')
        scored_sections = []
        
        for section in sections:
            section_lower = section.lower()
            score = sum(1 for word in query_words if len(word) > 3 and word in section_lower)
            if score > 0:
                scored_sections.append((score, section))
        
        scored_sections.sort(reverse=True, key=lambda x: x[0])
        relevant = [section for score, section in scored_sections[:3]]
        
        if relevant:
            return '\n\n'.join(relevant)
        
        return self.knowledge[:2000]
kb = KnowledgeBase()

# ===========================
# AI Setup (Groq + Gemini Fallback)
# ===========================
def setup_ai():
    """Setup Groq or Gemini (whichever is available)"""
    
    # Try Groq first (faster)
    if GROQ_AVAILABLE and GROQ_API_KEY:
        try:
            client = Groq(api_key=GROQ_API_KEY)
            # Test with CURRENT model
            response = client.chat.completions.create(
                model="llama-3.3-70b-versatile",  # UPDATED MODEL
                messages=[{"role": "user", "content": "Hi"}],
                max_tokens=5
            )
            print("✅ Groq AI ready (llama-3.3-70b-versatile)")
            return ("groq", client)
        except Exception as e:
            error_msg = str(e)
            if "decommissioned" in error_msg or "llama-3.1" in error_msg:
                # Try newer model
                try:
                    response = client.chat.completions.create(
                        model="llama-3.3-70b-versatile",
                        messages=[{"role": "user", "content": "Hi"}],
                        max_tokens=5
                    )
                    print("✅ Groq AI ready (llama-3.3-70b-versatile)")
                    return ("groq", client)
                except:
                    pass
            print(f"⚠️  Groq failed: {error_msg[:100]}")
    
    # Fallback to Gemini
    if GENAI_AVAILABLE and GEMINI_API_KEY:
        try:
            genai.configure(api_key=GEMINI_API_KEY)
            model = genai.GenerativeModel('gemini-1.5-flash')
            # Test
            response = model.generate_content("Hi")
            print("✅ Gemini AI ready (gemini-1.5-flash)")
            return ("gemini", model)
        except Exception as e:
            print(f"⚠️  Gemini failed: {e}")
    
    print("❌ No AI configured!")
    print("   Option 1: Get FREE Groq key: https://console.groq.com")
    print("   Option 2: Get FREE Gemini key: https://makersuite.google.com/app/apikey")
    return (None, None)

AI_TYPE, ai_client = setup_ai()

# ===========================
# Database
# ===========================
def init_db():
    conn = sqlite3.connect(DB_FILE, check_same_thread=False)
    c = conn.cursor()
    
    c.execute('''CREATE TABLE IF NOT EXISTS leads (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        phone_number TEXT UNIQUE NOT NULL,
        lead_name TEXT,
        company TEXT,
        lead_context TEXT,
        call_purpose TEXT,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    )''')
    
    c.execute('''CREATE TABLE IF NOT EXISTS contact_history (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        lead_id INTEGER,
        phone_number TEXT,
        contact_date TEXT,
        contact_type TEXT,
        status TEXT,
        call_sid TEXT,
        recording_url TEXT,
        transcript_file TEXT,
        full_transcript TEXT,
        ai_summary TEXT,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    )''')
    
    c.execute('''CREATE TABLE IF NOT EXISTS conversation_turns (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        contact_history_id INTEGER,
        phone_number TEXT,
        turn_number INTEGER,
        speaker TEXT,
        message TEXT,
        response_time_ms INTEGER,
        timestamp TEXT DEFAULT CURRENT_TIMESTAMP
    )''')
    
    c.execute('''CREATE TABLE IF NOT EXISTS active_calls (
        call_sid TEXT PRIMARY KEY,
        phone_number TEXT,
        lead_name TEXT,
        contact_history_id INTEGER,
        turn_count INTEGER DEFAULT 0,
        transcript_file TEXT,
        started_at TEXT DEFAULT CURRENT_TIMESTAMP
    )''')
    
    c.execute('CREATE INDEX IF NOT EXISTS idx_phone ON leads(phone_number)')
    c.execute('CREATE INDEX IF NOT EXISTS idx_call_sid ON active_calls(call_sid)')
    
    conn.commit()
    return conn

# ===========================
# AI Response with RAG
# ===========================
def generate_ai_response(user_input, phone_number, lead_name, call_sid, is_first=False):
    """Generate response using AI + Knowledge Base"""
    
    if not ai_client:
        return f"I apologize {lead_name}, I'm having technical difficulties. Can I have someone call you back?"
    
    start_time = time.time()
    
    try:
        if is_first:
            # Opening - use company overview
            context = kb.search("what is autonomis overview")
            
            system_prompt = """You are a friendly sales representative calling on behalf of Autonomis. 
Keep responses natural, conversational, and under 20 seconds when spoken."""
            
            user_prompt = f"""You're calling {lead_name} to introduce Autonomis.

COMPANY INFORMATION:
{context[:1000]}

Create a warm, natural 15-second opening:
1. Greet {lead_name} warmly
2. Introduce yourself and Autonomis in ONE simple sentence
3. Ask if they have a moment to chat

Keep it SHORT and conversational. Don't oversell."""
        
        else:
            # Search knowledge base for relevant info
            context = kb.search(user_input)
            
            system_prompt = """You are a sales representative for Autonomis. 

CRITICAL RULES:
1. Answer ONLY using the provided COMPANY INFORMATION
2. If the answer is NOT in the information, say: "That's a great question! Let me have our team send you detailed information on that via email."
3. Keep responses under 20 seconds when spoken
4. Be natural and conversational
5. End with a soft question to keep conversation going
6. Never make up information"""
            
            user_prompt = f"""CUSTOMER ({lead_name}) SAID: "{user_input}"

COMPANY INFORMATION TO USE:
{context}

Respond naturally based ONLY on the information above. If you don't know, admit it and offer to follow up."""
        
        # Call AI (Groq or Gemini)
        if AI_TYPE == "groq":
            response = ai_client.chat.completions.create(
                model="llama-3.3-70b-versatile",  # UPDATED MODEL
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt}
                ],
                max_tokens=150,
                temperature=0.7,
            )
            ai_response = response.choices[0].message.content.strip()
        
        elif AI_TYPE == "gemini":
            full_prompt = f"{system_prompt}\n\n{user_prompt}"
            response = ai_client.generate_content(
                full_prompt,
                generation_config=genai.types.GenerationConfig(
                    max_output_tokens=150,
                    temperature=0.7,
                )
            )
            ai_response = response.text.strip().replace('**', '').replace('*', '')
        
        else:
            return "I apologize, I'm having technical difficulties."
        
        response_time = int((time.time() - start_time) * 1000)
        print(f"   ⚡ {AI_TYPE.upper()} responded in {response_time}ms")
        
        return ai_response
    
    except Exception as e:
        print(f"   ❌ AI error: {e}")
        return f"I apologize {lead_name}, could you repeat that? I want to make sure I give you accurate information."

# ===========================
# Conversation Recording
# ===========================
def save_conversation_turn(call_sid, speaker, message, response_time_ms=0):
    """Save to database AND text file"""
    try:
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        
        cursor.execute('''SELECT contact_history_id, turn_count, transcript_file, phone_number, lead_name
            FROM active_calls WHERE call_sid = ?''', (call_sid,))
        
        result = cursor.fetchone()
        if not result:
            conn.close()
            return
        
        contact_id, turn_count, transcript_file, phone, lead_name = result
        
        # Save to DB
        cursor.execute('''INSERT INTO conversation_turns 
            (contact_history_id, phone_number, turn_number, speaker, message, response_time_ms)
            VALUES (?, ?, ?, ?, ?, ?)''',
            (contact_id, phone, turn_count + 1, speaker, message, response_time_ms))
        
        cursor.execute('UPDATE active_calls SET turn_count = turn_count + 1 WHERE call_sid = ?', (call_sid,))
        conn.commit()
        conn.close()
        
        # Create/update transcript file
        if not transcript_file:
            ts = datetime.now().strftime("%Y%m%d_%H%M%S")
            safe_name = lead_name.replace(" ", "_") if lead_name else "Unknown"
            transcript_file = TRANSCRIPTS_DIR / f"{safe_name}_{phone[-4:]}_{ts}.txt"
            
            conn = sqlite3.connect(DB_FILE)
            cursor = conn.cursor()
            cursor.execute('UPDATE active_calls SET transcript_file = ? WHERE call_sid = ?', 
                         (str(transcript_file), call_sid))
            conn.commit()
            conn.close()
            
            # Write header
            with open(transcript_file, 'w', encoding='utf-8') as f:
                f.write(f"{'='*70}\n")
                f.write(f"CALL TRANSCRIPT - AUTONOMIS\n")
                f.write(f"{'='*70}\n")
                f.write(f"Lead Name: {lead_name}\n")
                f.write(f"Phone: {phone}\n")
                f.write(f"Call SID: {call_sid}\n")
                f.write(f"Date: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
                f.write(f"{'='*70}\n\n")
        
        # Append conversation
        with open(transcript_file, 'a', encoding='utf-8') as f:
            timestamp = datetime.now().strftime("%H:%M:%S")
            f.write(f"[{timestamp}] {speaker}:\n{message}\n")
            if response_time_ms > 0:
                f.write(f"(Response time: {response_time_ms}ms)\n")
            f.write(f"\n")
        
        print(f"   📝 Saved to: {transcript_file.name}")
        
    except Exception as e:
        print(f"   ⚠️  Save error: {e}")

# ===========================
# Twilio Webhooks
# ===========================
@app.route("/voice/start", methods=['POST'])
def voice_start():
    start_time = time.time()
    call_sid = request.values.get('CallSid', '')
    to_phone = request.values.get('To', '')
    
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
    
    cursor.execute('''INSERT INTO contact_history 
        (lead_id, phone_number, contact_date, contact_type, status, call_sid)
        VALUES (?, ?, ?, ?, ?, ?)''',
        (lead_id, to_phone, datetime.now().isoformat(), "Voice", "In Progress", call_sid))
    contact_history_id = cursor.lastrowid
    
    cursor.execute('''INSERT INTO active_calls (call_sid, phone_number, lead_name, contact_history_id)
        VALUES (?, ?, ?, ?)''', (call_sid, to_phone, lead_name, contact_history_id))
    conn.commit()
    conn.close()
    
    # Generate opening with RAG
    opening = generate_ai_response("", to_phone, lead_name, call_sid, is_first=True)
    save_conversation_turn(call_sid, "AI", opening, int((time.time() - start_time) * 1000))
    
    response = VoiceResponse()
    gather = Gather(input='speech', timeout=3, action='/voice/respond',
                    speech_timeout='auto', language='en-IN')
    gather.say(opening, voice='Polly.Kajal-Neural', language='en-IN')
    response.append(gather)
    response.redirect('/voice/respond')
    
    return str(response)

@app.route("/voice/respond", methods=['POST'])
def voice_respond():
    start_time = time.time()
    call_sid = request.values.get('CallSid', '')
    speech_result = request.values.get('SpeechResult', '')
    
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute('SELECT phone_number, lead_name, turn_count FROM active_calls WHERE call_sid = ?', (call_sid,))
    result = cursor.fetchone()
    
    if not result:
        conn.close()
        response = VoiceResponse()
        response.say("Thank you for your time!")
        response.hangup()
        return str(response)
    
    phone_number, lead_name, turn_count = result
    conn.close()
    
    if speech_result:
        print(f"   👤 {lead_name}: {speech_result}")
        save_conversation_turn(call_sid, "User", speech_result)
    
    if turn_count >= 8:
        response = VoiceResponse()
        response.say(f"Thank you {lead_name}. I'll send you details via email. Have a great day!",
                    voice='Polly.Kajal-Neural', language='en-IN')
        response.hangup()
        finalize_call(call_sid, "Completed")
        return str(response)
    
    # Generate AI response with RAG
    ai_response = generate_ai_response(speech_result, phone_number, lead_name, call_sid)
    print(f"   🤖 AI: {ai_response}")
    
    response_time = int((time.time() - start_time) * 1000)
    save_conversation_turn(call_sid, "AI", ai_response, response_time)
    
    # Check exit phrases
    if speech_result and any(p in speech_result.lower() for p in 
                              ["not interested", "no thanks", "busy", "goodbye", "stop"]):
        response = VoiceResponse()
        response.say(f"No problem {lead_name}. Have a wonderful day!",
                    voice='Polly.Kajal-Neural', language='en-IN')
        response.hangup()
        finalize_call(call_sid, "User declined")
        return str(response)
    
    response = VoiceResponse()
    gather = Gather(input='speech', timeout=3, action='/voice/respond',
                    speech_timeout='auto', language='en-IN')
    gather.say(ai_response, voice='Polly.Kajal-Neural', language='en-IN')
    response.append(gather)
    response.say("Thanks for your time!", voice='Polly.Kajal-Neural', language='en-IN')
    response.hangup()
    
    return str(response)

def finalize_call(call_sid, final_status):
    try:
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        
        # Get recording
        recording_url = None
        try:
            tw_client = Client(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN)
            recordings = tw_client.recordings.list(call_sid=call_sid, limit=1)
            if recordings:
                recording_url = f"https://api.twilio.com{recordings[0].uri.replace('.json', '.mp3')}"
        except:
            pass
        
        cursor.execute('''SELECT ct.speaker, ct.message, ac.transcript_file
            FROM conversation_turns ct
            JOIN active_calls ac ON ct.contact_history_id = ac.contact_history_id
            WHERE ac.call_sid = ? ORDER BY ct.turn_number''', (call_sid,))
        
        rows = cursor.fetchall()
        transcript_file = rows[0][2] if rows else None
        full_transcript = "\n".join([f"{s}: {m}" for s, m, _ in rows])
        
        if transcript_file and os.path.exists(transcript_file):
            with open(transcript_file, 'a', encoding='utf-8') as f:
                f.write(f"\n{'='*70}\n")
                f.write(f"CALL ENDED: {final_status}\n")
                f.write(f"End Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
                if recording_url:
                    f.write(f"Recording URL: {recording_url}\n")
                f.write(f"{'='*70}\n")
        
        summary = f"{final_status} - {len(rows)} exchanges"
        
        cursor.execute('''UPDATE contact_history 
            SET status = ?, full_transcript = ?, ai_summary = ?, recording_url = ?, transcript_file = ?
            WHERE call_sid = ?''',
            (final_status, full_transcript, summary, recording_url, str(transcript_file) if transcript_file else None, call_sid))
        
        cursor.execute('DELETE FROM active_calls WHERE call_sid = ?', (call_sid,))
        conn.commit()
        conn.close()
        
        print(f"✅ Call finalized")
        if transcript_file:
            print(f"   📄 Transcript: {transcript_file}")
    except Exception as e:
        print(f"   ⚠️  Finalize error: {e}")

@app.route("/voice/status", methods=['POST'])
def voice_status():
    call_sid = request.values.get('CallSid', '')
    call_status = request.values.get('CallStatus', '')
    if call_status in ['completed', 'busy', 'failed', 'no-answer']:
        finalize_call(call_sid, f"Call {call_status}")
    return '', 200

# ===========================
# DATABASE VIEWER (WEB UI)
# ===========================
@app.route("/", methods=['GET'])
def dashboard():
    html = """
<!DOCTYPE html>
<html>
<head>
    <title>GTM Dashboard</title>
    <style>
        body { font-family: Arial; margin: 20px; background: #f5f5f5; }
        .container { max-width: 1200px; margin: 0 auto; background: white; padding: 20px; border-radius: 10px; }
        h1 { color: #333; }
        table { width: 100%; border-collapse: collapse; margin: 20px 0; }
        th, td { padding: 12px; text-align: left; border-bottom: 1px solid #ddd; }
        th { background: #4CAF50; color: white; }
        tr:hover { background: #f5f5f5; }
        .btn { background: #4CAF50; color: white; padding: 10px 20px; border: none; border-radius: 5px; cursor: pointer; }
        .btn:hover { background: #45a049; }
        .transcript { background: #f9f9f9; padding: 15px; border-left: 4px solid #4CAF50; margin: 10px 0; }
    </style>
</head>
<body>
    <div class="container">
     <h1>🎯 Autonomis GTM Dashboard</h1>
        <div id="stats" style="background:#e8f5e9;padding:15px;border-radius:5px;margin:20px 0;"></div>
        <p><a href="/api/calls" target="_blank"><button class="btn">📊 View All Calls (JSON)</button></a></p>
        <p><a href="/api/transcripts" target="_blank"><button class="btn">📄 View Transcripts</button></a></p>
        <h2>Recent Calls</h2>
        <div id="calls">Loading...</div>
    </div>
    
    <script>
        fetch('/api/stats')
            .then(r => r.json())
            .then(data => {
                const status = data.vector_db_enabled ? '✅ Enabled (Semantic Search)' : '⚠️ Keyword Search Only';
                document.getElementById('stats').innerHTML = `
                    <h3>System Status</h3>
                    <p><strong>Vector DB:</strong> ${status}</p>
                    <p><strong>AI Provider:</strong> ${data.ai_provider || 'None'}</p>
                    <p><strong>Documents Indexed:</strong> ${data.total_documents}</p>
                    <p><strong>Total Calls:</strong> ${data.total_calls}</p>
                    <p><strong>Avg Response Time:</strong> ${data.avg_response_time_ms}ms</p>
                `;
            });
        
        // Load calls
        fetch('/api/calls')
            .then(r => r.json())
    </script>
</body>
</html>
    """
    return render_template_string(html)

@app.route("/api/stats", methods=['GET'])
def api_stats():
    """Show system statistics"""
    stats = {
        'vector_db_enabled': kb.use_vector_db if kb else False,
        'total_documents': len(kb.documents) if kb and hasattr(kb, 'documents') else 0,
        'ai_provider': AI_TYPE if AI_TYPE else 'None',
        'knowledge_base_size': len(kb.knowledge) if kb else 0
    }
    
    # Get call stats
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute('SELECT COUNT(*) FROM contact_history')
    stats['total_calls'] = cursor.fetchone()[0]
    
    cursor.execute('SELECT AVG(response_time_ms) FROM conversation_turns WHERE speaker = "AI" AND response_time_ms > 0')
    avg_time = cursor.fetchone()[0]
    stats['avg_response_time_ms'] = int(avg_time) if avg_time else 0
    
    conn.close()
    return jsonify(stats)

@app.route("/api/calls", methods=['GET'])
def api_calls():
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute('''SELECT id, contact_date, lead_name, phone_number, status, full_transcript
        FROM contact_history JOIN leads ON contact_history.lead_id = leads.id
        ORDER BY contact_date DESC LIMIT 50''')
    
    calls = []
    for row in cursor.fetchall():
        calls.append({
            'id': row[0],
            'date': row[1],
            'lead_name': row[2],
            'phone': row[3],
            'status': row[4],
            'transcript': row[5]
        })
    conn.close()
    return jsonify(calls)

@app.route("/api/transcript/<int:call_id>", methods=['GET'])
def api_transcript(call_id):
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute('SELECT full_transcript, transcript_file FROM contact_history WHERE id = ?', (call_id,))
    result = cursor.fetchone()
    conn.close()
    
    if not result:
        return "Transcript not found", 404
    
    transcript, file_path = result
    
    html = f"""
<!DOCTYPE html>
<html>
<head>
    <title>Transcript #{call_id}</title>
    <style>
        body {{ font-family: Arial; margin: 20px; background: #f5f5f5; }}
        .container {{ max-width: 800px; margin: 0 auto; background: white; padding: 20px; border-radius: 10px; }}
        pre {{ background: #f9f9f9; padding: 15px; border-radius: 5px; white-space: pre-wrap; }}
    </style>
</head>
<body>
    <div class="container">
        <h1>Transcript #{call_id}</h1>
        {f'<p><a href="/static/transcripts/{Path(file_path).name}" download>Download Text File</a></p>' if file_path else ''}
        <pre>{transcript or 'No transcript available'}</pre>
    </div>
</body>
</html>
    """
    return render_template_string(html)

@app.route("/api/transcripts", methods=['GET'])
def api_transcripts():
    files = list(TRANSCRIPTS_DIR.glob("*.txt"))
    html = """
<!DOCTYPE html>
<html>
<head>
    <title>All Transcripts</title>
    <style>
        body { font-family: Arial; margin: 20px; background: #f5f5f5; }
        .container { max-width: 1000px; margin: 0 auto; background: white; padding: 20px; border-radius: 10px; }
        .file { background: #f9f9f9; padding: 10px; margin: 10px 0; border-radius: 5px; }
        .file:hover { background: #e9e9e9; }
    </style>
</head>
<body>
    <div class="container">
        <h1>📄 All Transcript Files</h1>
    """
    
    for f in sorted(files, reverse=True):
        html += f'<div class="file">📄 <a href="/view_file/{f.name}">{f.name}</a> ({f.stat().st_size} bytes)</div>'
    
    html += """
    </div>
</body>
</html>
    """
    return render_template_string(html)

@app.route("/view_file/<filename>", methods=['GET'])
def view_file(filename):
    file_path = TRANSCRIPTS_DIR / filename
    if not file_path.exists():
        return "File not found", 404
    
    with open(file_path, 'r', encoding='utf-8') as f:
        content = f.read()
    
    html = f"""
<!DOCTYPE html>
<html>
<head>
    <title>{filename}</title>
    <style>
        body {{ font-family: Arial; margin: 20px; background: #f5f5f5; }}
        .container {{ max-width: 900px; margin: 0 auto; background: white; padding: 20px; border-radius: 10px; }}
        pre {{ background: #f9f9f9; padding: 15px; border-radius: 5px; white-space: pre-wrap; line-height: 1.6; }}
    </style>
</head>
<body>
    <div class="container">
        <h1>{filename}</h1>
        <a href="/api/transcripts">← Back to all transcripts</a>
        <pre>{content}</pre>
    </div>
</body>
</html>
    """
    return render_template_string(html)

# ===========================
# Phone Normalization
# ===========================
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

# ===========================
# Campaign Processor
# ===========================
def process_campaign(csv_path, public_url):
    conn = init_db()
    cursor = conn.cursor()
    
    if not all([TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_PHONE_NUMBER]):
        print("❌ Missing Twilio credentials")
        sys.exit(1)
    
    if not ai_client:
        print("❌ AI not configured")
        print("   Set GROQ_API_KEY or GEMINI_API_KEY in .env")
        sys.exit(1)
    
    twilio_client = Client(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN)
    
    df = pd.read_csv(csv_path, dtype=str)
    df.columns = [c.strip() for c in df.columns]
    print(f"✅ Loaded {len(df)} leads")
    
    for idx, row in df.iterrows():
        lead = row.to_dict()
        lead_name = lead.get("Lead Name") or lead.get("First Name") or "Unknown"
        phone_raw = lead.get("Phone Number") or lead.get("phone") or ""
        phone = normalize_phone(phone_raw)
        
        if not phone:
            continue
        
        print(f"\n📊 Lead #{idx+1}: {lead_name} - {phone}")
        
        cursor.execute(
            "SELECT contact_date FROM contact_history WHERE phone_number = ? ORDER BY contact_date DESC LIMIT 1",
            (phone,)
        )
        last = cursor.fetchone()
        
        if last:
            last_dt = datetime.fromisoformat(last[0])
            days_since = (datetime.now() - last_dt).days
            if days_since < 3:
                print(f"   ⏭️  SKIP: Contacted {days_since} days ago")
                continue
        
        cursor.execute("SELECT id FROM leads WHERE phone_number=?", (phone,))
        if not cursor.fetchone():
            cursor.execute(
                "INSERT INTO leads (phone_number, lead_name, company, lead_context, call_purpose) VALUES (?, ?, ?, ?, ?)",
                (phone, lead_name, lead.get("Company") or "", lead.get("Context") or "", lead.get("Purpose") or "")
            )
            conn.commit()
        
        try:
            call = twilio_client.calls.create(
                to=phone,
                from_=TWILIO_PHONE_NUMBER,
                url=f"{public_url}/voice/start",
                status_callback=f"{public_url}/voice/status",
                status_callback_event=['completed'],
                record=True
            )
            print(f"   ✅ Call initiated: {call.sid}")
        except Exception as e:
            print(f"   ❌ Call failed: {e}")
        
        time.sleep(2)
    
    conn.close()
    print(f"\n✅ Campaign complete!")
    print(f"\n📂 CHECK OUTPUTS:")
    print(f"   - Transcripts: {TRANSCRIPTS_DIR}/")
    print(f"   - Dashboard: http://localhost:5000")

# ===========================
# Main
# ===========================
if __name__ == "__main__":
    print("""
╔══════════════════════════════════════════════════════════════════╗
║     FINAL PRODUCTION GTM SYSTEM WITH RAG                         ║
║     ✅ AI answers from YOUR knowledge base                       ║
║     ✅ Groq OR Gemini (both FREE)                                ║
║     ✅ Conversation recording (text files)                       ║
║     ✅ Web dashboard to view all data                            ║
╚══════════════════════════════════════════════════════════════════╝

📁 KNOWLEDGE BASE CREATED:
   Edit these files to customize AI responses:
   - knowledge_base/company_info.txt
   - knowledge_base/faq.txt

🔑 SETUP OPTIONS (Choose ONE):
   Option 1 (FASTER): Groq API
   - Get FREE key: https://console.groq.com
   - Add to .env: GROQ_API_KEY=gsk_your_key
   - Speed: ⚡⚡⚡ Very Fast
   
   Option 2 (EASIER): Gemini API  
   - Get FREE key: https://makersuite.google.com/app/apikey
   - Add to .env: GEMINI_API_KEY=AIza_your_key
   - Speed: ⚡⚡ Fast
    """)
    
    public_url = input("\nEnter your ngrok HTTPS URL: ").strip()
    if not public_url.startswith("https://"):
        print("❌ Must be HTTPS URL from ngrok")
        sys.exit(1)
    
    csv_file = input("CSV file path (default: hubspot-data.csv): ").strip() or "hubspot-data.csv"
    if not os.path.exists(csv_file):
        print(f"❌ File not found: {csv_file}")
        sys.exit(1)
    
    from threading import Thread
    server = Thread(target=lambda: app.run(port=5000, debug=False, threaded=True))
    server.daemon = True
    server.start()
    
    print("\n🚀 Flask server running")
    print(f"   📞 Webhook: {public_url}/voice/start")
    print(f"   📊 Dashboard: http://localhost:5000\n")
    
    time.sleep(2)
    
    try:
        process_campaign(csv_file, public_url)
        
        print("\n✅ ALL DONE!")
        print(f"\n📊 VIEW RESULTS:")
        print(f"   - Dashboard: http://localhost:5000")
        print(f"   - Transcripts folder: {TRANSCRIPTS_DIR}")
        print(f"   - Database file: {DB_FILE}")
        
        print("\n💡 DASHBOARD FEATURES:")
        print("   - View all calls")
        print("   - Read transcripts")
        print("   - Download conversation files")
        
        input("\n\nPress Enter to stop server...")
        
    except KeyboardInterrupt:
        print("\n\n⏹️  Stopped")
    except Exception as e:
        print(f"\n❌ Error: {e}")
        import traceback
        traceback.print_exc()