"""pytest 공통 설정. 실행: python -m pytest

agent/ 모듈은 .env 값을 임포트할 때가 아니라 쓸 때 읽는다. 그래도 가짜 값을 먼저 넣어 둔다:
검사가 실수로 진짜 서비스를 부르면 가짜 주소·키라 바로 실패하게. 실제 키가 환경에 있어도 덮어쓰고,
load_dotenv는 이미 있는 값을 덮지 않으므로 .env가 있어도 이 값이 쓰인다.
여기 있는 검사는 모두 가짜 함수로 돌아 Gmail·Odoo·Gemini를 부르지 않는다.
"""
import os

for key, value in {
    "GEMINI_API_KEY": "test", "ODOO_URL": "http://127.0.0.1:9", "ODOO_DB": "test", "ODOO_API_KEY": "test",
    "GMAIL_ADDRESS": "sales@example.com", "GMAIL_APP_PASSWORD": "test", "AGENT_API_KEY": "test-key",
}.items():
    os.environ[key] = value
