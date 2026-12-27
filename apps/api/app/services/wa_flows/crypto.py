"""WhatsApp Flows encryption: RSA-OAEP + AES-128-GCM.

Meta encrypts the request body with our public key. We decrypt with our
private key, process it, then encrypt the response with AES-GCM using
a shared key derived from the request.

See: https://developers.facebook.com/docs/whatsapp/flows/guides/implementingyourflowendpoint
"""
import base64
import json
import logging
from cryptography.hazmat.primitives.asymmetric import padding as asym_padding
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

logger = logging.getLogger(__name__)


def decrypt_request(encrypted_aes_key_b64: str, encrypted_flow_data_b64: str, initial_vector_b64: str, private_key_pem: str) -> tuple[dict, bytes, bytes]:
    """Decrypt a WhatsApp Flow request.

    Meta sends three separate base64 fields: encrypted_aes_key,
    encrypted_flow_data, and initial_vector.

    Returns:
        (decrypted_data_dict, aes_key_bytes, iv_bytes) — the AES key and IV
        are needed to encrypt the response.
    """
    encrypted_aes_key = base64.b64decode(encrypted_aes_key_b64)
    encrypted_flow_data = base64.b64decode(encrypted_flow_data_b64)
    iv = base64.b64decode(initial_vector_b64)

    private_key = serialization.load_pem_private_key(private_key_pem.encode(), password=None)

    aes_key = private_key.decrypt(
        encrypted_aes_key,
        asym_padding.OAEP(
            mgf=asym_padding.MGF1(algorithm=hashes.SHA256()),
            algorithm=hashes.SHA256(),
            label=None,
        ),
    )

    aesgcm = AESGCM(aes_key)
    plaintext = aesgcm.decrypt(iv, encrypted_flow_data, None)

    return json.loads(plaintext.decode()), aes_key, iv


def encrypt_response(response_data: dict, aes_key: bytes, iv: bytes) -> str:
    """Encrypt the response to send back to WhatsApp.

    Uses the same AES key but flips the IV bytes for the response.

    Returns:
        Base64-encoded encrypted response.
    """
    flipped_iv = bytes(b ^ 0xFF for b in iv)

    plaintext = json.dumps(response_data, separators=(",", ":")).encode()
    aesgcm = AESGCM(aes_key)
    ciphertext = aesgcm.encrypt(flipped_iv, plaintext, None)

    return base64.b64encode(ciphertext).decode()
