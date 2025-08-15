import random

async def get_balance(olb_id: str):
    # Mock balance
    balance = f"{random.randint(100, 5000)}.{random.randint(0,99):02d}"
    return balance
