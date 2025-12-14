"""
Agentic GTM System with REAL Voice Calls using Twilio
FREE $15 Credit - No Credit Card Required for Trial
FIXED VERSION - Handles all CSV formats and phone number types
"""

import pandas as pd
from datetime import datetime
import json
import os
from pathlib import Path
import time
from dotenv import load_dotenv

# Twilio for REAL voice calls (FREE trial)
from twilio.rest import Client
from twilio.twiml.voice_response import VoiceResponse, Gather

# gTTS for backup/audio generation
from gtts import gTTS

# Load environment variables
load_dotenv()


class AgenticGTMVoiceSystem:
    """
    Complete Agentic GTM System with REAL voice calls
    Uses Twilio (FREE $15 credit)
    """
    
    def __init__(self, csv_file_path, use_real_calls=True):
        """
        Initialize the system
        
        Args:
            csv_file_path: Path to CSV with CRM data
            use_real_calls: If True, makes real calls via Twilio. If False, simulates
        """
        self.csv_file = csv_file_path
        self.leads = None
        self.logs = []
        self.use_real_calls = use_real_calls
        
        # Setup directories
        self.setup_directories()
        
        # Initialize Twilio if using real calls
        if self.use_real_calls:
            self.setup_twilio()
        
        # Load CRM data
        self.load_crm_data()
    
    def setup_directories(self):
        """Create output directories"""
        self.output_dir = Path("outputs")
        self.audio_dir = self.output_dir / "audio_files"
        self.logs_dir = self.output_dir / "logs"
        self.recordings_dir = self.output_dir / "recordings"
        
        for directory in [self.audio_dir, self.logs_dir, self.recordings_dir]:
            directory.mkdir(parents=True, exist_ok=True)
        
        print("✅ Output directories created")
    
    def setup_twilio(self):
        """Setup Twilio client for real calls"""
        try:
            self.twilio_account_sid = os.getenv('TWILIO_ACCOUNT_SID')
            self.twilio_auth_token = os.getenv('TWILIO_AUTH_TOKEN')
            self.twilio_phone_number = os.getenv('TWILIO_PHONE_NUMBER')
            
            if not all([self.twilio_account_sid, self.twilio_auth_token, self.twilio_phone_number]):
                print("⚠️  Twilio credentials not found in .env file")
                print("   Falling back to simulation mode")
                self.use_real_calls = False
                return
            
            self.twilio_client = Client(self.twilio_account_sid, self.twilio_auth_token)
            
            # Test connection
            account = self.twilio_client.api.accounts(self.twilio_account_sid).fetch()
            print(f"✅ Twilio connected: {account.friendly_name}")
            
            # Get actual balance
            try:
                balance = self.twilio_client.balance.fetch()
                print(f"   Balance: ${balance.balance} {balance.currency}")
            except:
                print(f"   Account Status: Active")
            
        except Exception as e:
            print(f"⚠️  Twilio setup failed: {e}")
            print("   Falling back to simulation mode")
            self.use_real_calls = False
    
    def load_crm_data(self):
        """Load CRM data from CSV"""
        try:
            # Read CSV with phone numbers as strings
            self.leads = pd.read_csv(self.csv_file, dtype={'Phone Number': str, 'phone': str})
            print(f"\n✅ Loaded {len(self.leads)} leads from {self.csv_file}")
            print(f"📋 Columns: {list(self.leads.columns)}")
            
            # Standardize column names - Handle HubSpot format
            column_mapping = {}
            for col in self.leads.columns:
                col_lower = col.lower().strip()
                
                # Name mapping
                if 'first name' in col_lower or 'firstname' in col_lower:
                    column_mapping[col] = 'First Name'
                elif 'last name' in col_lower or 'lastname' in col_lower:
                    column_mapping[col] = 'Last Name'
                elif col_lower in ['lead name', 'leadname', 'name', 'full name']:
                    column_mapping[col] = 'Lead Name'
                
                # Company mapping
                elif col_lower in ['company', 'organization', 'company name']:
                    column_mapping[col] = 'Company'
                
                # Phone mapping
                elif 'phone' in col_lower or 'mobile' in col_lower or 'whatsapp' in col_lower:
                    column_mapping[col] = 'Phone Number'
                
                # Date mapping
                elif 'contact' in col_lower and 'date' in col_lower:
                    column_mapping[col] = 'Last Contact Date'
                elif 'create' in col_lower and 'date' in col_lower:
                    column_mapping[col] = 'Last Contact Date'
                
                # Message mapping
                elif 'message' in col_lower or 'note' in col_lower:
                    column_mapping[col] = 'Last Message'
                elif 'status' in col_lower:
                    column_mapping[col] = 'Lead Status'
            
            # Rename columns
            self.leads.rename(columns=column_mapping, inplace=True)
            
            # Create Lead Name from First + Last if needed
            if 'Lead Name' not in self.leads.columns:
                if 'First Name' in self.leads.columns and 'Last Name' in self.leads.columns:
                    self.leads['Lead Name'] = (
                        self.leads['First Name'].fillna('') + ' ' + 
                        self.leads['Last Name'].fillna('')
                    ).str.strip()
                    print("   ✅ Created 'Lead Name' from First Name + Last Name")
            
            # Ensure Phone Number is string and clean it
            if 'Phone Number' in self.leads.columns:
                self.leads['Phone Number'] = self.leads['Phone Number'].astype(str)
                self.leads['Phone Number'] = self.leads['Phone Number'].str.replace('nan', '')
                print("   ✅ Phone numbers converted to text format")
            
            print(f"\n📋 Mapped columns: {[c for c in self.leads.columns if c in ['Lead Name', 'Company', 'Phone Number', 'Last Contact Date', 'Last Message']]}")
            
            return True
            
        except Exception as e:
            print(f"❌ Error loading CSV: {e}")
            import traceback
            traceback.print_exc()
            return False
    
    def calculate_days_since_contact(self, last_contact_date):
        """Calculate days since last contact"""
        if pd.isna(last_contact_date) or last_contact_date == '' or str(last_contact_date).strip() == '':
            return 999
        
        try:
            date_formats = [
                '%Y-%m-%d', '%Y/%m/%d',
                '%d-%m-%Y', '%d/%m/%Y',
                '%m-%d-%Y', '%m/%d/%Y',
                '%Y%m%d',
                '%Y-%m-%d %H:%M:%S',
                '%Y-%m-%dT%H:%M:%S',
                '%m/%d/%Y %H:%M:%S'
            ]
            
            contact_date = None
            date_str = str(last_contact_date).strip()
            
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
            
        except Exception as e:
            return 999
    
    def generate_voice_script(self, lead):
        """Generate personalized voice call script"""
        name = lead.get('Lead Name', 'there')
        if not name or name.strip() == '' or name == 'nan':
            first_name = lead.get('First Name', '')
            last_name = lead.get('Last Name', '')
            if first_name and first_name != 'nan':
                name = first_name
            elif last_name and last_name != 'nan':
                name = last_name
            else:
                name = 'there'
        
        company = lead.get('Company', 'your organization')
        if not company or company == 'N/A' or company == 'nan':
            company = 'your organization'
        
        last_message = lead.get('Last Message', 'exploring our services')
        if not last_message or last_message == 'N/A' or last_message == 'nan':
            status = lead.get('Lead Status', '')
            if status and status != 'nan':
                last_message = f"your interest as a {status}"
            else:
                last_message = 'exploring our services'
        
        script = f"""Hello {name}, this is an automated follow-up call from our team.

We wanted to reach out regarding {company} and follow up on {last_message}.

We believe we can provide valuable solutions for your needs.

If you're interested in learning more, please press 1.
If you'd like us to call back at a better time, press 2.
To opt out of future calls, press 3.

Thank you for your time."""
        
        return script.strip()
    
    def create_twiml_response(self, script):
        """Create TwiML for Twilio call"""
        response = VoiceResponse()
        
        # Say the script
        response.say(script, voice='Polly.Joanna', language='en-US')
        
        # Gather user input
        gather = Gather(num_digits=1, action='/handle-response', timeout=10)
        gather.say(
            "Press 1 if interested, 2 for callback later, or 3 to opt out",
            voice='Polly.Joanna'
        )
        response.append(gather)
        
        # If no input, say goodbye
        response.say("We didn't receive any input. Goodbye!", voice='Polly.Joanna')
        
        return str(response)
    
    def make_real_twilio_call(self, lead, script):
        """Make REAL phone call using Twilio"""
        try:
            phone_number = lead.get('Phone Number', '')
            
            # Convert to string and clean
            phone_number = str(phone_number).strip()
            
            # Validate phone number
            if not phone_number or phone_number == 'N/A' or phone_number == 'nan' or phone_number == '':
                return {
                    'status': 'Failed - Invalid phone number',
                    'response': 'No valid phone number provided',
                    'call_sid': None,
                    'timestamp': datetime.now().isoformat()
                }
            
            # Clean phone number - remove all non-digits
            clean_number = ''.join(filter(str.isdigit, phone_number))
            
            # Format phone number (add +91 for India if needed)
            if len(clean_number) == 10:
                phone_number = f'+91{clean_number}'
            elif len(clean_number) == 12 and clean_number.startswith('91'):
                phone_number = f'+{clean_number}'
            elif not phone_number.startswith('+'):
                phone_number = f'+91{clean_number}'
            else:
                phone_number = f'+{clean_number}'
            
            print(f"   📞 Calling {phone_number}...")
            
            # Create TwiML
            twiml = self.create_twiml_response(script)
            
            # Make the call
            call = self.twilio_client.calls.create(
                to=phone_number,
                from_=self.twilio_phone_number,
                twiml=twiml,
                record=True,  # Record the call
                recording_status_callback_event=['completed'],
                status_callback_event=['initiated', 'ringing', 'answered', 'completed']
            )
            
            # Wait a bit to get initial status
            time.sleep(3)
            
            # Fetch updated call status
            call_status = self.twilio_client.calls(call.sid).fetch()
            
            status_map = {
                'queued': 'Pending - Call queued',
                'ringing': 'In Progress - Ringing',
                'in-progress': 'Success - Call in progress',
                'completed': 'Success - Call completed',
                'busy': 'Failed - Line busy',
                'no-answer': 'Failed - No answer',
                'failed': 'Failed - Call failed',
                'canceled': 'Failed - Call canceled'
            }
            
            result = {
                'status': status_map.get(call_status.status, f'Unknown - {call_status.status}'),
                'response': f'Call {call_status.status}. Duration: {call_status.duration or 0}s',
                'call_sid': call.sid,
                'call_duration': call_status.duration,
                'call_price': call_status.price,
                'timestamp': datetime.now().isoformat()
            }
            
            print(f"   ✅ Call initiated: SID={call.sid}, Status={call_status.status}")
            
            return result
            
        except Exception as e:
            print(f"   ❌ Call failed: {e}")
            return {
                'status': 'Failed - Technical error',
                'response': str(e),
                'call_sid': None,
                'timestamp': datetime.now().isoformat()
            }
    
    def simulate_voice_call(self, lead, script):
        """Simulate voice call (backup if Twilio not available)"""
        lead_name = str(lead.get('Lead Name', 'Unknown')).replace(' ', '_').replace('nan', 'Unknown')
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        audio_file = self.audio_dir / f"call_{lead_name}_{timestamp}.mp3"
        
        try:
            print(f"   🎵 Generating audio for {lead.get('Lead Name', 'Unknown')}...")
            
            # Generate speech using gTTS
            tts = gTTS(text=script, lang='en', slow=False)
            tts.save(str(audio_file))
            
            print(f"   💾 Audio saved: {audio_file}")
            
            # Simulate outcomes
            outcomes = [
                {
                    'status': 'Success - Lead answered and interested',
                    'response': 'Lead expressed interest and requested more information'
                },
                {
                    'status': 'Success - Left voicemail',
                    'response': 'Voicemail delivered successfully'
                },
                {
                    'status': 'Failed - No answer',
                    'response': 'Phone rang but no answer'
                },
                {
                    'status': 'Success - Requested callback',
                    'response': 'Lead requested callback at specific time'
                }
            ]
            
            import random
            result = random.choice(outcomes)
            result['audio_file'] = str(audio_file)
            result['call_sid'] = f'SIMULATED_{timestamp}'
            result['timestamp'] = datetime.now().isoformat()
            
            time.sleep(1)
            
            return result
            
        except Exception as e:
            return {
                'status': 'Failed - Technical error',
                'response': str(e),
                'audio_file': None,
                'call_sid': None,
                'timestamp': datetime.now().isoformat()
            }
    
    def process_leads(self):
        """Main processing loop"""
        print("\n" + "="*70)
        print("🚀 STARTING AGENTIC GTM VOICE CAMPAIGN")
        if self.use_real_calls:
            print("📞 Mode: REAL CALLS via Twilio")
        else:
            print("🎭 Mode: SIMULATION (Audio generation only)")
        print("="*70 + "\n")
        
        for index, lead in self.leads.iterrows():
            lead_dict = lead.to_dict()
            lead_name = str(lead_dict.get('Lead Name', 'Unknown'))
            if lead_name == 'nan' or not lead_name.strip():
                lead_name = 'Unknown'
            
            company = str(lead_dict.get('Company', 'N/A'))
            if company == 'nan':
                company = 'N/A'
            
            phone = str(lead_dict.get('Phone Number', 'N/A'))
            if phone == 'nan':
                phone = 'N/A'
            
            last_contact = lead_dict.get('Last Contact Date', '')
            
            print(f"\n{'='*70}")
            print(f"📊 Lead #{index + 1}: {lead_name}")
            print(f"   🏢 Company: {company}")
            print(f"   📱 Phone: {phone}")
            
            # Calculate days since last contact
            days_since = self.calculate_days_since_contact(last_contact)
            print(f"   📅 Last Contact: {last_contact if last_contact else 'Never'} ({days_since} days ago)")
            
            # Decision logic: Follow up if >= 3 days
            if days_since >= 3:
                print(f"   ✅ Decision: CALL (>= 3 days since contact)")
                
                # Generate script
                script = self.generate_voice_script(lead_dict)
                print(f"   📝 Script: {script[:80]}...")
                
                # Execute voice call
                if self.use_real_calls:
                    call_result = self.make_real_twilio_call(lead_dict, script)
                else:
                    call_result = self.simulate_voice_call(lead_dict, script)
                
                # Log the result
                log_entry = {
                    'Lead Name': lead_name,
                    'Company': company,
                    'Phone Number': phone,
                    'Last Contact Date': str(last_contact) if last_contact else 'Never',
                    'Days Since Contact': days_since,
                    'Channel': 'Voice',
                    'Action': 'Voice Call Attempted',
                    'Status': call_result['status'],
                    'Response': call_result['response'],
                    'Call SID': call_result.get('call_sid', 'N/A'),
                    'Audio File': call_result.get('audio_file', 'N/A'),
                    'Timestamp': call_result['timestamp'],
                    'Script': script
                }
                
                print(f"   📞 Result: {call_result['status']}")
                print(f"   💬 Response: {call_result['response']}")
                
            else:
                print(f"   ⏭️  Decision: SKIP (recently contacted - {days_since} days ago)")
                
                # Log skipped lead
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
                    'Call SID': 'N/A',
                    'Audio File': 'N/A',
                    'Timestamp': datetime.now().isoformat(),
                    'Script': 'N/A'
                }
            
            self.logs.append(log_entry)
            
            # Delay between leads (be nice to the API)
            time.sleep(1)
        
        print("\n" + "="*70)
        print("✅ CAMPAIGN COMPLETED")
        print("="*70 + "\n")
        
        self.generate_report()
    
    def generate_report(self):
        """Generate comprehensive campaign report"""
        if not self.logs:
            print("⚠️  No logs to report")
            return
        
        # Create DataFrame
        df_logs = pd.DataFrame(self.logs)
        
        # Save CSV
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        csv_file = self.logs_dir / f"campaign_logs_{timestamp}.csv"
        df_logs.to_csv(csv_file, index=False)
        print(f"💾 CSV logs saved: {csv_file}")
        
        # Save JSON
        json_file = self.logs_dir / f"campaign_logs_{timestamp}.json"
        with open(json_file, 'w') as f:
            json.dump(self.logs, f, indent=2)
        print(f"💾 JSON logs saved: {json_file}")
        
        # Generate summary
        print("\n" + "="*70)
        print("📈 CAMPAIGN SUMMARY")
        print("="*70)
        print(f"Total Leads Processed: {len(self.logs)}")
        print(f"Voice Calls Made: {len([l for l in self.logs if l['Action'] == 'Voice Call Attempted'])}")
        print(f"Skipped (Recently Contacted): {len([l for l in self.logs if l['Action'] == 'Skipped'])}")
        
        # Status breakdown
        print("\n📊 Status Breakdown:")
        status_counts = df_logs['Status'].value_counts()
        for status, count in status_counts.items():
            print(f"   - {status}: {count}")
        
        # Twilio-specific stats
        if self.use_real_calls:
            real_calls = [l for l in self.logs if l.get('Call SID') and l['Call SID'] != 'N/A' and not l['Call SID'].startswith('SIMULATED')]
            if real_calls:
                print(f"\n📞 Real Calls Made: {len(real_calls)}")
                print(f"   Check Twilio Console: https://console.twilio.com/")
        
        print("\n✅ Report generation complete!")
        print(f"📁 All outputs saved in: {self.output_dir}/")


def create_sample_csv():
    """Create sample CRM data"""
    sample_data = {
        'Lead Name': ['Rohit Sharma', 'Neha Mehta', 'Arjun Patel', 'Priya Singh', 'Amit Kumar'],
        'Company': ['TechCorp Inc', 'Digital Solutions', 'Innovation Labs', 'Smart Systems', 'Future Tech'],
        'Phone Number': ['+919876543210', '+919876543211', '+919876543212', '+919876543213', '+919876543214'],
        'Last Contact Date': [
            (datetime.now() - pd.Timedelta(days=21)).strftime('%Y-%m-%d'),
            (datetime.now() - pd.Timedelta(days=3)).strftime('%Y-%m-%d'),
            (datetime.now() - pd.Timedelta(days=15)).strftime('%Y-%m-%d'),
            (datetime.now() - pd.Timedelta(days=2)).strftime('%Y-%m-%d'),
            (datetime.now() - pd.Timedelta(days=26)).strftime('%Y-%m-%d')
        ],
        'Last Message': [
            'Discussed product demo',
            'Sent pricing information',
            'Follow up on proposal',
            'Answered technical questions',
            'Shared case studies'
        ]
    }
    
    df = pd.DataFrame(sample_data)
    df.to_csv('sample_crm_data.csv', index=False)
    print("✅ Sample CSV created: sample_crm_data.csv")
    return 'sample_crm_data.csv'


if __name__ == "__main__":
    print("""
    ╔══════════════════════════════════════════════════════════════════╗
    ║    AGENTIC GTM VOICE CALL SYSTEM WITH REAL TWILIO CALLS         ║
    ║    Get FREE $15 Credit: https://www.twilio.com/try-twilio       ║
    ╚══════════════════════════════════════════════════════════════════╝
    """)
    
    # Check for .env file
    if not os.path.exists('.env'):
        print("\n⚠️  No .env file found!")
        print("   Creating template .env file...")
        with open('.env', 'w') as f:
            f.write("# Twilio Credentials (Get FREE $15 at twilio.com/try-twilio)\n")
            f.write("TWILIO_ACCOUNT_SID=your_account_sid_here\n")
            f.write("TWILIO_AUTH_TOKEN=your_auth_token_here\n")
            f.write("TWILIO_PHONE_NUMBER=+1234567890\n")
        print("   ✅ Template .env created. Please add your Twilio credentials.\n")
    
    # Get CSV file
    csv_file = input("Enter CSV file path (or press Enter for sample data): ").strip()
    
    if not csv_file:
        print("\n📝 Creating sample CSV data...")
        csv_file = create_sample_csv()
    
    if not os.path.exists(csv_file):
        print(f"❌ File not found: {csv_file}")
        print("Creating sample data instead...")
        csv_file = create_sample_csv()
    
    # Ask about real calls
    use_real = input("\nMake REAL calls via Twilio? (y/n, default=n): ").strip().lower()
    use_real_calls = use_real == 'y'
    
    if use_real_calls:
        print("\n⚠️  IMPORTANT: Real calls will be made to the phone numbers in your CSV!")
        print("   Make sure you have valid phone numbers and Twilio credits.")
        confirm = input("   Continue? (yes/no): ").strip().lower()
        if confirm != 'yes':
            use_real_calls = False
            print("   Switching to simulation mode...")
    
    # Run the system
    try:
        system = AgenticGTMVoiceSystem(csv_file, use_real_calls=use_real_calls)
        system.process_leads()
        
        print("\n🎉 Campaign execution complete!")
        print(f"\n📁 Check outputs folder:")
        print(f"   - Audio files: outputs/audio_files/")
        print(f"   - Logs: outputs/logs/")
        
        if use_real_calls:
            print(f"\n📞 Check Twilio Console for call details:")
            print(f"   https://console.twilio.com/us1/monitor/logs/calls")
        
    except Exception as e:
        print(f"\n❌ Error: {e}")
        import traceback
        traceback.print_exc()