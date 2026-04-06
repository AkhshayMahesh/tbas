"""
Thin facade over `tally_client_impl`: same public API for routers and tests.
"""

from __future__ import annotations

from tally_integration import TallyAPIError, TallyConnectionError

from .tally_client_impl import (
    TallyClient,
    _MASTER_DATA_CACHE,
    _gateway_url,
    configure,
    create_ledger,
    create_receipt_voucher,
    create_stock_item,
    fetch_master_data,
    get_companies,
    get_current_company,
    get_ledgers,
    get_license_info,
    post_voucher,
    refresh_master_data,
    test_connection,
)

__all__ = [
    "TallyAPIError",
    "TallyConnectionError",
    "TallyClient",
    "configure",
    "test_connection",
    "fetch_master_data",
    "refresh_master_data",
    "post_voucher",
    "get_current_company",
    "get_ledgers",
    "get_companies",
    "create_ledger",
    "create_stock_item",
    "create_receipt_voucher",
    "get_license_info",
    "_gateway_url",
    "_MASTER_DATA_CACHE",
]
