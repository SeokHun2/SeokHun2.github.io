---
title: "타임아웃 2초를 걸었는데 요청이 10초 걸린 이유"
excerpt: "requests에 timeout=(3, 2)를 주고 1초마다 1바이트씩 보내는 서버를 불렀더니, 오류 없이 10.02초 뒤에 끝났습니다. 읽기 타임아웃은 요청 전체가 아니라 바이트 사이의 침묵을 재기 때문입니다. 연결 타임아웃, 읽기 타임아웃, 전체 마감 시간의 차이를 Python requests·curl·Node fetch로 재현하고, 요청이 정해진 시각에 끝나게 하는 방법을 주니어 눈높이로 정리합니다."
categories: [Network]
tags: [타임아웃, timeout, HTTP, requests, curl, fetch, AbortSignal, 트러블슈팅]
permalink: /network/http-client-timeout-connect-read-deadline/
toc: true
toc_sticky: true
date: 2026-12-21 07:45:00 +0900
---

## 들어가며

외부 API를 부르는 배치 작업에 타임아웃을 분명히 걸어 두었는데, 가끔 한 건이 몇 분씩 붙잡혀 있다는 이야기를 듣는다. 로그를 보면 타임아웃 오류는 없고, 요청은 결국 성공으로 끝나 있다. 설정한 숫자보다 훨씬 오래 걸렸는데도 타임아웃이 나지 않은 것이다.

이번에는 HTTP 클라이언트의 타임아웃이 무엇을 재는지 로컬 서버로 재현해 봤다. Python `requests`에 `timeout=(3, 2)`를 주고 세 가지 서버를 불렀을 때의 결과가 아래 표다. 괄호 안의 두 숫자는 차례로 연결 타임아웃 3초와 읽기 타임아웃 2초이고, 두 말의 뜻은 바로 아래 용어 절에 적었다.

| 서버 | 결과 | 걸린 시간 |
|---|---|---:|
| 3초 뒤 응답 시작 | 읽기 타임아웃 | 2.00초 |
| 1초마다 1바이트 | **성공** | 10.02초 |
| 3초마다 1바이트 | 연결 오류 | 2.00초 |

둘째 줄이 출발점이다. 읽기 타임아웃을 2초로 줬는데 10초 넘게 걸리고도 성공했다. 셋째 줄은 같은 서버에서 간격만 3초로 늘린 경우인데, 이번에는 2초 만에 실패했고 예외 이름도 타임아웃이 아니었다.

## 먼저 알아둘 용어

- 타임아웃: "이만큼 기다려도 안 되면 포기한다"는 시간이다. 클라이언트가 정하고, 넘으면 예외를 던진다.
- TCP 연결: HTTP 요청을 보내기 전에 클라이언트와 서버가 주고받는 짧은 인사다. 전화를 걸어 상대가 받을 때까지를 떠올리면 된다.
- 연결 타임아웃(connect timeout): 그 인사가 끝날 때까지 기다리는 시간이다. 전화가 연결되기까지 몇 번 울리게 둘지에 해당한다.
- 읽기 타임아웃(read timeout): 연결된 뒤 서버가 보내는 데이터를 기다리는 시간이다. 전화를 받은 상대가 말없이 있을 때 얼마나 참을지와 같다.
- 마감 시간(deadline): 요청을 시작한 순간부터 끝나야 하는 시각이다. "통화 전체를 5분 안에 끝낸다"에 해당하고, 위의 두 타임아웃과 따로 정해야 한다.

## 실측 환경

| 항목 | 값 |
|---|---|
| Python | 3.13.18, requests 2.34.2, urllib3 2.8.0 |
| curl | 8.5.0 |
| Node | v22.23.5 내장 `fetch`(undici 6.29.1) |
| 서버 | Python `asyncio`로 만든 HTTP 서버 |
| 실행 | 2026-12-21 07:53(KST), 같은 컴퓨터 안 |

서버는 경로에 따라 세 가지로 움직이게 만들었다. `/slow?h=3`은 3초를 기다린 뒤에 응답을 보내고, `/drip?n=10&gap=1`은 응답 머리(헤더)를 바로 보낸 다음 본문 10바이트를 1초에 1바이트씩 보낸다. `/fast`는 바로 답한다. 서버와 클라이언트는 다른 프로세스로 띄웠고, 각 경우를 3번씩 돌렸다. 3번의 결과(성공·실패와 예외 이름)는 모든 경우에서 같았고 시간 차이는 0.02초 안이었는데, 이 판정은 결과 파일을 스크립트로 묶어 확인했다. 본문에는 첫 번째 실행의 출력을 실었다.

## 1. 연결 타임아웃: 서버에 닿기까지

연결 타임아웃이 걸리는 상황을 만들려면 서버가 연결을 받아 주지 않아야 한다. 연결 대기열이 0칸인 서버를 띄우고 한 연결로 대기열을 채운 뒤, 다음 연결을 `timeout=(3, 2)`로 시도했다. 대기열이 넘치면 서버가 연결 요청을 버리는 이유는 [listen backlog 글]({% post_url 2026-12-07-listen-backlog-syn-drop %})에 정리했다.

```text
R8 connect      ConnectTimeout      3.01s
R10 refused     ConnectionError     0.00s
```

첫 줄의 `ConnectTimeout`과 `3.01s`가 핵심으로, 튜플의 앞 숫자인 3초에서 포기했다. 둘째 줄은 아무도 듣고 있지 않은 포트(1번)에 접속한 경우다. 오류 메시지 끝에 `[Errno 111] Connection refused`(연결 거절)가 찍혔고, 기다림 없이 0.00초 만에 `ConnectionError`가 났다. 받는 프로그램이 없는 포트라서 연결 요청이 그 자리에서 거절된 것이다. 같은 "연결 실패"라도 바로 실패하면 주소나 포트가 틀렸을 가능성을, 타임아웃 시간을 꽉 채우고 실패하면 서버가 응답하지 못하는 상황을 먼저 의심하면 된다.

`timeout`을 아예 빼면 어떻게 될까. 같은 서버에 `requests.get(url)`만 부르자 프로그램이 2분 넘게 멈춰 있다가 운영체제가 연결을 포기하고 나서야 끝났다.

```text
no timeout: ConnectTimeout 134.0s
```

이 시간은 코드가 아니라 운영체제가 정한 값이다. 이 컴퓨터는 연결 요청을 다시 보내는 횟수(`tcp_syn_retries`)가 6인데, 이 값만 2로 바꾸고 같은 코드를 돌리자 7.1초 만에 끝났다. 실험 뒤에는 6으로 되돌렸다.

```text
tcp_syn_retries=2
no timeout: ConnectTimeout 7.1s
```

같은 조건(재시도 6)을 `requests` 없이 소켓만으로 두 번 더 재 봤을 때는 134.6초와 135.2초였다. 타임아웃을 주지 않은 코드가 얼마나 기다릴지는 결국 코드가 도는 서버의 설정에 달린 셈이다. 연결은 됐는데 서버가 아무것도 보내지 않는 경우라면 운영체제가 끊어 줄 일도 없으니 더 오래 걸릴 수 있다. 이 경우는 재 보지 않았다.

## 2. 읽기 타임아웃: 바이트 사이의 침묵

연결이 되고 나면 읽기 타임아웃이 시계를 넘겨받는다. 3초 뒤에야 응답을 시작하는 `/slow`에 읽기 타임아웃 2초를 주면 2초에 포기하고, 1초 뒤에 응답하는 서버는 문제없이 받는다.

```text
R2 slow h=1     ok                  1.00s
R3 slow h=3     ReadTimeout         2.00s
```

여기까지는 예상대로다. 문제는 응답이 조금씩 오는 경우인데, `/drip`은 1초마다 1바이트씩 보내서 10바이트를 다 보내는 데 10초가 걸린다.

```text
R4 drip gap=1   ok                 10.02s
R5 drip gap=3   ConnectionError     2.00s
```

`R4`는 읽기 타임아웃 2초를 걸고도 10.02초 뒤에 성공했다. 간격만 3초로 늘린 `R5`는 2.00초 만에 실패했으니, 두 실행의 차이는 바이트 사이 간격이 읽기 타임아웃보다 짧은지 긴지 하나뿐이다. 읽기 타임아웃은 요청 전체가 아니라 **데이터가 한 번 오고 다음이 올 때까지의 침묵**을 잰다. 바이트가 하나 올 때마다 시계가 0으로 돌아가므로, 서버가 2초 안에 한 바이트씩만 보내 주면 요청은 몇 분이든 이어진다.

<svg viewBox="0 0 520 270" width="100%" role="img" aria-label="시간 축 그림. 1초마다 1바이트가 오면 바이트마다 2초짜리 읽기 타임아웃이 새로 시작되어 10초 동안 한 번도 끝나지 않고 성공한다. 3초마다 1바이트가 오면 첫 바이트 전에 2초가 지나 2초에 실패한다. 마감 5초를 따로 걸면 5초에 멈춘다.">
  <style>
    .to-h { font: 600 14px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #1e293b; }
    .to-t { font: 13px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #1e293b; }
    .to-s { font: 12px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #64748b; }
    .to-ok { font: 600 13px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #15803d; }
    .to-ng { font: 600 13px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #b91c1c; }
    .to-ax { stroke: #94a3b8; stroke-width: 1; }
    .to-win { fill: #dbeafe; stroke: #93c5fd; stroke-width: 1; }
    .to-exp { fill: #fee2e2; stroke: #f87171; stroke-width: 1; }
    .to-dot { fill: #2563eb; }
    .to-wait { fill: #fff; stroke: #94a3b8; stroke-width: 1.5; stroke-dasharray: 2 2; }
    .to-dl { stroke: #dc2626; stroke-width: 2; stroke-dasharray: 5 3; }
  </style>
  <text class="to-h" x="10" y="22">읽기 타임아웃 2초, 10바이트 응답</text>
  <text class="to-s" x="10" y="42">파란 점: 바이트 도착 / 띠: 그때부터 기다리는 2초</text>
  <text class="to-t" x="10" y="90">1초 간격</text>
  <rect class="to-win" x="110" y="66" width="78" height="11"/>
  <rect class="to-win" x="149" y="80" width="78" height="11"/>
  <rect class="to-win" x="188" y="66" width="78" height="11"/>
  <rect class="to-win" x="227" y="80" width="78" height="11"/>
  <rect class="to-win" x="266" y="66" width="78" height="11"/>
  <rect class="to-win" x="305" y="80" width="78" height="11"/>
  <rect class="to-win" x="344" y="66" width="78" height="11"/>
  <rect class="to-win" x="383" y="80" width="78" height="11"/>
  <rect class="to-win" x="422" y="66" width="78" height="11"/>
  <rect class="to-win" x="461" y="80" width="39" height="11"/>
  <circle class="to-dot" cx="149" cy="100" r="4"/>
  <circle class="to-dot" cx="188" cy="100" r="4"/>
  <circle class="to-dot" cx="227" cy="100" r="4"/>
  <circle class="to-dot" cx="266" cy="100" r="4"/>
  <circle class="to-dot" cx="305" cy="100" r="4"/>
  <circle class="to-dot" cx="344" cy="100" r="4"/>
  <circle class="to-dot" cx="383" cy="100" r="4"/>
  <circle class="to-dot" cx="422" cy="100" r="4"/>
  <circle class="to-dot" cx="461" cy="100" r="4"/>
  <circle class="to-dot" cx="500" cy="100" r="4"/>
  <text class="to-ok" x="384" y="124">성공 10.02초</text>
  <text class="to-t" x="10" y="160">3초 간격</text>
  <rect class="to-exp" x="110" y="150" width="78" height="11"/>
  <circle class="to-wait" cx="227" cy="155" r="4"/>
  <text class="to-ng" x="246" y="160">2초에 실패</text>
  <text class="to-s" x="246" y="180">3초에 올 첫 바이트 전에 포기</text>
  <text class="to-t" x="10" y="214">마감 5초</text>
  <circle class="to-dot" cx="149" cy="210" r="4"/>
  <circle class="to-dot" cx="188" cy="210" r="4"/>
  <circle class="to-dot" cx="227" cy="210" r="4"/>
  <circle class="to-dot" cx="266" cy="210" r="4"/>
  <circle class="to-dot" cx="305" cy="210" r="4"/>
  <line class="to-dl" x1="311" y1="194" x2="311" y2="226"/>
  <text class="to-ng" x="321" y="215">5초에 멈춤</text>
  <line class="to-ax" x1="110" y1="240" x2="500" y2="240"/>
  <text class="to-s" x="106" y="258">0</text>
  <text class="to-s" x="301" y="258">5</text>
  <text class="to-s" x="484" y="258">10초</text>
</svg>

`R5`의 예외 이름도 눈여겨볼 만하다. 응답 머리는 바로 왔고 본문을 읽다가 2초를 넘겼는데, `requests`는 이 경우 `ReadTimeout`이 아닌 `ConnectionError`를 던졌다. requests 2.34.2 소스(`models.py`)에서 본문을 읽는 부분이 urllib3의 `ReadTimeoutError`를 받아 그대로 `ConnectionError`로 바꿔 던지기 때문이다.

```text
except ReadTimeoutError as e:
    raise ConnectionError(e)
```

그래서 `except requests.Timeout:`만 잡아 두면 본문을 받다가 멈춘 경우는 빠져나간다. 타임아웃 처리 코드를 짤 때는 `requests.ConnectionError`도 함께 잡고, 로그에는 예외 이름과 메시지를 같이 남긴다. 이번 실행에서 `R5`의 메시지는 `Read timed out.`으로 끝났고, 1장의 연결 거절은 `Connection refused`로 끝났다. 이름이 같은 `ConnectionError`라도 메시지를 보면 둘을 가려낼 수 있다.

## 3. 전체 마감 시간: 끝나는 시각을 정하기

그럼 요청 전체를 5초로 묶으려면 어떻게 해야 할까. urllib3에는 `Timeout(total=5)`라는 설정이 있어서 이름만 보면 전체 시간처럼 보이는데, 같은 `/drip`에 걸어 보니 그대로 10초를 다 썼다.

```text
R6 total=5      ok                 10.02s
```

urllib3 2.8.0의 설명을 읽어 보면 이유가 나온다. `total`은 연결과 읽기 타임아웃을 하나로 합친 값일 뿐이고, 읽기 타임아웃처럼 읽기 사이의 시간만 잰다고 적혀 있다. 같은 설명에 이번 실험과 거의 같은 예도 있다. "if a server streams one byte every fifteen seconds, a timeout of 20 seconds will not trigger, even though the request will take several minutes to complete."

### 도구마다 마감을 거는 방법

curl과 Node `fetch`로 같은 서버를 불러 봤다. 결과의 `exit=28`은 curl 매뉴얼에서 "Operation timeout"으로 설명하는 종료 코드다.

```text
C1 none         curl exit=0        10.02s
C2 connect=3    curl exit=0        10.01s
C3 max-time=5   curl exit=28        5.00s
N1 default      ok                 10.07s
N2 abort=5      TimeoutError        5.01s
```

curl은 기본값으로는 끝까지 기다렸고(`C1`), `--connect-timeout 3`도 연결 단계만 제한하므로 10초가 걸렸다(`C2`). 요청 전체를 끊은 것은 `-m 5`(`--max-time`)를 준 `C3`뿐이다. curl 매뉴얼은 `--max-time`을 "Maximum time in seconds that you allow each transfer to take."라고 설명한다.

```bash
curl -m 5 --connect-timeout 3 \
  "$URL"
```

Node의 `fetch`도 기본으로는 10.07초를 다 기다렸다(`N1`). Node에 들어 있는 undici의 문서를 보면 머리를 기다리는 `headersTimeout`과 본문 사이를 재는 `bodyTimeout`이 둘 다 "Defaults to 300 seconds."다. 300초짜리 침묵은 이번에 재 보지 않았다. 마감은 `AbortSignal.timeout()`으로 건다(`N2`).

```js
const r = await fetch(url, {
  signal: AbortSignal.timeout(5000),
});
await r.text();
```

이 신호는 응답 머리를 받은 뒤 `r.text()`로 본문을 읽는 동안에도 살아 있어서, 본문을 받던 중인 5.01초에 `TimeoutError`로 끝났다. MDN 문서도 시간이 지나면 신호가 `TimeoutError`로 중단된다고 적는다.

### requests로 마감 걸기

`requests`의 `timeout`에는 연결과 읽기 두 가지만 있고 마감은 없다. 가장 단순한 방법은 본문을 조금씩 받으면서 시계를 직접 보는 것이다.

```python
def get_with_deadline(url, limit):
    end = time.monotonic() + limit
    r = requests.get(
        url, stream=True,
        timeout=(3, 2))
    body = b""
    for chunk in r.iter_content(1):
        body += chunk
        if time.monotonic() > end:
            r.close()
            raise TimeoutError()
    return body
```

`stream=True`로 본문을 한 번에 받지 않고, 조각이 올 때마다 마감을 넘었는지 확인한다. `time.monotonic()`은 설명에 "Monotonic clock, cannot go backward."라고 적힌 대로 뒤로 가지 않는 시계라서, 경과 시간을 잴 때 쓴다. 같은 `/drip`에서 5.01초에 멈췄다.

```text
R7 deadline=5   TimeoutError        5.01s
R9 deadline/1.8 TimeoutError        5.41s
```

다만 이 방법은 조각이 도착해야 시계를 볼 수 있다. 1.8초마다 1바이트를 보내게 바꾼 `R9`에서는 5초가 지난 뒤 다음 바이트가 온 5.41초에야 멈췄다. 조각 사이에서 기다리는 동안은 읽기 타임아웃(2초)만 지켜 주므로, 이 함수가 끝나는 시간은 대략 "마감 + 읽기 타임아웃"까지 늦어질 수 있다. 정확히 5초에 끊어야 한다면 별도 스레드나 비동기 라이브러리의 취소 기능을 써야 하는데, 이번에는 재 보지 않았다.

## 오늘 해 볼 것

- 코드에서 `requests.get(`, `requests.post(`를 찾아 `timeout=`이 없는 호출을 센다. 없는 호출은 1장처럼 운영체제가 포기할 때까지 멈출 수 있다.
- 타임아웃을 숫자 하나로 준 곳은 연결과 읽기 중 무엇을 기대했는지 팀에 물어보고, `(연결, 읽기)` 튜플로 나눠 적는다.
- 배치 작업이나 화면 응답처럼 "몇 초 안에 끝나야 한다"는 요구가 있는 곳에는 읽기 타임아웃과 별도로 마감을 건다. curl은 `-m`, Node는 `AbortSignal.timeout()`, requests는 3장의 함수 같은 방법을 쓴다.
- 테스트 환경에 `/drip` 같은 느린 서버를 하나 두고, 클라이언트가 정한 시간 안에 포기하는지 확인하는 테스트를 만든다. 이번 서버는 40줄이 안 된다.

## 마치며

`timeout=(3, 2)`의 2초는 요청 전체가 아니라 데이터 사이의 침묵에 걸린 제한이었다. 1초마다 1바이트씩 오는 응답은 10.02초가 걸려도 성공했고, urllib3의 `total=5`도 같은 이유로 10.02초를 다 썼다. 요청이 끝나는 시각을 정하려면 curl의 `-m`, `fetch`의 `AbortSignal.timeout()`처럼 마감을 따로 걸어야 했고, requests에서는 코드로 시계를 봐야 했다.

실험은 한 컴퓨터 안에서 일부러 만든 느린 서버로 한 것이라, 실제 네트워크에서 응답이 이렇게 조금씩 오는 일이 얼마나 자주 있는지는 이번 측정으로 말할 수 없다. 프록시나 로드 밸런서가 중간에 있으면 그쪽의 타임아웃이 먼저 끊을 수도 있는데, 그 경우도 재지 않았다.

## 더 깊이 알고 싶다면

- 연결 재시도: 1장의 134.0초는 이 컴퓨터의 운영체제가 연결 요청(SYN)을 다시 보내다 포기한 시간이다. 재전송 간격과 커널 설정은 [listen backlog 글]({% post_url 2026-12-07-listen-backlog-syn-drop %})에서 다뤘다. 서버와 클라이언트가 다른 머신일 때는 재지 않았다.
- `requests`의 타임아웃 설명: 함수 설명은 "How many seconds to wait for the server to send data before giving up, as a float, or a (connect timeout, read timeout) tuple."이다. 숫자 하나를 주면 연결과 읽기에 같은 값이 들어간다.
- urllib3 `Timeout`: 읽기 타임아웃은 "The maximum amount of time (in seconds) to wait between consecutive read operations for a response from the server."로 정의되어 있고, `total`은 "This combines the connect and read timeouts into one"이다. 재시도(`Retry`)와 함께 쓸 때의 전체 시간은 재 보지 않았다.
- 서버 쪽 대책: 느리게 보내는 클라이언트가 서버의 연결을 붙잡는 반대 방향의 문제도 있다. 이번 글은 클라이언트가 느린 서버를 기다리는 쪽만 다뤘다.
- 다른 종류의 타임아웃: 게이트웨이가 답한 504와 아무도 답하지 않은 클라이언트 타임아웃을 구분하는 법은 [가끔 실패하는 API 재현 글]({% post_url 2026-11-30-api-failure-reproduction-curl-har-trace %})에 있다.

## 참고 자료

- [requests 소스 (GitHub)](https://github.com/psf/requests): 2.34.2의 `api.py` `timeout` 설명, `models.py`에서 `ReadTimeoutError`를 `ConnectionError`로 바꾸는 부분
- [urllib3 소스, `util/timeout.py` (GitHub)](https://github.com/urllib3/urllib3/blob/main/src/urllib3/util/timeout.py): `connect`·`read`·`total` 정의와 "one byte every fifteen seconds" 예
- [curl 매뉴얼](https://curl.se/docs/manpage.html): `--max-time`, `--connect-timeout` (인용은 curl 8.5.0의 `curl --manual`에서 확인)
- [everything curl, *Timeouts*](https://everything.curl.dev/usingcurl/timeouts): `--max-time`과 `--connect-timeout`의 차이
- [undici 문서, *Dispatcher*](https://undici.nodejs.org/api/Dispatcher): `headersTimeout`, `bodyTimeout` 기본 300초 (인용은 npm의 undici 6.29.1 패키지 문서에서 확인)
- [MDN, *AbortSignal: timeout() static method*](https://developer.mozilla.org/docs/Web/API/AbortSignal/timeout_static): 시간이 지나면 `TimeoutError`로 중단
