"""Python client for the PrimePay payments API."""

from importlib.metadata import PackageNotFoundError, version

from primepay.client import Client, Customer, LineItem, PrimePayError

try:
    __version__ = version("primepay")
except PackageNotFoundError:  # running from a source checkout that is not installed
    __version__ = "0.0.0"

__all__ = ["Client", "Customer", "LineItem", "PrimePayError", "__version__"]
