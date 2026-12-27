from app.channel_adapters import MetaAdapter
from app.secrets import decrypt_credentials, encrypt_credentials


def test_credentials_are_encrypted_and_round_trip():
    value = encrypt_credentials({"access_token": "secret-token", "page_id": "123"})
    assert "secret-token" not in value
    assert decrypt_credentials(value)["page_id"] == "123"


def test_response_window():
    adapter = MetaAdapter("whatsapp", "", "")
    assert adapter.within_response_window(None) is False
