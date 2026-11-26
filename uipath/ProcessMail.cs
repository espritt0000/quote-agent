using System;
using System.Collections.Generic;
using System.Net;
using System.Net.Http;
using System.Text;
using System.Text.Json;
using UiPath.CodedWorkflows;
using UiPath.GSuite.Models;

namespace quoteagentcaller
{
    // Main.xaml의 Gmail 트리거가 넘긴 메일 한 통을 에이전트 API(POST /mails)에 넣고 결과(thread_id, 상태)를 돌려준다.
    // 메일을 거르지 않는다: 라벨 필터는 Orchestrator 트리거가 한다. 승인도 하지 않는다: 사람 승인은 대시보드에서.
    public class ProcessMail : CodedWorkflow
    {
        const string BaseUrl = "http://127.0.0.1:8000";  // 로봇과 API 서버가 같은 PC에서 돈다

        [Workflow]
        public (string ThreadId, string Status) Execute(GmailMessage mail, string eventObjectId)
        {
            // 트리거가 고른 메일 ID(eventObjectId)도 API에 넘긴다. 가져온 메일과 다르거나 비어 있으면 API가 처리하지 않고
            // 운영 채널에 알린 뒤 409를 준다 → 아래에서 작업이 실패로 끝난다 (11-26: 인자가 빠져 4통 중 3통이 조용히 사라졌다)
            Log($"트리거 메일 {eventObjectId ?? "(없음)"} / 가져온 메일 {mail.MessageId}");

            // API 키는 Orchestrator Credential Asset(비밀번호 칸)에 둔다. 배포된 로봇은 저장소의 .env를 볼 수 없다
            var (_, password) = system.GetCredential("AGENT_API_KEY");
            string apiKey = new NetworkCredential("", password).Password;

            // Gmail 트리거는 ReceivedDateTime을 주지 않는다(시험 3번 모두 비어 있음). 메일 Date 헤더(SentDateTime)를 기준일로 쓴다
            // shortcut: SentDateTime의 Kind가 Unspecified면 이 PC 시간대(KST)로 본다. 해외 메일이 늘면 헤더 원문 시간대를 쓴다
            DateTime sent = mail.SentDateTime ?? DateTime.Now;
            var body = new Dictionary<string, string>
            {
                ["message_id"] = mail.MessageId,  // Gmail 메일 ID. 같은 메일로 작업이 두 번 돌아도 API가 한 번만 처리한다
                ["event_object_id"] = eventObjectId ?? "",
                ["sender"] = mail.FromAddress,
                ["sender_name"] = mail.FromDisplayName ?? "",
                ["subject"] = mail.Subject ?? "",
                ["date"] = new DateTimeOffset(sent.Kind == DateTimeKind.Unspecified ? DateTime.SpecifyKind(sent, DateTimeKind.Local) : sent).ToString("o"),
                ["body"] = mail.Body ?? "",
            };
            Log($"메일 받음: {body["message_id"]} [{body["subject"]}] 날짜 {body["date"]} (SentDateTime Kind {sent.Kind})");

            // 시간 제한 5분: Gemini 503이면 호출 하나가 재시도로 30초 넘게 걸리고, 메일당 최대 3번 부른다
            using var http = new HttpClient { Timeout = TimeSpan.FromMinutes(5) };
            using var request = new HttpRequestMessage(HttpMethod.Post, BaseUrl + "/mails")
            {
                Content = new StringContent(JsonSerializer.Serialize(body), Encoding.UTF8, "application/json"),
            };
            request.Headers.Add("X-API-Key", apiKey);
            HttpResponseMessage response;
            try
            {
                response = http.Send(request);
            }
            catch (HttpRequestException e)  // 서버가 꺼져 있으면 작업이 실패로 남아 Orchestrator에서 보인다
            {
                throw new Exception($"에이전트 API({BaseUrl})에 연결하지 못했다. 서버가 켜져 있는지 확인: {e.Message}", e);
            }
            using (response)
            {
                string text = response.Content.ReadAsStringAsync().GetAwaiter().GetResult();
                if (!response.IsSuccessStatusCode)  // 401 키 틀림, 409 트리거 메일과 다름(운영 채널 알림), 422 입력 형식 오류
                    throw new Exception($"API 오류 {(int)response.StatusCode}: {text}");

                using var json = JsonDocument.Parse(text);
                string threadId = json.RootElement.GetProperty("thread_id").GetString();
                string status = json.RootElement.GetProperty("status").GetString();
                Log($"처리 결과 {threadId}: {status}");
                // API는 처리가 실패해도 200과 status "실패"를 준다(체크포인터에 남기려고). 작업도 실패로 끝내야 Orchestrator에서 보인다
                if (status == "실패")
                    throw new Exception($"에이전트 처리 실패 {threadId}: 대시보드 실패 탭에서 다시 시도 (Gemini 503 등은 서버 로그 확인)");
                if (status == "승인 대기")
                    Log("승인 대기: 담당자가 대시보드에서 승인하면 발송된다", LogLevel.Warn);
                return (threadId, status);
            }
        }
    }
}
