from dataclasses import dataclass
from typing import Literal
from urllib.parse import quote
import uuid

import httpx


@dataclass
class LineItem:
    """One line in a checkout session or sub-merchant payment link.

    Attributes:
        name: What the customer is buying.
        unit_amount: Price of one unit.
        quantity: How many units.
        description: Optional extra detail shown to the customer.
    """

    name: str
    unit_amount: float
    quantity: int
    description: str | None = None


@dataclass
class Customer:
    """Details of the customer paying for a checkout session.

    Every field is optional. Fields left as None are not sent to PrimePay.
    """

    first_name: str | None = None
    last_name: str | None = None
    email: str | None = None
    phone: str | None = None


class PrimePayError(Exception):
    """Raised when PrimePay returns an error, or a response that cannot be read.

    Attributes:
        message: PrimePay's explanation of the error, or a generic one.
        status_code: The HTTP status code, if there was a response.
        code: PrimePay's error code, such as "payment_not_found", if given.
        request_id: The X-Request-Id header, if PrimePay sent one. Quote it to
            PrimePay support.
        body: The parsed JSON response, or the raw text if it was not JSON.
    """

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        code: str | None = None,
        request_id: str | None = None,
        body: object = None,
    ):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code
        self.request_id = request_id
        self.body = body

    def __str__(self) -> str:
        details = [f"HTTP {self.status_code}"] if self.status_code is not None else []
        if self.code:
            details.append(f"code {self.code}")
        if self.request_id:
            details.append(f"request {self.request_id}")
        return f"{self.message} ({', '.join(details)})" if details else self.message


def _require(**values: object) -> None:
    for name, value in values.items():
        if value is None or (isinstance(value, str) and not value.strip()):
            raise ValueError(f"{name} is required.")


def _without_none(values: dict) -> dict:
    return {key: value for key, value in values.items() if value is not None}


def _read_json(response: httpx.Response):
    try:
        return response.json()
    except ValueError:
        return None


def _error_from(response: httpx.Response) -> PrimePayError:
    body = _read_json(response)
    message = code = None

    if isinstance(body, dict):
        error = body.get("error")
        if isinstance(error, dict):
            message = error.get("message")
            code = error.get("code")
        elif isinstance(error, str):
            message = error
        message = body.get("message") or message
        code = body.get("code") or code

    return PrimePayError(
        str(message) if message else f"PrimePay request failed with HTTP {response.status_code}.",
        status_code=response.status_code,
        code=str(code) if code is not None else None,
        request_id=response.headers.get("x-request-id"),
        body=body if body is not None else response.text,
    )


class Client:
    """Client for the PrimePay payments API.

    Every method sends one request (``refund_payment`` may send two) and returns
    the ``data`` part of PrimePay's JSON response.

    Methods raise ``ValueError`` for missing or invalid arguments before sending
    anything, and ``PrimePayError`` when PrimePay rejects a request. Network
    problems such as timeouts raise httpx's own exceptions (``httpx.HTTPError``).

    Example:
        >>> client = Client(base_url="https://api.primepay.example", secret_key="sk_...")
        >>> client.list_operators("MW")
    """

    def __init__(self, base_url: str, secret_key: str, api_version: str = "v1"):
        """Create a client.

        Args:
            base_url: The PrimePay API base URL, without the version (no "/v1").
            secret_key: Your PrimePay secret key. Keep it out of source control.
            api_version: The API version to call. Defaults to "v1".
        """
        self.base_url = base_url.rstrip("/")
        self.api_version = api_version.strip("/")
        self._secret_key = secret_key

    def _url(self, path: str, versioned: bool = True) -> str:
        if versioned:
            return f"{self.base_url}/{self.api_version}/{path}"
        return f"{self.base_url}/{path}"

    def _handle(self, response: httpx.Response):
        if response.status_code >= 400:
            raise _error_from(response)

        body = _read_json(response)
        if body is None:
            raise PrimePayError(
                "PrimePay returned a response that is not JSON.",
                status_code=response.status_code,
                request_id=response.headers.get("x-request-id"),
                body=response.text,
            )

        if isinstance(body, dict) and "data" in body:
            return body["data"]

        return body

    def _get(self, path: str, params: dict | None = None, versioned: bool = True):
        url = self._url(path, versioned)
        headers = {"Authorization": f"Bearer {self._secret_key}"}

        response = httpx.get(url, params=params, headers=headers, timeout=30)
        return self._handle(response)

    def _post(self, path: str, body: dict | None = None, idempotency_key: str | None = None):
        url = self._url(path)
        headers = {
            "Authorization": f"Bearer {self._secret_key}",
            "Secret-key": self._secret_key,
            "Idempotency-Key": idempotency_key or str(uuid.uuid4()),
        }

        response = httpx.post(url, json=body, headers=headers, timeout=30)
        return self._handle(response)

    def list_operators(self, country: str) -> list[dict]:
        """List the mobile money operators available in a country.

        Args:
            country: Two-letter ISO country code, such as "MW". Case and spaces are ignored.

        Returns:
            A list of operators. Use an operator's ``shortCode`` as ``provider`` in
            other methods.

        Raises:
            ValueError: If ``country`` is missing or is not two letters. PrimePay returns
                an empty list for unknown countries, so this is checked before sending.
            PrimePayError: If PrimePay rejects the request.
        """
        _require(country=country)
        country = country.strip().upper()
        # PrimePay answers an unknown country with an empty list, not an error, so check it here.
        if len(country) != 2 or not country.isalpha():
            raise ValueError("country must be a two-letter ISO code, for example 'MW'.")
        return self._get("mobile-money/operators", params={"country": country}, versioned=False)

    def get_payment(self, reference: str) -> dict:
        """Look up a payment by its PrimePay reference.

        Args:
            reference: The payment reference, such as "TXN-...".

        Returns:
            The payment.

        Raises:
            ValueError: If a required argument is missing or blank.
            PrimePayError: If PrimePay rejects the request.
        """
        _require(reference=reference)
        return self._get(f"payments/{quote(reference, safe='')}")

    def get_payment_by_order_id(self, order_id: str) -> dict:
        """Look up a payment by your own order ID.

        Args:
            order_id: The ``merchant_order_id`` you gave when creating the payment.

        Returns:
            The payment.

        Raises:
            ValueError: If a required argument is missing or blank.
            PrimePayError: If PrimePay rejects the request.
        """
        _require(order_id=order_id)
        return self._get("payments/", params={"merchantOrderId": order_id})

    def list_refunds(self, reference: str) -> dict:
        """List the refunds on a payment and how much can still be refunded.

        Args:
            reference: The payment reference.

        Returns:
            A dict with ``refundable`` (the amount left to refund) and ``refunds``.

        Raises:
            ValueError: If a required argument is missing or blank.
            PrimePayError: If PrimePay rejects the request.
        """
        _require(reference=reference)
        return self._get(f"payments/{quote(reference, safe='')}/refunds")

    def get_refund(self, reference: str) -> dict:
        """Look up a refund.

        Args:
            reference: The refund reference.

        Returns:
            The refund.

        Raises:
            ValueError: If a required argument is missing or blank.
            PrimePayError: If PrimePay rejects the request.
        """
        _require(reference=reference)
        return self._get(f"refunds/{quote(reference, safe='')}")

    def get_account(self, account_code: str) -> dict:
        """Look up a PrimePay merchant account before transferring to it.

        Args:
            account_code: The merchant account code.

        Returns:
            The account holder's details.

        Raises:
            ValueError: If a required argument is missing or blank.
            PrimePayError: If PrimePay rejects the request.
        """
        _require(account_code=account_code)
        return self._get("transfers/merchant-account/recipient", params={"accountCode": account_code})

    def get_wallet(self, phone: str) -> dict:
        """Look up a PrimePay wallet by phone number before transferring to it.

        Args:
            phone: The wallet's phone number.

        Returns:
            The wallet holder's details.

        Raises:
            ValueError: If a required argument is missing or blank.
            PrimePayError: If PrimePay rejects the request.
        """
        _require(phone=phone)
        return self._get("transfers/wallet/recipient", params={"phone": phone})

    def get_transfer(self, reference: str) -> dict:
        """Look up a transfer.

        Args:
            reference: The transfer reference.

        Returns:
            The transfer.

        Raises:
            ValueError: If a required argument is missing or blank.
            PrimePayError: If PrimePay rejects the request.
        """
        _require(reference=reference)
        return self._get(f"transfers/{quote(reference, safe='')}")

    def get_mobile_money(self, provider: str, phone: str) -> dict:
        """Check a mobile money number before sending a payout to it.

        Args:
            provider: Operator short code, such as "airtel" or "tnm".
            phone: The recipient's phone number. Surrounding spaces are removed.

        Returns:
            The recipient's details.

        Raises:
            ValueError: If a required argument is missing or blank.
            PrimePayError: If PrimePay rejects the request.
        """
        _require(provider=provider, phone=phone)
        return self._get("payouts/mobile-money/recipient", params={"provider": provider, "phone": phone.strip()})

    def get_bank(self, bank_code: str) -> dict:
        """Look up a bank for payouts.

        Args:
            bank_code: The bank code.

        Returns:
            The bank.

        Raises:
            ValueError: If a required argument is missing or blank.
            PrimePayError: If PrimePay rejects the request.
        """
        _require(bank_code=bank_code)
        return self._get("payouts/bank/recipient", params={"bankCode": bank_code})

    def get_banks(self) -> list[dict]:
        """List the banks you can send payouts to.

        Returns:
            A list of banks.

        Raises:
            PrimePayError: If PrimePay rejects the request or returns an unexpected shape.
        """
        result = self._get("payouts/banks")
        if isinstance(result, dict):
            result = result.get("banks")
        if not isinstance(result, list):
            raise PrimePayError("PrimePay returned an unexpected response for the bank list.", body=result)
        return result

    def get_payout(self, reference: str) -> dict:
        """Look up a payout.

        Args:
            reference: The payout reference.

        Returns:
            The payout.

        Raises:
            ValueError: If a required argument is missing or blank.
            PrimePayError: If PrimePay rejects the request.
        """
        _require(reference=reference)
        return self._get(f"payouts/{quote(reference, safe='')}")

    def get_payment_link(self, reference: str) -> dict:
        """Look up a payment link.

        Args:
            reference: The payment link reference.

        Returns:
            The payment link.

        Raises:
            ValueError: If a required argument is missing or blank.
            PrimePayError: If PrimePay rejects the request.
        """
        _require(reference=reference)
        return self._get(f"payment-links/{quote(reference, safe='')}")

    def get_checkout(self, session_id: str) -> dict:
        """Look up a checkout session.

        Args:
            session_id: The checkout session ID.

        Returns:
            The checkout session.

        Raises:
            ValueError: If a required argument is missing or blank.
            PrimePayError: If PrimePay rejects the request.
        """
        _require(session_id=session_id)
        return self._get(f"checkout/sessions/{quote(session_id, safe='')}")

    def create_payment_link(
        self,
        name: str,
        amount: float,
        description: str | None = None,
        collect_email: bool = False,
        idempotency_key: str | None = None,
    ) -> dict:
        """Create a payment link you can share with customers.

        Args:
            name: What the link is for, shown to the customer.
            amount: Amount to charge.
            description: Optional extra detail shown to the customer.
            collect_email: Ask the customer for their email address.
            idempotency_key: Optional key for safe retries. A random key is used if
                left out.

        Returns:
            The new payment link.

        Raises:
            PrimePayError: If PrimePay rejects the request.
        """
        body = {"name": name, "amount": amount, "collectEmail": collect_email}

        if description is not None:
            body["description"] = description

        return self._post("payment-links", body, idempotency_key)

    def create_sub_merchant_payment_link(
        self,
        sub_merchant_code: str,
        name: str,
        amount: float,
        idempotency_key: str,
        description: str | None = None,
        items: list[LineItem] | None = None,
        usage: Literal["once", "many"] | None = None,
        expires_in: str | None = None,
        collect_email: bool = False,
    ) -> dict:
        """Create a payment link on behalf of a sub-merchant.

        Args:
            sub_merchant_code: The sub-merchant's code.
            name: What the link is for, shown to the customer.
            amount: Amount to charge.
            idempotency_key: A key that stays the same if you retry this request, such as
                your own order ID. PrimePay carries out the request only once per key.
            description: Optional extra detail shown to the customer.
            items: Optional line items (see ``LineItem``).
            usage: "once" for a link that can be paid once, "many" for reuse.
            expires_in: Optional lifetime of the link, in PrimePay's format.
            collect_email: Ask the customer for their email address.

        Returns:
            The new payment link.

        Raises:
            ValueError: If a required argument is missing or blank.
            PrimePayError: If PrimePay rejects the request.
        """
        if not sub_merchant_code:
            raise ValueError("sub_merchant_code is required.")
        if not idempotency_key:
            raise ValueError("idempotency_key is required.")

        body = {"name": name, "amount": amount, "collectEmail": collect_email}

        if description is not None:
            body["description"] = description
        if usage is not None:
            body["usage"] = usage
        if expires_in is not None:
            body["expiresIn"] = expires_in
        if items is not None:
            body["items"] = [
                _without_none({
                    "name": item.name,
                    "unitAmount": item.unit_amount,
                    "quantity": item.quantity,
                    "description": item.description,
                })
                for item in items
            ]

        path = f"sub-merchants/{quote(sub_merchant_code, safe='')}/payment-links"
        return self._post(path, body, idempotency_key)

    def deactivate_payment_link(self, link_id: str, idempotency_key: str | None = None) -> dict:
        """Stop a payment link from accepting payments.

        Args:
            link_id: The payment link ID.
            idempotency_key: Optional key for safe retries. A random key is used if
                left out.

        Returns:
            The updated payment link.

        Raises:
            ValueError: If a required argument is missing or blank.
            PrimePayError: If PrimePay rejects the request.
        """
        if not link_id:
            raise ValueError("link_id is required.")

        return self._post(f"payment-links/{quote(link_id, safe='')}/deactivate", None, idempotency_key)

    def reactivate_payment_link(self, link_id: str, idempotency_key: str | None = None) -> dict:
        """Let a deactivated payment link accept payments again.

        Args:
            link_id: The payment link ID.
            idempotency_key: Optional key for safe retries. A random key is used if
                left out.

        Returns:
            The updated payment link.

        Raises:
            ValueError: If a required argument is missing or blank.
            PrimePayError: If PrimePay rejects the request.
        """
        if not link_id:
            raise ValueError("link_id is required.")

        return self._post(f"payment-links/{quote(link_id, safe='')}/reactivate", None, idempotency_key)

    def create_checkout_session(
        self,
        amount: float,
        currency: str,
        reference: str,
        description: str,
        return_url: str,
        cancel_url: str,
        idempotency_key: str,
        customer: Customer | None = None,
        line_items: list[LineItem] | None = None,
        metadata: dict[str, str] | None = None,
        sub_merchant_account_code: str | None = None,
    ) -> dict:
        """Create a hosted checkout session for the customer to pay on.

        Args:
            amount: Total amount to charge.
            currency: Currency code, such as "MWK".
            reference: Your own reference for this checkout.
            description: Shown to the customer.
            return_url: Where the customer goes after paying.
            cancel_url: Where the customer goes if they cancel.
            idempotency_key: A key that stays the same if you retry this request, such as
                your own order ID. PrimePay carries out the request only once per key.
            customer: Optional customer details (see ``Customer``).
            line_items: Optional line items (see ``LineItem``).
            metadata: Optional string key/value pairs stored with the session.
            sub_merchant_account_code: Take the payment on behalf of this sub-merchant.

        Returns:
            The checkout session.

        Raises:
            ValueError: If a required argument is missing or blank.
            PrimePayError: If PrimePay rejects the request.
        """
        if not idempotency_key:
            raise ValueError("idempotency_key is required.")

        body = {
            "amount": amount,
            "currency": currency,
            "reference": reference,
            "description": description,
            "return_url": return_url,
            "cancel_url": cancel_url,
        }

        if customer is not None:
            body["customer"] = _without_none({
                "first_name": customer.first_name,
                "last_name": customer.last_name,
                "email": customer.email,
                "phone": customer.phone,
            })

        if line_items is not None:
            body["line_items"] = [
                _without_none({
                    "name": item.name,
                    "description": item.description,
                    "quantity": item.quantity,
                    "unit_amount": item.unit_amount,
                })
                for item in line_items
            ]

        if metadata is not None:
            body["metadata"] = metadata

        if sub_merchant_account_code is not None:
            body["sub_merchant_account_code"] = sub_merchant_account_code

        return self._post("checkout/sessions", body, idempotency_key)

    def cancel_checkout_session(self, session_id: str, idempotency_key: str | None = None) -> dict:
        """Expire a checkout session so it can no longer be paid.

        Args:
            session_id: The checkout session ID.
            idempotency_key: Optional key for safe retries. A random key is used if
                left out.

        Returns:
            The expired checkout session.

        Raises:
            ValueError: If a required argument is missing or blank.
            PrimePayError: If PrimePay rejects the request.
        """
        if not session_id:
            raise ValueError("session_id is required.")

        return self._post(f"checkout/sessions/{quote(session_id, safe='')}/expire", None, idempotency_key)

    def pay_bank_account(
        self,
        amount: float,
        currency: str,
        bank_code: str,
        account_number: str,
        account_name: str,
        reference: str,
        idempotency_key: str,
        recipient_name: str | None = None,
        description: str | None = None,
    ) -> dict:
        """Send a payout to a bank account.

        This moves money. Check the account with ``get_bank`` first.

        Args:
            amount: Amount to send.
            currency: Currency code, such as "MWK".
            bank_code: The recipient's bank code (see ``get_banks``).
            account_number: The recipient's account number.
            account_name: The name on the account.
            reference: Your own reference for this payout.
            idempotency_key: A key that stays the same if you retry this request, such as
                your own order ID. PrimePay carries out the request only once per key.
            recipient_name: Optional recipient name.
            description: Optional note for the payout.

        Returns:
            The payout.

        Raises:
            ValueError: If a required argument is missing or blank.
            PrimePayError: If PrimePay rejects the request.
        """
        if not idempotency_key:
            raise ValueError("idempotency_key is required.")

        body = {
            "amount": amount,
            "currency": currency,
            "bankCode": bank_code,
            "accountNumber": account_number,
            "accountName": account_name,
            "reference": reference,
        }

        if recipient_name is not None:
            body["recipientName"] = recipient_name
        if description is not None:
            body["description"] = description

        return self._post("payouts/bank", body, idempotency_key)

    def pay_mobile_money(
        self,
        amount: float,
        currency: str,
        provider: str,
        phone: str,
        reference: str,
        idempotency_key: str,
        recipient_name: str | None = None,
        description: str | None = None,
    ) -> dict:
        """Send a payout to a mobile money number.

        This moves money. Check the number with ``get_mobile_money`` first.

        Args:
            amount: Amount to send.
            currency: Currency code, such as "MWK".
            provider: Operator short code, such as "airtel" or "tnm".
            phone: The recipient's phone number.
            reference: Your own reference for this payout.
            idempotency_key: A key that stays the same if you retry this request, such as
                your own order ID. PrimePay carries out the request only once per key.
            recipient_name: Optional recipient name.
            description: Optional note for the payout.

        Returns:
            The payout.

        Raises:
            ValueError: If a required argument is missing or blank.
            PrimePayError: If PrimePay rejects the request.
        """
        if not idempotency_key:
            raise ValueError("idempotency_key is required.")

        body = {
            "amount": amount,
            "currency": currency,
            "provider": provider,
            "phone": phone,
            "reference": reference,
        }

        if recipient_name is not None:
            body["recipientName"] = recipient_name
        if description is not None:
            body["description"] = description

        return self._post("payouts/mobile-money", body, idempotency_key)

    def transfer_to_wallet(
        self,
        amount: float,
        currency: str,
        phone: str,
        idempotency_key: str,
        description: str | None = None,
    ) -> dict:
        """Transfer money to a PrimePay wallet.

        This moves money.

        Args:
            amount: Amount to send.
            currency: Currency code, such as "MWK".
            phone: The wallet's phone number (see ``get_wallet``).
            idempotency_key: A key that stays the same if you retry this request, such as
                your own order ID. PrimePay carries out the request only once per key.
            description: Optional note for the transfer.

        Returns:
            The transfer.

        Raises:
            ValueError: If a required argument is missing or blank.
            PrimePayError: If PrimePay rejects the request.
        """
        if not idempotency_key:
            raise ValueError("idempotency_key is required.")

        body = {"amount": amount, "currency": currency, "phone": phone}

        if description is not None:
            body["description"] = description

        return self._post("transfers/wallet", body, idempotency_key)

    def transfer_to_merchant_account(
        self,
        amount: float,
        currency: str,
        account_code: str,
        recipient_type: Literal["own_account", "other_account"],
        idempotency_key: str,
        description: str | None = None,
    ) -> dict:
        """Transfer money to a PrimePay merchant account.

        This moves money.

        Args:
            amount: Amount to send.
            currency: Currency code, such as "MWK".
            account_code: The receiving account code (see ``get_account``).
            recipient_type: "own_account" for one of your own accounts, otherwise
                "other_account".
            idempotency_key: A key that stays the same if you retry this request, such as
                your own order ID. PrimePay carries out the request only once per key.
            description: Optional note for the transfer.

        Returns:
            The transfer.

        Raises:
            ValueError: If a required argument is missing or blank.
            PrimePayError: If PrimePay rejects the request.
        """
        if not idempotency_key:
            raise ValueError("idempotency_key is required.")

        body = {
            "amount": amount,
            "currency": currency,
            "accountCode": account_code,
            "recipientType": recipient_type,
        }

        if description is not None:
            body["description"] = description

        return self._post("transfers/merchant-account", body, idempotency_key)

    def refund_payment(
        self,
        reference: str,
        idempotency_key: str,
        amount: float | None = None,
        reason: str | None = None,
    ) -> dict:
        """Refund all or part of a payment.

        With no ``amount``, this first calls ``list_refunds`` to find the amount left.

        Args:
            reference: The payment reference.
            idempotency_key: A key that stays the same if you retry this request, such as
                your own order ID. PrimePay carries out the request only once per key.
            amount: Amount to refund. Leave out to refund everything that is left.
            reason: Optional reason for the refund.

        Returns:
            The refund.

        Raises:
            ValueError: If a required argument is missing or blank, or if nothing is left to refund.
            PrimePayError: If PrimePay rejects the request.
        """
        if not reference:
            raise ValueError("reference is required.")
        if not idempotency_key:
            raise ValueError("idempotency_key is required.")

        # No amount means a full refund. PrimePay needs an amount, so look up what is left.
        if amount is None:
            amount = self.list_refunds(reference)["refundable"]
            if amount <= 0:
                raise ValueError(f"Payment {reference} has nothing left to refund.")

        body = {"amount": amount}

        if reason is not None:
            body["reason"] = reason

        return self._post(f"payments/{quote(reference, safe='')}/refunds", body, idempotency_key)

    def create_payment(
        self,
        amount: float,
        currency: str,
        customer_phone: str,
        provider: str,
        merchant_order_id: str,
        idempotency_key: str,
        description: str | None = None,
        email: str | None = None,
        first_name: str | None = None,
        last_name: str | None = None,
        callback_url: str | None = None,
        metadata: dict[str, str] | None = None,
    ) -> dict:
        """Charge a customer's mobile money account.

        Args:
            amount: Amount to charge.
            currency: Currency code, such as "MWK".
            customer_phone: The customer's phone number.
            provider: Operator short code, such as "airtel" or "tnm" (see
                ``list_operators``).
            merchant_order_id: Your own order ID. You can look the payment up by it later.
            idempotency_key: A key that stays the same if you retry this request, such as
                your own order ID. PrimePay carries out the request only once per key.
            description: Optional description of the payment.
            email: Optional customer email.
            first_name: Optional customer first name.
            last_name: Optional customer last name.
            callback_url: Optional URL PrimePay notifies when the payment changes.
            metadata: Optional string key/value pairs stored with the payment.

        Returns:
            The payment. Check its status later with ``get_payment`` or
            ``get_payment_by_order_id``.

        Raises:
            ValueError: If a required argument is missing or blank.
            PrimePayError: If PrimePay rejects the request.
        """
        if not idempotency_key:
            raise ValueError("idempotency_key is required.")

        body = self._payment_body(
            amount, currency, customer_phone, provider, merchant_order_id,
            description, email, first_name, last_name, callback_url, metadata,
        )
        return self._post("payments/mobile-money", body, idempotency_key)

    def create_sub_merchant_payment(
        self,
        sub_merchant_code: str,
        amount: float,
        currency: str,
        customer_phone: str,
        provider: str,
        merchant_order_id: str,
        idempotency_key: str,
        description: str | None = None,
        email: str | None = None,
        first_name: str | None = None,
        last_name: str | None = None,
        callback_url: str | None = None,
        metadata: dict[str, str] | None = None,
    ) -> dict:
        """Charge a customer's mobile money account on behalf of a sub-merchant.

        Args:
            sub_merchant_code: The sub-merchant's code.
            Other arguments: The same as ``create_payment``.

        Returns:
            The payment.

        Raises:
            ValueError: If a required argument is missing or blank.
            PrimePayError: If PrimePay rejects the request.
        """
        if not sub_merchant_code:
            raise ValueError("sub_merchant_code is required.")
        if not idempotency_key:
            raise ValueError("idempotency_key is required.")

        body = self._payment_body(
            amount, currency, customer_phone, provider, merchant_order_id,
            description, email, first_name, last_name, callback_url, metadata,
        )
        path = f"sub-merchants/{quote(sub_merchant_code, safe='')}/payments/mobile-money"
        return self._post(path, body, idempotency_key)

    def _payment_body(
        self,
        amount: float,
        currency: str,
        customer_phone: str,
        provider: str,
        merchant_order_id: str,
        description: str | None,
        email: str | None,
        first_name: str | None,
        last_name: str | None,
        callback_url: str | None,
        metadata: dict[str, str] | None,
    ) -> dict:
        body = {
            "amount": amount,
            "currency": currency,
            "customerPhone": customer_phone,
            "provider": provider,
            "merchantOrderId": merchant_order_id,
        }

        optional = {
            "description": description,
            "email": email,
            "firstName": first_name,
            "lastName": last_name,
            "callbackUrl": callback_url,
            "metadata": metadata,
        }
        for key, value in optional.items():
            if value is not None:
                body[key] = value

        return body
