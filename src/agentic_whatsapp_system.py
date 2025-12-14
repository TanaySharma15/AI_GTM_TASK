"""
Agentic GTM WhatsApp System
Uses Twilio WhatsApp Sandbox (100% FREE - No verification needed)
"""

import pandas as pd
from datetime import datetime
import json
import os
from pathlib import Path
import time
from dotenv import load_dotenv
from twilio.rest import Client

load_dotenv()


class AgenticWhatsAppSystem:
    """WhatsApp follow-up system using Twilio Sandbox"""
    
    def __init__(self, csv_file_path):
        self.csv_file = csv_file_path
        self.leads = None
        self.logs = []
        
        # Setup directories
        self.setup_directories()
        
        # Initialize Twilio
        self.setup_twilio()
        
        # Load CRM data
        self.load_crm_data()
    
    def setup_directories(self):
        """Create output directories"""
        self.output_dir = Path("outputs")
        self.whatsapp_logs_dir = self.output_dir / "whatsapp_logs"
        
        for directory in [self.whatsapp_logs_dir]:
            directory.mkdir(parents=True, exist_ok=True)
        
        print("✅ WhatsApp output directories created")
    
    def setup_twilio(self):
        """Setup Twilio client for WhatsApp"""
        try:
            self.twilio_account_sid = os.getenv('TWILIO_ACCOUNT_SID')
            self.twilio_auth_token = os.getenv('TWILIO_AUTH_TOKEN')
            self.whatsapp_from = os.getenv('WHATSAPP_FROM', 'whatsapp:+14155238886')
            
            if not all([self.twilio_account_sid, self.twilio_auth_token]):
                print("❌ Twilio credentials not found in .env file")
                raise Exception("Missing Twilio credentials")
            
            self.twilio_client = Client(self.twilio_account_sid, self.twilio_auth_token)
            
            # Test connection
            account = self.twilio_client.api.accounts(self.twilio_account_sid).fetch()
            print(f"✅ Twilio WhatsApp connected: {account.friendly_name}")
            
        except Exception as e:
            print(f"❌ Twilio WhatsApp setup failed: {e}")
            raise
    
    def load_crm_data(self):
        """Load CRM data from CSV"""
        try:
            self.leads = pd.read_csv(self.csv_file, dtype={'Phone Number': str})
            print(f"\n✅ Loaded {len(self.leads)} leads from {self.csv_file}")
            
            # Standardize column names (same as voice system)
            column_mapping = {}
            for col in self.leads.columns:
                col_lower = col.lower().strip()
                
                if 'first name' in col_lower or 'firstname' in col_lower:
                    column_mapping[col] = 'First Name'
                elif 'last name' in col_lower or 'lastname' in col_lower:
                    column_mapping[col] = 'Last Name'
                elif col_lower in ['lead name', 'leadname', 'name']:
                    column_mapping[col] = 'Lead Name'
                elif col_lower in ['company', 'organization']:
                    column_mapping[col] = 'Company'
                elif 'phone' in col_lower or 'mobile' in col_lower:
                    column_mapping[col] = 'Phone Number'
                elif 'contact' in col_lower and 'date' in col_lower:
                    column_mapping[col] = 'Last Contact Date'
                elif 'create' in col_lower and 'date' in col_lower:
                    column_mapping[col] = 'Last Contact Date'
                elif 'status' in col_lower:
                    column_mapping[col] = 'Lead Status'
            
            self.leads.rename(columns=column_mapping, inplace=True)
            
            # Create Lead Name from First + Last if needed
            if 'Lead Name' not in self.leads.columns:
                if 'First Name' in self.leads.columns and 'Last Name' in self.leads.columns:
                    self.leads['Lead Name'] = (
                        self.leads['First Name'].fillna('') + ' ' + 
                        self.leads['Last Name'].fillna('')
                    ).str.strip()
            
            # Ensure Phone Number is string
            if 'Phone Number' in self.leads.columns:
                self.leads['Phone Number'] = self.leads['Phone Number'].astype(str)
            
            return True
            
        except Exception as e:
            print(f"❌ Error loading CSV: {e}")
            return False
    
    def calculate_days_since_contact(self, last_contact_date):
        """Calculate days since last contact"""
        if pd.isna(last_contact_date) or last_contact_date == '':
            return 999
        
        try:
            date_formats = [
                '%Y-%m-%d', '%Y/%m/%d', '%d-%m-%Y', '%d/%m/%Y',
                '%m-%d-%Y', '%m/%d/%Y', '%Y%m%d',
                '%Y-%m-%d %H:%M:%S', '%m/%d/%Y %H:%M:%S'
            ]
            
            date_str = str(last_contact_date).strip()
            contact_date = None
            
            for fmt in date_formats:
                try:
                    contact_date = datetime.strptime(date_str, fmt)
                    break
                except ValueError:
                    continue
            
            if contact_date is None:
                return 999
            
            days_diff = (datetime.now() - contact_date).days
            return max(0, days_diff)
            
        except:
            return 999
    
    def generate_whatsapp_message(self, lead):
        """Generate personalized WhatsApp message"""
        name = str(lead.get('Lead Name', lead.get('First Name', 'there')))
        if name == 'nan' or not name.strip():
            name = 'there'
        
        company = str(lead.get('Company', ''))
        if company == 'nan' or not company.strip():
            company = None
        
        # Create personalized message
        if company:
            message = f"""Hi {name}! 👋

I'm following up on our conversation about {company}.

We have some exciting updates that might interest you!

Would you like to:
✅ Schedule a quick call
📧 Receive more information
❌ Unsubscribe

Just reply with your choice!"""
        else:
            message = f"""Hi {name}! 👋

I'm following up on our previous conversation.

We have some updates that might interest you!

Would you like to:
✅ Learn more
📧 Schedule a call
❌ Unsubscribe

Just reply with your choice!"""
        
        return message
    
    def send_whatsapp_message(self, lead, message):
        """Send WhatsApp message via Twilio"""
        try:
            phone_number = str(lead.get('Phone Number', '')).strip()
            
            # Validate
            if not phone_number or phone_number == 'nan':
                return {
                    'status': 'Failed - Invalid phone number',
                    'response': 'No valid phone number',
                    'message_sid': None,
                    'timestamp': datetime.now().isoformat()
                }
            
            # Clean and format
            clean_number = ''.join(filter(str.isdigit, phone_number))
            
            if len(clean_number) == 10:
                phone_number = f'+91{clean_number}'
            elif len(clean_number) == 12:
                phone_number = f'+{clean_number}'
            elif not phone_number.startswith('+'):
                phone_number = f'+91{clean_number}'
            
            whatsapp_to = f'whatsapp:{phone_number}'
            
            print(f"   💬 Sending WhatsApp to {whatsapp_to}...")
            
            # Send message
            message_obj = self.twilio_client.messages.create(
                from_=self.whatsapp_from,
                body=message,
                to=whatsapp_to
            )
            
            # Check status
            time.sleep(2)
            msg_status = self.twilio_client.messages(message_obj.sid).fetch()
            
            status_map = {
                'queued': 'Success - Message queued',
                'sending': 'Success - Message sending',
                'sent': 'Success - Message sent',
                'delivered': 'Success - Message delivered',
                'undelivered': 'Failed - Undelivered',
                'failed': 'Failed - Message failed'
            }
            
            result = {
                'status': status_map.get(msg_status.status, f'Unknown - {msg_status.status}'),
                'response': f'Message {msg_status.status}',
                'message_sid': message_obj.sid,
                'timestamp': datetime.now().isoformat()
            }
            
            print(f"   ✅ Message sent: SID={message_obj.sid}, Status={msg_status.status}")
            
            return result
            
        except Exception as e:
            error_msg = str(e)
            print(f"   ❌ WhatsApp failed: {error_msg[:100]}...")
            
            # Check for sandbox error
            if 'not a valid' in error_msg.lower() or 'sandbox' in error_msg.lower():
                print("   ℹ️  Note: Recipient must join your WhatsApp sandbox first")
                print("   ℹ️  They need to send 'join <code>' to +1 415 523 8886")
                status = 'Failed - Recipient not in sandbox'
            else:
                status = 'Failed - Technical error'
            
            return {
                'status': status,
                'response': error_msg[:200],
                'message_sid': None,
                'timestamp': datetime.now().isoformat()
            }
    
    def process_leads(self):
        """Main processing loop"""
        print("\n" + "="*70)
        print("🟢 STARTING AGENTIC GTM WHATSAPP CAMPAIGN")
        print("="*70 + "\n")
        
        for index, lead in self.leads.iterrows():
            lead_dict = lead.to_dict()
            lead_name = str(lead_dict.get('Lead Name', 'Unknown'))
            if lead_name == 'nan':
                lead_name = 'Unknown'
            
            company = str(lead_dict.get('Company', 'N/A'))
            if company == 'nan':
                company = 'N/A'
            
            phone = str(lead_dict.get('Phone Number', 'N/A'))
            last_contact = lead_dict.get('Last Contact Date', '')
            
            print(f"\n{'='*70}")
            print(f"📊 Lead #{index + 1}: {lead_name}")
            print(f"   🏢 Company: {company}")
            print(f"   📱 Phone: {phone}")
            
            # Calculate days since contact
            days_since = self.calculate_days_since_contact(last_contact)
            print(f"   📅 Last Contact: {last_contact if last_contact else 'Never'} ({days_since} days ago)")
            
            # Decision: WhatsApp if >= 3 days
            if days_since >= 3:
                print(f"   ✅ Decision: SEND WHATSAPP (>= 3 days since contact)")
                
                # Generate message
                message = self.generate_whatsapp_message(lead_dict)
                print(f"   📝 Message preview: {message[:60]}...")
                
                # Send WhatsApp
                result = self.send_whatsapp_message(lead_dict, message)
                
                # Log
                log_entry = {
                    'Lead Name': lead_name,
                    'Company': company,
                    'Phone Number': phone,
                    'Last Contact Date': str(last_contact) if last_contact else 'Never',
                    'Days Since Contact': days_since,
                    'Channel': 'WhatsApp',
                    'Action': 'WhatsApp Message Sent',
                    'Status': result['status'],
                    'Response': result['response'],
                    'Message SID': result.get('message_sid', 'N/A'),
                    'Timestamp': result['timestamp'],
                    'Message': message
                }
                
                print(f"   💬 Result: {result['status']}")
                
            else:
                print(f"   ⏭️  Decision: SKIP (recently contacted - {days_since} days ago)")
                
                log_entry = {
                    'Lead Name': lead_name,
                    'Company': company,
                    'Phone Number': phone,
                    'Last Contact Date': str(last_contact) if last_contact else 'Never',
                    'Days Since Contact': days_since,
                    'Channel': 'N/A',
                    'Action': 'Skipped',
                    'Status': 'Recently Contacted',
                    'Response': f'Last contacted {days_since} days ago',
                    'Message SID': 'N/A',
                    'Timestamp': datetime.now().isoformat(),
                    'Message': 'N/A'
                }
            
            self.logs.append(log_entry)
            time.sleep(1)
        
        print("\n" + "="*70)
        print("✅ WHATSAPP CAMPAIGN COMPLETED")
        print("="*70 + "\n")
        
        self.generate_report()
    
    def generate_report(self):
        """Generate campaign report"""
        if not self.logs:
            print("⚠️  No logs to report")
            return
        
        df_logs = pd.DataFrame(self.logs)
        
        # Save CSV
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        csv_file = self.whatsapp_logs_dir / f"whatsapp_logs_{timestamp}.csv"
        df_logs.to_csv(csv_file, index=False)
        print(f"💾 WhatsApp logs saved: {csv_file}")
        
        # Save JSON
        json_file = self.whatsapp_logs_dir / f"whatsapp_logs_{timestamp}.json"
        with open(json_file, 'w') as f:
            json.dump(self.logs, f, indent=2)
        print(f"💾 JSON logs saved: {json_file}")
        
        # Summary
        print("\n" + "="*70)
        print("📈 WHATSAPP CAMPAIGN SUMMARY")
        print("="*70)
        print(f"Total Leads Processed: {len(self.logs)}")
        print(f"WhatsApp Messages Sent: {len([l for l in self.logs if l['Action'] == 'WhatsApp Message Sent'])}")
        print(f"Skipped: {len([l for l in self.logs if l['Action'] == 'Skipped'])}")
        
        print("\n📊 Status Breakdown:")
        status_counts = df_logs['Status'].value_counts()
        for status, count in status_counts.items():
            print(f"   - {status}: {count}")
        
        print("\n✅ Report generation complete!")


if __name__ == "__main__":
    print("""
    ╔══════════════════════════════════════════════════════════════════╗
    ║         AGENTIC GTM WHATSAPP SYSTEM (100% FREE)                  ║
    ║         Using Twilio WhatsApp Sandbox                            ║
    ╚══════════════════════════════════════════════════════════════════╝
    """)
    
    csv_file = input("Enter CSV file path (or press Enter for sample): ").strip()
    
    if not csv_file:
        csv_file = "hubspot-data.csv"
    
    if not os.path.exists(csv_file):
        print(f"❌ File not found: {csv_file}")
        exit(1)
    
    print("\n⚠️  IMPORTANT: Recipients must join your WhatsApp sandbox first!")
    print("   Ask them to send 'join <your-code>' to +1 415 523 8886")
    print("   (You'll see your code in Twilio Console)")
    
    confirm = input("\nContinue? (yes/no): ").strip().lower()
    if confirm != 'yes':
        print("Cancelled.")
        exit(0)
    
    try:
        system = AgenticWhatsAppSystem(csv_file)
        system.process_leads()
        
        print("\n🎉 WhatsApp campaign complete!")
        print("📁 Check outputs/whatsapp_logs/")
        
    except Exception as e:
        print(f"\n❌ Error: {e}")
        import traceback
        traceback.print_exc()