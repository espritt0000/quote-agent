""".env 없이도 모듈을 임포트할 수 있는지 (새로 받은 저장소, GitHub Actions). 설정은 쓸 때 읽는다."""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SECRETS = ("GEMINI_API_KEY", "ODOO_URL", "ODOO_DB", "ODOO_API_KEY", "GMAIL_ADDRESS", "GMAIL_APP_PASSWORD")


def test_import_without_settings(tmp_path):
    # 환경에서 설정을 뺀다. 저장소에 .env가 있으면 load_dotenv가 그 값을 다시 읽으므로, 이 검사가 진짜로 시험하는 곳은
    # .env가 없는 곳(GitHub Actions)이다
    env = {k: v for k, v in os.environ.items() if k not in SECRETS}
    chroma_before = (ROOT / "chroma_db").exists()
    code = ("import agent.graph, agent.run_inbox, agent.recheck, agent.services.mail_client, rag.retriever, "
            "dashboard.threads; print('ok')")
    result = subprocess.run([sys.executable, "-c", code], cwd=tmp_path, env={**env, "PYTHONPATH": str(ROOT)},
                            capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stderr[-2000:]
    assert (ROOT / "chroma_db").exists() == chroma_before  # 임포트만으로 벡터DB 폴더를 만들지 않는다
