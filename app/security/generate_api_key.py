"""Generate a high-entropy PayCore API key and its safe configuration hash.

Run: python -m app.security.generate_api_key merchant-demo
The plaintext key is shown once. Store it securely and never commit it.
"""
import argparse
import hashlib
import json
import secrets


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate a PayCore merchant API key")
    parser.add_argument("merchant_id", help="Merchant identifier the key belongs to")
    args = parser.parse_args()

    merchant_id = args.merchant_id.strip()
    if not merchant_id or len(merchant_id) > 100:
        parser.error("merchant_id must contain 1 to 100 characters")

    api_key = "pc_live_" + secrets.token_urlsafe(32)
    key_hash = hashlib.sha256(api_key.encode("utf-8")).hexdigest()

    print("API key (copy it now; it cannot be recovered later):")
    print(api_key)
    print("\nAdd this object to the PAYCORE_API_KEYS JSON array:")
    print(json.dumps({"merchant_id": merchant_id, "key_hash": key_hash}, indent=2))
    print("\nKeep the plaintext key out of Git, logs, screenshots and browser JavaScript.")


if __name__ == "__main__":
    main()
