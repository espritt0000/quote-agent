"""에이전트 API: UiPath 같은 외부 프로그램이 메일 처리·상태 조회·승인을 HTTP로 부른다.

실행: uvicorn agent.api:app --host 127.0.0.1 --port 8000   → 문서 http://127.0.0.1:8000/docs
켜져 있는 동안 5분마다 열린 견적의 납기를 다시 확인한다 (agent/recheck.py).
모든 요청에 X-API-Key 헤더가 필요하다 (.env의 AGENT_API_KEY). 승인을 부르면 실제로 고객 메일이 나가기 때문이다.

그래프·체크포인터는 run_inbox, 대시보드와 같은 것을 쓰고 입구만 다르다.
thread_id는 api-<message_id>. 같은 message_id를 다시 보내면 그래프를 돌리지 않고 지금 상태만 돌려준다
(UiPath가 시간 초과로 재시도해도 고객이 메일을 두 번 받지 않게. run_inbox가 체크포인터를 먼저 보는 것과 같은 이유).
"""
import logging
import os
import threading
from contextlib import asynccontextmanager
from secrets import compare_digest

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import AwareDatetime, BaseModel, Field

from agent import recheck
from agent.graph import CHECKPOINT_DB, build, open_checkpointer
from agent.services import discord_client
from dashboard.threads import alert, decide, status  # 상태 판정·승인 잠금은 대시보드와 같은 규칙을 쓴다

load_dotenv()
API_KEY = os.environ.get("AGENT_API_KEY", "")
if not API_KEY:  # 키 없이 뜨면 아무나 발송할 수 있다 → 아예 안 뜬다
    raise RuntimeError(".env에 AGENT_API_KEY가 없다")

if not logging.getLogger().handlers:  # uvicorn은 자기 로거만 설정한다. 노드 로그(입력·출력)를 남기려고 루트에 붙인다
    CHECKPOINT_DB.parent.mkdir(exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s: %(message)s",
                        handlers=[logging.StreamHandler(),
                                  logging.FileHandler(CHECKPOINT_DB.parent / "api.log", encoding="utf-8")])
log = logging.getLogger("api")
graph = build(open_checkpointer())
# 메일 처리를 한 번에 하나씩: Gemini 분당 15회를 넘지 않고, 같은 message_id가 동시에 와도 한 번만 돈다.
# 메일 처리는 run_inbox(gmail-)와 thread_id가 달라 겹치지 않는다.
# shortcut: 승인은 decide의 잠금이라 이 프로세스 안에서만 막는다. 같은 thread를 대시보드와 API에서 동시에 승인하면 못 막는다
# (명령어 approve와 대시보드 사이의 기존 한계와 같다. 데모는 한 사람이 쓴다)
# shortcut: 한 번에 하나라 503(메일당 최대 약 1분 30초)이 겹친 채 4통 이상 몰리면 뒤 메일은 로봇 5분 제한을 넘긴다.
# 로봇 작업은 실패로 남지만 처리·발송은 끝까지 간다(동기 처리기는 끊겨도 안 멈춤: anyio to_thread abandon_on_cancel=False).
# 그 메일은 다시 시도하지 않는다. 잦아지면 접수만 하고 202를 준 뒤 뒤에서 처리, 로봇은 상태를 따로 묻게 바꾼다
_lock = threading.Lock()


def check_key(x_api_key: str = Header(default="")):
    if not compare_digest(x_api_key.encode(), API_KEY.encode()):  # 글자 단위 비교 시간 차로 키를 알아내지 못하게
        raise HTTPException(401, "X-API-Key가 틀렸다")


@asynccontextmanager
async def lifespan(app):
    # 서버가 켜져 있는 동안 5분마다 열린 견적 납기 재확인 (14일차). 서버가 꺼지면 함께 멈춘다(daemon)
    threading.Thread(target=recheck.loop, daemon=True, name="recheck").start()
    yield


app = FastAPI(title="quote-agent", dependencies=[Depends(check_key)], lifespan=lifespan)


class Mail(BaseModel):
    """외부에서 받는 메일. 길이 제한은 LLM 입력 토큰(분당 250K)을 지키려고."""
    # 실제 Message-ID는 <CA+x=y@mail.gmail.com>처럼 <>+=가 들어간다. 공백과 URL 경로를 깨는 글자만 막는다
    message_id: str = Field(pattern=r"^[^\s/?#]{1,200}$", description="호출하는 쪽의 메일 ID. 같은 ID는 한 번만 처리")
    event_object_id: str = Field("", max_length=200,
                                 description="트리거가 고른 메일 ID(UiPathEventObjectId). message_id와 같아야 처리한다")
    sender: str = Field(pattern=r"^[^@\s]+@[^@\s]+$", max_length=200, description="보낸 사람 주소. 고객 확인·회신에 쓴다")
    sender_name: str = Field("", max_length=100)
    subject: str = Field(max_length=300)
    date: AwareDatetime = Field(description="수신 시각(시간대 포함). 납기 계산의 기준일")
    body: str = Field(max_length=20000)


class Decision(BaseModel):
    approved: bool


def result(thread_id):
    snapshot = graph.get_state({"configurable": {"thread_id": thread_id}})
    if not snapshot.values:
        raise HTTPException(404, f"{thread_id}가 없다")
    values = snapshot.values
    return {"thread_id": thread_id, "status": status(snapshot), "quote": values.get("quote"),
            "approval_reasons": values.get("approval_reasons", [])}


def check_event(mail):
    """로봇이 트리거가 고른 메일을 가져왔는지 확인한다. 아니면 운영 채널에 알리고 409.
    11-26: 로봇이 트리거 인자를 못 받아 매번 '최근 메일'을 가져왔고, 같은 ID를 '이미 받은 메일'로 넘겨 4통 중 3통이 조용히 사라졌다.
    ID가 비어 있어도 막는다: 인자 연결이 빠지면 비어서 오고, 그때가 바로 그 버그다."""
    if mail.event_object_id and mail.event_object_id == mail.message_id:
        return
    got = mail.event_object_id or "(없음: 로봇 Main.xaml의 UiPathEvent* 인자 확인)"
    # 처리 안 된 건 트리거 메일이다. 제목은 가져온 메일 것이라 따로 표시하고, 트리거 메일은 Gmail 링크로 바로 연다.
    # 다시 넣는 방법은 없다: 트리거는 같은 메일로 다시 돌지 않고, run_inbox는 로봇이 처리한 메일까지 다시 처리해 회신이 두 번 나간다
    # shortcut: 링크의 u/0은 브라우저의 첫 번째 Google 계정이다. 영업 계정이 첫 번째가 아니면 다른 계정이 열린다
    link = f"https://mail.google.com/mail/u/0/#all/{mail.event_object_id}" if mail.event_object_id else "(링크 없음)"
    text = (f"⚠️ 로봇이 트리거와 다른 메일을 가져옴. 처리 안 된 트리거 메일: {got}\n"
            f"가져온 메일 {mail.message_id} (제목 \"{mail.subject}\")은 자기 작업에서 따로 처리된다\n"
            f"→ 트리거 메일을 열어 담당자가 직접 회신하세요: {link}")
    log.warning(text)
    discord_client.notify(text, "OPS")  # 고객 주소는 넣지 않는다 (제목만)
    raise HTTPException(409, f"트리거 메일 {got}와 가져온 메일 {mail.message_id}가 다르다")


@app.post("/mails")
def process_mail(mail: Mail):
    check_event(mail)
    thread_id = f"api-{mail.message_id}"
    config = {"configurable": {"thread_id": thread_id}}
    with _lock:
        if graph.get_state(config).values:
            log.info("이미 받은 메일 %s → 상태만 돌려준다", thread_id)
        else:
            log.info("새 메일 %s [%s]", thread_id, mail.subject)
            state = {"from": mail.sender.lower(), "from_name": mail.sender_name, "subject": mail.subject,
                     "date": mail.date, "body": mail.body}  # mail_client가 주는 형식과 같게
            try:
                graph.invoke({"mail": state}, config)
            except Exception:  # 실패한 단계는 체크포인터에 남는다 → 응답 status "실패", 대시보드 실패 탭에서 다시 시도
                log.exception("처리 실패 %s", thread_id)
            alert(graph, thread_id)  # 승인 대기·실패·클레임이면 Discord. 같은 ID 재요청은 다시 알리지 않는다
        return result(thread_id)


@app.get("/threads/{thread_id}")
def get_thread(thread_id: str):
    return result(thread_id)


@app.post("/threads/{thread_id}/approve")
def approve_thread(thread_id: str, decision: Decision):
    try:
        decide(thread_id, decision.approved)  # 대시보드 승인 버튼과 같은 함수. 승인이면 여기서 발송된다
    except ValueError as e:  # 없는 thread거나 승인 대기가 아니다 (이미 승인·반려됨)
        raise HTTPException(409, str(e))
    return result(thread_id)
