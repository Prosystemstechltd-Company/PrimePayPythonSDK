# primepay

A Python client for the PrimePay payments API. Use it to take mobile money payments, create payment links and checkout sessions, send payouts and transfers, and issue refunds.

- Python 3.10 or newer
- One dependency: [httpx](https://www.python-httpx.org/)
- Fully typed (ships `py.typed`)

## Installation

```bash
pip install primepay
```

Or with uv:

```bash
uv add primepay
```

To install the latest code straight from GitHub:

```bash
pip install "git+https://github.com/Prosystemstechltd-Company/PrimePayPythonSDK.git"
```

## Quick start

```python
from primepay import Client

client = Client(
    base_url="https://api.primepay.example",  # your PrimePay API base URL, without /v1
    secret_key="sk_...",                       # keep this out of source control
)

for operator in client.list_operators("MW"):
    print(operator["name"], operator["shortCode"])
```

Load the key from an environment variable or a secrets store rather than writing it in code.

## Taking a mobile money payment

```python
payment = client.create_payment(
    amount=5000,
    currency="MWK",
    customer_phone="+265991234567",
    provider="airtel",
    merchant_order_id="ORDER-1001",
    idempotency_key="order-1001-payment",
    description="Order 1001",
    callback_url="https://example.com/webhooks/primepay",
)
print(payment)

# Later, look up the payment by your own order ID to check its status.
status = client.get_payment_by_order_id("ORDER-1001")
```

## Idempotency keys

Every method that moves money (payments, payouts, transfers, refunds and checkout sessions) requires an `idempotency_key`. If a request times out and you send it again with the same key, PrimePay carries it out only once. Base the key on something stable in your own system, such as an order ID, not a random value made at the time of the call.

For the other `POST` methods the key is optional, and a random one is generated when you leave it out.

## Errors

The client raises two kinds of errors:

- `ValueError` when an argument is missing or invalid, such as an empty reference or a country code that is not two letters. Nothing is sent to PrimePay.
- `PrimePayError` when PrimePay rejects the request or sends back a response that is not JSON.

```python
from primepay import Client, PrimePayError

try:
    client.get_payment("TXN-123")
except PrimePayError as error:
    print(error.message)      # "No payment with that reference on this account."
    print(error.code)         # "payment_not_found"
    print(error.status_code)  # 404
    print(error.request_id)   # quote this to PrimePay support, when present
```

Network failures such as timeouts raise httpx's own exceptions (`httpx.TimeoutException`, `httpx.ConnectError`, which are subclasses of `httpx.HTTPError`).

## API version

Requests go to version `v1` of the API by default. To use another version:

```python
client = Client(base_url=..., secret_key=..., api_version="v2")
```

## Methods

| Area | Methods |
|---|---|
| Operators | `list_operators(country)` |
| Payments | `create_payment`, `create_sub_merchant_payment`, `get_payment`, `get_payment_by_order_id` |
| Refunds | `refund_payment`, `list_refunds`, `get_refund` |
| Payment links | `create_payment_link`, `create_sub_merchant_payment_link`, `get_payment_link`, `deactivate_payment_link`, `reactivate_payment_link` |
| Checkout | `create_checkout_session`, `get_checkout`, `cancel_checkout_session` |
| Payouts | `pay_mobile_money`, `pay_bank_account`, `get_payout`, `get_mobile_money`, `get_bank`, `get_banks` |
| Transfers | `transfer_to_wallet`, `transfer_to_merchant_account`, `get_transfer`, `get_wallet`, `get_account` |

Leaving out `amount` in `refund_payment` refunds whatever is left on the payment.

`create_checkout_session` and `create_sub_merchant_payment_link` take `LineItem` objects, and `create_checkout_session` also takes a `Customer`:

```python
from primepay import Customer, LineItem

session = client.create_checkout_session(
    amount=7000,
    currency="MWK",
    reference="ORDER-1002",
    description="Order 1002",
    return_url="https://example.com/thanks",
    cancel_url="https://example.com/cart",
    idempotency_key="order-1002-checkout",
    customer=Customer(first_name="Ann", email="ann@example.com"),
    line_items=[LineItem(name="T-shirt", unit_amount=3500, quantity=2)],
)
```

## Development

```bash
git clone https://github.com/Prosystemstechltd-Company/PrimePayPythonSDK.git
cd PrimePayPythonSDK
uv sync
uv run pytest
```

The tests replace httpx with a fake, so they never call PrimePay. To try the client against the real API, put `PRIMEPAY_BASE_URL` and `PRIMEPAY_SECRET_KEY` in a `.env` file and run `uv run python examples/quickstart.py`.

## License

MIT. See [LICENSE](LICENSE).
