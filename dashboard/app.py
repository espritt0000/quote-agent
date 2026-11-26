"""담당자 대시보드: 승인 대기, 전체 현황, 클레임, 실패. 요구사항 F10.

실행(프로젝트 폴더에서): python -m streamlit run dashboard/app.py
Streamlit은 버튼을 누를 때마다 이 파일을 위에서부터 다시 실행한다. 그래서 목록은 매번 체크포인터에서 새로 읽는다.
"""
import logging

import streamlit as st

from agent.graph import CHECKPOINT_DB, build, open_checkpointer
from dashboard import threads as th

# 승인·다시 시도 때 노드 로그(발송 등)를 남긴다. 설정이 없으면 INFO 로그는 버려진다.
# Streamlit은 이 파일을 클릭마다 다시 실행한다 → 처음 한 번만 설정 (안 막으면 실행마다 로그 파일을 새로 연다)
if not logging.getLogger().handlers:  # Streamlit은 루트 로거를 안 건드린다 (streamlit/logger.py)
    CHECKPOINT_DB.parent.mkdir(exist_ok=True)  # output/은 Git에 없다. 새로 받은 저장소에서 파일을 열다 죽지 않게
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s: %(message)s",
                        handlers=[logging.StreamHandler(),
                                  logging.FileHandler(CHECKPOINT_DB.parent / "dashboard.log", encoding="utf-8")])
st.set_page_config(page_title="quote-agent 대시보드", layout="wide")


@st.cache_resource  # 다시 실행할 때마다 DB 연결을 새로 열지 않는다
def get_graph():
    return build(open_checkpointer())


def act(label, action):
    """버튼 동작을 실행하고 결과 메시지를 남긴 뒤 목록을 새로 그린다."""
    try:
        with st.spinner(f"{label} 처리 중..."):
            action()
        result = ("success", f"{label} 완료")
    except Exception as e:  # 이미 처리된 메일(두 번 클릭), Odoo·Gemini 오류 → 화면에 보여 주고 대시보드는 계속 쓴다
        result = ("error", f"{label} 실패: {e}")
    # 덮어쓰지 않고 쌓는다: 두 번 클릭하면 "완료" 뒤에 "승인 대기 상태가 아니다"가 와서 첫 결과를 가린다
    st.session_state.setdefault("messages", []).append(result)
    st.rerun()


def mail_header(tid, values):
    mail = values["mail"]
    # 제목·이름은 고객이 쓴 글이라 마크다운으로 그리지 않는다 ([글](주소)가 클릭 링크가 되는 것을 막는다)
    st.text(f"제목: {mail['subject'] or '(제목 없음)'}")
    st.text(f"{tid} · {mail['from_name']} <{mail['from']}> · {mail['date']}")
    with st.expander("고객 메일 원문"):
        st.text(mail["body"])


def quote_text(values):
    q = values.get("quote")
    return f"{q['name']} · 공급가 {q['untaxed']:,.0f}원 · 합계 {q['total']:,.0f}원" if q else "없음 (회신만 발송)"


def show_pending(rows):
    if not rows:
        st.info("승인 대기 중인 메일이 없습니다.")
    for tid, snap in rows:
        v = snap.values
        with st.container(border=True):
            mail_header(tid, v)
            st.markdown(f"**견적서:** {quote_text(v)}")
            for reason in v.get("approval_reasons", []):  # review_reasons도 reply 노드가 여기에 합쳐 둔다
                st.warning(reason)
            subject = st.text_input("회신 제목", v["reply"].subject, key=f"subj-{tid}")
            body = st.text_area("회신 본문 (문단은 빈 줄로 나눈다)", v["reply"].body, height=250, key=f"body-{tid}")
            edited = (subject, body) != (v["reply"].subject, v["reply"].body)
            if edited:  # 견적서 PDF·금액은 여기서 못 고친다 (Odoo가 계산). 고친 글은 회신 검사를 다시 하지 않는다
                st.caption("고친 회신으로 발송합니다. 견적서 금액은 바뀌지 않습니다.")
            left, right, _ = st.columns([1, 1, 4])
            if left.button("승인 → 발송", key=f"ok-{tid}", type="primary"):
                act("승인·발송", lambda: th.decide(tid, True, (subject, body) if edited else None))
            if right.button("반려", key=f"no-{tid}"):
                act("반려", lambda: th.decide(tid, False))


def show_all(rows):
    st.dataframe([{
        "thread": tid,
        "수신일": snap.values["mail"]["date"],
        "보낸 사람": snap.values["mail"]["from_name"],
        "제목": snap.values["mail"]["subject"],
        "유형": ", ".join(t.value for t in snap.values["extraction"].types) if "extraction" in snap.values else "",
        "상태": th.status(snap),
        "견적서": snap.values.get("quote", {}).get("name", ""),
    } for tid, snap in rows], hide_index=True, width="stretch")


def show_claims(rows):
    st.caption("품질팀 확인용. 접수 확인 회신은 에이전트가 자동 발송합니다.")
    if not rows:
        st.info("클레임 메일이 없습니다.")
    for tid, snap in rows:
        with st.container(border=True):
            mail_header(tid, snap.values)
            st.markdown(f"**상태:** {th.status(snap)}")
            if "reply" in snap.values:
                with st.expander("보낸 접수 확인 회신"):
                    st.text(snap.values["reply"].body)


def show_failed(graph, rows):
    st.caption("두 번 실패해 멈춘 메일. 다시 시도하면 실패한 단계부터 이어서 돌리며, 그 단계가 LLM을 부르면 Gemini 요청이 생깁니다.")
    if not rows:
        st.info("실패한 메일이 없습니다.")
    for tid, snap in rows:
        with st.container(border=True):
            mail_header(tid, snap.values)
            st.error(f"멈춘 단계: {', '.join(snap.next)} · {th.failed_error(snap)}")
            if st.button("다시 시도", key=f"retry-{tid}"):
                act("다시 시도", lambda: th.retry(graph, tid))


graph = get_graph()
rows = th.load_threads(graph)
for kind, text in st.session_state.pop("messages", []):
    getattr(st, kind)(text)

pending = [r for r in rows if th.status(r[1]) == th.PENDING]
failed = [r for r in rows if th.status(r[1]) == th.FAILED]
claims = [r for r in rows if th.is_claim(r[1].values)]

st.title("quote-agent 대시보드")
tabs = st.tabs([f"승인 대기 ({len(pending)})", f"전체 현황 ({len(rows)})",
                f"클레임 ({len(claims)})", f"실패 ({len(failed)})"])
with tabs[0]:
    show_pending(pending)
with tabs[1]:
    show_all(rows)
with tabs[2]:
    show_claims(claims)
with tabs[3]:
    show_failed(graph, failed)
