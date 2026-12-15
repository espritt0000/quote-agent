"""테스트 메일을 발송하지 않고 Gmail quote-agent 라벨에 넣는다 (AGENTS.md 확정된 결정). run_inbox 시험용.

실행: python -m evaluation.load_inbox E07 E01
"""
import sys
from email.utils import formataddr

from agent.services.mail_client import append_mail, connect
from evaluation.run_graph import load_mails, to_mail


def main(ids):
    mails = load_mails()
    with connect() as imap:
        for mail_id in ids:
            m = to_mail(mails[mail_id])
            append_mail(imap, formataddr((m["from_name"], m["from"])), m["subject"], m["body"], m["date"])
            print(f"넣음 {mail_id} {m['subject']}")


if __name__ == "__main__":
    main(sys.argv[1:])
