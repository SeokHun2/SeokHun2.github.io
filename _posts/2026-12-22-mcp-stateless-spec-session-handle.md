---
title: "MCP가 무상태로 바뀌었는데도 장바구니가 사라지는 경우"
excerpt: "2026-07-28 MCP 스펙은 세션과 initialize 핸드셰이크를 없앴습니다. 서버 3대 앞에서 장바구니 200개를 채워 보니, 옛 스펙은 온전한 장바구니가 0~3개였고 새 스펙도 상태를 메모리에 두면 0~1개였습니다. 200개를 지킨 것은 스펙 버전보다 상태를 둔 자리였습니다."
categories: [AI]
tags: [MCP, ModelContextProtocol, 무상태, 세션, 로드밸런서, AI에이전트, JSON-RPC, 배포]
permalink: /ai/mcp-stateless-spec-session-handle/
toc: true
toc_sticky: true
date: 2026-12-22 07:50:00 +0900
---

## 들어가며

장바구니 도구를 가진 MCP 서버를 만들었다고 하자. 노트북에서 한 대로 띄웠을 때는 잘 되는데, 서버를 세 대로 늘리자 에이전트가 다섯 개를 담고도 "장바구니가 비어 있다"고 답한다. 서버 로그에 500 오류는 없다.

원인은 옛 MCP 스펙의 세션이다. 서버가 세션을 자기 메모리에 두면, 다음 요청이 옆 서버로 갔을 때 그 서버는 세션을 모른다. 2026-07-28에 나온 스펙은 이 세션을 아예 없앴고, 공식 블로그는 이렇게 적었다.

> Any request can now land on any server instance behind a plain round-robin load balancer without needing shared storage.

그러면 새 스펙으로 옮기기만 하면 장바구니도 안전해질까. 두 스펙의 서버를 작게 만들어 서버 3대 앞에서 장바구니 200개에 물건을 다섯 개씩 담아 봤다. 표는 마지막에 다섯 개가 그대로 있던 장바구니 수이고, 난수 시드를 바꿔 세 번 실측한 범위다. 요청을 같은 서버로 묶어 주는 고정 라우팅은 켜지 않았다.

| 상태를 둔 곳 | 옛 스펙 | 새 스펙 |
|---|---:|---:|
| 서버 메모리 | 0~3 | 0~1 |
| 공유 DB | 200 | 200 |

스펙을 바꿔도 상태가 서버 메모리에 있으면 똑같이 사라졌고, 공유 DB에 두면 옛 스펙으로도 200개가 모두 남았다. 공식 블로그의 문장은 프로토콜 세션에 대한 말이고, 장바구니 같은 애플리케이션 상태는 여전히 서버를 만드는 사람의 몫이다.

## 먼저 알아둘 용어

- MCP(Model Context Protocol): AI 에이전트가 외부 도구를 부르는 공통 규격이다. 도구 호출은 `tools/call`이라는 JSON 메시지로 오간다.
- 세션: 여러 요청을 한 묶음으로 기억하는 것이다. 옛 스펙에서는 서버가 `MCP-Session-Id`라는 번호표를 주고, 클라이언트가 요청마다 그 번호를 보여 줬다.
- 고정 라우팅(sticky session): 로드밸런서가 번호표를 보고 같은 손님을 늘 같은 서버로 보내는 설정이다.
- 핸들: 도구가 돌려주는 식별자다. `create_basket`이 `basket_id`를 주면, 다음 호출에서 그 값을 인자로 다시 넘긴다.

## 스펙에서 바뀐 것

새 스펙의 변경 목록 두 번째 항목은 "Make MCP stateless: remove the `initialize`/`notifications/initialized` handshake."로 시작한다. 옛 스펙에서는 도구를 부르기 전에 `initialize`를 보내고, 세션 번호를 받고, `notifications/initialized`로 확인까지 해야 했다. 이제는 첫 요청이 바로 `tools/call`이어도 된다.

대신 예전에 처음 한 번 알려 주던 정보를 요청마다 싣는다. 스펙 문서에 있는 예시 요청이다.

```http
POST /mcp HTTP/1.1
Content-Type: application/json
MCP-Protocol-Version: 2026-07-28
Mcp-Method: tools/call
Mcp-Name: get_weather
```

본문의 `_meta`에도 프로토콜 버전과 클라이언트 기능(capabilities)이 들어간다. 도구 이름이 헤더에도 있어서, 게이트웨이는 본문을 열지 않고 어떤 도구를 부르는지 알 수 있다.

공식 Python SDK(`mcp`)는 2026-12-18에 2.4.0이 올라왔고, 저장소의 별은 2026-12-22 기준 25,214개다. 이번에는 이 SDK를 돌리지 않았다. 글을 쓴 환경의 권한 검사가 패키지 설치를 거부해서, 스펙 원문을 읽고 실험에 필요한 부분만 파이썬 표준 라이브러리로 구현했다. 따라서 아래 숫자는 스펙대로 만든 최소 서버의 동작이고, 특정 SDK의 성능이나 버그를 뜻하지 않는다.

## 서버 3대에 나눠 보내면

Python 3.13.18로 서버 프로세스 3개와 로드밸런서 1개를 띄웠다. 클라이언트 200개가 각자 장바구니를 만들어 물건을 5개 담고, 마지막에 개수를 묻는다. 클라이언트들의 순서는 뒤섞었고 요청은 하나씩 차례로 보냈다. 로드밸런서는 요청마다 서버를 무작위로 고른다.

<svg viewBox="0 0 520 410" width="100%" role="img" aria-label="상태를 두는 자리에 따른 차이. 위 그림에서는 세션이 서버 1의 메모리에만 있어서, 로드밸런서가 다음 요청을 서버 2로 보내면 모르는 번호라고 거절한다. 아래 그림에서는 서버 3대가 모두 같은 DB에서 장바구니를 찾으므로 어느 서버로 가도 결과가 같다.">
  <style>
    .ms-h { font: 600 14px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #1e293b; }
    .ms-b { font: 600 13px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #1e293b; }
    .ms-s { font: 12px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #475569; }
    .ms-box { fill: #e0e7ff; stroke: #6366f1; stroke-width: 1.2; }
    .ms-ok { fill: #dcfce7; stroke: #16a34a; stroke-width: 1.2; }
    .ms-bad { fill: #fee2e2; stroke: #dc2626; stroke-width: 1.2; }
    .ms-gray { fill: #f1f5f9; stroke: #94a3b8; stroke-width: 1.2; }
    .ms-ar { stroke: #334155; stroke-width: 1.5; }
    .ms-re { stroke: #dc2626; stroke-width: 1.8; }
    .ms-sep { stroke: #cbd5e1; stroke-width: 1; }
  </style>
  <defs>
    <marker id="ms-m" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="#334155"/></marker>
    <marker id="ms-r" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="#dc2626"/></marker>
  </defs>
  <rect x="0" y="0" width="520" height="410" rx="8" fill="#f8fafc"/>
  <text class="ms-h" x="20" y="28">상태가 서버 메모리에 있을 때</text>
  <rect class="ms-gray" x="20" y="92" width="92" height="40" rx="6"/>
  <text class="ms-b" x="66" y="117" text-anchor="middle">에이전트</text>
  <rect class="ms-gray" x="150" y="92" width="100" height="40" rx="6"/>
  <text class="ms-b" x="200" y="117" text-anchor="middle">로드밸런서</text>
  <rect class="ms-ok" x="330" y="44" width="170" height="38" rx="6"/>
  <text class="ms-b" x="415" y="68" text-anchor="middle">서버 1: 상태 있음</text>
  <rect class="ms-bad" x="330" y="93" width="170" height="38" rx="6"/>
  <text class="ms-b" x="415" y="117" text-anchor="middle">서버 2: 처음 보는 번호</text>
  <rect class="ms-gray" x="330" y="142" width="170" height="38" rx="6"/>
  <text class="ms-b" x="415" y="166" text-anchor="middle">서버 3</text>
  <line class="ms-ar" x1="112" y1="112" x2="149" y2="112" marker-end="url(#ms-m)"/>
  <line class="ms-ar" x1="250" y1="104" x2="329" y2="64" marker-end="url(#ms-m)"/>
  <line class="ms-re" x1="250" y1="112" x2="329" y2="112" marker-end="url(#ms-r)"/>
  <text class="ms-s" x="248" y="66">첫 요청</text>
  <text class="ms-s" x="256" y="132">다음 요청</text>
  <line class="ms-sep" x1="20" y1="202" x2="500" y2="202"/>
  <text class="ms-h" x="20" y="232">상태가 공유 DB에 있을 때</text>
  <rect class="ms-gray" x="20" y="296" width="78" height="40" rx="6"/>
  <text class="ms-b" x="59" y="321" text-anchor="middle">에이전트</text>
  <rect class="ms-gray" x="132" y="296" width="86" height="40" rx="6"/>
  <text class="ms-b" x="175" y="321" text-anchor="middle">로드밸런서</text>
  <rect class="ms-box" x="272" y="248" width="80" height="38" rx="6"/>
  <text class="ms-b" x="312" y="272" text-anchor="middle">서버 1</text>
  <rect class="ms-box" x="272" y="297" width="80" height="38" rx="6"/>
  <text class="ms-b" x="312" y="321" text-anchor="middle">서버 2</text>
  <rect class="ms-box" x="272" y="346" width="80" height="38" rx="6"/>
  <text class="ms-b" x="312" y="370" text-anchor="middle">서버 3</text>
  <rect class="ms-ok" x="410" y="286" width="90" height="60" rx="6"/>
  <text class="ms-b" x="455" y="312" text-anchor="middle">공유 DB</text>
  <text class="ms-s" x="455" y="332" text-anchor="middle">장바구니</text>
  <line class="ms-ar" x1="98" y1="316" x2="131" y2="316" marker-end="url(#ms-m)"/>
  <line class="ms-ar" x1="218" y1="308" x2="271" y2="268" marker-end="url(#ms-m)"/>
  <line class="ms-ar" x1="218" y1="316" x2="271" y2="316" marker-end="url(#ms-m)"/>
  <line class="ms-ar" x1="218" y1="324" x2="271" y2="364" marker-end="url(#ms-m)"/>
  <line class="ms-ar" x1="352" y1="268" x2="409" y2="302" marker-end="url(#ms-m)"/>
  <line class="ms-ar" x1="352" y1="316" x2="409" y2="316" marker-end="url(#ms-m)"/>
  <line class="ms-ar" x1="352" y1="364" x2="409" y2="330" marker-end="url(#ms-m)"/>
</svg>

옛 스펙 서버부터 보자. 서버가 1대일 때와 3대일 때의 출력이다(시드 1).

```text
old x1           ok 200/200 req  1600 404    0
  carts 5:200
old x3           ok   0/200 req  8764 404 4095
  reinit 2388 toolerr 0 giveup 0 noans 0
  carts 0:126 1:51 2:18 3:3 4:2
```

`carts`는 "마지막에 센 개수:장바구니 수"다. 다섯 개를 담은 200개 중 126개가 빈 장바구니로 끝났고, 다섯 개가 다 남은 것은 없었다. 요청 수는 1,600번에서 8,764번으로 5.5배가 됐다.

더 곤란한 것은 `toolerr 0`이다. 도구 오류가 한 번도 보고되지 않았다. 옛 스펙은 세션 번호를 보냈다가 404를 받은 클라이언트가 "**MUST** start a new session"이라고 정한다. 그래서 실험의 클라이언트도 404를 받으면 새 세션을 열고 같은 호출을 다시 보냈다. 새 세션의 장바구니는 비어 있지만 호출 자체는 성공하니, 에이전트 쪽에서는 물건이 사라진 줄 모른다.

로드밸런서에 고정 라우팅을 켜자 같은 서버 코드로 200개가 모두 온전했다. 세션을 쓰는 옛 스펙 서버를 여러 대로 운영할 때 고정 라우팅이나 공유 세션 저장소가 필요했던 이유다.

## 새 스펙인데도 사라지는 경우

새 스펙 서버는 세션 대신 핸들을 쓴다. `create_basket`이 `basket_id`를 돌려주고 `add_item`이 그 값을 받는다. 그런데 장바구니 내용을 파이썬 딕셔너리, 즉 서버 메모리에 두면 어떻게 될까.

```text
new x3 mem       ok   0/200 req  1400 404    0
  reinit 0 toolerr 778 giveup 0 noans 137
  carts 0:9 1:15 2:19 3:16 4:4
new x3 db        ok 200/200 req  1400 404    0
  carts 5:200
```

세션은 없어졌지만 `basket_id`를 아는 서버는 여전히 한 대뿐이다. 처음 만든 서버로 나머지 여섯 번의 호출이 모두 가야 온전하니 확률은 (1/3)⁶, 약 0.14%다. 200개 중 0~1개만 남은 결과와 맞는다. 저장소를 SQLite 파일 하나로 바꾸자 같은 요청 1,400번으로 200개가 모두 온전했다.

달라진 점도 있다. 이번에는 `toolerr`가 778번 찍혔다. 옛 스펙 실험에서는 클라이언트가 세션을 새로 열며 문제를 덮었는데, 핸들 방식에서는 "모르는 basket_id"라는 도구 오류가 에이전트에게 그대로 간다. 물건이 사라지는 것은 같아도 원인을 찾기는 훨씬 쉽다.

반대쪽도 확인했다. 옛 스펙 서버의 세션을 같은 SQLite 파일에 두면 고정 라우팅 없이도 세 시드 모두 200개가 남았다. 결과를 가른 것은 상태를 둔 자리였고, 새 스펙은 그 자리를 도구 인자로 드러나게 만든 셈이다.

### 고정 라우팅은 배포할 때 깨진다

"옛 스펙에 고정 라우팅이면 충분하지 않나"라는 생각이 들 수 있다. 그래서 실험 도중에 서버 3대를 한 대씩 차례로 재시작했다. 재시작하는 동안에는 요청을 멈춰서, 달라지는 것은 메모리가 비워지는 것뿐이다. 표의 "옛·고정"은 옛 스펙에 고정 라우팅, "새·DB"는 새 스펙에 공유 DB이고, 숫자는 온전한 장바구니 수다.

| 재시작 | 시드 1 | 시드 2 | 시드 3 |
|---|---:|---:|---:|
| 옛·고정 | 25 | 29 | 30 |
| 새·DB | 200 | 200 | 200 |

고정 라우팅은 요청을 같은 서버로 보내 줄 뿐, 그 서버가 재시작하며 잃은 메모리까지 되살리지는 못한다. 평소에는 멀쩡하다가 배포한 날에만 장바구니가 비는 서비스라면 이 조합을 먼저 의심할 만하다.

## 요청은 줄고, 한 번의 크기는 커진다

핸드셰이크가 사라진 대신 요청마다 `_meta`와 헤더가 붙는다. 클라이언트가 직접 넣은 헤더와 본문의 바이트를 더해 봤다. 두 스펙 모두 `add_item`에 물건 이름만 넘기는 조건으로 맞췄고, `basket_id`를 함께 넘기면 새 스펙 쪽에 47바이트가 더 붙는다.

```text
calls  1: old   725 B  3 req / new   450 B  1 req
calls  2: old   994 B  4 req / new   900 B  2 req
calls  3: old  1263 B  5 req / new  1350 B  3 req
calls 20: old  5836 B 22 req / new  9000 B 20 req
```

한 번만 부르고 끝나는 도구라면 요청이 3번에서 1번으로 줄고 바이트도 적다. 세 번째 호출부터는 새 스펙이 더 많이 보내고, 20번이면 1.5배다. 그래도 차이는 3KB 남짓이라, 왕복 횟수가 줄어드는 쪽이 더 크게 느껴지는 환경이 있을 것이다. 네트워크 지연까지 넣은 시간은 측정하지 않았다.

## 헤더만 믿는 게이트웨이의 구멍

`Mcp-Name` 헤더가 생겨서 게이트웨이가 "`delete_all` 도구는 막는다" 같은 규칙을 쉽게 걸 수 있다. 문제는 헤더와 본문에 서로 다른 도구 이름을 적은 요청이다. 스펙은 이런 요청을 서버가 거부하도록 정했다.

> Servers that process the request body **MUST** reject requests where the values specified in the headers do not match the corresponding values in the request body.

게이트웨이가 헤더로만 `delete_all`을 막게 해 두고, 서버의 대조 검사를 켰을 때와 껐을 때를 비교했다.

```text
== check on
header=delete_all body=delete_all: 403 
header=create_basket body=delete_all: 400 -32020 Header mismatch: Mcp-Name
server ran: []
== check off
header=delete_all body=delete_all: 403 
header=create_basket body=delete_all: 200 
server ran: ['delete_all']
```

검사를 끈 서버는 게이트웨이가 막으려던 `delete_all`을 실행했다. 실험 서버의 검사 함수는 아래와 같다.

```python
def bad_header(h, body):
    p = body["params"]
    m = body["method"]
    want = {
        "MCP-Protocol-Version":
            p["_meta"][P + VER],
        "Mcp-Method": m,
    }
    if m == "tools/call":
        want["Mcp-Name"] = \
            p["name"]
    for k, v in want.items():
        if h.get(k) != v:
            return k
    return None
```

도구 이름에 한글처럼 ASCII가 아닌 글자가 있으면 스펙은 헤더 값을 `=?base64?…?=` 꼴로 감싸게 한다. 위 함수는 이 형식을 풀지 않으므로, 실제 서버에서는 값을 먼저 푼 뒤 비교해야 한다.

## 옮길 때 확인할 것

도구 코드에서 먼저 찾을 것은 요청 사이에 살아남는 전역 변수다. 딕셔너리, 캐시, 열어 둔 브라우저 객체가 여기에 해당한다. 이것을 공유 저장소로 옮기고 핸들로 찾게 바꾸면 아래처럼 된다. `ok`와 `fail`은 도구 결과를 만드는 짧은 함수이고, `fail`은 `isError`를 `true`로 넣는다.

```python
def add_item(user, bid, name):
    row = db.execute(
        "select 1 from basket"
        " where id=? and owner=?",
        (bid, user)).fetchone()
    if row is None:
        return fail(
            "unknown basket_id: "
            "call create_basket")
    db.execute(
        "insert into item"
        " values (?, ?)",
        (bid, name))
    return ok(added=name)
```

`owner`를 함께 보는 이유가 있다. 스펙의 도구 설계 안내는 로그인이 있는 서버라면 "a handle is a name, not a capability"라고 적는다. 번호를 안다고 권한이 생기는 것은 아니니 호출할 때마다 주인을 확인하라는 뜻이다. 이 함수에 다른 사용자의 `basket_id`를 넣어 보니 도구 오류가 돌아왔다. 만료 시간은 "baskets expire after 24 hours of inactivity"처럼 도구 설명에 적어 두라고 권하는데, 모델이 그 설명을 읽고 새로 만들지 판단하기 때문이다.

테스트에는 다음 세 가지를 넣어 두면 이번에 본 문제를 배포 전에 잡을 수 있다.

- [ ] 서버를 2대 이상 띄우고 고정 라우팅을 끈 채로 "만들기, 담기, 세기"를 돌린다. 이번 실험에서도 한 대일 때는 200개가 모두 통과했다.
- [ ] 담기와 세기 사이에 서버를 재시작한다.
- [ ] 헤더와 본문의 도구 이름을 다르게 보내 400과 `-32020`이 오는지 본다.

옛 클라이언트와 새 서버가 만나는 경우도 확인해야 한다. 새 스펙만 아는 실험 서버에 옛 방식의 `initialize`를 보내자 `400 -32020`이 돌아왔다. 스펙은 이 상황을 두고 "legacy clients have no fall-forward mechanism"이라고 적었다. 옛 클라이언트가 스스로 새 방식으로 바꿔 시도하지는 못한다는 뜻이라, 사용자가 남아 있다면 서버가 두 방식을 함께 받아야 한다.

## 측정 조건과 한계

- 서버·로드밸런서·클라이언트가 모두 한 컨테이너 안에서 돌았고, 요청을 동시에 보내지 않았다. 처리량이나 지연은 비교하지 않았다.
- 고정 라우팅 없는 옛 스펙의 숫자는 클라이언트의 재시도 방식에 따라 달라진다. 실험에서는 호출마다 최대 20번까지 새 세션을 열어 다시 시도했고, 시드 3에서 한 번은 20번을 다 쓰고 포기했다.
- 서버를 차례대로 고르는 라운드로빈에서는 옛 스펙이 더 나빴다. 요청이 하나씩 순서대로 가니 세션을 만든 직후의 호출은 늘 다른 서버로 갔고, 요청이 46,440~50,098번까지 늘었다. 동시 요청이 섞이는 실제 환경의 숫자로 읽으면 안 된다.
- 서버는 도구 호출에 필요한 부분만 구현했다. 새 스펙이 필수로 정한 `server/discover`와 응답 스트리밍은 넣지 않았다.

## 마치며

새 스펙은 핸드셰이크와 세션 번호를 없애서 로드밸런서 설정을 단순하게 만들어 준다. 하지만 도구가 기억해야 하는 것이 있다면 그것을 둘 곳은 따로 정해야 한다. 서버 3대에 무작위로 나눠 보냈을 때, 메모리에 둔 장바구니는 옛 스펙에서도 새 스펙에서도 200개 중 많아야 3개만 온전했다.

이미 운영하는 옛 스펙 서버가 급하다면 스펙을 옮기기 전에 세션 저장소부터 밖으로 빼는 것으로도 같은 문제를 막을 수 있다. 요청이 서버마다 흩어질 때 생기는 다른 증상은 [연결 대기열이 넘칠 때의 1초 지연]({% post_url 2026-12-07-listen-backlog-syn-drop %})과 [타임아웃 2초인데 10초 걸린 요청]({% post_url 2026-12-21-http-client-timeout-connect-read-deadline %})에서 다뤘다.

## 참고 자료

- [MCP 2026-07-28 변경 목록](https://modelcontextprotocol.io/specification/2026-07-28/changelog): 세션·핸드셰이크 제거, 새 헤더
- [MCP 2026-07-28 Streamable HTTP](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/streamable-http): 헤더와 본문 대조, 오류 코드 `-32020`, base64 형식
- [MCP 2026-07-28 Tools](https://modelcontextprotocol.io/specification/2026-07-28/server/tools): Stateful Tools 절의 핸들 설계 안내
- [MCP 2026-07-28 Versioning](https://modelcontextprotocol.io/specification/2026-07-28/basic/versioning): 옛 버전과 새 버전의 호환 표
- [MCP 2025-11-25 Transports](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports): `MCP-Session-Id`와 404 처리 규칙
- [MCP 블로그, 2026-07-28 스펙 발표](https://blog.modelcontextprotocol.io/posts/2026-07-28/): 라운드로빈 문장
- [mcp (PyPI)](https://pypi.org/project/mcp/): Python SDK 2.4.0, 2026-12-18 업로드
