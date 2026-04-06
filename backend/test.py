from tally_integration import TallyClient, TallyConnectionError

# Initialize client (default: http://localhost:9000)
# client = TallyClient()

# For remote Tally server:
client = TallyClient(tally_url="http://172.21.208.1", tally_port=9000)

try:
    # Test connection
    if client.test_connection():
        print("✓ Connected to Tally!")
        
        # Get company information
        company_info = client.get_current_company() 
        ledger_info = client.get_ledgers_list(company_name="Test Company")
        print("Company info retrieved", company_info)
        print("Ledger info retrieved", ledger_info)
        
    else:
        print("✗ Cannot connect to Tally. Please ensure Tally is running.")
        
except TallyConnectionError as e:
    print(f"Connection error: {e}")