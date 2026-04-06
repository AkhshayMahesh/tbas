import pytest
from werkzeug.wrappers import Response

from backend.config import get_settings
from backend.services import tally_client
import backend.services.tally_client as tally_client_mod
from backend.services.tally_client_impl import _tally_records_from_xml


STOCK_XML = """
<ENVELOPE>
  <BODY>
    <DATA>
      <STOCKITEM>
        <NAME>Lux Soap 100g</NAME>
        <ALIAS>LUX100</ALIAS>
        <UNIT>NOS</UNIT>
        <GODOWN>Main Godown</GODOWN>
      </STOCKITEM>
    </DATA>
  </BODY>
</ENVELOPE>
""".strip()


LEDGERS_XML = """
<ENVELOPE>
  <BODY>
    <DATA>
      <LEDGER>
        <NAME>Sri Murugan Trading Co.</NAME>
        <LEDGERGROUPNAME>Sundry Creditors</LEDGERGROUPNAME>
        <PARTYGSTIN>33AABCS1429B1Z4</PARTYGSTIN>
      </LEDGER>
      <LEDGER>
        <NAME>IGST @18%</NAME>
        <LEDGERGROUPNAME>Tax</LEDGERGROUPNAME>
        <PARTYGSTIN></PARTYGSTIN>
      </LEDGER>
      <LEDGER>
        <NAME>CGST @9%</NAME>
        <LEDGERGROUPNAME>Tax</LEDGERGROUPNAME>
        <PARTYGSTIN></PARTYGSTIN>
      </LEDGER>
    </DATA>
  </BODY>
</ENVELOPE>
""".strip()


VOUCHER_TYPES_XML = """
<ENVELOPE>
  <BODY>
    <DATA>
      <VOUCHERTYPE>
        <NAME>Purchase</NAME>
        <PARENT>Accounting Voucher</PARENT>
      </VOUCHERTYPE>
    </DATA>
  </BODY>
</ENVELOPE>
""".strip()


GROUPS_XML = """
<ENVELOPE>
  <BODY>
    <DATA>
      <GROUP>
        <NAME>Sundry Creditors</NAME>
        <PARENT>Current Liabilities</PARENT>
      </GROUP>
    </DATA>
  </BODY>
</ENVELOPE>
""".strip()


UNITS_XML = """
<ENVELOPE>
  <BODY>
    <DATA>
      <UNIT>
        <NAME>BOX</NAME>
        <FORMALNAME>BOX</FORMALNAME>
      </UNIT>
    </DATA>
  </BODY>
</ENVELOPE>
""".strip()


GODOWNS_XML = """
<ENVELOPE>
  <BODY>
    <DATA>
      <GODOWN>
        <NAME>Secondary</NAME>
      </GODOWN>
    </DATA>
  </BODY>
</ENVELOPE>
""".strip()


COMPANY_XML = (
    "<ENVELOPE><BODY><DATA><COMPANYNAME>TBAS</COMPANYNAME></DATA></BODY></ENVELOPE>"
)


VOUCHER_SUCCESS_RESPONSE = """
<ENVELOPE>
  <BODY>
    <DATA>
      <VOUCHERNUMBER>Purch/2024/001</VOUCHERNUMBER>
    </DATA>
  </BODY>
</ENVELOPE>
""".strip()


VOUCHER_LINEERROR_RESPONSE = """
<ENVELOPE>
  <BODY>
    <LINEERROR>Bad request</LINEERROR>
  </BODY>
</ENVELOPE>
""".strip()


@pytest.fixture(autouse=True)
def _clear_settings_cache(monkeypatch):
    monkeypatch.setenv("TALLY_HOST", "http://127.0.0.1")
    monkeypatch.setenv("OCR_PROVIDER", "tesseract")
    monkeypatch.setenv("GEMINI_API_KEY", "dummy")
    monkeypatch.setenv("OPENAI_API_KEY", "")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture(autouse=True)
def _reset_tally_master_cache():
    tally_client_mod._MASTER_DATA_CACHE = None
    yield
    tally_client_mod._MASTER_DATA_CACHE = None


def _bind_httpserver(httpserver) -> None:
    tally_client.configure(
        tally_host=f"http://{httpserver.host}",
        tally_port=httpserver.port,
        timeout_seconds=5,
    )


def test_connection_success(httpserver, monkeypatch):
    _bind_httpserver(httpserver)

    def respond(request):
        raw = request.get_data(as_text=True)
        if not raw.strip():
            return Response("", status=200)
        if "CompanyInfo" in raw:
            return Response(COMPANY_XML, status=200, content_type="text/xml")
        return Response("unexpected", status=500)

    httpserver.expect_request("/", method="POST").respond_with_handler(respond)

    resp = tally_client.test_connection()
    assert resp["ok"] is True
    assert resp["company_name"] == "TBAS"


def test_connection_failure(httpserver, monkeypatch):
    _bind_httpserver(httpserver)
    httpserver.expect_request("/").respond_with_data("nope", status=503)

    with pytest.raises(tally_client.TallyConnectionError):
        tally_client.test_connection()


def test_fetch_master_returns_expected_keys(httpserver, monkeypatch):
    _bind_httpserver(httpserver)

    def respond(request):
        raw = request.get_data(as_text=True)
        if "Custom List of StockItems" in raw:
            body = STOCK_XML
        elif "<ID>Ledgers</ID>" in raw:
            body = LEDGERS_XML
        elif "List of Voucher Types" in raw:
            body = VOUCHER_TYPES_XML
        elif "List of Groups" in raw:
            body = GROUPS_XML
        elif "List of Units" in raw:
            body = UNITS_XML
        elif "List of Godowns" in raw:
            body = GODOWNS_XML
        elif "CompanyInfo" in raw:
            body = COMPANY_XML
        else:
            body = "<ENVELOPE><BODY><DATA></DATA></BODY></ENVELOPE>"
        return Response(body, status=200, content_type="text/xml")

    httpserver.expect_request("/", method="POST").respond_with_handler(respond)

    data = tally_client.fetch_master_data(force_refresh=True)
    expected = {
        "stock_items",
        "ledgers",
        "units",
        "godowns",
        "tax_ledgers",
        "voucher_types",
        "vouchers_by_type",
        "groups",
        "party_ledgers",
        "company",
        "company_name",
    }
    assert expected == set(data.keys())
    assert data["stock_items"][0]["name"] == "Lux Soap 100g"
    assert any(l["name"] == "Sri Murugan Trading Co." for l in data["ledgers"])
    assert "NOS" in data["units"]
    assert "BOX" in data["units"]
    assert "Main Godown" in data["godowns"]
    assert "Secondary" in data["godowns"]
    assert any(t["type"] == "IGST" for t in data["tax_ledgers"])
    assert data["voucher_types"][0]["name"] == "Purchase"
    assert "Purchase" in data["vouchers_by_type"]
    assert data["company_name"] == "TBAS"
    assert any(p["name"] == "Sri Murugan Trading Co." for p in data["party_ledgers"])


def test_post_voucher_success(httpserver, monkeypatch):
    _bind_httpserver(httpserver)
    httpserver.expect_request("/", method="POST").respond_with_data(VOUCHER_SUCCESS_RESPONSE)

    resp = tally_client.post_voucher("<ENVELOPE/>")
    assert resp["success"] is True
    assert resp["voucher_number"] == "Purch/2024/001"


def test_post_voucher_lineerror(httpserver, monkeypatch):
    _bind_httpserver(httpserver)
    httpserver.expect_request("/", method="POST").respond_with_data(VOUCHER_LINEERROR_RESPONSE)

    resp = tally_client.post_voucher("<ENVELOPE/>")
    assert resp["success"] is False
    assert resp["error"] == "Bad request"


def test_tally_records_nested_ledger_name():
    """TallyPrime often puts ledger title under LANGUAGENAME.LIST, not as a direct LEDGER child."""
    xml = """
    <ENVELOPE><BODY><DATA>
      <LEDGER>
        <LANGUAGENAME.LIST>
          <NAME.LIST>
            <NAME TYPE="String">Petty Cash</NAME>
          </NAME.LIST>
        </LANGUAGENAME.LIST>
        <PARENT>Cash-in-Hand</PARENT>
      </LEDGER>
    </DATA></BODY></ENVELOPE>
    """.strip()
    rows = _tally_records_from_xml(xml, "LEDGER")
    assert len(rows) == 1
    assert rows[0]["name"] == "Petty Cash"
    assert rows[0]["parent"] == "Cash-in-Hand"


def test_tally_records_nested_stockitem_name():
    xml = """
    <ENVELOPE><BODY><DATA>
      <STOCKITEM>
        <LANGUAGENAME.LIST><NAME.LIST><NAME>Widget A</NAME></NAME.LIST></LANGUAGENAME.LIST>
        <BASEUNITS>NOS</BASEUNITS>
      </STOCKITEM>
    </DATA></BODY></ENVELOPE>
    """.strip()
    rows = _tally_records_from_xml(xml, "STOCKITEM")
    assert rows[0]["name"] == "Widget A"
    assert rows[0]["baseunits"] == "NOS"
