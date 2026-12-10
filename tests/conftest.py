"""pytest 공통 설정. 실행: python -m pytest

agent/·rag/ 모듈은 임포트할 때 .env 값을 읽는다(llm.py, erp_client.py, mail_client.py).
.env가 없는 곳(GitHub Actions, 새로 받은 저장소)에서도 임포트가 되도록 가짜 값을 먼저 넣는다.
실제 키가 환경에 있어도 덮어쓴다: 검사가 실수로 진짜 서비스를 부르면 가짜 주소·키라 바로 실패하게.
load_dotenv는 이미 있는 값을 덮지 않으므로 .env가 있어도 이 값이 쓰인다.
여기 있는 검사는 모두 가짜 함수로 돌아 Gmail·Odoo·Gemini를 부르지 않는다.
"""
import os

for key, value in {
    "GEMINI_API_KEY": "test", "ODOO_URL": "http://127.0.0.1:9", "ODOO_DB": "test", "ODOO_API_KEY": "test",
    "GMAIL_ADDRESS": "sales@example.com", "GMAIL_APP_PASSWORD": "test", "AGENT_API_KEY": "test-key",
}.items():
    os.environ[key] = value
