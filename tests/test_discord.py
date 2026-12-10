"""Discord 알림 (실제 웹훅 0회, 가짜 requests)."""
import os
from unittest.mock import MagicMock, patch

import requests

from agent.services import discord_client
from agent.services.discord_client import TEAMS, fit, notify

SECRET = "https://discord.com/api/webhooks/1/SECRET"


def test_fit():
    assert fit("가" * 2000) == "가" * 2000
    assert len(fit("가" * 2001)) == 2000 and fit("가" * 2001).endswith("…")


def test_failure_returns_false_without_url_in_log():
    # 실패해도 예외 없이 False, 로그에 URL(토큰) 없음. 예외가 나면 API가 이미 처리한 메일에 500을 돌려 로봇 작업이 실패한다
    with patch.dict(os.environ, {"DISCORD_WEBHOOK_URL_OPS": SECRET}), \
            patch.object(discord_client.log, "warning") as warning:
        with patch.object(requests, "post", side_effect=requests.ConnectionError(f"연결 실패: {SECRET}")):
            assert notify("연결 오류", "OPS") is False
        with patch.object(requests, "post", return_value=MagicMock(ok=False, status_code=404, text="Unknown Webhook")):
            assert notify("없는 웹훅", "OPS") is False
        assert warning.call_count == 2 and "SECRET" not in str(warning.call_args_list)


def test_each_team_own_url():
    urls = {f"DISCORD_WEBHOOK_URL_{t}": f"https://x/{t}" for t in TEAMS}
    with patch.dict(os.environ, urls), patch.object(requests, "post", return_value=MagicMock(ok=True)) as post:
        assert notify("클레임", "QUALITY") and post.call_args.args == ("https://x/QUALITY",)
        assert post.call_args.kwargs["json"]["allowed_mentions"] == {"parse": []}  # @everyone을 울리지 않는다


def test_missing_url_skips():
    with patch.dict(os.environ, {"DISCORD_WEBHOOK_URL_SALES": ""}), patch.object(requests, "post") as post:
        assert notify("승인 대기", "SALES") is False and post.call_count == 0
