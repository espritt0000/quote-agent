"""Gmail 접근은 이 파일에서만 한다 (AGENTS.md 코딩 규칙).

에이전트는 Gmail을 IMAP으로 읽기만 하고, 고객 회신은 Odoo가 보낸다.
개인 메일을 읽지 않도록 받은편지함 전체가 아니라 `quote-agent` 라벨(IMAP 폴더)만 쓴다.
Python 표준 라이브러리(imaplib, email)만 쓴다.

로그인은 실행 한 번에 한 번: 부르는 쪽이 `with connect() as imap:`으로 연결을 열고 함수들에 넘긴다.
"""
import email
import hashlib
import imaplib
import logging
import os
from html.parser import HTMLParser
from email.header import decode_header, make_header
from email.message import EmailMessage
from email.utils import format_datetime, make_msgid, parseaddr, parsedate_to_datetime

from dotenv import load_dotenv

load_dotenv()
MAILBOX = "quote-agent"  # Gmail 라벨 = IMAP 폴더
log = logging.getLogger(__name__)


def gmail_address():
    # 임포트할 때가 아니라 쓸 때 읽는다: .env 없이도 이 파일의 함수(_parse 등)를 검사할 수 있게
    return os.environ["GMAIL_ADDRESS"]


def connect():
    """Gmail에 로그인하고 quote-agent 폴더를 연다. with 블록이 끝나면 로그아웃한다."""
    imap = imaplib.IMAP4_SSL("imap.gmail.com")
    imap.login(gmail_address(), os.environ["GMAIL_APP_PASSWORD"].replace(" ", ""))  # 복사할 때 섞인 띄어쓰기 제거
    imap.create(MAILBOX)  # 이미 있으면 Gmail이 무시한다
    imap.select(MAILBOX)
    return imap


def _decode(value):
    """'=?UTF-8?B?...?=' 처럼 인코딩된 메일 헤더를 읽을 수 있는 글자로 바꾼다."""
    return str(make_header(decode_header(value or "")))


class _HTMLText(HTMLParser):
    """HTML 본문에서 글자만 모은다. 줄을 나누는 태그는 줄바꿈으로, script·style 안은 버린다."""
    BREAKS = {"br", "p", "div", "tr", "li", "h1", "h2", "h3", "h4", "table", "blockquote"}

    def __init__(self):
        super().__init__(convert_charrefs=True)  # &nbsp; &amp; 같은 글자 참조를 글자로
        self.parts, self._skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self._skip += 1
        elif tag in self.BREAKS:
            self.parts.append("\n")
        elif tag in ("td", "th"):  # 표 칸이 붙어 "TS-200500개"가 되지 않게
            self.parts.append(" ")

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self._skip = max(self._skip - 1, 0)
        elif tag in self.BREAKS:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self._skip:
            self.parts.append(data)


def html_to_text(html):
    parser = _HTMLText()
    parser.feed(html)
    lines = [" ".join(line.split()) for line in "".join(parser.parts).splitlines()]  # 줄 안의 공백·nbsp를 하나로
    text = "\n".join(lines)
    while "\n\n\n" in text:  # 빈 줄은 하나까지만 (태그마다 줄바꿈을 넣어 빈 줄이 몰린다)
        text = text.replace("\n\n\n", "\n\n")
    return text.strip()


def _decoded(part):
    return part.get_payload(decode=True).decode(part.get_content_charset() or "utf-8", errors="replace")


def _text_body(msg):
    """메일에서 본문 텍스트를 꺼낸다. 첨부파일은 건너뛴다.

    text/plain이 있으면 그것을, 없으면 text/html에서 태그를 걷어 쓴다.
    HTML만 보내는 메일 프로그램에서 오면 본문이 비어 "견적 품목이 없음"으로 승인에 가고, 왜 그런지 알기 어려웠다.
    """
    parts = [p for p in msg.walk() if not p.get_filename()]
    for part in parts:
        if part.get_content_type() == "text/plain":
            return _decoded(part)
    for part in parts:
        if part.get_content_type() == "text/html":
            return html_to_text(_decoded(part))
    return ""


def mail_key(msg, raw):
    """메일마다 바뀌지 않는 열쇠. run_inbox가 thread_id로 써서 같은 메일을 두 번 처리하지 않는다.

    IMAP UID는 쓰지 않는다: 라벨을 지웠다 다시 만들면(UIDVALIDITY가 바뀌면) 1부터 다시 매겨져,
    새 메일이 예전 메일 번호를 받아 "이미 처리됨"으로 읽음 표시만 되고 사라진다.
    Message-ID 헤더가 없는 메일(드물다)은 원본 바이트의 해시를 쓴다. 같은 메일이면 같은 값이다.
    """
    message_id = (msg["Message-ID"] or "").strip()
    return message_id or "sha256-" + hashlib.sha256(raw).hexdigest()[:32]


def _parse(uid, raw):
    msg = email.message_from_bytes(raw)
    from_name, from_addr = parseaddr(_decode(msg["From"]))
    return {
        "uid": uid,                 # 읽음 표시용. 같은 메일인지는 key로 판단한다
        "key": mail_key(msg, raw),
        "from": from_addr.lower(),  # 고객 확인(Odoo)용
        "from_name": from_name,     # LLM에는 주소 대신 이름만 보낸다
        "subject": _decode(msg["Subject"]),
        "date": parsedate_to_datetime(msg["Date"]),  # 납기 판단의 기준일 (요구사항 6장)
        "body": _text_body(msg),
    }


def fetch_unread(imap):
    """읽지 않은 메일을 들어온 순서대로 돌려준다. 읽음 표시는 하지 않는다(처리가 끝나면 mark_read).

    형식이 깨진 메일(날짜 없음, 알 수 없는 인코딩 등)은 로그만 남기고 건너뛴다.
    하나 때문에 나머지 메일까지 못 읽으면 안 되기 때문이다. 건너뛴 메일은 읽지 않은 채로 남는다.
    """
    _, data = imap.uid("search", None, "UNSEEN")
    mails = []
    for uid in data[0].split():
        _, msg_data = imap.uid("fetch", uid, "(BODY.PEEK[])")  # PEEK: 열어 봐도 읽음 표시가 안 된다
        try:
            mails.append(_parse(uid.decode(), msg_data[0][1]))
        except Exception as e:  # 어떤 형식 오류든 이 메일 하나만 건너뛴다
            log.warning("메일 uid=%s 건너뜀 (형식 오류: %s: %s)", uid.decode(), type(e).__name__, e)
    return mails


def mark_read(imap, uid):
    """처리가 끝난 메일을 읽음으로 표시한다. 다음 확인 때 다시 가져오지 않는다."""
    imap.uid("store", uid, "+FLAGS", "\\Seen")


def append_mail(imap, sender, subject, body, date):
    """테스트 메일을 발송하지 않고 라벨에 직접 넣는다 (요구사항 10장). 보낸 사람과 날짜를 정할 수 있다."""
    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = gmail_address()
    msg["Subject"] = subject
    msg["Date"] = format_datetime(date)
    msg["Message-ID"] = make_msgid()
    msg.set_content(body)
    imap.append(MAILBOX, "", imaplib.Time2Internaldate(date), msg.as_bytes())


if __name__ == "__main__":
    # 연결 확인: 테스트 메일 1통을 넣고, 읽고, 읽음 표시한 뒤 지운다. 실행: python -m agent.services.mail_client
    import re
    from datetime import datetime, timedelta, timezone

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    user, domain = (os.environ.get("CUSTOMER_GMAIL") or gmail_address()).split("@")  # 보낸 사람 = 고객 별칭
    sent_at = datetime(2026, 12, 1, 9, 5, tzinfo=timezone(timedelta(hours=9)))
    subject = "[연결 확인] 온도센서 견적 문의"
    with connect() as imap:  # 아래 전부 로그인 한 번으로
        append_mail(imap, f"{user}+daehan@{domain}", subject, "TS-200 500개 견적 부탁드립니다.", sent_at)

        # 날짜 헤더가 없는 깨진 메일도 하나 넣는다. 이 메일만 건너뛰고 위 메일은 읽혀야 한다.
        _, resp = imap.append(MAILBOX, "", None, b"From: x@example.com\r\nSubject: broken\r\n\r\nno date header")
        broken_uid = re.search(rb"APPENDUID \d+ (\d+)", resp[0]).group(1).decode()

        unread = fetch_unread(imap)
        assert all(x["uid"] != broken_uid for x in unread)  # 깨진 메일은 건너뜀
        mine = [m for m in unread if m["subject"] == subject]
        assert len(mine) == 1, mine
        m = mine[0]
        print("읽은 메일:", m["subject"], "|", m["from"].split("@")[0].split("+")[1], "|", m["date"], "|", m["body"].strip())
        assert m["date"] == sent_at and m["body"].strip() == "TS-200 500개 견적 부탁드립니다."

        mark_read(imap, m["uid"])
        assert all(x["uid"] != m["uid"] for x in fetch_unread(imap))  # 읽음 표시 후에는 안 나와야 한다

        # 시험 메일 정리 (Gmail에서는 라벨만 빠지고 전체보관함에 남는다)
        imap.uid("store", f"{m['uid']},{broken_uid}", "+FLAGS", "\\Deleted")
        imap.expunge()
    print("mail_client 확인 통과")
