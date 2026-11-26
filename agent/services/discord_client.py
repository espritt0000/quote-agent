"""Discord 채널에 담당자 알림을 올린다 (웹훅). 담당자가 대시보드를 열지 않아도 승인 대기·클레임·실패를 알게.

Discord 호출은 이 파일에서만 한다. 다른 메신저(Slack, 잔디)로 바꾸면 이 파일만 고친다.
알림은 부가 기능이라 실패해도 예외를 내지 않는다: 알림 때문에 고객 회신이 멈추면 안 된다.
받는 팀마다 채널(웹훅)을 나눈다: .env의 DISCORD_WEBHOOK_URL_SALES(영업), _QUALITY(품질), _OPS(운영).
실행(자체 검사, 주소가 있는 채널마다 시험 글 1개): python -m agent.services.discord_client
"""
import logging
import os

import requests
from dotenv import load_dotenv

load_dotenv()
log = logging.getLogger("discord")
MAX_LEN = 2000  # Discord 메시지(content) 최대 글자 수 (공식 문서 Execute Webhook)
# 팀(채널). 알림 종류가 아니라 받는 사람 기준: 승인 대기와 납기 변경은 둘 다 영업팀이 판단한다
TEAMS = ("SALES", "QUALITY", "OPS")


def fit(text):
    return text if len(text) <= MAX_LEN else text[:MAX_LEN - 1] + "…"


def notify(text, team):
    """team 채널에 보냈으면 True. 웹훅 주소가 없거나 실패하면 로그만 남기고 False."""
    assert team in TEAMS, team  # 오타면 주소를 못 찾아 알림이 조용히 사라진다 → 바로 드러나게
    url = os.environ.get(f"DISCORD_WEBHOOK_URL_{team}", "")
    if not url:  # 다른 채널로 대신 보내지 않는다: 클레임이 영업 채널에 섞이면 품질팀은 모른다
        log.info("DISCORD_WEBHOOK_URL_%s 없음 → 알림 건너뜀: %s", team, text.splitlines()[0])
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
    log.info("Discord 알림 %s: %s", team, text.splitlines()[0])
    return True


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="  %(name)s: %(message)s")
    assert fit("가" * 2000) == "가" * 2000
    assert len(fit("가" * 2001)) == 2000 and fit("가" * 2001).endswith("…")
    # 실패해도 예외 없이 False, 로그에 URL(토큰) 없음. 예외가 나면 API가 이미 처리한 메일에 500을 돌려 로봇 작업이 실패한다
    from unittest.mock import MagicMock, patch
    secret = "https://discord.com/api/webhooks/1/SECRET"
    with patch.dict(os.environ, {"DISCORD_WEBHOOK_URL_OPS": secret}), patch.object(log, "warning") as warning:
        with patch.object(requests, "post", side_effect=requests.ConnectionError(f"연결 실패: {secret}")):
            assert notify("연결 오류", "OPS") is False
        with patch.object(requests, "post", return_value=MagicMock(ok=False, status_code=404, text="Unknown Webhook")):
            assert notify("없는 웹훅", "OPS") is False
        assert warning.call_count == 2 and "SECRET" not in str(warning.call_args_list)
    # 팀마다 자기 주소로 간다
    urls = {f"DISCORD_WEBHOOK_URL_{t}": f"https://x/{t}" for t in TEAMS}
    with patch.dict(os.environ, urls), patch.object(requests, "post", return_value=MagicMock(ok=True)) as post:
        assert notify("클레임", "QUALITY") and post.call_args.args == ("https://x/QUALITY",)
    for team in TEAMS:
        if os.environ.get(f"DISCORD_WEBHOOK_URL_{team}"):
            assert notify(f"[시험] {team} 채널 연결 확인 @everyone (멘션은 울리지 않아야 한다)", team)
    print("discord_client 확인 통과")
