"""Quick start: list mobile money operators and look up a payment.

Set PRIMEPAY_BASE_URL and PRIMEPAY_SECRET_KEY in the environment (or in a .env
file), then run:

    uv run python examples/quickstart.py
"""

import os

from dotenv import load_dotenv

from primepay import Client, PrimePayError

load_dotenv()

client = Client(
    base_url=os.environ["PRIMEPAY_BASE_URL"],
    secret_key=os.environ["PRIMEPAY_SECRET_KEY"],
)

try:
    for operator in client.list_operators("MW"):
        print(f"{operator['name']} ({operator['shortCode']})")

    payment = client.get_payment("TXN-REPLACE-ME")
    print(payment)
except ValueError as error:
    print(f"Invalid input: {error}")
except PrimePayError as error:
    print(f"PrimePay error: {error}")
