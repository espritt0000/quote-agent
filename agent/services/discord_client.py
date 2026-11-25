"""Discord 채널에 담당자 알림을 올린다 (웹훅). 담당자가 대시보드를 열지 않아도 승인 대기·클레임·실패를 알게.

Discord 호출은 이 파일에서만 한다. 다른 메신저(Slack, 잔디)로 바꾸면 이 파일만 고친다.
알림은 부가 기능이라 실패해도 예외를 내지 않는다: 알림 때문에 고객 회신이 멈추면 안 된다.
실행(자체 검사, DISCORD_WEBHOOK_URL이 있으면 채널에 시험 글 1개): python -m agent.services.discord_client
"""
import logging
import os

import requests
from dotenv import load_dotenv

load_dotenv()
log = logging.getLogger("discord")
MAX_LEN = 2000  # Discord 메시지(content) 최대 글자 수 (공식 문서 Execute Webhook)


def fit(text):
    return text if len(text) <= MAX_LEN else text[:MAX_LEN - 1] + "…"


def notify(text):
    """보냈으면 True. 웹훅 주소가 없거나 실패하면 로그만 남기고 False."""
    url = os.environ.get("DISCORD_WEBHOOK_URL", "")
    if not url:  # 평가·자체 검사는 주소 없이 돈다
        log.info("DISCORD_WEBHOOK_URL 없음 → 알림 건너뜀: %s", text.splitlines()[0])
        return False
    try:
        # allowed_mentions: 고객 메일 제목에 @everyone이 있어도 채널 전체를 부르지 않게
        response = requests.post(url, json={"content": fit(text), "allowed_mentions": {"parse": []}}, timeout=10)
    except requests.RequestException as e:
        log.warning("Discord 알림 실패: %s", type(e).__name__)  # 예외 문구에는 URL(비밀 토큰 포함)이 들어가서 이름만
        return False
    if not response.ok:
        # shortcut: 429(요청 과다)도 다시 보내지 않는다. 메일 한 통에 알림 1개라 거의 안 난다. 잦아지면 retry_after만큼 기다려 한 번 더
        log.warning("Discord 알림 실패 %s: %s", response.status_code, response.text[:200])
        return False
    log.info("Discord 알림: %s", text.splitlines()[0])
    return True


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="  %(name)s: %(message)s")
    assert fit("가" * 2000) == "가" * 2000
    assert len(fit("가" * 2001)) == 2000 and fit("가" * 2001).endswith("…")
    # 실패해도 예외 없이 False, 로그에 URL(토큰) 없음. 예외가 나면 API가 이미 처리한 메일에 500을 돌려 로봇 작업이 실패한다
    from unittest.mock import MagicMock, patch
    secret = "https://discord.com/api/webhooks/1/SECRET"
    with patch.dict(os.environ, {"DISCORD_WEBHOOK_URL": secret}), patch.object(log, "warning") as warning:
        with patch.object(requests, "post", side_effect=requests.ConnectionError(f"연결 실패: {secret}")):
            assert notify("연결 오류") is False
        with patch.object(requests, "post", return_value=MagicMock(ok=False, status_code=404, text="Unknown Webhook")):
            assert notify("없는 웹훅") is False
        assert warning.call_count == 2 and "SECRET" not in str(warning.call_args_list)
    if os.environ.get("DISCORD_WEBHOOK_URL"):
        assert notify("[시험] quote-agent 알림 연결 확인 @everyone (멘션은 울리지 않아야 한다)")
    print("discord_client 확인 통과")
