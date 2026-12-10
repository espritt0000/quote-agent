"""Odoo 호출의 오류 처리와 영업 기회 재사용 (실제 Odoo 0회, 가짜 requests·call)."""
from unittest.mock import MagicMock, patch

import pytest
import requests

from agent.services import erp_client
from agent.services.erp_client import OdooError, call, record_opportunity

QUOTE = {"id": 5, "name": "S00005", "untaxed": 1_200_000}


def fake_response(status, json_body=None, text=""):
    response = MagicMock(ok=status < 400, status_code=status, text=text)
    if json_body is None:
        response.json.side_effect = requests.exceptions.JSONDecodeError("Expecting value", text, 0)
    else:
        response.json.return_value = json_body
    return response


def test_odoo_error_message():
    with patch.object(requests, "post", return_value=fake_response(400, {"message": "Invalid field 'x'"})):
        with pytest.raises(OdooError, match=r"res.partner.search_read 실패 \(400\): Invalid field 'x'"):
            call("res.partner", "search_read")


def test_html_error_page_shows_real_cause():
    # Odoo가 꺼지는 중이거나 프록시가 HTML 오류 페이지를 주면, JSON 파싱 오류가 아니라 상태 코드와 응답 글자가 보인다
    page = "<html><body><h1>502 Bad Gateway</h1></body></html>"
    with patch.object(requests, "post", return_value=fake_response(502, text=page)):
        with pytest.raises(OdooError, match=r"\(502\): <html><body><h1>502 Bad Gateway"):
            call("sale.order", "read")
    with patch.object(requests, "post", return_value=fake_response(503, text="")):
        with pytest.raises(OdooError, match=r"\(503\): \(빈 응답\)"):
            call("sale.order", "read")


def test_reads_settings_when_called(monkeypatch):
    # 주소·키는 부를 때 읽는다 (임포트할 때 읽으면 .env 없이 임포트조차 안 된다)
    monkeypatch.setenv("ODOO_URL", "http://odoo.test")
    with patch.object(requests, "post", return_value=fake_response(200, [])) as post:
        call("res.partner", "search_read")
    assert post.call_args.args[0] == "http://odoo.test/json/2/res.partner/search_read"


def test_record_opportunity_creates_once():
    # 처음: 연결된 영업 기회가 없으면 만들고 견적서에 연결한다
    replies = {("sale.order", "read"): [{"opportunity_id": False}], ("crm.lead", "create"): [42],
               ("sale.order", "write"): True}
    with patch.object(erp_client, "call", side_effect=lambda model, method, **_: replies[(model, method)]) as fake:
        assert record_opportunity(QUOTE, 1) == 42
    assert [c.args for c in fake.call_args_list] == [("sale.order", "read"), ("crm.lead", "create"), ("sale.order", "write")]


def test_record_opportunity_reused_on_retry():
    # 발송이 실패해 다시 시도: 이미 연결된 영업 기회를 돌려주고 새로 만들지 않는다
    with patch.object(erp_client, "call", return_value=[{"opportunity_id": [42, "S00005 견적"]}]) as fake:
        assert record_opportunity(QUOTE, 1) == 42
    assert [c.args for c in fake.call_args_list] == [("sale.order", "read")]
