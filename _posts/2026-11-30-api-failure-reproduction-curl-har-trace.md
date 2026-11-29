---
title: "API 장애 재현과 버그 리포트 — curl·HAR·추적 로그로 '가끔 실패'를 증거로 바꾸는 절차"
excerpt: "'가끔 실패해요'는 정보가 아닙니다. 40회 중 13회 실패하는 API를 로컬 게이트웨이로 재현해, curl의 trace·write-out, 브라우저 HAR, traceparent 추적 로그가 각각 무엇을 증명하고 무엇을 놓치는지 실측으로 비교하고, 5분 안에 같은 실패를 다시 볼 수 있는 버그 리포트 템플릿을 정리합니다."
categories: [QA]
tags: [버그리포트, API장애, curl, HAR, 재현절차, traceparent, ProblemDetails, 장애분석]
permalink: /qa/api-failure-reproduction-curl-har-trace/
toc: true
toc_sticky: true
date: 2026-11-30 08:30:00 +0900
---

## 들어가며: "재현이 안 됩니다"에는 정보가 없다

QA가 장애를 제보하면 대화는 대개 이렇게 흐른다.

```text
QA   : 주문 취소가 가끔 실패해요.
개발 : 재현해 주세요.
QA   : 방금 해 보니 또 됐어요...
개발 : 그럼 서버 문제가 아닌 것 같은데요.
```

여기서 정보가 사라지는 지점은 "가끔"이라는 말이 아니다. **몇 번 중 몇 번인지, 어떤 조건에서 실패하는지를 아무도 모른 채 대화가 끝난다는 것**이다. 실패율이 30%라면 10회 연속 성공할 확률은 2.8%다. 3번 해 보고 안 되면 "재현 불가"라고 결론 내리기 딱 좋은 확률이다.

이 글은 그 대화를 바꾸는 절차를 다룬다.

```text
[1] 왜 재현이 안 되는가     환경 · 시간 · 상태 · 입력의 네 축
        ↓
[2] 한 요청의 완전한 기록    curl --trace-ascii · -w '%{json}' · exit code
        ↓
[3] 세션 전체의 기록         브라우저 HAR · timings · 재생(replay)
        ↓
[4] 시스템 전체의 연결       traceparent · X-Request-Id · 서버 로그
        ↓
[5] 증거를 리포트로          받는 사람이 5분 안에 같은 실패를 보게 만드는 형식
```

원리를 확인하려고 로컬에 **일부러 가끔 실패하는 게이트웨이**를 세우고 실제로 측정했다. 본문에서 **실측**이라고 표시한 모든 수치는 이 환경에서 나온 값이고, 실행하지 않은 도구(Chrome DevTools의 HAR 저장, mitmproxy, Wireshark)는 "예시"로만 표시했다.

| 항목 | 값 |
|------|-----|
| curl | 8.14.1 (libcurl 8.14.1, OpenSSL 3.5.7) |
| Python | 3.12.16 |
| Playwright (Python) | 1.65.2 (HAR creator 표기 1.65.1) |
| 브라우저 | Chromium 159.0.8154.6 (headless shell) |
| 대상 | 로컬 게이트웨이 `127.0.0.1:18080` → 업스트림 앱 `127.0.0.1:18081` |
| 장애 주입 | 고정 시드(20261130) 502 · 504 · 요청 ID 누락 · 데이터 상태 오류 |

---

## 1. 재현을 막는 네 축

장애가 "안 잡히는" 이유는 대개 네 축 중 하나가 로컬과 다르기 때문이다. 이 축을 먼저 지목하면 시도 횟수를 늘리는 대신 **조건을 좁힐 수 있다**.

| 축 | 실제 모습 | 확인하는 방법 |
|----|-----------|----------------|
| 환경 | 다른 게이트웨이·프록시·배포 버전, 다른 DNS | 응답 헤더(`Via`, `Server`), `--resolve`로 호스트 고정 |
| 시간 | 타임아웃 경계, 커넥션 재사용, 캐시 만료 | `-w`의 구간 시간, 게이트웨이/클라이언트 타임아웃 분리 |
| 상태 | 특정 주문·계정·재고에서만 실패 | 같은 요청을 **다른 리소스 ID**로 한 번 더 |
| 입력 | 헤더 누락, 인코딩, 본문 크기 | 요청 원문을 `--trace-ascii`로 남겨 비교 |

### 1.1 상태 축: 같은 호출, 다른 결과

실측에서 가장 먼저 확인한 것은 "내 계정에서만 된다"의 정체다. 주문 취소 API를 두 주문에 똑같이 호출했다.

```bash
curl -sS -X POST "http://127.0.0.1:18080/orders/42/cancel" -o body42.json -w 'order=42 code=%{http_code} ctype=%{content_type}\n'
curl -sS -X POST "http://127.0.0.1:18080/orders/43/cancel" -o body43.json -w 'order=43 code=%{http_code} ctype=%{content_type}\n'
```

```text
order=42 code=422 ctype=application/problem+json
order=43 code=200 ctype=application/json
```

422는 RFC 9110 §15.5.21에서 "문법은 맞지만 담긴 지시를 처리할 수 없다"는 뜻으로 정의된다. 상태 전이 규칙 위반을 422로 표현한 것이고, 본문은 RFC 9457(Problem Details for HTTP APIs)의 형식을 따랐다.

```json
{
  "type": "https://api.example.com/problems/order-already-shipped",
  "title": "Order can no longer be cancelled.",
  "status": 422,
  "detail": "This order was shipped on 2026-11-28; cancellation is only possible before shipment.",
  "instance": "/orders/42/cancel"
}
```

여기서 QA가 리포트에 적어야 하는 것은 "취소가 안 됨"이 아니라 **"orderId 42에서 100% 재현, orderId 43은 정상"** 이다. 그러면 개발자는 상태 전이 로직을 5분 만에 찾는다. 상태 축의 재현은 확률이 아니라 **데이터 선택**의 문제다.

### 1.2 시간 축: 서버가 답한 타임아웃과 아무도 답하지 않은 타임아웃

같은 "타임아웃"이라도 두 가지가 있고, 책임자가 다르다.

```bash
# 게이트웨이가 2초에서 끊고 504를 돌려주는 경우
curl -sS --max-time 3 -X POST "http://127.0.0.1:18080/orders/42/cancel" \
  -H 'X-Fault-Hint: 504' -D h504.txt -o /dev/null \
  -w 'gw504 code=%{http_code} exit=%{exitcode} total=%{time_total} ttfb=%{time_starttransfer}\n'
```

```text
gw504 code=504 exit=0 total=2.014877 ttfb=2.002633
```

```bash
# 클라이언트가 1초에서 먼저 끊는 경우
curl -sS --max-time 1 -X POST "http://127.0.0.1:18080/orders/42/cancel" \
  -H 'X-Fault-Hint: 504' -o /dev/null \
  -w 'client-timeout code=%{http_code} exit=%{exitcode} total=%{time_total}\n'
```

```text
client-timeout code=000 exit=28 total=1.001248
curl: (28) Operation timed out after 1001 milliseconds with 0 bytes received
```

RFC 9110 §15.6.5는 504를 "게이트웨이가 요청을 완료하는 데 필요한 업스트림에서 제때 응답을 받지 못했다"로, §15.6.3은 502를 "게이트웨이가 업스트림에서 유효하지 않은 응답을 받았다"로 정의한다. 둘 다 **게이트웨이가 대신 쓴 응답**이라는 공통점이 있다.

`http_code=504`는 **누군가 답을 했다**는 뜻이다(게이트웨이). `http_code=000, exit=28`은 **아무도 답하지 않았다**는 뜻이다. 전자는 게이트웨이·업스트림 소유이고, 후자는 클라이언트·네트워크·서버 침묵 중 하나다. 이 둘을 뭉쳐 "타임아웃"이라고 적으면 조사 방향이 절반이 된다.

---

## 2. curl: 한 요청을 완전한 기록으로 남기기

### 2.1 무엇을 남길지 고르기

| 옵션 | 남는 것 | 크기·가독성 | 쓸 때 |
|------|---------|-------------|--------|
| `-v` | 요청/응답 헤더, 연결 정보(TLS, ALPN) | 작고 읽기 쉬움 | 사람이 눈으로 볼 때 |
| `--trace-ascii` | 헤더 + 본문 + curl 내부 이벤트 전부(ASCII) | 중간 | 티켓 첨부용 원문 |
| `--trace` | 위와 같되 16진 덤프 포함 | 큼 | 바이너리·인코딩 문제 |
| `-w` | 상태·시간·크기 등 수치 | 아주 작음 | 스크립트·비교표 |

실무에서는 셋을 같이 쓴다. 본문은 `--trace-ascii`로, 비교 가능한 수치는 `-w`로, 요약은 `-o /dev/null -D headers.txt`로 남긴다.

### 2.2 `-w '%{json}'`: 기계가 읽는 영수증

`curl` 8.14.1에 `-w '%{json}'`을 주면 한 요청의 수치가 JSON 한 줄로 나온다. 실측에서 200 응답을 받은 요청의 값이다.

```bash
curl -sS "http://127.0.0.1:18080/orders/42?scenario=A" \
  -H 'X-Request-Id: qa-A-0001' -o body.json -w '%{json}\n'
```

```json
{"http_code":200,"exitcode":0,"http_version":"1.1","method":"GET",
 "num_connects":1,"num_headers":7,"num_redirects":0,"num_retries":0,
 "remote_ip":"127.0.0.1","remote_port":18080,
 "size_request":185,"size_header":204,"size_download":152,
 "time_namelookup":0.000016,"time_connect":0.000116,
 "time_starttransfer":0.002049,"time_total":0.019272}
```

(실제 출력은 필드가 60개가 넘는다. 위는 이 글에서 쓰는 항목만 옮긴 것이다.)

이 네 시간값이 타임라인을 만든다.

```text
t=0
  ├─ time_namelookup        DNS 조회 끝
  ├─ time_connect           TCP 연결(그리고 TLS면 time_appconnect) 끝
  ├─ time_starttransfer     첫 바이트 도착 = TTFB. 서버가 계산을 끝낸 시점
  └─ time_total             본문까지 전부 받음
```

- `starttransfer`가 크고 `connect`가 작다 → **서버(또는 업스트림)가 느리다**.
- `connect`가 크다 → 네트워크·DNS·TLS.
- `total - starttransfer`가 크다 → 본문 전송이 느리다(크기·압축·회선).

실측에서 504가 난 요청은 `ttfb=2.002633`, `total=2.014877`이었다. TTFB가 게이트웨이 타임아웃 2초에 정확히 붙어 있다는 사실 자체가 "게이트웨이가 끊었다"는 증거다.

### 2.3 exit code와 status code는 다른 축이다

여기가 스크립트를 조용히 망가뜨리는 지점이다. 502를 세 가지 방식으로 받아 봤다.

| 명령 | `http_code` | `exitcode` | 저장된 본문 |
|------|:---:|:---:|---:|
| `curl -sS ...` (기본) | 502 | **0** | 110 bytes |
| `curl -sS -f ...` | 502 | 22 | **0 bytes** |
| `curl -sS --fail-with-body ...` | 502 | 22 | 110 bytes |

기본 동작에서 curl은 **HTTP 502를 성공(exit 0)으로 반환한다**. 전송 자체는 완료됐기 때문이다. 그래서

```bash
curl -sS "$URL" -o out.json && echo "OK" || echo "FAIL"
```

은 502에서 `OK`를 찍는다. CI 스크립트와 모니터링이 조용히 초록불이 되는 전형적인 경로다. `-f`를 쓰면 22로 실패하지만 본문을 버리고, `--fail-with-body`는 실패 코드와 본문을 함께 남긴다. 장애 조사용 수집 스크립트에는 `--fail-with-body`가 맞다.

`-w`로 상태를 직접 찍는 습관도 같이 들이면 좋다.

```text
plain          code=502 exit=0  size=110
fail           code=502 exit=22 size=0
fail-with-body code=502 exit=22 size=110
```

### 2.4 `--retry`가 증거를 지운다

curl의 `--retry`는 타임아웃과 408·429·500·502·503·504·522·524에서 재시도한다. 문제를 "가려 주는" 대신 **재현의 증거를 지운다**. 같은 시드로 40회를 두 번 돌렸다.

```bash
curl -sS "http://127.0.0.1:18080/orders/42" -H "X-Request-Id: qa-B-$n" \
  -o /dev/null -w "$n,%{http_code},%{exitcode},%{time_total}\n"
```

| 조건 | 최종 상태 | 실패로 보이는 호출 | 서버가 실제로 받은 요청 |
|------|-----------|:---:|---:|
| 재시도 없음 | 200 27 · 502 7 · 504 6 | **13 / 40 (32.5%)** | 40 |
| `--retry 3 --retry-delay 0` | **200 40** | 0 / 40 | **56** |

재시도를 붙이자 40회 전부 200이 됐다. 대신 11개 호출이 조용히 재시도됐고(총 16회), 서버는 클라이언트가 40번 부른 줄 아는 동안 56번 요청을 받았다. 로그만 보면 "정상"이고, 사용자는 여전히 가끔 실패를 겪는다.

반대로 상태 오류는 재시도로 고쳐지지 않는다.

```text
code=422 num_retries=0 exit=0
```

422는 curl의 재시도 대상이 아니다. **전송 오류는 재시도가 숨기고, 상태 오류는 재시도가 건드리지도 않는다.** 그래서 "재시도 후 성공 화면"은 증거가 될 수 없다.

### 2.5 호스트를 고정하는 `--resolve`

스테이징 IP로 같은 호스트를 보내고 싶을 때 `/etc/hosts`를 고치면, 그 사실을 잊고 다음 사람이 다른 결과를 본다. curl은 명령 안에서 해결한다.

```bash
curl -sS "http://api.example.com:18080/orders/42?scenario=F" \
  --resolve api.example.com:18080:127.0.0.1 \
  -H 'X-Request-Id: qa-F-0001' -o /dev/null \
  -w 'code=%{http_code} remote=%{remote_ip}:%{remote_port} url=%{url_effective}\n'
```

```text
code=200 remote=127.0.0.1:18080 url=http://api.example.com:18080/orders/42?scenario=F
```

`Host` 헤더와 TLS SNI는 `api.example.com` 그대로 유지되고, 접속만 로컬로 간다. 재현 절차에 이 한 줄을 넣으면 "그 서버에서 그 호스트로"를 정확히 재현할 수 있다.

### 2.6 `--trace-ascii` + `--trace-time` + `--trace-ids`

헤더와 본문을 시간축과 함께 남기는 조합이다.

```bash
curl -sS "http://127.0.0.1:18080/orders/42?scenario=E" \
  -H 'Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.demo.payload.sig' \
  -H 'Cookie: session=QA-SESSION-VALUE-9931; theme=dark' \
  -H 'X-Request-Id: qa-E-0001' \
  --trace-ascii trace.txt --trace-time --trace-ids -o /dev/null
```

```text
08:40:27.676665 [0-0] => Send header, 236 bytes (0xec)
0000: GET /orders/42?scenario=E HTTP/1.1
0024: Host: 127.0.0.1:18080
0061: Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.demo.payload.sig
009e: Cookie: session=QA-SESSION-VALUE-9931; theme=dark
00d1: X-Request-Id: qa-E-0001
08:40:27.678337 [0-0] <= Recv header, 17 bytes (0x11)
0000: HTTP/1.1 200 OK
08:40:27.678585 [0-0] <= Recv header, 25 bytes (0x19)
0000: X-Request-Id: qa-E-0001
```

`[0-0]`은 `--trace-ids`가 붙인 전송·연결 식별자다. 요청이 여러 개 섞여도 어느 줄이 같은 연결인지 보인다. `--trace-time`의 시각은 **클라이언트 로컬 시간**이다(여기서는 08:40, 서버 로그는 23:40Z). 이 차이는 4.3절에서 다시 다룬다.

한 가지 주의. curl 문서가 직접 경고한다.

> Note that verbose output of curl activities and network traffic might contain sensitive data, including usernames, credentials or secret data content. Be aware and be careful when sharing trace logs with others.

실측 trace 파일은 1,605바이트였고, 그 안에 Bearer 토큰과 세션 쿠키가 그대로 들어 있었다. 첨부 전 마스킹은 선택이 아니다. 3.6절의 스크립트를 trace에도 HAR에도 같은 방식으로 적용한다.

---

## 3. HAR: 브라우저 세션 전체의 기록

curl은 "내가 만든 한 요청"을 증명한다. HAR은 "화면이 실제로 보낸 요청들"을 증명한다. 둘은 대체가 아니라 보완이다.

### 3.1 기록하는 방법

표준 경로는 두 가지다.

- **브라우저**: DevTools → Network → 우클릭 → Save all as HAR with content. (예시. 이 글에서는 실행하지 않았다.)
- **자동화**: Playwright의 컨텍스트 옵션 `record_har_path`. (실측. 아래 코드가 실제로 돌린 것이다.)

```python
ctx = browser.new_context(
    record_har_path="session.har",
    record_har_content="embed",   # 본문까지 파일에 넣는다
    record_har_mode="full",
)
ctx.add_cookies([{"name": "session", "value": "QA-SESSION-VALUE-9931",
                  "domain": "127.0.0.1", "path": "/"}])
page = ctx.new_page()
page.goto("http://127.0.0.1:18080/app")
page.wait_for_function("window.__done === true")   # 페이지가 끝날 때까지
ctx.close()   # 닫을 때 파일이 flush 된다
```

`ctx.close()`를 빠뜨리면 HAR이 비어 있거나 잘린 채로 남는다. 테스트 코드에서 가장 흔한 실수다.

### 3.2 실측 세션 요약

페이지가 주문 조회 6회와 취소 1회를 실행했고, 게이트웨이는 같은 시드로 실패를 섞었다.

| 항목 | 값 |
|------|-----|
| 엔트리 수 | 8 (페이지 1 + API 7) |
| 파일 크기 | 17,811 bytes |
| 502 | 2건 (본문 `text/html`, 110 bytes) |
| 504 | 1건 (본문 `text/html`, `wait` 2,007.89ms) |
| 200 | 5건 |
| 200인데 `X-Request-Id` 없는 응답 | 1건 |

HAR의 힘은 **실패한 요청도 같은 파일에 남는다**는 점이다. 사용자가 "가끔 안 돼요"라고 말할 때 화면에는 성공만 보이지만, HAR에는 실패한 그 요청의 헤더·본문·시각이 그대로 있다.

### 3.3 `timings` 읽기: 504 엔트리 해부

HAR 1.2는 요청-응답 왕복을 구간으로 나눠 기록한다. 실측 504 엔트리의 `timings`다.

```json
"timings": {"dns": -1, "connect": -1, "ssl": -1, "send": 0, "wait": 2007.89, "receive": 42.254}
```

| 필드 | 뜻 | 이 값이 말하는 것 |
|------|-----|-------------------|
| `blocked` | 연결을 기다린 시간(큐) | 필드가 없음 = 제공하지 않음(스펙상 optional) |
| `dns`, `connect`, `ssl` | 이름 해석·TCP·TLS | `-1` = 해당 없음. **연결을 재사용했다** |
| `send` | 요청 전송 | 0ms |
| `wait` | 응답을 기다린 시간 | **2,007.89ms — 게이트웨이 2초 타임아웃에 붙음** |
| `receive` | 본문을 읽은 시간 | 42.25ms |

`dns=-1, connect=-1`이 "이 요청은 새 연결을 만들지 않았다"는 증거가 된다. 브라우저가 연결을 재사용하는 동안 게이트웨이가 2초를 기다렸다는 뜻이므로, "네트워크가 느려서"라는 추측은 바로 배제된다.

### 3.4 스펙 검증: HAR이 맞는지 확인하는 최소 검사

HAR 1.2는 `entry.time`이 `timings`의 합(값이 -1인 항목 제외)과 같아야 한다고 규정한다. `send`, `wait`, `receive`는 필수이고 음수가 될 수 없다. 실측 파일을 검사한 결과다.

```text
version: 1.2 | creator: {'name': 'Playwright', 'version': '1.65.1'}
entries: 8 | pages: 1
entries missing required fields: none
time != sum(timings >= 0) beyond 1ms: none
```

필수 필드 누락 0건, 합계 불일치 0건이었다(1ms 허용 오차 기준). 이 검사를 습관으로 만들면 "HAR이 열리지 않는다"는 티켓을 절반으로 줄일 수 있다. 검사 스크립트는 부록에 있다. 직접 만든 HAR이나 프록시가 만든 HAR은 반올림 때문에 1~2ms 차이가 나기도 하므로, **정확 일치가 아니라 허용 오차로 판정**해야 한다.

### 3.5 재생: 32.5%의 우연을 100%의 재현으로

HAR의 가장 실무적인 용도는 테스트에서 **네트워크를 고정**하는 것이다. Playwright는 `route_from_har`로 요청을 기록된 응답으로 대체한다.

```python
ctx = browser.new_context()
ctx.route_from_har("session_sanitized.har", not_found="abort")
page = ctx.new_page()
page.goto("http://127.0.0.1:18080/app")   # 서버는 꺼져 있어도 된다
```

실측: 서버를 모두 내린 상태에서 같은 페이지를 10회 실행했다.

```text
run  1 502 200 200 200 200 502 504  (105ms)
run  2 502 200 200 200 200 502 504  (75ms)
run  3 502 200 200 200 200 502 504  (67ms)
...
run 10 502 200 200 200 200 502 504  (60ms)
```

10회 모두 같은 시퀀스, 같은 실패 위치다. 라이브에서는 32.5% 확률로만 보이던 실패가 **테스트에서는 항상 재현**된다. 이제 개발자는 고치고, QA는 같은 파일로 회귀를 확인한다.

그런데 여기에 함정이 있다. **재생은 타이밍을 고정하지 않는다.** 라이브의 504는 2,050ms가 걸렸지만, 재생 세션 전체(8 엔트리)는 60~105ms에 끝났다. HAR 재생은 녹화된 상태 코드와 본문을 즉시 돌려줄 뿐, 2초의 지연을 다시 만들지 않는다. 그래서

- 상태·본문·헤더 의존 버그 → HAR 재생으로 **완전 재현**된다.
- 타임아웃·경합·순서 의존 버그 → HAR 재생으로는 **재현되지 않는다**. 이쪽은 서버에 지연을 주는 별도 하네스가 필요하다.

이 구분을 모르면 "HAR로 재현했는데 테스트에서는 통과한다"는 혼란이 생긴다.

### 3.6 HAR에는 비밀이 들어 있다

HAR 스펙은 첫 문단에서 이렇게 경고한다.

> Notice that resulting HAR file can contain privacy & security sensitive data and user-agents should find some way to notify the user of this fact before they transfer the file to anyone else.

실측 파일에도 세션 쿠키 값이 요청 헤더와 `cookies` 배열 양쪽에 들어 있었다. 구조를 유지한 채 값만 마스킹하는 스크립트를 돌린 결과다.

| 항목 | 마스킹 건수 |
|------|:---:|
| 민감 헤더(`cookie`, `authorization`, `x-api-key` 등) | 8 |
| 쿠키 객체의 `value` | 8 |
| 민감 쿼리 파라미터 | 0 |
| 본문 내 JWT 패턴 | 0 |

```text
secret occurrences: raw=1 sanitized=0
sizes: raw=17,811 bytes -> sanitized=25,816 bytes
```

값만 바꾸고 `headersSize`·`bodySize`는 그대로 두었기 때문에 재생과 타이밍 분석은 계속 동작한다. 파일이 오히려 커진 것은 들여쓰기 때문이니, 크기로 마스킹 여부를 판단하면 안 된다. 확인은 **원래 비밀 문자열이 0건인지 grep**으로 한다.

---

## 4. 추적 로그: 요청 하나를 시스템 전체에서 찾기

curl과 HAR은 클라이언트 쪽 증거다. 개발자가 필요한 것은 "그 요청이 서버에서 무엇을 했는가"이고, 그 연결고리가 요청 ID와 trace ID다.

### 4.1 traceparent 한 줄

W3C Trace Context의 `traceparent`는 55자 고정 형식이다.

```text
00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01
```

| 구간 | 이 값에서 | 길이 |
|------|-----------|------|
| version | `00` | 2 hex |
| trace-id | `4bf92f3577b34da6a3ce929d0e0e4736` | 32 hex |
| parent-id | `00f067aa0ba902b7` | 16 hex |
| trace-flags | `01` (sampled) | 2 hex, 생략 가능 |

하이픈까지 합쳐 55자다. 스펙은 55자보다 짧은 헤더는 파싱하지 말고 새 트레이스를 시작하라고 규정한다.

실측에서 이 헤더를 그대로 보내고 서버 로그에서 같은 trace ID를 찾았다.

```bash
curl -sS "http://127.0.0.1:18080/orders/42?scenario=G" \
  -H "traceparent: 00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01" \
  -H 'X-Request-Id: qa-G-0001' -o /dev/null
```

```text
{"ts": "2026-11-29T23:40:28", "req_id": "qa-G-0001",
 "trace_id": "4bf92f3577b34da6a3ce929d0e0e4736",
 "method": "GET", "path": "/orders/42?scenario=G", "status": 200,
 "upstream_ms": 0.8, "fault": "ok"}
```

이제 티켓에 trace ID 한 줄만 적어도 개발자는 전체 분산 추적에서 그 요청을 바로 연다. **재현 절차보다 강한 것이 이 식별자**다.

### 4.2 요청 ID가 끊기는 지점

문제는 모든 응답이 ID를 돌려주지 않는다는 것이다. 40회 중 **7건의 200 응답에 `X-Request-Id` 헤더가 없었다**. 클라이언트 기준으로는 이렇게 확인한다.

```bash
curl -sS "$URL" -o /dev/null -w 'rid=[%header{x-request-id}] code=%{http_code}\n'
```

```text
rid=[] code=200
```

헤더가 없으면 `[]`로 비어 나온다. 이 상태에서는 사용자가 겪은 실패를 서버 로그와 맞출 방법이 없다. 여기서 HAR이 힘을 발휘한다. 실측 HAR의 해당 엔트리는 **요청 헤더에 `X-Request-Id: ui-2`가 남아 있고 응답 헤더에는 없다**. 즉 "클라이언트는 보냈는데 응답에서 사라졌다"는 사실이 파일로 증명된다. 원인은 게이트웨이의 헤더 전달 누락이고, 수정 대상이 명확해진다.

정리하면 역할이 이렇게 나뉜다.

```text
클라이언트 curl   내가 보낸 요청의 원문과 수치
브라우저 HAR      화면이 보낸 요청들, 실패 포함, 헤더 누락 증명
서버 로그         요청 ID / trace ID로 본 처리 결과
세 개가 같은 ID로 이어질 때 비로소 "재현"이 아니라 "설명"이 된다
```

### 4.3 시계와 시간대를 맞춰라

같은 순간을 두 파일이 다르게 적는다.

```text
trace (클라이언트 로컬)   08:41:33.933821
server log (UTC)         2026-11-29T23:41:33Z
```

9시간 차이지만 같은 사건이다. 티켓에 시각을 적을 때 시간대를 빼면, 로그를 뒤지는 사람이 9시간 엉뚱한 구간을 본다. 실무 규칙 두 개면 충분하다.

- 수집하는 쪽은 **UTC와 로컬을 함께** 적는다(`date -u`, `date`).
- 서버 로그는 가능하면 UTC ISO 8601(`...Z`)로 남기고, 리포트에는 "로그는 UTC"라고 한 줄 쓴다.

### 4.4 게이트웨이 오류 페이지가 JSON 클라이언트를 죽인다

실측에서 502와 504의 `Content-Type`은 `text/html`이었고, 본문은 게이트웨이가 만든 HTML 오류 페이지였다.

```html
<html><head><title>504 Gateway Time-out</title></head>...
```

애플리케이션 오류(422)만 `application/problem+json`이고, 게이트웨이 오류는 스키마 밖이다. 클라이언트가 응답을 무조건 `response.json()`으로 파싱하면 502에서 `Unexpected token '<'`가 나고, 그 오류가 원래 상태 코드를 덮는다. 리포트에는 "JSON 파싱 오류"로 적히고, 개발자는 API 로직을 보다가 시간을 버린다.

그래서 수집 절차에 한 줄을 넣는다.

```text
상태 코드를 먼저 기록하고, 본문 파싱은 그다음이다.
Content-Type이 application/problem+json이 아니면 게이트웨이 오류로 분류한다.
```

---

## 5. 버그 리포트 템플릿

증거를 모았으면 형식이 중요하다. 받는 사람이 **5분 안에 같은 실패를 다시 볼 수 있으면** 좋은 리포트다. 실측 데이터로 채운 예다.

```markdown
## [API][주문] 취소 요청이 502/504로 간헐 실패 (13/40)

### 환경
- 서비스: order-api (게이트웨이 경유)
- 클라이언트: curl 8.14.1 / 웹 UI Chromium 159
- 시각: 2026-11-30 08:39 KST (= 2026-11-29T23:39Z)
- trace: 4bf92f3577b34da6a3ce929d0e0e4736

### 재현 절차
1. 아래 명령을 그대로 실행한다(호스트 고정 포함).
   curl -sS "http://api.example.com/orders/42" \
     --resolve api.example.com:443:<staging-ip> \
     -H "X-Request-Id: qa-$(date +%s)" -o /dev/null \
     -w '%{http_code} %{time_total}\n'
2. 40회 반복한다.
3. 관찰: 200 27회, 502 7회, 504 6회. 재현율 13/40 (32.5%).

### 기대 / 실제
- 기대: 200 + application/json
- 실제: 502/504 + text/html (게이트웨이 오류 페이지), X-Request-Id는 응답에 존재

### 증거
- trace_raw.txt  : 요청 원문(마스킹 전, 내부 보관)
- trace_redacted.txt : 첨부용
- session.har    : 8 엔트리, 실패 3건 포함(마스킹 완료)
- gateway.log    : 요청 ID·trace ID·upstream_ms

### 영향 / 우회
- 결제 취소 화면에서 사용자에게 "알 수 없는 오류"로 표시된다.
- 재시도하면 90%는 성공하지만, 재시도는 전송 오류만 가린다(422는 재시도 안 됨).
```

### 5.1 항목별로 무엇을 증명하는가

| 항목 | 없으면 생기는 일 |
|------|------------------|
| 재현율 n/N | "가끔"으로 남아 우선순위를 못 정한다 |
| 실행한 명령 원문 | 다른 사람이 다른 조건으로 시도한다 |
| 상태 코드 + Content-Type | 게이트웨이 오류를 앱 오류로 오해한다 |
| trace/request ID | 서버 로그에서 그 요청을 못 찾는다 |
| 시간대 명시 | 9시간 어긋난 로그를 본다 |
| 마스킹한 증거 파일 | 보안 검토에서 첨부가 반려된다 |

### 5.2 리포트에 쓰면 안 되는 것

- 성공 화면 스크린샷만 (실패의 증거가 아니다)
- 재시도 후 성공했다는 사실만 (재시도가 증거를 지운다)
- "가끔", "종종", "몇 번 해보니" (횟수를 모르면 확률을 모른다)
- 마스킹하지 않은 HAR·trace (세션 쿠키가 그대로 들어 있다)

---

## 6. 증거 수집 도구 비교

| 도구 | 잡는 것 | 못 잡는 것 | 비용 |
|------|---------|-------------|------|
| `curl -v` / `--trace-ascii` | 요청·응답 원문, 헤더, 본문 | 화면이 보낸 다른 요청들 | 낮음 |
| `curl -w` | 시간·크기·상태 수치 | 본문 내용 | 매우 낮음 |
| 브라우저 HAR | 세션 전체, 실패 포함, 순서 | 재생 시 타이밍, 서버 내부 | 낮음 |
| `traceparent` + 서버 로그 | 요청의 서버 처리 경로 | 네트워크 구간 | 중간(계측 필요) |
| 프록시(mitmproxy 등) | 앱 코드 수정 없이 전 구간 | TLS 핀닝 환경, 설정 비용 | 중간 |
| `tcpdump` | 패킷 수준 재전송·RST | 애플리케이션 의미 | 높음 |

실무 순서는 보통 이렇다. **`curl`로 한 요청을 잡고 → 브라우저 HAR로 세션을 확인하고 → trace ID로 서버 로그를 연다.** 패킷 분석은 그 뒤에도 설명이 안 될 때 간다.

---

## 7. 체크리스트

### 수집 전

- [ ] 재현율을 먼저 잰다(최소 20~40회). 1회 성공은 증거가 아니다.
- [ ] 같은 요청을 다른 리소스 ID로 한 번 더 보낸다(상태 축).
- [ ] 게이트웨이·클라이언트 타임아웃 값을 확인하고 둘을 구분해 기록한다.
- [ ] 시각을 UTC와 로컬로 함께 적는다.

### 수집 중

- [ ] `--fail-with-body`로 상태 코드와 본문을 함께 받는다.
- [ ] `-w '%{json}'` 또는 `%{http_code} %{exitcode} %{time_total}`을 남긴다.
- [ ] `--trace-ascii`에 `--trace-time`·`--trace-ids`를 붙인다.
- [ ] `traceparent` 또는 `X-Request-Id`를 보내고 **응답에도 있는지** 확인한다.
- [ ] HAR은 컨텍스트를 닫아 flush하고, 엔트리 수를 확인한다.
- [ ] Content-Type을 기록한다(게이트웨이 오류는 대개 `text/html`).

### 제출 전

- [ ] Authorization·Cookie·토큰·쿠키 값을 마스킹하고, 원래 문자열이 0건인지 grep한다.
- [ ] HAR 불변식(`time` = `timings` 합)을 검사한다.
- [ ] 증거 파일마다 "이 파일이 무엇을 증명하는지" 한 줄을 붙인다.
- [ ] 재현 명령을 **복사해서 그대로 실행**해 본다.
- [ ] 재현율과 시도 횟수를 숫자로 적는다.

---

## 8. 마무리

이 글의 결론은 도구 목록이 아니다. **재현이란 "같은 실패를 다른 사람이 다시 보게 만드는 것"** 이고, 그를 위해서는 세 가지가 필요하다.

1. **확률을 숫자로** — 40회 중 13회, 32.5%. 이 한 줄이 "가끔"을 없앤다.
2. **조건을 명령으로** — `--resolve`, 시드, 리소스 ID, 타임아웃 값. 말로 된 조건은 재현되지 않는다.
3. **증거를 파일로** — trace, HAR, 로그가 같은 ID로 이어져야 개발자가 5분 안에 원인에 닿는다.

그리고 도구마다 못 잡는 것이 있다는 사실을 알고 써야 한다. HAR 재생은 상태를 고정하지만 타이밍은 고정하지 않고, `--retry`는 실패를 숨기며, curl은 HTTP 502를 성공으로 반환한다. 이 경계를 알고 있으면 "재현이 안 됩니다" 대신 "이 조건에서 32.5% 재현되고, 여기 증거가 있습니다"라고 말할 수 있다.

---

## 참고한 1차 자료

- curl man page — `--trace-ascii`, `--trace-time`, `--trace-ids`, `--write-out`, `--resolve`, `--retry`, `--fail-with-body`: https://curl.se/docs/manpage.html
- HTTP Archive (HAR) 1.2 Spec — 객체 구조, `timings` 정의, `time` 합계 규칙, 민감정보 경고: http://www.softwareishard.com/blog/har-12-spec/
- RFC 9110 HTTP Semantics — 422(§15.5.21), 502(§15.6.3), 504(§15.6.5): https://www.rfc-editor.org/rfc/rfc9110.html
- RFC 9457 Problem Details for HTTP APIs — `type`·`title`·`status`·`detail`·`instance`: https://www.rfc-editor.org/rfc/rfc9457.html
- W3C Trace Context — `traceparent` 형식과 55자 규칙: https://www.w3.org/TR/trace-context/
- Playwright Mock APIs — HAR 기록(`record_har_path`)과 재생(`route_from_har`): https://playwright.dev/python/docs/mock

---

## 부록: 실측 환경과 스크립트

| 파일 | 역할 |
|------|------|
| `src/app.py` | 업스트림 주문 API(18081). 주문 42는 422, 43은 200 |
| `src/gateway.py` | 시드 고정 장애 주입 게이트웨이(18080). JSONL 로그 |
| `run_lab.sh` | A~G 단계: 단일 요청, 40회 탐색, 재시도 비교, 타임아웃, trace, resolve, traceparent |
| `run_fail.sh` | 502 처리 방식(-f/--fail-with-body), 422 재시도, 시계 비교 |
| `run_har.sh` | HAR 기록·검증·마스킹·재생 10회 |
| `src/redact.py` | trace/로그 마스킹 |
| `src/redact_har.py` | HAR 구조 보존 마스킹 |
| `src/validate_har.py` | HAR 1.2 불변식 검사 |
| `src/replay_har.py` | `route_from_har` 재생 |

장애 주입은 고정 시드(20261130)를 쓰므로 서버를 다시 띄우면 같은 순서가 재현된다. 실제 장애에서는 시드 대신 **요청 ID와 시각**이 그 역할을 한다.
