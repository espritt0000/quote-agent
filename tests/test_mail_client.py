"""메일 읽기: 본문 꺼내기와 메일 고유 열쇠 (Gmail 0회)."""
from email.message import EmailMessage

from agent.services.mail_client import _parse, html_to_text, mail_key


def build(plain=None, html=None, message_id="<abc@mail.example.com>", attachment=False):
    msg = EmailMessage()
    msg["From"] = "김구매 <Buyer@Example.com>"
    msg["Subject"] = "견적 문의"
    msg["Date"] = "Tue, 01 Dec 2026 09:00:00 +0900"
    if message_id:
        msg["Message-ID"] = message_id
    if plain is not None:
        msg.set_content(plain)
        if html is not None:
            msg.add_alternative(html, subtype="html")
    elif html is not None:
        msg.set_content(html, subtype="html")
    if attachment:
        msg.add_attachment("첨부 안의 글 TS-999 1000개", filename="order.txt")
    return msg.as_bytes()


def test_plain_text_preferred():
    m = _parse("7", build(plain="TS-200 500개 견적 부탁드립니다.\n", html="<p>HTML 쪽</p>"))
    assert m["body"].strip() == "TS-200 500개 견적 부탁드립니다." and m["from"] == "buyer@example.com"


def test_html_only_mail_has_body():
    # HTML만 있는 메일도 본문을 읽는다. 전에는 빈 문자열이 되어 "견적 품목이 없음"으로 승인에 갔다
    html = ("<html><head><style>p{color:red}</style></head><body><p>안녕하세요.</p>"
            "<div>TS-200&nbsp;500개<br>견적 부탁드립니다.</div><script>alert(1)</script></body></html>")
    assert _parse("7", build(html=html))["body"] == "안녕하세요.\n\nTS-200 500개\n견적 부탁드립니다."


def test_attachment_not_body():
    assert "TS-999" not in _parse("7", build(plain="본문", attachment=True))["body"]  # 첨부 파일은 읽지 않는다


def test_html_to_text_tables_and_entities():
    table = "<table><tr><td>TS-200</td><td>500개</td></tr><tr><td>PS-100</td><td>60개</td></tr></table>"
    assert html_to_text(table) == "TS-200 500개\n\nPS-100 60개"  # 칸은 띄우고 줄은 나눈다
    assert html_to_text("A &amp; B&lt;C&gt;") == "A & B<C>"
    assert html_to_text("") == ""


def test_mail_key_uses_message_id():
    m = _parse("7", build(plain="본문"))
    assert m["key"] == "<abc@mail.example.com>" and m["uid"] == "7"
    # UID가 달라도(라벨을 다시 만들어 번호가 바뀌어도) 같은 메일이면 같은 열쇠, 다른 메일이면 다른 열쇠
    assert _parse("1", build(plain="본문"))["key"] == m["key"]
    assert _parse("7", build(plain="본문", message_id="<other@mail.example.com>"))["key"] != m["key"]


def test_mail_key_without_message_id():
    raw = build(plain="본문", message_id=None)
    key = _parse("7", raw)["key"]
    assert key.startswith("sha256-") and key == _parse("8", raw)["key"]  # 같은 메일이면 같은 값
    assert key != _parse("7", build(plain="다른 본문", message_id=None))["key"]
    assert mail_key({"Message-ID": "  "}, b"x").startswith("sha256-")  # 빈 헤더도 없는 것으로
