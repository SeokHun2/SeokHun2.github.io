---
title: "요청이 늘 40ms씩 늦을 때 — Nagle 알고리즘과 지연 ACK의 교착을 실측으로 풀기"
excerpt: "헤더와 본문을 write 두 번으로 나눠 보내는 클라이언트는 루프백에서도 요청마다 44ms를 기다렸습니다. TCP_NODELAY를 켜거나 한 번에 보내면 0.04ms입니다. Nagle 알고리즘과 지연 ACK가 서로를 기다리는 구조를 재현하고, 라이브러리 기본값과 QA 진단 절차를 정리합니다."
categories: [Network]
tags: [TCP, Nagle, 지연ACK, TCP_NODELAY, TCP_QUICKACK, TCP_CORK, strace, 지연시간, 트러블슈팅]
permalink: /network/nagle-delayed-ack-40ms/
toc: true
toc_sticky: true
date: 2026-12-04 07:50:00 +0900
---

## 들어가며: 느린데 일정하게 느리다

성능 테스트에서 이상한 그래프를 만날 때가 있다. 응답 시간이 넓게 퍼지지 않고 **40ms 근처에 딱 붙어** 있다. 서버 처리 시간은 1ms도 안 되고, CPU도 한가하다. 같은 서버에 curl로 붙으면 빠르다. 우리 클라이언트로 붙을 때만 느리다.

이런 모양은 대개 TCP의 두 최적화가 서로를 기다리는 경우다. 보내는 쪽의 **Nagle 알고리즘**은 앞서 보낸 데이터의 ACK가 올 때까지 작은 데이터를 모아 둔다. 받는 쪽의 **지연 ACK(delayed ACK)**는 보낼 데이터가 생길 때까지 ACK를 잠시 미룬다. 둘 다 패킷 수를 줄이려는 좋은 규칙인데, 특정 순서로 만나면 타이머가 끝날 때까지 아무도 움직이지 않는다.

이 글은 그 교착을 루프백에서 재현해 숫자로 확인하고, 다섯 가지 해결 방법과 그 대가, 언어·라이브러리의 기본값, 그리고 QA가 의심 사례를 확인하는 순서를 정리한다.

| 요청 200건 | 중앙값 | 30ms 초과 |
|---|---:|---:|
| write 두 번 (Nagle 켬) | **44.00ms** | 199건 |
| 같은 코드 + NODELAY | **0.04ms** | 0건 |

---

## 실측 환경

| 항목 | 값 |
|---|---|
| 런타임 | Python 3.13.18, Node.js v22.23.5, pytest 9.1.1 |
| 머신 | Linux 6.18 컨테이너, 루프백(127.0.0.1) |
| 커널 설정 | `net.ipv4.tcp_autocorking = 1` (기본값) |
| 요청 모양 | 클라이언트가 헤더 200B, 본문 100B를 보내고 응답 100B를 기다림 |
| 서버 | 300B를 모두 받아야 응답 100B를 보냄 |
| 반복 | 연결 하나에서 200건, 설정마다 3회. 3회 값이 다르면 범위로 적음 |

본문에서 **실측**이라고 쓴 숫자는 모두 이 환경에서 나왔다. 루프백은 왕복 시간이 0에 가깝기 때문에 지연 ACK 타이머만 또렷하게 드러난다. 실제 네트워크에서는 여기에 왕복 시간이 더해진다. tcpdump는 컨테이너에 없어서, 패킷 수는 커널의 `TCP_INFO` 카운터로 셌다.

---

## 1. 두 규칙: Nagle과 지연 ACK

**Nagle 알고리즘**은 1984년 1월 RFC 896에 실렸다. 규칙은 한 문장이다. 앞서 보낸 데이터 중 ACK를 받지 못한 것이 있으면, 새로 들어온 데이터로 새 세그먼트를 만들지 않는다. RFC 원문은 이 억제를 타이머나 크기 조건 없이 "무조건" 적용하라고 썼다. Linux tcp(7)은 Nagle이 켜져 있으면 보낼 만큼 모일 때까지 데이터를 버퍼에 둔다고 설명한다.

**지연 ACK**는 RFC 1122 4.2.3.2절에 있다. 받은 데이터마다 바로 ACK를 보내지 않고 잠시 기다리면, 응답 데이터에 ACK를 얹어 보낼 수 있다. 단, 지연은 0.5초보다 짧아야 하고(MUST), 꽉 찬 세그먼트가 이어지면 적어도 두 개마다 ACK를 보내야 한다(SHOULD).

같은 RFC 1122의 4.2.3.4절은 TCP가 Nagle 알고리즘을 구현해야 한다(SHOULD)고 하면서, 응용이 연결마다 이를 끌 방법이 반드시 있어야 한다(MUST)고 덧붙인다. 그 방법이 `TCP_NODELAY` 소켓 옵션이다. 처음부터 "상황에 따라 끄는 것"이 설계에 들어 있었다는 뜻이다.

지연 ACK의 실제 대기 시간은 OS마다 다르다. 이 환경에서 서버 소켓의 `TCP_INFO`가 보고한 ACK 타임아웃(`tcpi_ato`)은 **40,000µs, 즉 40ms**였다(실측). Microsoft 문서는 Windows TCP 스택의 지연 ACK 타이머를 200ms로 설명한다.

---

## 2. 둘이 만나면: write-write-read 교착

문제가 되는 순서는 "쓰고, 또 쓰고, 읽기"다. HTTP 요청의 헤더와 본문을 따로 `write()`하거나, 길이 접두사와 메시지를 따로 보내는 프로토콜에서 흔하다.

<svg viewBox="0 0 520 400" width="100%" role="img" aria-label="write-write-read 교착 시퀀스. 클라이언트가 헤더 200바이트를 보낸다. 본문 100바이트는 헤더의 ACK가 오지 않아 Nagle 알고리즘에 의해 보류된다. 서버는 300바이트가 다 오지 않아 응답하지 않고, 보낼 데이터가 없으니 ACK를 지연 ACK 타이머 40ms 동안 미룬다. 40ms 뒤 ACK가 가면 클라이언트가 본문을 보내고, 서버가 응답한다. 실측 중앙값은 Nagle을 켰을 때 44.0ms, TCP_NODELAY일 때 0.04ms다.">
  <defs>
    <marker id="nd-ar" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
      <path d="M0,0 L10,5 L0,10 z" fill="#334155"/>
    </marker>
    <marker id="nd-arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
      <path d="M0,0 L10,5 L0,10 z" fill="#b91c1c"/>
    </marker>
    <style>
      .nd-h { font: 600 14px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #1e293b; }
      .nd-t { font: 13px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #1e293b; }
      .nd-r { font: 600 13px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #b91c1c; }
      .nd-s { font: 12px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #64748b; }
      .nd-life { stroke: #94a3b8; stroke-width: 2; }
      .nd-msg { stroke: #334155; stroke-width: 2; }
      .nd-ack { stroke: #b91c1c; stroke-width: 2; stroke-dasharray: 5 4; }
      .nd-wait { fill: #fee2e2; }
      .nd-hold { fill: #fef3c7; stroke: #d97706; stroke-width: 1; }
    </style>
  </defs>
  <rect x="0" y="0" width="520" height="400" rx="8" fill="#f8fafc"/>
  <text class="nd-h" x="70" y="30" text-anchor="middle">클라이언트</text>
  <text class="nd-h" x="450" y="30" text-anchor="middle">서버</text>
  <rect class="nd-wait" x="440" y="98" width="20" height="140"/>
  <line class="nd-life" x1="70" y1="42" x2="70" y2="360"/>
  <line class="nd-life" x1="450" y1="42" x2="450" y2="360"/>
  <line class="nd-msg" x1="70" y1="60" x2="448" y2="92" marker-end="url(#nd-ar)"/>
  <text class="nd-t" x="250" y="62" text-anchor="middle">① 헤더 200B 전송</text>
  <rect class="nd-hold" x="78" y="104" width="214" height="28" rx="4"/>
  <text class="nd-t" x="86" y="123">② 본문 100B 보류 (Nagle)</text>
  <text class="nd-t" x="430" y="160" text-anchor="end">③ 300B가 안 와서 응답 못 함</text>
  <text class="nd-r" x="430" y="190" text-anchor="end">④ 보낼 게 없으니 ACK도 미룸</text>
  <text class="nd-s" x="430" y="210" text-anchor="end">지연 ACK 타이머 40ms</text>
  <line class="nd-ack" x1="450" y1="240" x2="72" y2="262" marker-end="url(#nd-arr)"/>
  <text class="nd-r" x="250" y="240" text-anchor="middle">⑤ 40ms 뒤에야 ACK</text>
  <line class="nd-msg" x1="70" y1="276" x2="448" y2="298" marker-end="url(#nd-ar)"/>
  <text class="nd-t" x="250" y="280" text-anchor="middle">⑥ 이제 본문 100B 전송</text>
  <line class="nd-msg" x1="450" y1="312" x2="72" y2="334" marker-end="url(#nd-ar)"/>
  <text class="nd-t" x="250" y="316" text-anchor="middle">⑦ 응답 100B</text>
  <text class="nd-s" x="260" y="386" text-anchor="middle">실측 중앙값: Nagle 켬 44.0ms · TCP_NODELAY 0.04ms</text>
</svg>

순서대로 보면 이렇다.

1. 헤더 200B는 앞에 ACK를 기다리는 데이터가 없으니 바로 나간다.
2. 본문 100B는 작고, 헤더의 ACK가 아직 없다. Nagle 규칙에 따라 보류된다.
3. 서버는 300B를 다 받아야 응답한다. 200B만 왔으니 응답할 데이터가 없다.
4. 응답 데이터가 없으니 ACK를 얹을 곳도 없다. 지연 ACK 타이머가 끝날 때까지 ACK를 미룬다.
5. 40ms 뒤 ACK가 가고, 그제야 본문이 나가고, 응답이 온다.

어느 쪽도 버그가 아니다. 각자 규칙대로 상대의 다음 행동을 기다렸을 뿐이다. 그래서 지연이 들쭉날쭉하지 않고 **타이머 값 근처에 모인다**. 이 모양이 진단의 첫 단서다.

---

## 3. 재현: 루프백에서 44ms

클라이언트 핵심은 아래와 같다. 서버는 300B가 모일 때까지 읽고 100B를 돌려준다.

```python
# nagle_lab.py 클라이언트 (요약)
T = socket.IPPROTO_TCP
c = socket.create_connection(
    ("127.0.0.1", port))
c.setsockopt(
    T, socket.TCP_NODELAY, nd)
for _ in range(200):
    t0 = time.perf_counter()
    c.sendall(b"h" * 200)   # 헤더
    c.sendall(b"b" * 100)   # 본문
    got = 0
    while got < 100:  # 응답 100B
        got += len(c.recv(4096))
    dt = time.perf_counter() - t0
    lat.append(dt)
```

실행 출력의 앞부분이다(실측).

```text
# Python 3.13.18, kernel 6.18.44-fc-v1157, N=200
case            med_ms  p99_ms  >30ms  segs/req
split            44.00   45.10   199     2.00
  server tcpi_ato(us) first/median: 40000 40000.0
split+NODELAY     0.04    0.54     0     2.00
```

200건 중 199건이 30ms를 넘었다. 넘지 않은 1건은 따로 3회 확인한 결과 매번 연결의 첫 요청(0.09~0.21ms)이었다. tcp(7) 매뉴얼은 커널이 내부 처리와 지연 ACK 타임아웃 같은 요인에 따라 quickack 모드에 들어가고 나온다고 설명한다. 다만 첫 요청이 어떤 경로로 빨랐는지는 이 글에서 따로 확인하지 않았다.

측정된 44ms는 `tcpi_ato` 40ms보다 약 4ms 길다. 3회 반복의 중앙값이 모두 44.00ms로 같았지만, 이 4ms의 출처(타이머 해상도 등)는 확인하지 않았다. 중요한 것은 처리 시간 0.04ms짜리 요청이 **1,000배 넘게** 느려졌다는 사실이다.

---

## 4. 고치는 다섯 가지 방법과 그 대가

같은 요청 모양으로 방법마다 200건씩 3회를 쟀다(실측). `세그먼트/요청`은 클라이언트 `TCP_INFO`의 송신 세그먼트 수를 요청 수로 나눈 값이다.

| 방법 | 중앙값(ms) | 30ms 초과 | 세그먼트/요청 |
|---|---:|---:|---:|
| 그대로 (Nagle 켬) | 44.00 | 199 | 2 |
| `TCP_NODELAY` | 0.04 | 0 | 2 |
| 한 버퍼로 합쳐 `send` | 0.04 | 0 | 1 |
| `sendmsg`(writev) | 0.03~0.05 | 0 | 1 |
| `TCP_CORK` 막고 풀기 | 0.04 | 0 | 1 |
| 서버 `TCP_QUICKACK` | 0.04~0.05 | 0 | 2 |

p99는 그대로일 때 3회 범위 45.10~47.96ms, 나머지 다섯 방법은 0.07~0.54ms였다.

다섯 방법 모두 40ms를 없앴다. 차이는 **패킷 수**다. `TCP_NODELAY`와 `TCP_QUICKACK`은 요청당 세그먼트 2개를 그대로 보내고, 합쳐 보내는 세 방법은 1개로 줄인다. 코드로는 이렇게 쓴다.

```python
import socket as so
T = so.IPPROTO_TCP
H, B = header, body
# 1) 합쳐서 한 번에
c.sendall(H + B)
# 2) 버퍼 두 개를 시스템 호출 하나로
c.sendmsg([H, B])
# 3) Linux 전용: 막고, 쓰고, 풀기
c.setsockopt(T, so.TCP_CORK, 1)
c.sendall(H); c.sendall(B)
c.setsockopt(T, so.TCP_CORK, 0)
# 4) Nagle 끄기
c.setsockopt(T, so.TCP_NODELAY, 1)
# 5) 받는 쪽, recv 할 때마다 다시
s.setsockopt(T, so.TCP_QUICKACK, 1)
```

tcp(7) 매뉴얼에 따르면 `TCP_QUICKACK`은 영구 설정이 아니고 quickack 모드로 한 번 전환할 뿐이다. 그래서 실험에서도 `recv()` 뒤마다 다시 켰다. `TCP_CORK`는 코르크를 풀 때 모인 데이터를 보내며, 막아 둘 수 있는 시간에 200ms 상한이 있다. 두 옵션 모두 매뉴얼이 "이식성이 필요한 코드에는 쓰지 말라"고 적어 둔 Linux 전용 옵션이다.

### Nagle을 끄는 대가: 작은 쓰기가 많을 때

Nagle이 원래 막으려던 상황도 재 봤다. 응답을 기다리지 않고 10바이트를 2,000번 연달아 보내는 경우다(실측, 3회).

| 설정 | 세그먼트 | 시간 |
|---|---:|---:|
| Nagle 켬 | 355~410 | 6.5~7.2ms |
| NODELAY | 1,060~2,001 | 7.0~13.8ms |

Nagle을 끄면 세그먼트가 최대 2,001개, 즉 쓰기 한 번에 하나씩 나간다. Nagle을 켜면 355~410개로 모인다. `TCP_NODELAY` 쪽 개수가 회차마다 크게 흔들린 것은 커널의 `tcp_autocorking`이 일부를 합쳤기 때문일 수 있다. 매뉴얼은 이 기능이 같은 흐름의 앞 패킷이 큐에 남아 있을 때 작은 쓰기를 합친다고 설명한다. 다만 회차별 원인을 따로 나눠 보지는 않았다.

정리하면 `TCP_NODELAY`는 지연을 없애지만 작은 쓰기를 그대로 작은 패킷으로 만든다. 그래서 가장 좋은 처방은 **응용이 직접 모아서 한 번에 쓰는 것**이고, `TCP_NODELAY`는 그 위에 얹는 안전장치로 보는 편이 낫다. Marc Brooker는 2024년 글에서 지연에 민감한 데이터센터 시스템이라면 `TCP_NODELAY`를 걱정 없이 켜라고, 그것이 기본값이어야 한다고까지 썼다.

---

## 5. 언어·라이브러리 기본값

같은 증상이 "우리 클라이언트로만" 나는 이유는 기본값이 제각각이기 때문이다. 문서나 소스로 확인한 것과, 이 환경에서 잰 것을 나눠 적었다.

| 대상 | 기본 동작 | 확인 방법 |
|---|---|---|
| curl / libcurl | Nagle 끔. 7.50.2부터 기본값 1 | 공식 문서 |
| Go net 패키지 | Nagle 끔. SetNoDelay 기본 true | 표준 라이브러리 소스 |
| Python http.client | 연결 직후 NODELAY 켬 | CPython 3.13 소스 |
| urllib3 2.x | 기본 소켓 옵션에 NODELAY | 2.8.0 소스 |
| Python socket 직접 | Nagle 켬 | 실측 (위 표) |
| Python socketserver | Nagle 켬 | CPython 3.13 소스 |
| Node.js 22 net.Socket | Nagle 켬 | 실측 + strace |

Python `http.client`는 헤더를 보낸 뒤 본문을 별도 `send()`로 보낸다. 그런데도 느리지 않은 이유는 `connect()`에서 `TCP_NODELAY`를 켜기 때문이다. 반면 서버용 `socketserver`의 요청 핸들러는 `disable_nagle_algorithm = False`가 기본이다. 직접 만든 소켓 클라이언트나 사내 바이너리 프로토콜은 이런 보호가 없다. 테스트 도구나 목 서버를 직접 짤 때 특히 조심해야 한다.

Node.js는 같은 두 번의 `write()`로 쟀다. 기본값에서 중앙값 44.00~44.01ms, `setNoDelay(true)` 뒤 0.05ms였다(실측, 3회). 아래는 strace로 본 시스템 호출이다.

```bash
strace -f -s 8 \
  -e trace=setsockopt,write \
  -o st.txt node one.js nodelay
grep -E "setsockopt|write\(21" st.txt
```

```text
1950  setsockopt(21, SOL_TCP, TCP_NODELAY, [1], 4) = 0
1950  write(21, "hhhhhhhh"..., 200)     = 200
1950  write(21, "bbbbbbbb"..., 100)     = 100
```

기본값으로 돌리면 첫 줄 `setsockopt`가 사라지고 `write` 두 줄만 남는다. 라이브러리 문서를 찾기 전에 이렇게 **실제로 옵션을 켰는지**를 먼저 보는 편이 빠르다.

---

## 6. QA 진단 절차

"가끔이 아니라 늘 조금 느리다"는 제보를 받았을 때 확인하는 순서다.

1. **분포 모양을 본다.** 평균 말고 히스토그램을 본다. 값이 40ms 근처(Linux) 또는 200ms 근처(Windows 지연 ACK)에 몰리면 이 문제를 의심한다. 넓게 퍼지면 다른 원인이다.
2. **요청 모양을 본다.** 한 요청이 `write`/`send` 두 번 이상으로 나가는지 strace(Linux)로 확인한다. 이어서 응답을 기다리는 `read`가 오면 write-write-read다.
3. **옵션을 본다.** 같은 strace에서 `TCP_NODELAY` 설정이 있는지 확인한다. 위 Node 예시처럼 한 줄로 갈린다.
4. **받는 쪽을 본다.** 서버 소켓에서 `TCP_INFO`의 `tcpi_ato`를 읽으면 현재 ACK 지연 값을 알 수 있다. 이 실험에서는 40,000µs였다.
5. **한 변수만 바꿔 다시 잰다.** 클라이언트에 `TCP_NODELAY`만 켜서 분포가 0 근처로 내려가면 확정이다. 그다음 쓰기를 합치는 근본 수정으로 간다.

4번은 Python에서 이렇게 읽었다. 오프셋 12는 Linux `struct tcp_info`의 `tcpi_ato` 자리이며, 이 커널에서 40,000이라는 값으로 확인했다.

```python
T = socket.IPPROTO_TCP
b = s.getsockopt(
    T, socket.TCP_INFO, 232)
(ato_us,) = struct.unpack_from(
    "I", b, 12)
```

### 회귀 테스트로 고정하기

고친 뒤에는 다시 생기지 않게 테스트로 남긴다. 라이브러리를 올리다 기본값이 바뀌거나, 누가 쓰기를 둘로 나누면 바로 잡힌다.

```python
CASES = [("split", True),
         ("join", False),
         ("sendmsg", False)]

@pytest.mark.parametrize(
    "m,nd", CASES)
def test_no_40ms_stall(m, nd):
    lat, *_ = run(m, nd)
    assert st.median(lat) < 5
    assert max(lat) <= 30

def test_nagle_split_stalls():
    lat, *_ = run("split", False)
    assert st.median(lat) > 30
```

```text
4 passed in 8.80s
```

마지막 테스트는 일부러 문제를 재현하는 "대조군"이다. 커널이나 환경이 바뀌어 교착이 아예 재현되지 않으면 이 테스트가 깨지고, 그러면 위의 통과 결과도 믿을 수 없다는 신호가 된다.

---

## 체크리스트

- [ ] 지연 분포가 40ms(Linux)·200ms(Windows) 근처에 몰려 있는지 히스토그램으로 확인했다
- [ ] 한 요청이 `write` 두 번 이상으로 나가는지 strace로 확인했다
- [ ] 클라이언트 소켓의 `TCP_NODELAY` 설정 여부를 확인했다
- [ ] 근본 수정은 쓰기 합치기(한 버퍼, `sendmsg`/writev)로 하고, `TCP_NODELAY`는 보조로 켰다
- [ ] 직접 짠 테스트 도구·목 서버의 소켓 옵션도 점검했다
- [ ] 수정 전후를 같은 요청 수로 재고, 회귀 테스트에 대조군을 넣었다

---

## 마치며

Nagle 알고리즘과 지연 ACK는 각자 40년 안팎 패킷 수를 줄여 온 규칙이다. 문제는 둘을 동시에 만나는 "쓰고, 쓰고, 읽기" 패턴에서만 생기고, 그때 지연은 들쭉날쭉하지 않고 타이머 값에 붙는다. 그래서 숫자가 **이상하게 일정할 때** 이 조합을 떠올리면 된다.

연결 재사용과 HOL 블로킹은 [HTTP/1.1 Keep-Alive vs HTTP/2 vs HTTP/3]({% post_url 2026-11-29-http-keepalive-h2-h3-hol-blocking %}) 글에, 연결이 끝난 뒤 남는 상태는 [TIME_WAIT과 포트 고갈]({% post_url 2026-11-27-time-wait-and-port-exhaustion %}) 글에 정리했다. 부하 테스트에서 지연 숫자를 읽을 때의 함정은 [부하 테스트의 p99가 거짓말할 때]({% post_url 2026-12-03-load-test-p99-coordinated-omission %})를 함께 보면 좋다.

---

## 참고 자료

- [RFC 896, *Congestion Control in IP/TCP Internetworks* (1984)](https://www.rfc-editor.org/rfc/rfc896.html) — Nagle 알고리즘 원문
- [RFC 1122 4.2.3.2, *When to Send an ACK Segment*](https://freesoft.org/CIE/RFC/1122/110.htm) — 지연 ACK 0.5초 상한, 두 세그먼트마다 ACK
- [RFC 1122 4.2.3.4, *When to Send Data*](https://freesoft.org/CIE/RFC/1122/112.htm) — Nagle 구현(SHOULD)과 연결별로 끌 방법(MUST)
- [tcp(7) — Linux manual page](https://man.archlinux.org/man/tcp.7.en.txt) — `TCP_NODELAY`, `TCP_CORK`, `TCP_QUICKACK`, `tcp_autocorking`
- [curl — CURLOPT_TCP_NODELAY](https://curl.se/libcurl/c/CURLOPT_TCP_NODELAY.html) — 기본값 1, 7.50.2에서 변경
- [Go 표준 라이브러리 `net/tcpsock.go`](https://golang.google.cn/src/net/tcpsock.go?m=text) — `SetNoDelay` 기본값 true
- [Microsoft — Design issues: Sending small data segments over TCP with Winsock](https://learn.microsoft.com/en-US/troubleshoot/windows/win32/data-segment-tcp-winsock) — Windows 지연 ACK 200ms, Nagle과의 상호작용
- [Marc Brooker, *It's always TCP_NODELAY. Every damn time.* (2024)](https://brooker.co.za/blog/2024/05/09/nagle.html) — 데이터센터 시스템에서 `TCP_NODELAY` 권고

## 부록: 실측 파일

| 파일 | 역할 |
|---|---|
| `nagle_lab.py` | 서버·클라이언트, 방법 6가지 × 3회, `TCP_INFO`로 `ato`·세그먼트 수 |
| `node_client.js` | Node.js `net.Socket` 기본값과 `setNoDelay(true)` 비교 |
| `one.js` | strace용 요청 1건 |
| `test_nagle.py` | 40ms 회귀 테스트와 대조군 |

본문에는 핵심 부분만 실었다. 모든 실행은 루프백에서 했고, 실제 네트워크(왕복 시간이 있는 환경)에서의 수치는 측정하지 않았다.
