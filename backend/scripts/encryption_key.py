"""Print a new ENCRYPTION_KEY for backend/.env: `make encryption-key`. Keep it safe and
stable: changing it makes stored integration credentials unreadable (reconnect to fix)."""

from app.modules.integrations.crypto import new_key

if __name__ == "__main__":
    print(f"ENCRYPTION_KEY={new_key()}")
