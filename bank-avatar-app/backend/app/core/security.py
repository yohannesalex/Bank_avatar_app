from cryptography.fernet import Fernet
from typing import List
import base64, os

key = os.getenv("ENCRYPTION_KEY")
if not key:
    # Dev fallback only; set ENCRYPTION_KEY in production!
    key = Fernet.generate_key().decode()
fernet = Fernet(key.encode())

def encrypt_vector(vector: List[float]) -> str:
    data = ",".join(map(str, vector)).encode()
    token = fernet.encrypt(data)
    # store as base64 string to be Mongo-friendly
    return base64.urlsafe_b64encode(token).decode()

def decrypt_vector(token_b64: str) -> List[float]:
    token = base64.urlsafe_b64decode(token_b64.encode())
    decrypted = fernet.decrypt(token).decode()
    return list(map(float, decrypted.split(",")))
