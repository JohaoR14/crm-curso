"""One-time script: generate a fresh RSA key pair for a channel,
update all its WA Flows in the DB, and upload the public key to Meta."""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import select, create_engine
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Channel, WhatsAppFlow
from app.secrets import encrypt_credentials, decrypt_credentials
from app.services.wa_flows.meta_client import generate_rsa_keypair, FlowsAPIClient

settings = get_settings()
engine = create_engine(settings.database_url)


def sync_keys(channel_id: str):
    with Session(engine) as db:
        channel = db.get(Channel, channel_id)
        if not channel:
            print(f"Channel {channel_id} not found")
            return

        creds = decrypt_credentials(channel.credentials_encrypted)
        phone_number_id = creds.get("phone_number_id", "")
        token = creds.get("access_token", "")
        waba_id = creds.get("waba_id", "")

        if not phone_number_id or not token:
            print("Channel missing phone_number_id or access_token")
            return

        print(f"Channel: {channel_id}")
        print(f"Phone number ID: {phone_number_id}")

        private_pem, public_pem = generate_rsa_keypair()
        encrypted_key = encrypt_credentials({"private_key": private_pem})

        flows = db.scalars(
            select(WhatsAppFlow).where(WhatsAppFlow.channel_id == channel_id)
        ).all()

        for flow in flows:
            flow.rsa_private_key_encrypted = encrypted_key
            flow.rsa_public_key = public_pem
            print(f"  Updated flow: {flow.name} ({flow.id})")

        db.commit()
        print(f"Updated {len(flows)} flows in DB")

        client = FlowsAPIClient(access_token=token, waba_id=waba_id)
        result = client.upload_public_key(phone_number_id, public_pem)
        print(f"Uploaded public key to Meta: {result}")
        print("Done!")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python scripts/sync_rsa_keys.py <channel_id>")
        print("\nAvailable channels:")
        with Session(engine) as db:
            channels = db.scalars(select(Channel)).all()
            for ch in channels:
                flows_count = len(db.scalars(
                    select(WhatsAppFlow).where(WhatsAppFlow.channel_id == ch.id)
                ).all())
                print(f"  {ch.id} - {ch.name} ({flows_count} flows)")
        sys.exit(1)
    sync_keys(sys.argv[1])
