---
title: "연결이 가끔 1초씩 늦을 때: listen backlog가 넘쳐 커널이 SYN을 버리는 경우"
excerpt: "accept가 0.2초 멈춘 서버에 동시 접속 100개를 보냈더니, backlog 128에서는 모두 0.21초 안에 끝났고 backlog 5에서는 45~65건이 1초를 넘겼고 29~49건은 78~132초 뒤 연결이 끊겼습니다. 리스너의 두 큐, backlog 숫자의 실제 의미, 언어·서버별 기본값, 그리고 QA가 확인할 커널 카운터를 실측으로 정리합니다."
categories: [Network]
tags: [TCP, listen, backlog, somaxconn, SYN, syncookies, 지연시간, 트러블슈팅]
permalink: /network/listen-backlog-syn-drop/
toc: true
toc_sticky: true
date: 2026-12-07 08:25:00 +0900
---

## 들어가며

[Nagle과 지연 ACK]({% post_url 2026-12-04-nagle-delayed-ack-40ms %}) 글에서는 응답이 늘 40ms씩 늦는 경우를 다뤘다. 이번에는 평소에는 빠른데 가끔 1초를 조금 넘는 요청이 섞이는 경우다. 서버 로그의 처리 시간은 몇 ms인데 클라이언트가 잰 시간만 1.0초, 1.2초, 2초로 튄다. 지연이 1초 근처에 모이고, 몰리는 시간대에만 생겨서 다시 재 보면 재현이 잘 안 된다.

이 모양은 대개 서버의 listen 큐가 넘친 경우다. 커널은 앱이 `accept()`로 꺼내 가지 않은 연결을 큐에 쌓아 두는데, 큐가 가득 차면 새로 온 SYN을 **아무 응답 없이 버린다**. 클라이언트는 거절당한 줄도 모르고 1초를 기다렸다가 SYN을 다시 보낸다. 앱 입장에서는 연결이 아직 오지도 않았으니 서버 로그에는 이 1초가 남지 않는다.

여기서는 그 과정을 컨테이너 안에서 재현해 숫자로 확인하고, backlog 숫자가 실제로 무엇을 뜻하는지, 언어·서버별 기본값은 얼마인지, QA가 어떤 카운터로 확인하는지를 차례로 적었다.

| backlog | 1초↑ | 끊김 | 최대 |
|---|---:|---:|---:|
| 128 | 0 | 0 | 0.21초 |
| 5 | 45~65 | 29~49 | 37~46초 |

accept가 0.2초 멈춘 서버에 동시 접속 100개를 보낸 결과이고, 숫자는 건수다(3회 반복. backlog 5는 3회 중 1회가 200초 안에 끝나지 않아 2회 값). "끊김"은 연결이 된 뒤 한참 지나 `ConnectionResetError`로 끝난 요청이며, 자세한 조건은 3장에 있다.

## 실측 환경

| 항목 | 값 |
|---|---|
| 런타임 | Python 3.13.18, Node.js v22.23.5 |
| 커널 | Linux 6.18 컨테이너, 루프백(127.0.0.1) |
| 커널 설정 | `somaxconn` 4096, `tcp_max_syn_backlog` 1024, `tcp_syncookies` 1, `tcp_abort_on_overflow` 0, `tcp_syn_linear_timeouts` 4 (모두 기본값) |
| 서버 | Python 소켓 서버. 클라이언트와 다른 프로세스 |
| 클라이언트 | 스레드 N개가 배리어에서 동시에 `connect()` |
| 반복 | 설정마다 3회. 다르면 범위로 적음 |

본문에서 실측이라고 쓴 숫자는 모두 이 환경에서 나왔다. 컨테이너에 `ss`·`nstat`·tcpdump가 없어서 큐 길이는 같은 값을 주는 sock_diag 넷링크를 직접 읽었고, 카운터는 `/proc/net/netstat`에서 읽었다. 루프백은 왕복 시간이 0에 가까워서 커널 타이머만 또렷하게 보이고, 실제 네트워크에서는 여기에 왕복 시간이 더해진다.

## 1. 리스너의 두 큐

`listen()` 중인 TCP 소켓에는 큐가 두 개 있다. Cloudflare의 Marek Majkowski는 2018년 글에서 이를 SYN 큐와 accept 큐로 나눠 설명한다. SYN 큐에는 SYN을 받고 SYN-ACK를 보낸 뒤 마지막 ACK를 기다리는 반쯤 열린 연결이 있고, 마지막 ACK가 오면 연결은 accept 큐로 옮겨져 앱이 `accept()`를 부를 때까지 거기서 기다린다.

<svg viewBox="0 0 520 400" width="100%" role="img" aria-label="리스너의 두 큐와 연결이 버려지는 두 지점. 클라이언트의 SYN이 오면 SYN 큐에 들어가고 SYN-ACK를 보낸다. 마지막 ACK가 오면 accept 큐로 옮겨지고 앱이 accept로 꺼낸다. accept 큐가 가득 차 있으면 첫째, 새 SYN을 응답 없이 버려 클라이언트가 1초 뒤 다시 보내고, 둘째, 마지막 ACK를 버려 클라이언트는 연결된 줄 알고 요청 데이터를 재전송한다.">
  <defs>
    <marker id="lq-ar" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
      <path d="M0,0 L10,5 L0,10 z" fill="#334155"/>
    </marker>
    <marker id="lq-arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
      <path d="M0,0 L10,5 L0,10 z" fill="#b91c1c"/>
    </marker>
    <style>
      .lq-h { font: 600 14px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #1e293b; }
      .lq-t { font: 13px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #1e293b; }
      .lq-s { font: 12px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #64748b; }
      .lq-r { font: 600 13px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #b91c1c; }
      .lq-rs { font: 12px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #7f1d1d; }
      .lq-box { fill: #e0f2fe; stroke: #0369a1; stroke-width: 1.5; }
      .lq-app { fill: #dcfce7; stroke: #15803d; stroke-width: 1.5; }
      .lq-drop { fill: #fee2e2; stroke: #b91c1c; stroke-width: 1.5; }
      .lq-ln { stroke: #334155; stroke-width: 2; }
      .lq-dl { stroke: #b91c1c; stroke-width: 2; stroke-dasharray: 5 4; }
    </style>
  </defs>
  <rect x="0" y="0" width="520" height="400" rx="8" fill="#f8fafc"/>
  <rect class="lq-box" x="20" y="20" width="220" height="48" rx="6"/>
  <text class="lq-h" x="130" y="50" text-anchor="middle">클라이언트 SYN 도착</text>
  <line class="lq-ln" x1="130" y1="68" x2="130" y2="114" marker-end="url(#lq-ar)"/>
  <text class="lq-s" x="140" y="96">SYN-ACK 보냄</text>
  <rect class="lq-box" x="20" y="116" width="220" height="62" rx="6"/>
  <text class="lq-h" x="130" y="142" text-anchor="middle">SYN 큐</text>
  <text class="lq-s" x="130" y="164" text-anchor="middle">마지막 ACK를 기다림</text>
  <line class="lq-ln" x1="130" y1="178" x2="130" y2="224" marker-end="url(#lq-ar)"/>
  <text class="lq-s" x="140" y="206">ACK 도착</text>
  <rect class="lq-box" x="20" y="226" width="220" height="62" rx="6"/>
  <text class="lq-h" x="130" y="252" text-anchor="middle">accept 큐</text>
  <text class="lq-s" x="130" y="274" text-anchor="middle">최대 backlog + 1개</text>
  <line class="lq-ln" x1="130" y1="288" x2="130" y2="334" marker-end="url(#lq-ar)"/>
  <rect class="lq-app" x="20" y="336" width="220" height="48" rx="6"/>
  <text class="lq-h" x="130" y="366" text-anchor="middle">앱의 accept()</text>
  <line class="lq-dl" x1="240" y1="44" x2="268" y2="72" marker-end="url(#lq-arr)"/>
  <rect class="lq-drop" x="270" y="56" width="236" height="98" rx="6"/>
  <text class="lq-r" x="282" y="80">① accept 큐가 가득이면</text>
  <text class="lq-rs" x="282" y="104">SYN을 응답 없이 버린다</text>
  <text class="lq-rs" x="282" y="124">→ 클라이언트가 1초 뒤 다시</text>
  <text class="lq-rs" x="282" y="144">SYN을 보낸다</text>
  <line class="lq-dl" x1="240" y1="166" x2="268" y2="196" marker-end="url(#lq-arr)"/>
  <rect class="lq-drop" x="270" y="176" width="236" height="118" rx="6"/>
  <text class="lq-r" x="282" y="200">② ACK가 와도 가득이면</text>
  <text class="lq-rs" x="282" y="224">마지막 ACK를 버린다</text>
  <text class="lq-rs" x="282" y="244">→ connect()는 이미 성공,</text>
  <text class="lq-rs" x="282" y="264">요청 데이터가 재전송되며</text>
  <text class="lq-rs" x="282" y="284">응답이 늦어진다</text>
</svg>

accept 큐가 가득 찼을 때 커널이 하는 일은 그림의 두 갈래이고, Linux 소스에서 직접 확인했다.

1. SYN이 오면 `tcp_conn_request()`가 `sk_acceptq_is_full()`을 보고, 가득이면 `ListenOverflows` 카운터를 올린 뒤 SYN을 버린다. SYN-ACK도 RST도 보내지 않는다.
2. 마지막 ACK가 오면 `tcp_check_req()`에서 자식 소켓을 만들지 못해 `listen_overflow`로 간다. `tcp_abort_on_overflow`가 0(기본값)이면 ACK를 버리고 끝내고, 1이면 RST를 보낸다.

②가 까다롭다. 클라이언트는 SYN-ACK를 받는 순간 `connect()`가 성공하기 때문에, 클라이언트 로그에는 연결 시간 초과 대신 **응답 대기(read) 시간 초과**로 남는다. 연결은 됐는데 서버가 요청을 못 받았다는, 겉보기에 이상한 상황이다.

listen(2) 매뉴얼도 큐가 가득 찼을 때 클라이언트가 `ECONNREFUSED`를 받을 수도 있고, 재전송을 지원하는 프로토콜이면 요청을 무시해 나중 재시도가 성공하게 할 수도 있다고 쓴다. Linux TCP는 뒤쪽이라서 문제가 오류보다는 지연으로 나타난다.

## 2. backlog 숫자의 실제 의미

`listen(fd, backlog)`의 숫자가 정확히 몇 개를 뜻하는지 재 봤다. `accept()`를 부르지 않는 서버에 연결 20개를 걸고 0.3초 뒤 큐 길이를 읽었다. `ss -lnt`가 보여 주는 LISTEN 소켓의 Recv-Q(지금 accept 큐에 있는 수)와 Send-Q(backlog 상한)는 커널 `tcp_diag.c`에서 각각 `sk_ack_backlog`, `sk_max_ack_backlog`에 해당하며, 여기서는 같은 값을 넷링크로 읽었다.

| 호출 | Send-Q | Recv-Q |
|---|---:|---:|
| `listen(0)` | 0 | 1 |
| `listen(1)` | 1 | 2 |
| `listen(4)` | 4 | 5 |
| `listen(8)` | 8 | 9 |
| `listen()` | 128 | 20 |
| `listen(100000)` | 4096 | 20 |

표에서 세 가지를 알 수 있다.

- accept 큐에는 **backlog + 1개**까지 들어간다. 커널의 가득 참 판정이 `sk_ack_backlog > sk_max_ack_backlog`로 "같으면 아직 아님"이기 때문이고, Cloudflare 글도 "backlog+1"이라고 적었다.
- 인자 없이 부른 Python `socket.listen()`은 128을 쓴다. CPython 3.13 소스가 `Py_MIN(SOMAXCONN, 128)`이다.
- 큰 값을 줘도 `net.core.somaxconn`(여기서는 4096)에서 **오류 없이 잘린다**. 커널의 `__sys_listen_socket()`이 그렇게 자르는데, 커널 문서에 따르면 이 값의 기본은 Linux 5.4부터 4096이고 그전에는 128이었다.

SYN 큐 쪽 상한도 같은 backlog 값을 쓴다. 현재 커널 소스의 `inet_csk_reqsk_queue_is_full()`은 SYN 큐 길이가 `sk_max_ack_backlog`를 넘는지 본다. 넘으면 `tcp_syncookies`가 1(기본값)일 때 상태를 저장하지 않는 SYN 쿠키로 응답하고, 커널 로그에 `Possible SYN flooding on port ... Sending cookies.`를 남긴다. 아래 실험에서도 이 로그가 찍혔으니, 공격이 없어도 정상 요청이 몰리기만 하면 찍힌다는 점을 기억해 둘 만하다.

## 3. 재현: accept가 0.2초 멈추면

서버가 잠깐 `accept()`를 못 하는 상황은 흔하다. GC 정지, 워커가 모두 바쁜 순간, 로그 디스크가 느려진 순간 같은 것들인데, 실험에서는 이를 단순하게 흉내 냈다. 서버는 시작 신호를 받고 0.2초 동안 `accept()`를 하지 않다가 그 뒤로는 연결마다 스레드를 띄워 바로 응답하고, 클라이언트 100개는 시작 신호와 동시에 `connect()`한다.

```python
q.get()               # 시작 신호
time.sleep(stall)     # accept 멈춤
while True:
    c, _ = srv.accept()
    threading.Thread(
        target=handle, args=(c,),
        daemon=True).start()
```

결과는 이렇다. 설정 칸의 숫자는 backlog, ①②③은 회차이고, "128×3"은 3회 모두 같은 결과라는 뜻이다. "1초 안"과 "1초↑"는 응답까지 받은 요청의 수, "끊김"은 `connect()`는 성공했는데 응답 대신 `ConnectionResetError`로 끝난 요청의 수다.

| 설정 | 1초 안 | 1초↑ | 끊김 | 최대 |
|---|---:|---:|---:|---:|
| 128×3 | 100 | 0 | 0 | 0.21초 |
| 5 ① | 6 | 65 | 29 | 37.4초 |
| 5 ② | 6 | 45 | 49 | 45.6초 |
| 5 ③ | 중단 | — | — | 200초↑ |

backlog 128에서는 100개가 모두 0.2초 멈춤이 끝나자마자 처리됐고(최대 0.204~0.208초) `ListenOverflows`는 0이었다. 0.2초를 기다린 것 말고는 아무 일도 없었던 셈이다.

backlog 5에서는 1초 안에 끝난 요청이 매번 정확히 6개, 즉 accept 큐에 들어간 backlog + 1개였고 나머지는 모두 1초 이상 걸렸다. 커널 카운터(`/proc/net/netstat`, 실행 전후 차이)도 1장의 그림과 맞았다.

| 카운터 | 1회 | 2회 |
|---|---:|---:|
| ListenOverflows | 399 | 356 |
| TCPSynRetrans | 97 | 96 |
| SyncookiesSent | 88 | 88 |

`TCPSynRetrans`는 클라이언트의 SYN 재전송과 서버의 SYN-ACK 재전송을 함께 센다(커널 `tcp_output.c`). 루프백이라 두 쪽이 한 머신에 있으므로 97·96은 둘을 더한 값이다. 끊긴 요청은 1회에서 78.4초, 2회에서 131.7초 무렵 한꺼번에 끊겼는데, 정확한 원인은 확인하지 못했다. 3회째는 200초가 지나도 끝나지 않아 중단했다.

0.2초짜리 멈춤이 왜 이렇게 길어졌는지는 다음 장에서 이어서 본다.

## 4. 1초 뒤에 무슨 일이 있었나

0.2초 멈춤이 끝난 뒤 서버는 빠르게 `accept()`했는데도 수십 초가 걸린 데는 두 가지가 겹쳤다.

첫째, 재전송이 한꺼번에 온다. 동시에 버려진 SYN은 동시에 다시 오기 때문이다. 큐에 못 들어간 94개 클라이언트가 1초 뒤 거의 같은 순간에 SYN을 다시 보내니, 큐가 비어 있어도 다시 넘친다. 아래 단순 서버 실험에서 1초 뒤 연결된 43개의 `connect()` 시간은 모두 1.031~1.033초 사이였다. 재시도가 흩어지지 않고 같은 순간에 그대로 몰린다는 뜻이다.

둘째, SYN 쿠키로 연결된 뒤 ACK가 버려진다. 그 순간 SYN 큐도 backlog를 넘으니 커널은 SYN 쿠키로 응답한다(위 표의 SyncookiesSent 88). 클라이언트는 SYN-ACK를 받았으니 `connect()`가 성공하고 바로 요청을 보내는데, 그 ACK와 데이터가 도착할 때 accept 큐는 또 가득이다. 그러면 1장 그림의 ②처럼 버려지고, 클라이언트는 재전송 타이머에 맞춰 데이터를 다시 보낸다. 재전송 타이머는 실패할 때마다 두 배로 늘어나기 때문에(RFC 6298 5.5절) 1초가 몇 초, 몇십 초가 된다. 실제로 응답을 받은 요청 중 34건(1회)·20건(2회)은 소켓의 `tcpi_total_retrans`가 2 이상이었는데, SYN 한 번에 더해 데이터도 다시 보냈다는 뜻이다.

이 파도 모양은 더 단순한 서버에서 또렷하게 보인다. 요청을 하나씩 10ms씩 처리하는 단일 스레드 서버(backlog 5)에 동시 접속 50개를 보낸 한 번의 실행으로, 응답을 받은 시각을 누적으로 그렸다.

<svg viewBox="0 0 520 360" width="100%" role="img" aria-label="응답을 받은 요청 수를 시간에 따라 누적한 계단 그래프. backlog 5인 단일 스레드 서버에 동시 접속 50개. 첫 7건은 0.07초 안에 끝나고, 나머지는 1초 SYN 재전송 뒤 6~8건씩 계단처럼 끝난다. 계단 사이 간격은 0.21, 0.21, 0.42, 0.83, 1.67, 3.30초로 늘어나 마지막 요청은 7.69초에 끝났다. backlog 128에서는 50건이 0.51초 안에 모두 끝났다.">
  <defs>
    <style>
      .lw-t { font: 13px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #1e293b; }
      .lw-s { font: 12px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #64748b; }
      .lw-r { font: 600 13px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #b91c1c; }
      .lw-g { font: 600 13px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #15803d; }
      .lw-ax { stroke: #94a3b8; stroke-width: 1.5; }
      .lw-grid { stroke: #e2e8f0; stroke-width: 1; }
      .lw-step { fill: none; stroke: #b91c1c; stroke-width: 2.5; }
      .lw-ok { stroke: #15803d; stroke-width: 2.5; stroke-dasharray: 6 4; }
    </style>
  </defs>
  <rect x="0" y="0" width="520" height="360" rx="8" fill="#f8fafc"/>
  <line class="lw-grid" x1="60" y1="60" x2="490" y2="60"/>
  <line class="lw-grid" x1="60" y1="180" x2="490" y2="180"/>
  <line class="lw-ax" x1="60" y1="300" x2="490" y2="300"/>
  <line class="lw-ax" x1="60" y1="40" x2="60" y2="300"/>
  <text class="lw-s" x="52" y="304" text-anchor="end">0</text>
  <text class="lw-s" x="52" y="184" text-anchor="end">25</text>
  <text class="lw-s" x="52" y="64" text-anchor="end">50</text>
  <text class="lw-s" x="60" y="322" text-anchor="middle">0</text>
  <text class="lw-s" x="113.75" y="322" text-anchor="middle">1</text>
  <text class="lw-s" x="167.5" y="322" text-anchor="middle">2</text>
  <text class="lw-s" x="275" y="322" text-anchor="middle">4</text>
  <text class="lw-s" x="382.5" y="322" text-anchor="middle">6</text>
  <text class="lw-s" x="490" y="322" text-anchor="middle">8</text>
  <text class="lw-s" x="275" y="346" text-anchor="middle">응답을 받은 시각(초)</text>
  <text class="lw-s" x="20" y="30">누적 응답 수</text>
  <line class="lw-ok" x1="60" y1="300" x2="87.4" y2="60"/>
  <text class="lw-g" x="96" y="88">backlog 128: 0.51초에 50건</text>
  <path class="lw-step" d="M60,300 H63.9 V266.4 H119.4 V232.8 H130.5 V199.2 H141.1 V170.4 H163.5 V141.6 H209.3 V103.2 H297.6 V74.4 H473.2 V60"/>
  <text class="lw-r" x="150" y="252">1초: SYN 재전송</text>
  <text class="lw-t" x="230" y="160">그 뒤 6~8건씩 계단,</text>
  <text class="lw-t" x="230" y="180">간격이 두 배씩 늘어남</text>
  <text class="lw-r" x="380" y="104">backlog 5: 7.69초</text>
</svg>

첫 7건(큐 6개 + 서버가 바로 꺼낸 1개)은 0.07초 안에 끝났다. 나머지 43건은 1초 뒤 SYN 재전송으로 연결됐지만 응답은 6~8건씩 계단처럼 왔고, 계단 사이 간격은 0.21, 0.21, 0.42, 0.83, 1.67, 3.30초였다. 첫 간격 0.21초는 Linux 최소 재전송 타이머의 기본값(`tcp_rto_min_us` 200,000µs)과 비슷하다. 매번 큐에 들어갈 만큼만 들어가고 나머지는 다음 재전송을 기다렸다. 같은 서버를 backlog 128로 띄우면 50건이 0.51초 안에 끝났고 `ListenOverflows`는 0이었다(3회).

이 실험은 실행마다 꼬리가 크게 달랐다. backlog 5로 5회 돌린 최대 응답 시간은 7.7, 68.0, 65.5, 63.5, 61.4초였고, 그중 3회는 16~18건이 139~149초 무렵 `ConnectionResetError`로 끝났다. 평균이나 중앙값만 보면 이 꼬리를 놓친다.

## 5. 커널 6.5 전후로 달라진 SYN 재전송 간격

클라이언트가 SYN을 다시 보내는 간격도 커널 버전에 따라 다르다. RFC 6298은 왕복 시간을 아직 모를 때 재전송 타이머를 1초로 두고(2.1절) 실패할 때마다 두 배로 늘리라고(5.5절) 한다. Linux 6.4까지는 이를 그대로 따라 SYN 재전송 간격이 1, 2, 4초로 늘었고, 커널 6.4 문서는 기본 6회 재전송이 마지막까지 63초라고 적는다.

Linux 6.5부터는 `tcp_syn_linear_timeouts` 설정이 생겼다(6.4와 6.5 커널 문서를 비교해 확인). 기본값 4는 재전송 네 번까지 대기 시간을 지수로 늘리지 않는다는 뜻이다. 첫 SYN을 보낸 뒤의 1초 대기까지 더하면 1초 간격이 다섯 번 이어지고, 커널 문서의 예도 "1, 1, 1, 1, 1, 2, 4"다. 패치 설명은 지수 백오프가 "불필요하게 보수적"일 수 있다는 점을 이유로 든다.

가득 찬 큐에 `connect()`를 걸어 두고 `tcpi_total_retrans`가 오르는 시각을 5ms 간격으로 12초 동안 기록했다.

```text
== synsched linear=4
SYN 재전송 시각(초): [1.01, 2.04, 3.06, 4.08, 5.11, 7.12, 11.38]
== synsched linear=0
SYN 재전송 시각(초): [1.01, 3.02, 7.19]
```

기본값(4)에서는 1초마다 다섯 번 보낸 뒤 2초, 4초로 늘었고, 0으로 바꾸면 예전처럼 1, 3, 7초에 보냈다. 그래서 지연 분포에서 찾을 숫자가 커널마다 다르다. 6.5 이후는 1, 2, 3, 4, 5초 근처에, 그 전 커널이나 이 설정을 끈 환경은 1, 3, 7초 근처에 몰린다. 클라이언트 OS가 Linux가 아니면 또 다르다(측정 안 함).

## 6. 언어·서버별 backlog 기본값

backlog를 직접 정하지 않으면 언어·서버가 정한 값을 쓴다. 아래는 소스나 공식 문서에서 확인한 값이다.

| 대상 | 기본 |
|---|---:|
| Linux somaxconn | 4096 |
| Python listen() | 128 |
| Python socketserver | 5 |
| Python asyncio | 100 |
| Node.js net | 511 |
| nginx (Linux) | 511 |
| gunicorn | 2048 |
| uvicorn | 2048 |
| Go net.Listen | somaxconn |

근거는 이렇다. somaxconn은 커널 문서(5.4 전은 128), Python `socket.listen()`은 CPython 소스의 `Py_MIN(SOMAXCONN, 128)`과 2장 실측, `socketserver`는 소스의 `request_queue_size = 5`, asyncio는 `create_server(..., backlog=100)`이다. Node.js는 공식 문서("511 (not 512)"), nginx는 Linux용 설정 헤더의 `NGX_LISTEN_BACKLOG 511`(FreeBSD·macOS용은 -1), gunicorn·uvicorn은 각자 소스의 설정 기본값, Go는 `/proc/sys/net/core/somaxconn`을 읽는 `maxListenerBacklog()`이다.

특히 조심할 값은 Python `socketserver`의 **5**다. `http.server`도 이 값을 물려받고, `python -m http.server`가 쓰는 `ThreadingHTTPServer`도 마찬가지다. 테스트용 목 서버를 이것으로 띄우는 경우가 많아서 직접 재 봤다. `ThreadingHTTPServer`에 GET 요청 100개를 동시에 보냈고(클라이언트 응답 대기 10초, 서버와 클라이언트는 같은 프로세스, 3회), 표의 큐 5가 기본값이며 "초과"는 10초 시간 초과로 끝난 건수다.

| 큐 | 1초↑ | 초과 | 최대 |
|---|---:|---:|---:|
| 5 | 58~91 | 0~35 | 5.6~9.7초 |
| 128 | 0 | 0 | 0.08~0.11초 |

기본값 그대로면 응답을 받은 요청의 대부분이 1초를 넘겼고, 3회 중 2회는 32~35건이 10초 시간 초과로 끝났다. 클래스 속성 `request_queue_size`만 128로 바꾸면 모두 0.11초 안에 끝났으니, 부하 테스트나 동시성 테스트에서 목 서버가 이상하게 느리면 이 숫자부터 본다.

gunicorn 설정 문서는 backlog를 넘으면 "클라이언트가 연결할 때 오류를 받는다"고 적는다. 하지만 이 Linux 실측에서 클라이언트는 대부분 오류 대신 1초 이상의 지연을 겪었고, 오류는 한참 뒤의 시간 초과나 연결 재설정으로 나타났다.

## 7. 고치는 방법과 그 대가

서버 쪽 두 가지(backlog 늘리기, accept 빨리 하기)와 클라이언트 쪽 한 가지(연결 재사용)가 효과가 있었고, 커널 설정 두 가지는 답이 되지 못했다.

가장 싸고 효과가 컸던 것은 backlog를 늘리는 방법이다. 앱의 backlog 인자와 `net.core.somaxconn`을 함께 봐야 하는데, 앱에서 4096을 줘도 somaxconn이 128인 커널(5.4 전)에서는 128로 잘리기 때문이다(2장). 다만 큐가 커도 처리 속도가 느리면 요청은 큐에서 기다린다. 큐는 짧은 몰림을 흡수할 뿐 처리량을 늘려 주지는 않는다.

accept도 빨리 해야 한다. accept 루프가 요청 처리와 같은 스레드에 있으면 처리 시간 동안 큐가 차므로(4장의 단일 스레드 서버), accept는 따로 돌리고 일은 워커에 넘긴다. 워커가 모두 바쁠 때 accept까지 멈추는 구조인지도 확인한다.

클라이언트 쪽에서는 연결을 재사용한다. 요청마다 새 연결을 맺지 않으면 SYN이 몰릴 일 자체가 줄어든다. keep-alive와 연결 풀은 [HTTP Keep-Alive와 HTTP/2·3]({% post_url 2026-11-29-http-keepalive-h2-h3-hol-blocking %}) 글에서, 연결을 자주 맺고 끊을 때 생기는 다른 문제는 [TIME_WAIT과 포트 고갈]({% post_url 2026-11-27-time-wait-and-port-exhaustion %}) 글에서 다뤘다.

**`tcp_abort_on_overflow`를 1로 바꾸는 것은 답이 아니다.** 커널 문서는 이 옵션을 "listening 데몬을 더 빨리 accept하게 조정할 수 없다고 정말 확신할 때만" 켜라고, 켜면 클라이언트에 해로울 수 있다고 쓴다. 3장 실험을 이 값으로 다시 돌려 보니(3회) 1초를 넘긴 요청은 70~91건으로 줄지 않았고, 연결 단계에서 RST로 바로 실패한 요청은 3~6건뿐이었다. 최대 응답 시간은 14.5~86.2초였고, 1회는 연결된 뒤 끊긴 요청도 21건 나왔다. 이 실험에서는 쿠키로 연결된 뒤의 지연이 그대로 남았다.

SYN 쿠키도 답이 아니다. 커널 문서는 쿠키가 대비책일 뿐이며 정상 요청이 많은 서버를 버티게 하는 데 쓰면 안 된다(MUST NOT)고 적고, 로그에 SYN flooding 경고가 찍혀도 실제로는 정상 부하라면 다른 설정을 조정하라고 한다.

## 8. QA 진단 절차

"가끔 1초씩 느리다"는 제보를 받았을 때 확인하는 순서다.

1. 분포를 본다. 클라이언트 쪽 지연이 1, 2, 3초(커널 6.5 이후) 또는 1, 3, 7초(그 전) 근처에 묶여 있으면 SYN 재전송을 의심한다. 서버 로그의 처리 시간에는 이 시간이 없다.
2. 서버 카운터를 본다. `nstat -az TcpExtListenOverflows TcpExtListenDrops`로 부하 전후 차이를 본다. 컨테이너처럼 nstat이 없으면 `/proc/net/netstat`의 `TcpExt` 두 줄을 읽으면 같다. 이 값은 시스템 전체 카운터라서 다른 서비스 몫이 섞일 수 있다.
3. 큐를 본다. 부하 중에 `ss -lnt`로 문제 포트의 Recv-Q가 Send-Q + 1에 닿는지 보고, 닿는다면 지금 큐가 가득 찬 것이다. Send-Q가 생각보다 작으면(5, 128) 기본값을 의심한다.
4. 커널 로그를 본다. `Possible SYN flooding on port ... Sending cookies.`가 있으면 SYN 큐까지 넘친 것이고, 공격이 아니어도 찍힌다.
5. 클라이언트 쪽에서 확인한다. 클라이언트 머신의 `TcpExtTCPSynRetrans`가 오르거나(이 카운터는 그 머신이 보낸 SYN-ACK 재전송도 함께 센다), 소켓의 `tcpi_total_retrans`가 1 이상이면 SYN이나 데이터를 다시 보낸 것이다.

2번은 Python으로 이렇게 읽었고, 모든 실험에서 이 함수로 카운터 차이를 쟀다.

```python
def mib():
    t = [l.split() for l in
         open("/proc/net/netstat")
         if l[:6] == "TcpExt"]
    d = dict(zip(t[0][1:],
             map(int, t[1][1:])))
    keys = ("ListenOverflows",
            "TCPSynRetrans",
            "SyncookiesSent")
    return {k: d[k] for k in keys}
```

### 회귀 테스트로 고정하기

동시 접속을 보내는 테스트 뒤에 `ListenOverflows`가 늘지 않았는지 확인하면 누가 backlog를 줄이거나 accept 구조를 바꿨을 때 바로 잡힌다. 두 번째 테스트는 일부러 큐를 채우는 대조군이라서, 카운터를 못 읽는 환경이면 대조군이 먼저 깨진다.

```python
def overflows(fn):
    k = "ListenOverflows"
    b = mib()[k]
    fn()
    return mib()[k] - b

def test_burst_fits_queue():
    out = []
    def go():
        out.append(run(128, 50))
    assert overflows(go) == 0
    res, _ = out[0]
    tot = [r[1] for r in res]
    assert max(tot) < 0.9
```

```text
2 passed in 0.74s
```

카운터가 시스템 전체 값이라 같은 머신에서 다른 서버가 넘치면 이 테스트도 실패하므로, CI처럼 격리된 환경에서 돌리는 것이 좋다.

## 체크리스트

- [ ] 지연 분포가 1초 단위(6.5 이후 1·2·3초, 그 전 1·3·7초)에 묶이는지 확인했다
- [ ] 부하 전후 `ListenOverflows`·`ListenDrops` 차이를 봤다
- [ ] 문제 포트의 Send-Q(backlog)가 의도한 값인지, somaxconn에 잘리지 않았는지 확인했다
- [ ] 커널 로그에 SYN flooding 경고가 있는지 봤다
- [ ] 목 서버·테스트 서버의 backlog 기본값(Python socketserver 5)을 확인했다
- [ ] `tcp_abort_on_overflow`와 SYN 쿠키를 해결책으로 쓰지 않았다

## 마치며

listen 큐가 넘치면 커널은 오류를 돌려주지 않고 SYN을 조용히 버린다. 그래서 문제는 **1초 단위의 지연**으로 보이고, 서버 로그에는 남지 않는다. 재전송이 같은 순간에 몰리면 1초가 몇십 초가 되기도 했다. 이 실험에서 backlog 128은 모두 0.21초 안에 끝났지만 backlog 5는 일부가 2분 넘게 걸렸다. 다만 모든 수치는 루프백 한 머신에서 잰 것이고, 클라이언트와 서버가 다른 머신인 환경은 측정하지 않았다.

지연이 40ms로 이상할 만큼 일정하면 [Nagle과 지연 ACK]({% post_url 2026-12-04-nagle-delayed-ack-40ms %})를, 1초 단위로 튀면 listen 큐를 먼저 의심해 볼 만하다. 부하 테스트 결과를 읽을 때의 함정은 [부하 테스트의 p99가 거짓말할 때]({% post_url 2026-12-03-load-test-p99-coordinated-omission %})에 정리했다.

## 참고 자료

- [Marek Majkowski, *SYN packet handling in the wild* (Cloudflare, 2018)](https://blog.cloudflare.com/syn-packet-handling-in-the-wild/): SYN 큐와 accept 큐, backlog+1, `ss`의 Recv-Q·Send-Q, ListenOverflows
- [Linux 커널 문서 ip-sysctl](https://github.com/torvalds/linux/blob/master/Documentation/networking/ip-sysctl.rst): `somaxconn`, `tcp_abort_on_overflow`, `tcp_syncookies`, `tcp_syn_linear_timeouts`, `tcp_rto_min_us`
- [Linux 소스 `net/ipv4/tcp_input.c`](https://github.com/torvalds/linux/blob/master/net/ipv4/tcp_input.c): `tcp_conn_request()`의 accept 큐 가득 참 처리, SYN flooding 로그
- [Linux 소스 `net/ipv4/tcp_minisocks.c`](https://github.com/torvalds/linux/blob/master/net/ipv4/tcp_minisocks.c): 마지막 ACK에서의 `listen_overflow`
- [Linux 소스 `include/net/sock.h`](https://github.com/torvalds/linux/blob/master/include/net/sock.h) · [`tcp_diag.c`](https://github.com/torvalds/linux/blob/master/net/ipv4/tcp_diag.c): `sk_acceptq_is_full()`, LISTEN 소켓의 Recv-Q·Send-Q
- [listen(2) 매뉴얼](https://github.com/mkerrisk/man-pages/blob/master/man2/listen.2): 큐가 가득 찰 때의 동작, somaxconn 상한
- [Patchwork, *tcp: make the first N SYN RTO backoffs linear* (2023)](https://patchwork.kernel.org/project/netdevbpf/patch/20230509180558.2541885-1-morleyd.kernel@gmail.com): `tcp_syn_linear_timeouts` 도입 이유
- [RFC 6298, *Computing TCP's Retransmission Timer*](https://www.rfc-editor.org/rfc/rfc6298): 초기 RTO 1초, 재전송마다 두 배
- [Node.js `net` 문서](https://nodejs.org/api/net.html) · [gunicorn `config.py`](https://github.com/benoitc/gunicorn/blob/master/gunicorn/config.py) · nginx·uvicorn·Go·CPython 소스: 기본 backlog 값

## 부록: 실측 파일

- `diag.py`: sock_diag 넷링크로 LISTEN 소켓의 Recv-Q·Send-Q 읽기
- `q.py`: backlog 인자별 실제 큐 크기
- `burst.py`: 단일 스레드 서버 버스트, `TCP_INFO`·카운터
- `stall2.py`: accept가 0.2초 멈춘 서버(별도 프로세스)
- `synsched.py`: SYN 재전송 시각
- `mock.py`: `ThreadingHTTPServer` 큐 5와 128 비교
- `test_backlog.py`: 회귀 테스트와 대조군

본문에는 핵심 부분만 실었다. 모든 실행은 루프백에서 했고, 클라이언트와 서버가 다른 머신인 환경의 수치는 측정하지 않았다. 실험 중에 `tcp_abort_on_overflow`와 `tcp_syn_linear_timeouts`를 바꿨다가 기본값으로 되돌렸다.
