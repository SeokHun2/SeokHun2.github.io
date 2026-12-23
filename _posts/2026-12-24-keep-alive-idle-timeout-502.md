---
title: "서버는 멀쩡한데 가끔 502가 나는 이유, 유휴 연결이 닫히는 순간"
excerpt: "게이트웨이와 앱 서버를 이어 놓고 요청 7,818개를 보냈더니 50개가 502로 실패했습니다. 앱이 쉬는 연결을 5초 만에 닫는데 게이트웨이는 60초까지 쓰려고 했기 때문입니다. 실패한 요청은 모두 직전 요청에서 약 4.9~5.0초 뒤에 나간 것이었습니다. 502가 나는 0.1초의 틈과 타임아웃을 맞추는 순서, 재시도 전에 확인할 것을 실측으로 정리합니다."
categories: [Network]
tags: [502 Bad Gateway, keep-alive, 유휴타임아웃, ECONNRESET, 게이트웨이, uvicorn, Node.js, 트러블슈팅]
permalink: /network/keep-alive-idle-timeout-502/
toc: true
toc_sticky: true
date: 2026-12-24 07:45:00 +0900
---

## 들어가며

API가 가끔 502를 돌려준다. 하루에 몇 건뿐이고, 같은 요청을 다시 보내면 잘 된다. 앱 서버 로그를 열어 보면 그 시각에 오류는커녕 요청이 들어온 기록도 없다. (설명을 위한 예시 상황이고, 아래 숫자는 직접 돌린 결과다.)

이럴 때 의심해 볼 만한 것이 게이트웨이와 앱 서버의 유휴 타임아웃이다. 둘 사이의 연결은 요청이 끝나도 바로 끊지 않고 다시 쓰는데, 앱 서버가 "오래 쉬었으니 닫자"고 결정하는 순간에 게이트웨이가 그 연결로 새 요청을 보내면 요청이 갈 곳을 잃는다. 작은 게이트웨이와 앱 서버를 만들어 두 쪽의 타임아웃만 바꿔 가며 502를 셌다.

| 앱 | 게이트웨이 | 요청 | 502 |
|---:|---:|---:|---:|
| 5초 | 60초 | 7,818 | **50** |
| 5초 | 5초 | 7,815 | 52 |
| 5초 | 4초 | 7,815 | 0 |
| 75초 | 60초 | 7,819 | 0 |

앞의 두 칸은 각자가 쉬는 연결을 몇 초까지 두는지를 나타낸다. 앱이 게이트웨이보다 먼저 닫거나 둘이 똑같은 값이면 502가 났고, 앱이 더 오래 열어 두면 한 건도 나지 않았다.

## 먼저 알아둘 용어

- 게이트웨이: 사용자의 요청을 받아 뒤쪽 앱 서버로 넘겨주는 서버다. nginx나 로드 밸런서가 이 일을 한다. 회사 대표번호로 온 전화를 담당자에게 돌려주는 교환원과 비슷하다.
- 502 Bad Gateway: 게이트웨이가 뒤쪽 서버에서 제대로 된 응답을 받지 못했을 때 사용자에게 돌려주는 상태 코드다. 앱이 아니라 게이트웨이가 만든 응답이다.
- 연결 재사용(keep-alive): 요청 하나가 끝난 뒤에도 연결을 끊지 않고 다음 요청에 다시 쓰는 방식이다. 통화를 끊지 않고 이어서 다음 용건을 말하는 셈이라, 매번 새로 전화를 거는 시간을 아낀다.
- 유휴 타임아웃(idle timeout): 아무 말도 오가지 않는 연결을 얼마나 두었다가 끊을지 정한 시간이다. 연결의 양쪽 끝이 따로 정하고, 상대에게 물어보지 않고 끊는다.

## 실측 환경

| 항목 | 값 |
|---|---|
| 앱 서버 | uvicorn 0.54.0, Python 3.13.18 |
| 게이트웨이 | Node v22.24.0 `http.Agent`로 직접 작성 |
| 거리 | 한쪽 방향 50ms(중계 프로그램으로 추가) |
| 트래픽 | 연결 통로 600개, 평균 10초 간격, 60초씩 2번 |
| 실행일 | 2026-12-24, 같은 컴퓨터 안 |

한 컴퓨터 안에서는 데이터가 거의 바로 도착해서, 서버끼리 떨어져 있는 상황을 흉내 내려고 양방향으로 50ms씩 늦게 전달하는 중계 프로그램을 사이에 넣었다. 요청 간격은 난수로 정하되 네 가지 설정에 같은 간격을 썼다. nginx나 실제 로드 밸런서로는 돌리지 않았다.

## 1. 연결은 서버가 먼저 닫을 수 있다

앱 서버가 쉬는 연결을 언제 닫는지는 밖에서 잴 수 있다. 요청을 하나 보내고 응답을 받은 다음, 아무것도 하지 않고 상대가 끊을 때까지 기다리면 된다.

```python
import socket, sys, time

host = sys.argv[1]
port = int(sys.argv[2])
s = socket.create_connection(
    (host, port))
s.sendall(b"GET / HTTP/1.1\r\n"
          b"Host: " + host.encode()
          + b"\r\n\r\n")
last = time.monotonic()
while s.recv(4096):
    last = time.monotonic()
gap = time.monotonic() - last
print(f"closed after {gap:.1f}s")
```

`recv`가 빈 값을 돌려주면 상대가 연결을 닫았다는 뜻이다. 기본 설정의 uvicorn과 Node 서버에 차례로 돌린 결과가 아래 두 줄이다.

```text
closed after 5.0s
closed after 6.0s
```

uvicorn은 5초였다. 도움말에도 `--timeout-keep-alive`의 기본값이 5라고 나온다. Node는 `keepAliveTimeout`이 5초지만 여유 시간(`keepAliveTimeoutBuffer`) 1초가 더해져 실제로는 6초에 닫았다. 설정 이름만 보고 짐작한 값과 실제 값이 다를 수 있으니 한 번 재 보는 편이 낫다.

반대편은 어떨까. nginx 문서에 따르면 뒤쪽 서버와의 유휴 연결을 두는 시간은 기본 60초이고, AWS Application Load Balancer의 유휴 타임아웃도 기본 60초다. 앱은 5초 만에 닫는데 앞쪽은 60초 동안 쓸 수 있다고 여기는 조합이 기본값만으로도 만들어진다. nginx는 2026년 3월에 나온 1.29.7부터 뒤쪽 서버와의 연결 재사용을 기본으로 켰으니, 따로 설정한 적이 없더라도 버전을 올렸다면 확인해 볼 만하다.

## 2. 닫는다는 소식이 도착하기 전의 0.1초

앱이 5초에 연결을 닫아도, 게이트웨이가 그 사실을 알고 있다면 문제가 없다. 새 연결을 만들어 보내면 그만이다. 탈이 나는 것은 닫는다는 소식이 아직 오는 중일 때다.

<svg viewBox="0 0 520 330" width="100%" role="img" aria-label="왼쪽 게이트웨이와 오른쪽 앱 서버 사이의 시간 순서 그림. 앱이 응답을 보낸 뒤 5초를 쉬고 연결을 닫는다. 닫는다는 소식이 게이트웨이로 가는 50밀리초 동안 게이트웨이가 같은 연결로 새 요청을 보내 두 화살표가 엇갈린다. 요청은 이미 닫힌 연결에 도착해 버려지고 게이트웨이는 502를 돌려준다.">
  <defs>
    <marker id="ka-a" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
      <path d="M0,0 L10,5 L0,10 z" fill="#334155"/>
    </marker>
    <marker id="ka-r" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
      <path d="M0,0 L10,5 L0,10 z" fill="#b91c1c"/>
    </marker>
    <style>
      .ka-h { font: 600 14px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #1e293b; }
      .ka-t { font: 13px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #1e293b; }
      .ka-s { font: 12px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #64748b; }
      .ka-ng { font: 600 13px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #b91c1c; }
      .ka-bg { fill: #ffffff; }
      .ka-box { fill: #eff6ff; stroke: #93c5fd; stroke-width: 1.5; }
      .ka-life { stroke: #94a3b8; stroke-width: 2; }
      .ka-idle { stroke: #94a3b8; stroke-width: 2; stroke-dasharray: 3 5; }
      .ka-ln { stroke: #334155; stroke-width: 1.8; }
    </style>
  </defs>
  <rect class="ka-bg" x="0" y="0" width="520" height="330"/>
  <rect class="ka-box" x="80" y="10" width="110" height="32" rx="6"/>
  <text class="ka-h" x="135" y="31" text-anchor="middle">게이트웨이</text>
  <rect class="ka-box" x="330" y="10" width="110" height="32" rx="6"/>
  <text class="ka-h" x="385" y="31" text-anchor="middle">앱 서버</text>
  <line class="ka-life" x1="135" y1="42" x2="135" y2="100"/>
  <line class="ka-life" x1="385" y1="42" x2="385" y2="80"/>
  <line class="ka-idle" x1="135" y1="100" x2="135" y2="170"/>
  <line class="ka-idle" x1="385" y1="80" x2="385" y2="200"/>
  <line class="ka-life" x1="135" y1="170" x2="135" y2="275"/>
  <line class="ka-life" x1="385" y1="200" x2="385" y2="275"/>
  <line class="ka-ln" x1="384" y1="70" x2="137" y2="100" marker-end="url(#ka-a)"/>
  <text class="ka-t" x="260" y="70" text-anchor="middle">응답</text>
  <text class="ka-s" x="395" y="138">5초 동안 쉼</text>
  <line class="ka-ln" x1="136" y1="180" x2="383" y2="225" marker-end="url(#ka-r)" style="stroke:#b91c1c"/>
  <line class="ka-ln" x1="384" y1="200" x2="137" y2="245" marker-end="url(#ka-a)"/>
  <text class="ka-t" x="126" y="184" text-anchor="end">새 요청 보냄</text>
  <text class="ka-t" x="395" y="204">연결 닫음</text>
  <text class="ka-ng" x="395" y="230">받을 곳 없음</text>
  <text class="ka-t" x="126" y="250" text-anchor="end">닫힘 도착</text>
  <text class="ka-ng" x="135" y="296" text-anchor="middle">사용자에게 502</text>
  <text class="ka-s" x="385" y="296" text-anchor="middle">앱은 요청을 처리한 적 없음</text>
  <text class="ka-s" x="260" y="321" text-anchor="middle">두 화살표가 엇갈리는 동안만 502가 난다</text>
</svg>

게이트웨이는 연결이 살아 있는 줄 알고 요청을 보냈고, 앱은 이미 닫은 연결이라 받지 않는다. 틈의 길이를 재려고 쉬는 시간을 0.02초씩 바꿔 가며 같은 연결로 두 번째 요청을 보냈다. 쉬는 시간마다 10번씩 했고, 아래는 결과가 바뀌는 언저리의 줄이다.

```text
4.88s {"reuse":10}
4.90s {"ECONNRESET:true":9,"reuse":1}
4.92s {"ECONNRESET:true":10}
4.94s {"ECONNRESET:true":10}
4.96s {"ECONNRESET:true":10}
4.98s {"ECONNRESET:true":10}
5.00s {"new":6,"ECONNRESET:true":4}
5.02s {"new":10}
```

`reuse`는 연결을 다시 써서 성공한 횟수, `ECONNRESET`은 실패한 횟수, `new`는 닫힌 것을 알고 새 연결로 성공한 횟수다. 4.88초까지는 멀쩡하고 5.02초부터도 멀쩡한데, 그 사이에서만 실패한다. 너비는 약 0.1초로 데이터가 갔다 오는 시간(50ms × 2)과 같다. 한쪽 지연을 10ms로 줄이면 실패 구간도 4.98~5.00초로 좁아졌다. 가끔만, 그것도 다시 보내면 되는 이유가 이 좁은 틈에 있다.

여러 요청이 섞인 트래픽에서도 같았다. 타임아웃이 5초와 60초인 설정에서 실패한 50개는 모두 직전 요청에서 약 4.9~5.0초 뒤에 나간 것이었고, 4.90초 이상 5.00초 미만에 나간 요청 49개는 하나도 빠짐없이 실패했다. 게이트웨이 로그에는 이렇게 남았다.

```text
502 ECONNRESET "socket hang up" reused=true
```

`reused=true`는 새로 만든 연결이 아니라 쓰던 연결에서 났다는 표시다.

앱 쪽에는 정말 기록이 없는지도 봤다. 통로 20개에서 요청을 하나 보내고 4.95초 뒤에 하나, 실패하면 곧바로 하나를 더 보내게 하자 20번 모두 200, 502, 200 순서로 나왔다. 요청은 60개를 보냈는데 앱의 접근 로그에는 40줄만 남았다. 실패한 20개는 앱에 닿은 적이 없는 요청이라, 앱 로그만 봐서는 502가 있었다는 사실조차 알 수 없다.

중계 프로그램을 빼고 지연 없이 60초를 돌렸을 때는 3,937개 중 502가 0개였다. 개발자 컴퓨터에서 재현되지 않더라도 이 문제가 아니라고 단정하기는 어렵다.

## 3. 앱이 더 오래 열어 두게 한다

고치는 방향은 하나다. 쉬는 연결을 요청을 보내는 쪽, 즉 게이트웨이가 먼저 닫게 만든다. 자기가 닫은 연결에 요청을 보낼 일은 없기 때문이다. AWS 문서도 앱의 유휴 타임아웃을 로드 밸런서보다 크게 두라고 권하고, 그러지 않으면 닫힘을 알리는 패킷이 오기 전에 요청을 보내 502가 날 수 있다고 설명한다.

게이트웨이가 60초라면 앱을 그보다 길게 잡는다. uvicorn은 실행 옵션으로 바꾼다.

```bash
uvicorn app:app \
  --timeout-keep-alive 75
```

앱을 그대로 두고 게이트웨이 쪽을 4초로 줄여도 502는 사라졌다. 실험에 쓴 Node 게이트웨이에서는 `timeout`이 쉬는 연결을 두는 시간이다.

```js
const opts = {
  keepAlive: true,
  timeout: idle * 1000,
};
const newAgent = () =>
  new http.Agent(opts);
```

둘 다 502는 0건이지만 치르는 값이 다르다. 게이트웨이를 60초로 두고 앱을 75초로 늘렸을 때는 요청의 85%가 쓰던 연결을 다시 썼는데, 앱을 5초로 두고 게이트웨이를 4초로 줄이자 33%로 떨어졌다. 나머지는 연결을 새로 맺었다는 뜻이다. 앱 설정을 바꿀 수 있다면 앱을 늘리는 쪽이 연결을 더 아낀다.

도입부 표의 둘째 줄처럼 두 값을 5초로 똑같이 맞추는 것은 해결이 되지 않았다. 게이트웨이의 시계는 응답이 도착한 다음에야 돌기 시작해 앱보다 늦고, 앱이 여전히 먼저 닫는다. **앱의 값을 분명히 더 크게** 두어야 한다.

## 4. 재시도로 덮기 전에

502가 가끔 나니 게이트웨이나 클라이언트에 자동 재시도를 넣고 싶어진다. 조회 요청이라면 괜찮은 방법이지만, 주문이나 결제처럼 무언가를 만드는 요청은 사정이 다르다. 오류만 봐서는 서버가 일을 했는지 알 수 없어서다.

주문을 저장하는 작은 서버를 따로 만들어 두 상황을 비교했다. A는 2장처럼 닫히는 연결에 주문을 보낸 경우고, B는 서버가 주문을 저장한 직후 응답 없이 끊어진 경우다.

```text
A closed key=no
  error : ECONNRESET "socket hang up" reused=true
  saved : 0
  retry : ok -> saved 1
```

```text
B died key=no
  error : ECONNRESET "socket hang up" reused=true
  saved : 1
  retry : ok -> saved 2
```

`error` 줄은 글자 하나까지 같다. 그런데 저장된 주문은 A가 0건, B가 1건이고, 그대로 재시도하면 B는 주문이 2건이 된다. 요청마다 고유한 번호를 붙이고 서버가 이미 처리한 번호면 다시 저장하지 않게 하자, B에서도 재시도 뒤 1건으로 남았다.

```text
B died key=yes
  error : ECONNRESET "socket hang up" reused=true
  saved : 1
  retry : ok -> saved 1
```

이 번호를 멱등성 키(idempotency key)라고 부른다. 헤더 이름은 `Idempotency-Key`로 표준화가 진행 중이고 아직 초안이다. 타임아웃을 먼저 맞추고, 만드는 요청의 재시도는 이런 장치가 있을 때만 켜는 순서가 안전하다.

## 오늘 해 볼 것

- 1장의 스크립트로 개발 서버의 앱 포트에 직접 붙어 몇 초 만에 끊는지 잰다. HTTPS가 아니라 HTTP로 열린 앱 포트에 써야 한다.
- 앞에 있는 게이트웨이나 로드 밸런서의 유휴 타임아웃을 찾아 나란히 적는다. 앱 쪽이 작거나 같으면 바꿀 후보다.
- 502가 난 시각에 앱 로그를 본다. 요청 기록이 없고 앱이 재시작한 흔적도 없으면 이 글의 상황과 맞는지 확인할 차례다.
- 게이트웨이와 앱 사이에 다른 프록시가 더 있는지 팀에 물어본다. 연결이 이어지는 구간마다 타임아웃을 따로 맞춰야 한다.

## 마치며

왕복 0.1초 거리에 앱 5초, 게이트웨이 60초로 두었을 때 요청 7,818개 중 50개(0.64%)가 502였고, 앱을 75초로 늘리자 같은 간격으로 보낸 7,819개에서 한 건도 나지 않았다. 앱의 코드는 손대지 않았고 바꾼 것은 타임아웃 하나다.

0.64%라는 비율은 요청이 평균 10초 간격으로 뜸하게 오도록 만든 실험의 값이라, 다른 서비스의 502 비율을 짐작하는 데 쓸 수는 없다. 502의 원인도 이것만 있지는 않다. 앱이 죽었거나 배포 중이거나 응답 형식이 잘못되어도 같은 코드가 나온다. 또 60초 동안만 돌린 실험이라 75초가 지나 앱이 닫는 상황까지는 보지 못했다.

## 더 깊이 알고 싶다면

- 실패 구간이 5초 앞에 있는 이유: 앱의 시계는 응답을 보낸 때부터, 게이트웨이의 쉬는 시간은 그 응답이 도착한 때(50ms 뒤)부터 잰다. 새 요청이 앱에 닿는 데 다시 50ms가 걸리므로, 게이트웨이 기준 4.9초보다 늦게 보내면 앱이 닫은 뒤에 도착한다. 5.0초부터는 닫힘 소식이 먼저 와 있다.
- Node 서버로 바꾸면: 같은 지연에서 쉬는 시간을 0.1초씩 바꿔 보니 5.9초에서 5번 모두, 6.0초에서 5번 중 1번 실패했다. 기본값이 실제로 6초인 것과 맞는다.
- Node 문서의 `request.reusedSocket`: 서버가 닫는 순간과 재사용이 겹치면 `ECONNRESET`이 날 수 있다고 적고, 이 값을 확인해 멱등한 요청만 재시도하는 예제를 싣는다. 멱등(idempotent)은 여러 번 보내도 결과가 한 번 보낸 것과 같다는 뜻이다.
- 닫힌 연결이 쌓이는 문제: 먼저 닫는 쪽에는 TIME_WAIT 상태가 남는다. 연결을 자주 새로 만들 때 생기는 일은 [TIME_WAIT과 포트 고갈 글]({% post_url 2026-11-27-time-wait-and-port-exhaustion %})에 있다.
- 오래 걸리는 요청의 타임아웃: 여기서 다룬 것은 요청이 없을 때의 시간이다. 응답을 기다리는 시간은 [타임아웃 2초 글]({% post_url 2026-12-21-http-client-timeout-connect-read-deadline %})에서 따로 다뤘다.

## 참고 자료

- [AWS, *Edit attributes for your Application Load Balancer*](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/edit-load-balancer-attributes.html): 유휴 타임아웃 기본 60초, 앱의 값을 더 크게 두라는 권고
- [AWS, *Troubleshoot your Application Load Balancers*](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/load-balancer-troubleshooting.html): 502의 원인 목록
- [nginx 문서, *ngx_http_upstream_module*](https://nginx.org/en/docs/http/ngx_http_upstream_module.html): `keepalive_timeout` 기본 60초, 1.29.7부터 `keepalive` 기본 켜짐
- [NGINX 블로그, *Keep-alive to upstreams is now default in NGINX 1.29.7*](https://blog.nginx.org/blog/keep-alive-to-upstreams-is-now-default-in-nginx-1-29-7): 2026-03-24 발표
- [Node.js 문서, *HTTP*](https://nodejs.org/api/http.html): `request.reusedSocket`, `keepAliveTimeout`
- [IETF 초안, *The Idempotency-Key HTTP Header Field*](https://datatracker.ietf.org/doc/draft-ietf-httpapi-idempotency-key-header/09/): 2026년 11월 09판
- uvicorn 0.54.0의 `uvicorn --help`: `--timeout-keep-alive` 기본 5초
