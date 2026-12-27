"""Client for the WhatsApp Flows API (Meta Graph API).

Handles: create flow, upload JSON, publish, deprecate, list, delete.
Also: RSA key pair generation for dynamic flows.
"""
import json
import logging
from typing import Any

import httpx
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives import serialization

from ...config import get_settings
from ...secrets import encrypt_credentials, decrypt_credentials

logger = logging.getLogger(__name__)

def _client() -> httpx.Client:
    return httpx.Client(timeout=30)


def generate_rsa_keypair() -> tuple[str, str]:
    """Generate an RSA-2048 keypair. Returns (private_pem, public_pem)."""
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode()
    public_pem = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode()
    return private_pem, public_pem


class FlowsAPIClient:
    def __init__(self, access_token: str, waba_id: str):
        self.access_token = access_token
        self.waba_id = waba_id
        settings = get_settings()
        self.base_url = f"{settings.meta_graph_url}/{settings.meta_graph_version}"
        self.headers = {"Authorization": f"Bearer {access_token}"}

    def create_flow(self, name: str, *, categories: list[str] | None = None) -> dict[str, Any]:
        url = f"{self.base_url}/{self.waba_id}/flows"
        payload: dict[str, Any] = {"name": name}
        payload["categories"] = json.dumps(categories or ["OTHER"])
        with _client() as c:
            resp = c.post(url, data=payload, headers=self.headers)
        if resp.status_code >= 400:
            logger.error("create_flow failed: %s %s", resp.status_code, resp.text)
        resp.raise_for_status()
        return resp.json()

    def upload_flow_json(self, flow_id: str, flow_json: dict[str, Any]) -> dict[str, Any]:
        url = f"{self.base_url}/{flow_id}/assets"
        files = {"file": ("flow.json", json.dumps(flow_json).encode(), "application/json")}
        data = {"name": "flow.json", "asset_type": "FLOW_JSON"}
        with _client() as c:
            resp = c.post(url, data=data, files=files, headers=self.headers)
        resp.raise_for_status()
        return resp.json()

    def publish_flow(self, flow_id: str) -> dict[str, Any]:
        url = f"{self.base_url}/{flow_id}/publish"
        with _client() as c:
            resp = c.post(url, headers=self.headers)
        if resp.status_code >= 400:
            logger.error("publish_flow failed: %s %s", resp.status_code, resp.text)
        resp.raise_for_status()
        return resp.json()

    def deprecate_flow(self, flow_id: str) -> dict[str, Any]:
        url = f"{self.base_url}/{flow_id}"
        with _client() as c:
            resp = c.post(url, data={"status": "DEPRECATED"}, headers=self.headers)
        resp.raise_for_status()
        return resp.json()

    def delete_flow(self, flow_id: str) -> dict[str, Any]:
        url = f"{self.base_url}/{flow_id}"
        with _client() as c:
            resp = c.delete(url, headers=self.headers)
        resp.raise_for_status()
        return resp.json()

    def get_flow(self, flow_id: str) -> dict[str, Any]:
        url = f"{self.base_url}/{flow_id}"
        with _client() as c:
            resp = c.get(url, params={"fields": "id,name,status,categories,validation_errors,json_version,data_api_version,data_channel_uri,preview"}, headers=self.headers)
        resp.raise_for_status()
        return resp.json()

    def list_flows(self) -> list[dict[str, Any]]:
        url = f"{self.base_url}/{self.waba_id}/flows"
        results: list[dict[str, Any]] = []
        with _client() as c:
            while url:
                resp = c.get(url, headers=self.headers)
                resp.raise_for_status()
                data = resp.json()
                results.extend(data.get("data", []))
                url = data.get("paging", {}).get("next")
        return results

    def set_flow_endpoint(self, flow_id: str, endpoint_uri: str) -> dict[str, Any]:
        url = f"{self.base_url}/{flow_id}"
        with _client() as c:
            resp = c.post(url, data={"endpoint_uri": endpoint_uri, "data_api_version": "3.0"}, headers=self.headers)
        resp.raise_for_status()
        return resp.json()

    def upload_public_key(self, phone_number_id: str, public_key_pem: str) -> dict[str, Any]:
        url = f"{self.base_url}/{phone_number_id}/whatsapp_business_encryption"
        with _client() as c:
            resp = c.post(url, data={"business_public_key": public_key_pem}, headers=self.headers)
        if resp.status_code >= 400:
            logger.error("upload_public_key failed: %s %s", resp.status_code, resp.text)
        resp.raise_for_status()
        return resp.json()


def get_flows_client(channel) -> FlowsAPIClient:
    """Build a FlowsAPIClient from a Channel model instance."""
    creds = decrypt_credentials(channel.credentials_encrypted)
    return FlowsAPIClient(
        access_token=creds.get("access_token", ""),
        waba_id=creds.get("waba_id", ""),
    )
