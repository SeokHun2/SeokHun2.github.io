---
title: "HTTP/1.1 Keep-Alive, HTTP/2 멀티플렉싱, HTTP/3 QUIC로 본 연결 재사용과 HOL 블로킹"
excerpt: "같은 서버, 같은 12개 요청인데 어떤 설정에서는 317ms, 어떤 설정에서는 631ms가 나옵니다. HTTP/1.1의 순서 보장과 6개 연결 한도, HTTP/2의 스트림 멀티플렉싱, HTTP/3의 QUIC 스트림 독립성을 로컬 하네스에서 직접 측정하고, 지금 이 연결이 실제로 무슨 프로토콜인지 curl·ss로 확인하는 절차를 정리합니다."
categories: [Network]
tags: [HTTP, HTTP2, HTTP3, QUIC, HOL블로킹, keep-alive, curl, ss, 성능분석]
permalink: /network/http-keepalive-h2-h3-hol-blocking/
toc: true
toc_sticky: true
date: 2026-11-29 08:30:00 +0900
---

## 들어가며

같은 서버, 같은 응답 시간(요청당 300ms)으로 12개 요청을 동시에 보냈다. 같은 12개 요청인데도 연결 방식에 따라 전체 완료 시간이 317ms에서 631ms까지 벌어졌다.

| 조건 | 실제 TCP 연결 수 | 전체 완료 시간 |
|------|:---:|---:|
| HTTP/1.1, 연결 6개까지 (브라우저 기본 동작) | 6 | **631ms** |
| HTTP/1.1, 연결 12개 | 12 | 342ms |
| HTTP/2, 연결 1개 | 1 | **317ms** |
| HTTP/3, 연결 1개 | 1 | 321ms |

차이를 만든 것은 프로토콜 자체의 빠르기보다, 동시에 몇 개의 요청이 실제로 처리 중일 수 있느냐다. HTTP/1.1은 한 연결에 요청을 하나씩만 흘려보내서 동시성을 만들려면 연결을 늘리는 수밖에 없는데, 브라우저는 그 연결을 오리진(origin)당 6개로 제한한다. 그래서 12개 요청은 6개씩 두 물결이 되고, 물결 사이에 300ms가 한 번 더 붙는다.

여기서는 그 차이를 세 층으로 나눠 본다.

```text
[1] HTTP/1.1   연결 재사용은 되지만 동시성은 없다
               응답 순서 보장 -> 앱 계층 HOL, 6연결 우회

[2] HTTP/2     스트림 멀티플렉싱으로 앱 계층 HOL 제거
               남는 것은 TCP의 바이트 순서 -> 전송 계층 HOL

[3] HTTP/3     QUIC 스트림은 서로 독립
               손실 1건이 다른 스트림을 막지 않는다
```

원리를 확인하려고 로컬에 TLS/QUIC 서버를 띄우고 `curl`로 직접 측정했다. 따로 밝히지 않은 수치는 모두 아래 환경에서 나온 실측값이고, 공개 인터넷에서 잰 수치만 따로 표시했다.

| 항목 | 값 |
|------|-----|
| 서버 | Hypercorn(ASGI) — TLS 1.3 TCP 8443 + QUIC 8443(UDP), 자체 서명 인증서 |
| 클라이언트 | curl 8.14.1 (nghttp2 1.64.0, nghttp3 1.8.0, OpenSSL 3.5.7) |
| 런타임 | Python 3.12.16, HTTP/3 서버는 aioquic 기반 Hypercorn QUIC 바인드 |
| 대상 | `127.0.0.1` 루프백. RTT는 사실상 0이고, "네트워크 지연"은 서버 처리 지연(300ms)과 사용자 공간 릴레이(300ms 정지·데이터그램 손실)로 통제했다 |
| 외부 비교 | `https://www.cloudflare.com/` 3회 반복 |
| 하네스 | 8절의 서버·릴레이 스크립트 |

측정값은 시나리오당 2~3회 반복했고, 표에는 대표값과 흔들린 범위를 함께 적었다.

## 1. 세 프로토콜을 "연결"이라는 축으로 다시 보기

| | HTTP/1.1 (RFC 9112) | HTTP/2 (RFC 9113) | HTTP/3 (RFC 9114) |
|---|---|---|---|
| 전송 | TCP + TLS(선택) | TCP + TLS(실질 필수) | QUIC(UDP 위, TLS 1.3 내장) |
| 다중화 단위 | 없음 (메시지 1개 = 연결 1개) | 스트림(프레임) | 스트림(QUIC 스트림) |
| 앱 계층 HOL | **있음** (응답 순서 보장) | 없음 | 없음 |
| 전송 계층 HOL | 있음 | **있음** (TCP) | **없음** (스트림 독립) |
| 연결 수립 | TCP 1 RTT + TLS 1~2 RTT | 동일 | QUIC 1 RTT (재방문 0-RTT) |
| 헤더 압축 | 없음 | HPACK | QPACK |
| 흐름 제어 | 없음 | 스트림·연결 단위 (초기 65,535바이트) | 스트림·연결 단위 |
| 발견 경로 | 그냥 붙는다 | ALPN `h2` | ALPN `h3`, Alt-Svc·HTTPS RR |

표만 보면 "3이 제일 좋다"로 끝나지만, 실무에서 문제가 되는 지점은 표의 마지막 줄인 발견 경로다. 지금 이 연결이 정말 h2/h3인지 확인하지 않고 하는 최적화는 추측에 가깝다. 그 확인 절차는 5절에서 다룬다.

## 2. HTTP/1.1의 Keep-Alive는 재사용일 뿐 동시성은 주지 않는다

### 2.1 영속 연결의 규칙

HTTP/1.1은 연결을 매번 새로 열지 않는다. RFC 9112 §9.3은 이렇게 시작한다.

> HTTP/1.1 defaults to the use of "persistent connections", allowing multiple requests and responses to be carried over a single connection.

keep-alive는 따로 켜는 옵션이 아니라 기본값이라서, 연결을 끊으려면 `Connection: close`를 명시해야 하고 영속 연결을 지원하지 않는 서버는 1xx를 제외한 모든 응답에 `close`를 붙여야 한다. 하지만 영속 연결이 약속하는 것은 연결이 살아 있는 동안 재사용한다는 것뿐이어서, 연결 하나가 동시에 처리할 수 있는 요청은 여전히 1개다.

```text
HTTP/1.0  (요청마다 연결)
  r1: [TCP+TLS handshake][ GET ][ 200 ][ FIN ]
  r2: [TCP+TLS handshake][ GET ][ 200 ][ FIN ]

HTTP/1.1  (영속 연결, 기본값)
  c1: [TCP+TLS][ GET ][ 200 ][ GET ][ 200 ][ GET ][ 200 ] ...
```

지난 글 [「TIME_WAIT은 왜 60초를 기다리는가」](/network/time-wait-and-port-exhaustion/)에서 다룬 문제가 여기서 바로 이어진다. 연결을 재사용하면 TIME_WAIT 소켓이 줄고 핸드셰이크도 사라지지만, 동시성까지 얻지는 못한다.

### 2.2 파이프라이닝: 순서 보장이 만든 앱 계층 HOL

HTTP/1.1에는 응답을 기다리지 않고 요청을 연달아 보내는 파이프라이닝이라는 기능이 있는데, RFC 9112 §9.3.2의 한 문장이 이 기능의 수명을 결정했다.

> A server MAY process a sequence of pipelined requests in parallel if they all have safe methods, but it MUST send the corresponding responses in the same order that the requests were received.

서버가 병렬로 처리하더라도 응답은 요청 순서대로 내보내야 하므로, 앞의 요청이 느리면 뒤의 빠른 응답이 줄을 서서 기다린다. MDN도 파이프라이닝이 사장된 이유로 "pipelining is subject to the head-of-line blocking"을 꼽는다.

같은 연결에 1000ms 걸리는 요청(`/slow`)과 1ms에 끝나는 요청(`/fast`)을 함께 보내 직접 확인했다.

| 조건 | `/slow` 완료 | `/fast` 완료 |
|------|------------:|------------:|
| HTTP/1.1, 연결 1개 (순차 전송) | 1,007ms | **1,008ms** |
| HTTP/1.1, 연결 2개 | 1,007ms | 6.1ms |
| HTTP/2, 연결 1개 | 1,006ms | **4.9ms** |
| HTTP/3, 연결 1개 | 1,010ms | 6.6ms |

HTTP/1.1에서 `/fast`를 조금이라도 빨리 끝내려면 연결을 하나 더 여는 수밖에 없다. 표의 두 번째 줄과 세 번째 줄이 바로 그 차이다.

### 2.3 그래서 브라우저는 오리진당 6개를 연다

MDN의 *Connection management in HTTP/1.x*는 이렇게 적는다.

> As an HTTP/1.x connection is serializing requests ... browsers open several connections to each domain, sending parallel requests. Default was once 2 to 3 connections, but this has now increased to a more common use of 6 parallel connections.

페이지에 리소스가 12개면 브라우저는 6개 연결로 두 물결을 만드는데, 측정 결과도 정확히 그 모양이었다.

| 시나리오 (요청당 300ms) | 동시 처리 | 연결 수 | 완료 |
|------|:---:|:---:|---:|
| HTTP/1.1, 연결 1개, 6요청 | 1 | 1 | **1,822ms** |
| HTTP/1.1, 연결 6개, 6요청 | 6 | 6 | 319ms |
| HTTP/2, 연결 1개, 6요청 | 6 | 1 | 316ms |
| HTTP/3, 연결 1개, 6요청 | 6 | 1 | 320ms |
| HTTP/1.1, 연결 6개, 12요청 | 6 | 6 | **631ms** |
| HTTP/1.1, 연결 12개, 12요청 | 12 | 12 | 342ms |
| HTTP/2, 연결 1개, 12요청 | 12 | 1 | **317ms** |
| HTTP/3, 연결 1개, 12요청 | 12 | 1 | 321ms |

```text
HTTP/1.1, 12 requests, 6 connections per origin
  conn1  r1  [====]  r7  [====]
  conn2  r2  [====]  r8  [====]
  conn3  r3  [====]  r9  [====]
  conn4  r4  [====]  r10 [====]
  conn5  r5  [====]  r11 [====]
  conn6  r6  [====]  r12 [====]
             |-- 300 --|-- 300 --|   -> 600ms+

HTTP/2 (or HTTP/3), 12 requests, 1 connection
  conn1  r1..r12 [====]
                 |-- 300 --|          -> 300ms+
```

"6개 연결이면 충분하다"는 말은 동시에 필요한 요청이 6개 이하일 때만 맞다. 이미지·JS·API 호출이 섞인 페이지에서 7번째 요청은 이미 열린 연결이 빌 때까지 커넥션 풀에서 기다린다. 사용자는 이때 "서버가 느리다"고 느끼지만, 서버는 아직 그 요청을 받지도 않았다.

숨은 비용도 하나 있다. 연결을 6개 열면 핸드셰이크도 6번 해야 한다. 공개 인터넷에서는 연결당 TLS 핸드셰이크에 RTT가 1회 이상 들기 때문에 6개 연결이면 최소 6 RTT가 동시에 나가고, 그만큼 CPU·메모리·TIME_WAIT도 6배가 된다.

### 2.4 재사용은 실제로 되는가

연결 재사용을 확인하는 가장 싼 방법은 `curl -w`의 `num_connects`로, 새 연결을 만들었으면 1, 재사용했으면 0이 찍힌다.

```bash
curl -sS -k --http2 -o /dev/null \
  -w 'num_connects=%{num_connects} appconnect=%{time_appconnect} total=%{time_total}\n' \
  https://127.0.0.1:8443/fast https://127.0.0.1:8443/fast \
  https://127.0.0.1:8443/fast https://127.0.0.1:8443/fast
```

```text
num_connects=1 appconnect=0.004321 total=0.005933
num_connects=0 appconnect=0.000000 total=0.001199
num_connects=0 appconnect=0.000000 total=0.000613
num_connects=0 appconnect=0.000000 total=0.000623
```

첫 요청만 TLS 핸드셰이크(4.3ms)를 하고 그 뒤는 0.6~1.2ms로 끝난다. 서버 쪽에서도 교차 확인했는데, 클라이언트 포트가 곧 연결 식별자라서 응답 헤더에 `프로토콜:클라이언트포트`를 넣고 한 연결로 3번 요청하면 같은 값이 나와야 한다.

```text
x-served-by: 2:49718
x-served-by: 2:49718
x-served-by: 2:49718
```

재사용이 깨지는 조건도 쟀다. 서버가 응답에 `Connection: close`를 붙이면 20개 요청이 그대로 20개 연결이 된다.

| 시나리오 (20개 순차 요청) | 연결 수 | 전체 시간 |
|------|:---:|---:|
| HTTP/1.1, 기본(영속) | **1** | 21.2ms |
| HTTP/1.1, `Connection: close` | **20** | 54.2ms |
| HTTP/2 | 1 | 24.0ms |
| HTTP/3 | 1 | 37.2ms |

루프백이라 핸드셰이크가 1ms 수준인데도 20개 연결로 늘어나자 시간이 2.5배가 됐다. RTT가 30ms인 구간이라면 이 차이는 20 RTT, 즉 600ms가 된다.

`Connection: close`가 실무에서 문제를 만드는 전형적인 경우는 세 가지다.

- 로드밸런서가 `Connection: close`를 내려보내 클라이언트 재사용을 막는 경우
- 애플리케이션이 응답 헤더를 직접 조작해 keep-alive를 꺼 버린 경우
- idle 타임아웃이 짧아 재사용 직전에 서버가 연결을 닫는 경우(재요청이 필요한 race)

마지막 경우는 HTTP/2에서도 똑같이 생겨서, 닫히는 순간과 요청이 겹치면 `GOAWAY`(RFC 9113 §6.8)를 받고 재시도해야 한다.

## 3. HTTP/2: 연결 하나에 여러 대화를 얹는다

### 3.1 프레임과 스트림

HTTP/2는 메시지를 텍스트 대신 프레임으로 쪼개고, 요청/응답 쌍마다 스트림을 하나씩 배정해 한 연결 안에 번갈아 끼워 보낸다(인터리브). RFC 9113의 도입부는 그 효과를 이렇게 설명한다.

> Multiplexing of requests is achieved by having each HTTP request/response exchange associated with its own stream. Streams are largely independent of each other, so a blocked or stalled request or response does not prevent progress on other streams.

`curl -v`로 보면 스트림 ID가 그대로 찍히는데, 클라이언트가 시작하는 스트림 ID는 1부터 홀수로 증가한다.

```bash
curl -sS -k --http2 --parallel --parallel-max 2 -o /dev/null -o /dev/null -v \
  https://127.0.0.1:8443/slow?ms=200 https://127.0.0.1:8443/fast
```

```text
* [HTTP/2] [1] OPENED stream for https://127.0.0.1:8443/slow?ms=200
* [HTTP/2] [1] [:path: /slow?ms=200]
* [HTTP/2] [3] OPENED stream for https://127.0.0.1:8443/fast
* [HTTP/2] [3] [:path: /fast]
```

연결은 1개, 스트림은 2개(1과 3)다. 같은 조건을 HTTP/1.1로 보내면 연결부터 갈린다.

```text
* Connected to 127.0.0.1 (127.0.0.1) port 8443
> GET /slow?ms=200 HTTP/1.1
* Connected to 127.0.0.1 (127.0.0.1) port 8443
> GET /fast HTTP/1.1
```

`Connected to`가 두 번 나오는 것은 요청마다 연결을 하나씩 썼다는 뜻이다.

### 3.2 흐름 제어와 동시성 한도는 "공짜"가 아니다

멀티플렉싱을 켜면 두 가지 제약을 함께 관리해야 한다.

| 제약 | 기본값·규칙 | 실무에서 보이는 증상 |
|------|-------------|----------------------|
| `SETTINGS_MAX_CONCURRENT_STREAMS` | "Initially, there is no limit", 권장치는 100 이상 (RFC 9113 §6.5.2) | 서버·프록시가 낮게 잡으면(예: 20) 그 이상은 스트림 대기. 프록시 뒤에서 특히 흔하다 |
| 흐름 제어 윈도 | 스트림·연결 각각 초기 **65,535바이트** (RFC 9113 §6.9.2) | 큰 응답이 중간에 멈춘 것처럼 보인다. `WINDOW_UPDATE`가 안 오는 쪽이 범인 |
| 우선순위 | RFC 7540의 트리 우선순위는 RFC 9113에서 폐기, RFC 9218(Extensible Prioritization)로 이동 | "중요한 JS가 이미지에 밀린다"는 튜닝이 예전 문서대로 동작하지 않는다 |

흐름 제어는 QA에서 자주 오해하는 부분이다. "HTTP/2로 바꿨더니 대용량 다운로드가 느려졌다"는 리포트의 상당수는 프로토콜 자체보다 수신 측 윈도 갱신 문제다. 스트림 하나에 65,535바이트만 허용되므로, 애플리케이션이 본문을 다 읽고 나서야 윈도를 갱신하는 구현이면 왕복마다 64KB씩만 흐른다.

### 3.3 앱 계층 HOL은 사라지고, 전송 계층 HOL이 남는다

HTTP/2는 2.2절의 문제를 없애서, 느린 응답과 빠른 응답이 같은 연결에서 서로를 막지 않는다. 그런데 TCP는 여전히 단일 바이트 스트림이다. 패킷 하나가 유실되면 커널은 순서를 지켜야 하므로 그 뒤에 도착한 바이트를 애플리케이션에 넘기지 못한다.

이 상황은 사용자 공간 릴레이로 재현했다. 서버가 8×64KB를 30ms 간격으로 흘려보내는 응답(`/stream`)과 즉시 끝나는 응답(`/fast`)을 한 연결에 동시에 요청하고, 첫 큰 덩어리가 지나갈 때 릴레이가 300ms 동안 전달을 멈추게 했다.

| 조건 (같은 300ms 정지/손실 1건) | `/fast` 완료 | `/stream` 완료 |
|------|------------:|--------------:|
| B1. TCP 릴레이, 정지 없음 (대조군) | 10.3ms | 255.3ms |
| C1. TCP 릴레이, 300ms 정지 | **309.9ms** | 310.4ms |
| D1. UDP 릴레이, 손실 없음 (대조군) | 13.3ms | 270.0ms |
| E1. UDP 릴레이, 큰 데이터그램 1개 손실 | **10.4ms** | 262.7ms |

3회 반복해도 결론은 같았다. `/fast`는 C1에서 307.7~309.0ms로 정지 시간만큼 그대로 밀렸고, E1에서는 8.5~13.1ms로 대조군과 구분되지 않았다. 스트림이 12개든 100개든 TCP 위에서는 이 줄서기가 남는다.

```text
packet #1 of stream A is lost

TCP: one ordered byte stream
  wire   [A1 LOST][A2][B1][A3][B2]
  kernel holds A2,B1,A3,B2 in the receive buffer
  app    stream B waits for A1 to be retransmitted

QUIC: independent streams inside packets
  dgram  [A1 LOST][A2][B1][A3][B2]
  app    B1, B2 are delivered immediately
  app    only stream A waits for the retransmission
```

"HTTP/2는 앱 계층 HOL을 풀었지만 전송 계층 HOL은 남는다"는 말이 실제로는 이런 모습이다. 3G·LTE·Wi-Fi 경계처럼 손실이 흔한 구간에서 h2의 이득이 기대만큼 안 나오는 이유도 여기에 있다.

## 4. HTTP/3의 QUIC는 전송 계층의 줄서기를 없앤다

### 4.1 UDP 위의 스트림, 그리고 RFC가 직접 말하는 이점

HTTP/3는 TCP 대신 QUIC(RFC 9000) 위에서 동작하는데, QUIC는 TCP처럼 바이트 스트림 하나를 주는 대신 스트림 여러 개를 제공한다.

> QUIC does not provide any means of ensuring ordering between bytes on different streams. (RFC 9000 §2)

같은 문서는 그 이점을 이렇게 요약한다.

> One of the benefits of QUIC is avoidance of head-of-line blocking across multiple streams. When a packet loss occurs, only streams with data in that packet are blocked waiting for a retransmission to be received, while other streams can make progress. Note that when data from multiple streams is included in a single QUIC packet, loss of that packet blocks all those streams from making progress. (RFC 9000 §13)

실무에서는 마지막 문장이 중요하다. 한 데이터그램에 여러 스트림을 섞으면 그 패킷 하나의 손실이 섞인 스트림 전부를 막는다. QUIC을 쓰더라도 스트림이 패킷에 어떻게 담기느냐에 따라 HOL 블로킹이 남을 수 있다는 뜻이다. 앞의 C1/E1 실험에서 E1의 큰 데이터그램 손실이 `/fast`에 영향을 주지 않은 것도 작은 응답이 별도 데이터그램(1,000바이트 미만)으로 나갔기 때문이다.

### 4.2 핸드셰이크: 1 RTT가 줄어드는 것의 크기

TCP+TLS는 TCP에 1 RTT, 그 위의 TLS 1.3에 1 RTT로 두 단계를 거친다. QUIC는 전송과 암호 핸드셰이크를 한 번에 하므로 1 RTT면 된다. 공개 인터넷에서 같은 엔드포인트에 세 프로토콜로 붙어 확인했다.

```bash
curl -sS -o /dev/null -k --http3 \
  -w 'ver=%{http_version} conn=%{time_connect} tls=%{time_appconnect} first=%{time_starttransfer} total=%{time_total}\n' \
  https://www.cloudflare.com/
```

| 프로토콜 | `time_connect` | `time_appconnect` | 첫 바이트 |
|------|------:|------:|------:|
| HTTP/1.1 (TCP+TLS 1.3) | 12.1~12.6ms | **22.6~24.2ms** | 122~153ms |
| HTTP/2 (TCP+TLS 1.3) | 11.8~12.3ms | 21.8~22.3ms | 30.5~31.9ms |
| HTTP/3 (QUIC) | 14.4~15.0ms | **14.7~16.6ms** | 25.5~26.4ms |

`time_connect`는 TCP 연결(또는 QUIC 핸드셰이크)이 끝난 시각, `time_appconnect`는 TLS까지 끝난 시각이다. HTTP/1.1·2는 두 값의 차이가 약 10ms(TLS 1 RTT)인데 HTTP/3는 두 값이 거의 같다. HTTP/3에는 TCP 연결이 따로 없고, QUIC 핸드셰이크 한 번에 연결과 암호 협상이 함께 끝나기 때문이다(RFC 9000 §7, "QUIC relies on a combined cryptographic and transport handshake").

RTT가 30ms인 모바일 구간에서 페이지가 새 오리진 3곳에 접속한다면 차이는 90ms가 된다. 눈에 띄는 크기는 아니어도 첫 화면이 뜨기까지의 임계 경로에서는 의미가 있다.

> 참고: 첫 바이트 수치는 CDN이 프로토콜별로 다른 응답을 줄 수 있어 프로토콜 비교 근거로 쓰지 않았다. 확실한 비교는 `connect`/`appconnect` 차이다.

### 4.3 HTTP/3가 항상 이기지는 않는다

- UDP가 막히는 망: 사내 방화벽·일부 공용 Wi-Fi는 UDP 443을 차단하는데, 그러면 브라우저는 별다른 표시 없이 TCP로 되돌아간다. Alt-Svc를 보고 시도했다가 실패하는 시간이 오히려 손해인 경우도 있다.
- 혼잡 제어는 손실에 여전히 반응한다: 스트림 독립성은 "줄서기"를 없앨 뿐, 패킷 손실로 혼잡 윈도가 줄면 전체 처리량은 같이 떨어진다. 3.3절 E1 실험에서 큰 응답의 완료 시간이 대조군과 비슷했던 것은, 30ms 간격으로 나가는 스트림이라 재전송이 다음 청크와 겹쳤기 때문이다. 전송이 빽빽했다면 손실 1건의 비용이 더 크게 나타난다.
- 관측 도구가 얇다: `ss`는 QUIC 스트림을 보여주지 않는다. 5절처럼 `ss`로 볼 수 있는 것은 UDP 소켓 하나뿐이고, 스트림 단위 진단은 서버 로그나 qlog 같은 별도 수단이 필요하다.
- 중간 장비: L4 로드밸런서·프록시가 UDP를 모르면 아예 경로가 없다. 엣지에서 HTTP/3를 종료하고 백엔드와는 HTTP/1.1이나 2로 통신하는 구성이라면, 앞에서 본 TCP 쪽 문제는 백엔드 구간에 그대로 남는다.

### 4.4 HTTP/3는 어떻게 발견되는가

HTTP/3는 주소만 알면 바로 접속하는 프로토콜이 아니다. ALPN 토큰은 `h3`이고(RFC 9114), 클라이언트는 아래 경로로 그 존재를 알게 된다.

- 응답 헤더 `Alt-Svc: h3=":443"; ma=86400` (RFC 7838)
- DNS의 HTTPS/SVCB 레코드(RFC 9460)의 `alpn="h3,h2"` 힌트
- 이미 알려진 목록(브라우저의 HSTS/HTTPS-RR 캐시)

그래서 "HTTP/3를 켰는데 안 된다"는 리포트를 받으면 이 순서로 본다.

1. 서버가 `Alt-Svc`를 내려주는가
2. UDP 443이 열려 있는가
3. 클라이언트가 실제로 h3로 붙었는가(`%{http_version}` = 3)
4. 실패 시 폴백이 얼마나 걸리는가

## 5. 지금 이 연결이 무슨 프로토콜인지 확인하는 절차

최적화하려면 먼저 관측해야 한다. 아래 명령은 모두 이 환경에서 실제로 돌려 본 것이다. `tcpdump`는 이 컨테이너에 없어 실행하지 못해서 `ss`와 `curl -v`로 대신 확인했다.

### 5.1 응답의 `http_version`으로 프로토콜 확인

```bash
for v in http1.1 http2 http3; do
  curl -sS -k -o /dev/null --$v -w "$v -> ver=%{http_version}\n" https://127.0.0.1:8443/fast
done
```

```text
http1.1 -> ver=1.1
http2 -> ver=2
http3 -> ver=3
```

`http_version`은 `2.0`이 아니라 `2`로 나오기 때문에, CI 스모크 테스트에서 문자열을 비교할 때 `2.0`을 기대하면 틀린다.

### 5.2 ALPN으로 조용한 강등 잡기

`--http2`를 줬다고 HTTP/2로 붙는다는 보장은 없다. ALPN 협상에서 서버가 고르지 않으면 조용히 HTTP/1.1로 내려가는데, HTTP/1.1만 광고하는 서버를 따로 띄워 확인했다.

```bash
curl -v -k --http2 -o /dev/null https://127.0.0.1:8444/
```

```text
* ALPN: curl offers h2,http/1.1
* ALPN: server accepted http/1.1
* using HTTP/1.x
< HTTP/1.1 200 OK
```

에러도 경고도 없어서 `-w '%{http_version}'`을 함께 보지 않으면 "h2로 테스트했다"는 착각이 남는다. 협상 결과만 따로 보고 싶다면 `openssl`이 더 직접적이다.

```bash
echo | openssl s_client -connect 127.0.0.1:8443 -alpn h2,http/1.1 2>/dev/null | grep "ALPN protocol"
# ALPN protocol: h2

echo | openssl s_client -connect 127.0.0.1:8443 -alpn h3 2>/dev/null | grep -i "alpn"
# No ALPN negotiated
```

`h3`는 TCP 위에서 협상되지 않으니, 이 결과 자체가 HTTP/3는 QUIC(UDP) 위에서만 존재한다는 확인이다. 참고로 정상 서버에서 `curl -v --http2`를 치면 이렇게 나온다.

```text
* ALPN: curl offers h2,http/1.1
* ALPN: server accepted h2
* using HTTP/2
```

### 5.3 연결 수를 세는 방법: `ss`

HTTP/2와 HTTP/3의 차이는 연결 수에서 바로 드러난다. 6개 요청을 각각 800ms 걸리게 만들어 놓고 전송이 진행되는 동안 소켓을 관찰했다.

```bash
curl -sS -k -o /dev/null --http1.1 --parallel --parallel-max 6 <url x6> &
sleep 0.4
ss -tn state established '( sport = :8443 )'
```

```text
Recv-Q Send-Q Local Address:Port  Peer Address:Port
0      0          127.0.0.1:8443    127.0.0.1:54526
0      0          127.0.0.1:8443    127.0.0.1:54540
0      0          127.0.0.1:8443    127.0.0.1:54546
0      0          127.0.0.1:8443    127.0.0.1:54550
0      0          127.0.0.1:8443    127.0.0.1:54558
0      0          127.0.0.1:8443    127.0.0.1:54564
```

같은 요청을 HTTP/2로 보내면 한 줄만 나온다.

```text
Recv-Q Send-Q Local Address:Port  Peer Address:Port
0      0          127.0.0.1:8443    127.0.0.1:54576
```

`-i`를 붙이면 소켓의 혼잡 상태도 보인다.

```text
127.0.0.1:8443  127.0.0.1:54576  rto:0.2 ato:0.04 qack:15 bidir cwnd:10 reordering:0
```

HTTP/3는 UDP라서 `-tn`에 잡히지 않고 `-uan`으로 봐야 하는데, 그마저도 스트림은 보이지 않는다.

```text
State  Recv-Q Send-Q Local Address:Port  Peer Address:Port
UNCONN 0      0          127.0.0.1:8443      0.0.0.0:*
```

> 이 컨테이너의 `ss`는 확장 필터 일부에서 `Cannot open netlink socket: Protocol not supported`를 출력하지만, 위 표는 정상적으로 나왔다. 필터가 동작하지 않는 환경이면 `ss -tn` 전체 출력에서 포트로 걸러 보면 된다.

### 5.4 `tcpdump`로 확인할 때 (예시, 미실행)

패킷 수준에서 확인해야 한다면 아래처럼 본다. 이 환경에는 `tcpdump`가 없어서 실행하지는 않았다.

```bash
# HTTP/2: 클라이언트 preface 문자열 "PRI * HTTP/2.0"
sudo tcpdump -i any -A -s0 'tcp port 8443' | grep -m1 "PRI \* HTTP/2.0"

# HTTP/3: QUIC initial packet (UDP)
sudo tcpdump -i any -s0 'udp port 443' -c 20

# ALPN은 TLS ClientHello 안에 들어 있다(암호화 전 평문)
sudo tcpdump -i any -A -s0 'tcp port 443' | grep -o "h2\|http/1.1\|h3"
```

`tcpdump`가 없으면 이미 측정에 쓴 방법을 대신 쓸 수 있다. 서버 애플리케이션에서 `scope["http_version"]`과 클라이언트 포트를 로그로 남기면 어떤 요청이 어느 연결에서 왔는지 그대로 드러난다.

## 6. QA 관점 체크리스트

프로토콜이 켜져 있는 것과 의도대로 동작하는 것은 다르므로, 릴리스 전에 아래 항목을 확인한다.

### 6.1 배포·설정 확인

- [ ] 엣지(CDN·LB)에서 h2/h3가 실제로 협상되는가(`curl -w '%{http_version}'`로 응답의 버전을 확인)
- [ ] `--http2`를 줬는데 `1.1`로 내려가는 구간이 없는가 (ALPN 로그 확인)
- [ ] `Alt-Svc` 헤더가 있고, `ma`(max-age)가 운영 정책과 맞는가
- [ ] UDP 443이 열려 있는가. 방화벽 정책 변경 이력과 함께 확인
- [ ] HTTP/3 실패 시 폴백이 동작하는가 (UDP 차단 환경 시뮬레이션)
- [ ] `SETTINGS_MAX_CONCURRENT_STREAMS`가 프록시마다 충분한가(100 미만이면 의심)

### 6.2 동작 확인

- [ ] 리다이렉트·인증·업로드가 h3에서도 같은 결과인가 (HTTP/3 경로는 별도 코드 경로인 경우가 많다)
- [ ] 스트리밍 응답(SSE·다운로드)이 흐름 제어 윈도에서 멈추지 않는가
- [ ] keep-alive 재사용이 유지되는가(부하 도구의 `connections`/`requests` 비율, `num_connects`)
- [ ] 핸드셰이크 실패율이 프로토콜별로 다른가 (UDP 손실 구간에서 h3 실패율이 튀는지)
- [ ] `Connection: close`를 내려보내는 중간 장비가 없는가

### 6.3 측정·회귀

| 확인 항목 | 도구 | 판정 기준 |
|------|------|-----------|
| 실제 프로토콜 | `curl -w %{http_version}` | 기대 버전과 일치 |
| 연결 재사용 | `curl -w %{num_connects}`, `ss -tn` | N요청에 연결 1개(h2/h3) |
| 동시성 | 부하 도구의 동시 연결 수 | 설정한 동시성 == 실제 동시 처리 |
| 전송 HOL 영향 | 손실 주입(프록시·netem) 후 p95 | 손실 시 h2의 p95가 h3보다 크게 튀는지 |
| 핸드셰이크 | `time_appconnect` | h3 ≈ h2 − 1 RTT |

마지막 항목은 회귀 테스트로 넣기 좋다. 같은 엔드포인트에 h1·h2·h3로 붙어 `connect`/`appconnect` 차이가 1 RTT 근처인지 보면, CDN 설정이 바뀌어 h3가 꺼졌는데 아무도 모르고 지나가는 날을 잡아낼 수 있다.

## 7. 흔한 오해 정리

| 오해 | 실제 |
|------|------|
| "keep-alive를 켜면 동시성이 좋아진다" | 재사용은 연결 수립 비용만 줄인다. 한 연결의 동시 요청 수는 1이다 |
| "HTTP/2면 무조건 빠르다" | 앱 계층 HOL은 사라지지만 TCP HOL은 남는다. 패킷 손실이 많은 구간에서는 이득이 줄어든다 |
| "HTTP/3면 병목이 사라진다" | 스트림 독립성은 줄서기만 없앤다. 혼잡 윈도·서버 처리 시간·흐름 제어는 그대로다 |
| "h2로 테스트했다" | `--http2`는 협상 실패 시 조용히 1.1로 내려간다. 응답 버전을 확인해야 한다 |
| "서버가 느리다" | 6개 연결이 모두 사용 중이면 7번째 요청은 아직 서버에 도착하지도 않았다 |
| "HTTP/3는 포트를 새로 쓴다" | 같은 443을 UDP로 쓴다. 그래서 UDP 차단이 곧 h3 불가다 |

## 8. 재현 환경

측정에 쓴 서버는 ASGI 앱 하나로, 지연(`ms`), 큰 본문(`bytes`), 느린 스트림(`/stream`), `Connection: close`(`/close`)를 쿼리로 통제한다.

```python
# server.py (요약)
import asyncio, time
from urllib.parse import parse_qs

async def app(scope, receive, send):
    qs = parse_qs(scope["query_string"].decode())
    delay_ms = int(qs.get("ms", ["0"])[0])
    if delay_ms:
        await asyncio.sleep(delay_ms / 1000.0)

    if scope["path"] == "/stream":                     # 8 x 64KB, 30ms 간격
        chunks, csize, gap = 8, 65536, 0.03
        await send({"type": "http.response.start", "status": 200, "headers": [
            (b"content-length", str(chunks * csize).encode())]})
        for _ in range(chunks):
            await send({"type": "http.response.body", "body": b"s" * csize, "more_body": True})
            await asyncio.sleep(gap)
        await send({"type": "http.response.body", "body": b"", "more_body": False})
        return

    body = b"ok"
    headers = [(b"content-length", str(len(body)).encode()),
               (b"x-served-by", f"{scope['http_version']}:{scope['client'][1]}".encode())]
    if scope["path"] == "/close":
        headers.append((b"connection", b"close"))
    await send({"type": "http.response.start", "status": 200, "headers": headers})
    await send({"type": "http.response.body", "body": body})
```

```bash
# TLS 8443 + QUIC 8443 을 같은 포트 번호로 함께 연다
openssl req -x509 -newkey rsa:2048 -nodes -keyout key.pem -out cert.pem -days 3 \
  -subj "/CN=localhost" -addext "subjectAltName=DNS:localhost,IP:127.0.0.1"

python3 -m hypercorn server:app --bind 127.0.0.1:8443 --quic-bind 127.0.0.1:8443 \
  --certfile cert.pem --keyfile key.pem
```

전송 계층 HOL 실험에 쓴 TCP 릴레이는 서버→클라이언트 방향으로 큰 덩어리가 오면 한 번 멈추는 일만 한다. TCP가 단일 바이트 스트림이라는 사실을 그대로 재현하려고 만든 것이다.

```python
# tcp_relay.py (핵심부)
async def handle(reader, writer):
    ur, uw = await asyncio.open_connection("127.0.0.1", 8443)
    state = {"hold_until": 0.0}

    async def pump(src, dst, downstream):
        while True:
            data = await src.read(65536)
            if not data:
                break
            if downstream and len(data) >= 16000 and state["hold_until"] == 0.0:
                state["hold_until"] = time.time() + 0.300     # 300ms 정지
            if downstream:
                remain = state["hold_until"] - time.time()
                if remain > 0:
                    await asyncio.sleep(remain)
            dst.write(data)
            await dst.drain()

    await asyncio.gather(pump(reader, uw, False), pump(ur, writer, True))
```

UDP(QUIC) 릴레이는 반대로 큰 데이터그램만 골라 버린다. 작은 응답은 1,000바이트 미만이라 통과하고, 버려진 큰 스트림의 데이터는 QUIC이 재전송한다.

```python
def on_downstream(self, data):                 # 서버 -> 클라이언트
    if len(data) >= 1000 and self.dropped < 1: # 큰 패킷 1개만 손실
        self.dropped += 1
        return
    self.transport.sendto(data, self.client_addr)
```

측정 명령은 아래처럼 남겼다. 같은 `curl` 프로세스로 여러 URL을 보내야 한 연결 안의 여러 스트림이 된다.

```bash
curl -sS -k --http2 --parallel --parallel-max 12 -o /dev/null -o /dev/null \
  -w '%{http_version} %{time_total} %{num_connects}\n' <url x12>
```

## 마치며

HTTP/1.1의 keep-alive는 연결을 재사용하게 해 줄 뿐 동시성을 주지는 않는다. 응답 순서 보장(RFC 9112 §9.3.2)이 앱 계층 HOL을 만들고 브라우저는 오리진당 6개 연결로 이를 우회하는데, 12개 요청이 6개씩 두 물결로 나뉘면 지연이 한 번 더 붙었다(631ms 대 317ms). HTTP/2는 연결 하나에 스트림을 얹어 앱 계층 HOL을 없애지만 TCP의 바이트 순서가 남아서, 한 곳에서 300ms 멈추자 작은 응답도 309.9ms까지 밀렸다. HTTP/3는 스트림을 전송 계층에서 독립시킨다. 같은 손실 조건에서 작은 응답은 10.4ms로 대조군과 구분되지 않았고, 핸드셰이크도 1 RTT 짧았다(공개 인터넷에서 잰 값으로 22.6ms → 15ms).

로컬 수치는 RTT가 거의 없는 루프백에 지연과 손실을 인위로 넣어 얻은 값이라는 점은 감안해야 한다. 그리고 어떤 프로토콜이든 바꾸기 전에 `curl -w '%{http_version}'`과 ALPN 로그, `ss -tn`의 연결 수부터 보고 지금 무엇이 켜져 있는지 확정해 두는 것이 순서다.

## 참고 자료

- RFC 9112, *HTTP/1.1*, §9.3 Persistence, §9.3.2 Pipelining(응답 순서 MUST): <https://www.rfc-editor.org/rfc/rfc9112.html#section-9.3>
- RFC 9113, *HTTP/2*, 스트림·멀티플렉싱(§5), 흐름 제어(§5.2), 설정(§6.5.2), GOAWAY(§6.8), 초기 윈도 65,535(§6.9.2): <https://www.rfc-editor.org/rfc/rfc9113.html>
- RFC 9000, *QUIC*, 스트림(§2), 스트림 간 순서 없음(§2), 패킷 처리와 HOL 회피(§13): <https://www.rfc-editor.org/rfc/rfc9000.html>
- RFC 9114, *HTTP/3*, ALPN 토큰 `h3`, 프레임과 스트림 매핑: <https://www.rfc-editor.org/rfc/rfc9114.html>
- RFC 9218, *Extensible Prioritization Scheme for HTTP*, RFC 9113에서 폐기된 트리 우선순위의 대체: <https://www.rfc-editor.org/rfc/rfc9218.html>
- RFC 7838, *HTTP Alternative Services*, `Alt-Svc`로 HTTP/3를 알리는 경로: <https://www.rfc-editor.org/rfc/rfc7838.html>
- MDN, *Connection management in HTTP/1.x*, 영속 연결, 파이프라이닝의 HOL, 오리진당 6개 연결: <https://developer.mozilla.org/en-US/docs/Web/HTTP/Guides/Connection_management_in_HTTP_1.x>
- curl 문서, *`--parallel`, `--parallel-max`, `-w` 변수*, `http_version`, `num_connects`, `time_appconnect` 정의: <https://curl.se/docs/manpage.html>
- Hypercorn, QUIC/HTTP/3 바인드 설정: <https://hypercorn.readthedocs.io/>
