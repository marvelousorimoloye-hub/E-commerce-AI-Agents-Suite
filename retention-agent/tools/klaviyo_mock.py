# tools.klaviyo_mock.py
def send_email(email_data):
    print(f"✅ [Mock] Email sent to {email_data['email']}")
    return {"status": "sent", "campaign_id": "demo_001"}