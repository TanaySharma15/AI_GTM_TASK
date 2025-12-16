import pandas as pd
import requests
import time
from datetime import datetime, date
from google import genai

# ================= CONFIG =================

GEMINI_API_KEY = "AIzaSyCibt03SYOOuyfXwY2NLZujBFALj61zifs"
WAHA_API_KEY = "0d0f90ba8e43417c8e9449495abce83b"
WAHA_SEND_URL = "http://localhost:3000/api/sendText"

CSV_FILE = "free_tool.csv"

# ================= GEMINI SETUP (NEW SDK) =================

client = genai.Client(api_key=GEMINI_API_KEY)

# ================= HELPERS =================

def days_since(date_str):
    if not date_str or pd.isna(date_str):
        return 999
    last = datetime.strptime(date_str, "%Y-%m-%d").date()
    return (date.today() - last).days

def generate_message(name, company=None):
    prompt = f"""
Write a short, polite WhatsApp follow-up message.

Personalize it for the person.

Name: {name}
Company: {company if company else "N/A"}

Tone: professional, friendly
Rules:
- No sales pressure
- Max 2 sentences
"""

    response = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=prompt
    )

    return response.text.strip()

def send_whatsapp(phone, text):
    payload = {
        "session": "default",
        "chatId": f"{phone}@c.us",
        "text": text
    }

    headers = {
        "X-API-Key": WAHA_API_KEY,
        "Content-Type": "application/json"
    }

    r = requests.post(WAHA_SEND_URL, json=payload, headers=headers)
    return r.status_code, r.text

# ================= MAIN =================

df = pd.read_csv(CSV_FILE)

for i, row in df.iterrows():
    name = row["name"]
    phone = str(row["phone"])
    company = row.get("company", "")
    last_contacted = row.get("last_contacted", "")

    # 3-day rule
    if days_since(last_contacted) < 3:
        print(f"Skipping {phone} (contacted recently)")
        continue

    # Generate AI message
    message = generate_message(name, company)
    print(f"Sending to {phone}: {message}")

    # Send WhatsApp message
    status, resp = send_whatsapp(phone, message)
    print("WAHA response:", status)

    if status == 200:
        df.at[i, "last_contacted"] = date.today().strftime("%Y-%m-%d")

    # IMPORTANT: delay to avoid WhatsApp ban
    time.sleep(10)

df.to_csv(CSV_FILE, index=False)
print("Done.")
