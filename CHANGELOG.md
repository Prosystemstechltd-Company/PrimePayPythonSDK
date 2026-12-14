# Changelog

All notable changes to this project are listed here.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses [Semantic Versioning](https://semver.org/). While the version is below 1.0, a minor release (0.x.0) may include breaking changes.

## [Unreleased]

## [0.2.2] - 2026-12-14

### Added
- Docstrings for every public class and method, so editors and `help()` show what each argument means, what is returned and which errors are raised.
- This changelog.

## [0.2.1] - 2026-12-14

First release on PyPI.

### Changed
- Project links now point to the company repository, `Prosystemstechltd-Company/PrimePayPythonSDK`.

## [0.2.0] - 2026-12-14

Prepared for release but never published to PyPI. Its changes first shipped in 0.2.1.

### Added
- `PrimePayError`, raised when PrimePay rejects a request. It carries PrimePay's `message`, `code`, `status_code`, `request_id` and the raw `body`. It is also raised for responses that are not JSON.
- `api_version` argument on `Client` (default `"v1"`).
- `Client`, `Customer`, `LineItem`, `PrimePayError` and `__version__` can be imported straight from `primepay`.
- Support for Python 3.10 to 3.13. The minimum was 3.14.
- README, MIT license, an example script and a test suite.

### Changed
- **Breaking:** API errors raise `PrimePayError` instead of `httpx.HTTPStatusError`.
- Lookup methods raise `ValueError` for an empty or blank ID instead of sending a request.
- `list_operators` raises `ValueError` for a country code that is not two letters. PrimePay answers an unknown country with an empty list rather than an error.
- `Customer` fields and line item fields left as `None` are no longer sent.

### Fixed
- `get_payment("")` and other lookups with an empty ID no longer call the wrong endpoint.
- `create_sub_merchant_payment_link` now sends line item descriptions.
- `get_banks` accepts the bank list with or without a `banks` wrapper.

## [0.1.0]

Initial development version, not published to PyPI.

[Unreleased]: https://github.com/Prosystemstechltd-Company/PrimePayPythonSDK/compare/v0.2.2...HEAD
[0.2.2]: https://github.com/Prosystemstechltd-Company/PrimePayPythonSDK/compare/v0.2.1...v0.2.2
[0.2.1]: https://github.com/Prosystemstechltd-Company/PrimePayPythonSDK/releases/tag/v0.2.1
