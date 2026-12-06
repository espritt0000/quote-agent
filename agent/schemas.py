"""LLM이 돌려줄 분류·추출 결과의 형식 (요구사항 F02, F03).

Field의 description은 Gemini에게도 전달되어, 각 칸에 무엇을 넣어야 하는지 알려 주는 역할을 한다.
"""
from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field


class InquiryType(str, Enum):
    QUOTE = "견적"
    TECH = "기술 문의"
    DELIVERY = "납기·재고"
    DISCOUNT = "할인 요청"
    CLAIM = "클레임"
    ORDER_ISSUE = "불만·주문 확인"  # 불량이 아닌 문제. 에이전트가 답을 알 수 없어 늘 사람이 본다


class Item(BaseModel):
    code: str | None = Field(description="제품 코드(예: TS-200). 메일에 코드가 없으면 null")
    text: str = Field(description="메일에 적힌 품목 표현 그대로")
    quantity: int | None = Field(description="수량. 메일에 없으면 null. 추측하지 않는다")


class Extraction(BaseModel):
    types: list[InquiryType] = Field(description="문의 유형. 한 메일에 여러 개일 수 있다")
    company: str | None = Field(description="고객사 이름. 메일에 없으면 null")
    contact_name: str | None = Field(description="담당자 이름. 없으면 null")
    items: list[Item] = Field(description="요청하거나 문의한 품목. 클레임이면 문제가 된 품목")
    desired_date: str | None = Field(
        description="희망 납기(YYYY-MM-DD). '다음 주', '이번 달 안에' 같은 표현은 메일 수신일 기준으로 "
                    "그 기간의 마지막 날로 바꾼다. 납기 언급이 없으면 null")
    questions: list[str] = Field(
        description="견적과 납기 가능 여부 외에 따로 답해야 하는 질문(사양, 인증, 사용 조건, 결제·정책). "
                    "할인 요청과 불량 증상 같은 클레임 내용은 넣지 않는다. 없으면 빈 목록")
    discount_request: str | None = Field(
        description="고객이 직접 요청한 추가 할인 내용(예: 10% 할인). 대량 구매·예산 언급만 있으면 null")
    split_delivery: bool = Field(
        default=False, description="고객이 재고분 먼저 받기·나눠 받기(분할 납품)를 직접 요청하면 true")
    language: Literal["ko", "en"] = Field(description="메일 본문 언어")
    confidence: float = Field(description="분류·추출 결과에 대한 확신(0~1). 애매하면 낮게")


class Answer(BaseModel):
    question: str = Field(description="고객 질문")
    answer: str = Field(description="고객 언어로 쓴 답. 근거 문서에 없으면 기술팀 확인 후 답하겠다는 안내만 쓴다")
    sources: list[str] = Field(description="답의 근거로 쓴 문서 조각의 이름([ ] 안의 이름 그대로). 근거가 없으면 빈 목록")
    needs_tech_check: bool = Field(description="근거 문서에 답이 없으면 true")


class Answers(BaseModel):
    answers: list[Answer] = Field(description="질문마다 하나씩")


class Reply(BaseModel):
    subject: str = Field(description="회신 메일 제목. 고객 언어로 쓴다")
    # 본문을 글 하나로 받으면 LLM이 줄바꿈 없이 쓴다(10일차 회신 39통 중 34통). 문단을 칸으로 나눠 받는다
    paragraphs: list[str] = Field(
        description="회신 메일 본문의 문단 목록(일반 텍스트). 인사, 안내·답변 내용별, 끝인사, 서명을 각각 다른 문단으로. 고객 언어로 쓴다")

    @property
    def body(self):
        """메일 본문. 문단을 빈 줄로 잇는다 (send.to_html이 빈 줄을 HTML 문단으로 바꾼다)."""
        return "\n\n".join(self.paragraphs)
