---
title: "주문 버튼을 막았는데도 주문이 두 번 들어가는 이유"
excerpt: "버튼을 비활성화하면 더블클릭은 막히지만, 응답이 늦어 다시 누른 주문은 그대로 두 건이 됩니다. '방금 주문했는지' 서버에서 확인하는 방법은 결제에 걸리는 0.3초의 틈에 더블클릭을 놓치고 정상적인 재주문까지 막았습니다. 네 가지 방법을 브라우저로 눌러 비교하고, 중복 주문을 잡는 짧은 테스트를 만들었습니다."
categories: [QA]
tags: [중복요청, 멱등성, 더블클릭, API테스트, pytest, Playwright, 동시성]
permalink: /qa/duplicate-order-double-click-ticket/
toc: true
toc_sticky: true
date: 2026-12-29 07:45:00 +0900
---

## 들어가며

주문은 한 번 했는데 결제 문자가 두 통 왔다는 문의가 들어온다. 개발팀은 "주문 버튼은 누르자마자 못 누르게 막아 뒀다"고 하고, 테스트할 때 버튼을 빠르게 두 번 눌러 봐도 주문은 하나만 생긴다. (설명을 위한 예시 상황이고, 아래 숫자는 직접 돌린 결과다.)

작은 주문 화면과 서버를 만들어 중복을 막는 방법을 바꿔 가며 눌러 봤다. 칸의 숫자는 완료된 주문 수이고, ✗는 기대와 다른 결과다.

| 상황 | 기대 | ① | ② | ③ | ④ |
|---|:-:|:-:|:-:|:-:|:-:|
| 한 번 클릭 | 1 | 1 | 1 | 1 | 1 |
| 더블클릭 | 1 | 2✗ | 1 | 2✗ | 1 |
| 늦어서 또 클릭 | 1 | 2✗ | 2✗ | 2✗ | 1 |
| 나중에 재주문 | 2 | 2 | 2 | 1✗ | 2 |

①은 아무것도 하지 않은 화면, ②는 누르는 순간 버튼을 막은 화면이다. ③은 서버가 "방금 같은 주문이 있었나"를 확인하고, ④는 주문마다 번호표를 붙인다. 버튼만 막은 ②는 더블클릭 시험을 통과하지만 응답이 늦은 날에는 막지 못한다.

## 먼저 알아둘 용어

- 비활성화(disabled): 버튼을 회색으로 만들어 눌러도 반응하지 않게 하는 것이다. 지금 열린 화면의 버튼에만 적용된다.
- 동시 요청: 앞 요청의 처리가 끝나기 전에 다음 요청이 도착한 상태다. 은행 창구 두 곳에서 같은 통장으로 동시에 돈을 찾으려는 것과 비슷하다.
- UNIQUE 제약: 데이터베이스에 "이 칸에는 같은 값이 두 번 들어올 수 없다"고 걸어 두는 규칙이다. 두 번째 저장은 데이터베이스가 거절한다.
- 번호표: 주문 한 건에 하나씩 붙이는 겹치지 않는 값이다. 실무에서는 멱등성 키(idempotency key)라고 부른다. 멱등성은 같은 요청을 여러 번 보내도 결과가 한 번 보낸 것과 같다는 뜻이다.

## 실측 환경

| 항목 | 값 |
|---|---|
| 브라우저 | Chromium 159.0.8154.112 |
| 서버 | Starlette 1.7.0, uvicorn 0.55.0 |
| 데이터베이스 | SQLite, 메모리에 저장 |
| 테스트 | Python 3.13.18, pytest 9.1.1 |
| 실행일 | 2026-12-29, 같은 컴퓨터 안 |

Starlette와 uvicorn은 파이썬으로 작은 웹 서버를 만드는 도구이고, SQLite는 따로 설치하지 않고 쓰는 가벼운 데이터베이스다. 클릭은 브라우저 자동화 도구 Playwright로 했다. 사람이 누르는 것처럼 버튼이 있던 자리를 0.12초 간격으로 두 번 눌렀다. 진짜 결제 회사에는 연결하지 않았고, 결제 자리에는 0.3초를 기다린 뒤 횟수를 세는 함수를 넣었다. 전체를 두 번 돌려 주문 수가 모두 같은 것을 확인했다.

## 1. 버튼을 막으면 그 화면만 막힌다

②의 화면 코드는 누르는 순간 버튼을 끄고, 주문이 실패하면 다시 켠다. 다시 켜지 않으면 실패한 사람이 재시도할 수 없다.

```js
b.disabled = true;
const ok = await send();
if (!ok) b.disabled = false;
```

문제는 마지막 줄의 "실패"에 있다. 화면은 1초 안에 답이 오지 않으면 기다리기를 그만두고 "다시 시도해 주세요"를 보여 준다. 결제가 2초 걸리게 해 봤더니, 화면이 포기한 뒤에도 서버는 첫 주문을 계속 처리하고 있었다. 이때 사용자가 안내대로 버튼을 다시 누르면 두 번째 주문이 들어간다.

화면이 아는 것은 "답을 못 받았다"까지다. 주문이 실패했는지, 성공했는데 답만 늦는지는 알 수 없다. 클릭 직후에 새로고침하고 다시 누르거나 탭 두 개에서 하나씩 누른 경우에도 ②는 주문이 두 건이었다. 새로 열린 화면의 버튼은 켜져 있기 때문이다.

버튼 막기가 쓸모없다는 말은 아니다. 사용자에게 처리 중이라고 알려 주고 더블클릭도 줄여 준다. 다만 돈이 오가는 일의 중복은 서버에서 한 번 더 막아야 한다.

## 2. 확인하고 저장하는 사이에 틈이 있다

서버에서 막는 방법으로 먼저 떠오르는 것은 최근 주문을 찾아보는 것이다. ③은 같은 사람이 같은 상품을 10초 안에 주문했으면 거절한다.

```python
async def check(req):
    b = await req.json()
    if recent(b):
        return reply(409)
    try:
        await pay(b["item"])
    except PayError:
        return reply(502)
    add_plain(b)
    return reply(200)
```

`recent`가 최근 주문을 찾는 함수이고, `add_plain`이 주문을 저장하는 함수다. `PayError`는 결제가 실패했을 때 나는 오류다. 409는 "이미 접수된 주문", 502는 "결제 실패"로 화면에 보인다. 순서만 보면 맞는 것 같은데 더블클릭에서 주문이 두 건 생겼다.

<svg viewBox="0 0 520 372" width="100%" role="img" aria-label="더블클릭한 두 요청의 시간 흐름. 확인 후 저장 방식에서는 첫 요청이 결제하는 0.3초 동안 두 번째 요청이 확인해도 저장된 주문이 없어 둘 다 저장된다. 번호표 방식에서는 첫 요청이 번호표를 먼저 적고 결제하므로 두 번째 요청은 같은 번호를 적으려다 바로 거절된다.">
  <defs>
    <style>
      .dt-h { font: 600 14px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #1e293b; }
      .dt-t { font: 13px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #1e293b; }
      .dt-r { font: 600 13px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #b91c1c; }
      .dt-g { font: 600 13px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #15803d; }
      .dt-q { fill: #ffffff; stroke: #64748b; stroke-width: 1.3; }
      .dt-p { fill: #dbeafe; stroke: #60a5fa; stroke-width: 1.3; }
      .dt-s { fill: #dcfce7; stroke: #22c55e; stroke-width: 1.3; }
      .dt-x { fill: #fee2e2; stroke: #dc2626; stroke-width: 1.3; }
    </style>
  </defs>
  <rect x="0" y="0" width="520" height="372" rx="8" fill="#f8fafc"/>
  <text class="dt-h" x="16" y="28">③ 확인하고, 결제하고, 저장</text>
  <text class="dt-t" x="16" y="66">첫 클릭</text>
  <rect class="dt-q" x="82" y="46" width="80" height="32" rx="4"/>
  <text class="dt-t" x="122" y="67" text-anchor="middle">확인: 없음</text>
  <rect class="dt-p" x="162" y="46" width="180" height="32" rx="4"/>
  <text class="dt-t" x="252" y="67" text-anchor="middle">결제 0.3초</text>
  <rect class="dt-s" x="342" y="46" width="50" height="32" rx="4"/>
  <text class="dt-t" x="367" y="67" text-anchor="middle">저장</text>
  <text class="dt-t" x="16" y="112">둘째 클릭</text>
  <rect class="dt-q" x="190" y="92" width="80" height="32" rx="4"/>
  <text class="dt-t" x="230" y="113" text-anchor="middle">확인: 없음</text>
  <rect class="dt-p" x="270" y="92" width="180" height="32" rx="4"/>
  <text class="dt-t" x="360" y="113" text-anchor="middle">결제 0.3초</text>
  <rect class="dt-x" x="450" y="92" width="54" height="32" rx="4"/>
  <text class="dt-t" x="477" y="113" text-anchor="middle">저장</text>
  <text class="dt-r" x="82" y="150">첫 주문이 저장되기 전에 확인해서 둘 다 통과한다</text>
  <text class="dt-h" x="16" y="208">④ 번호표를 적고, 결제하고, 완료로 표시</text>
  <text class="dt-t" x="16" y="246">첫 클릭</text>
  <rect class="dt-s" x="82" y="226" width="80" height="32" rx="4"/>
  <text class="dt-t" x="122" y="247" text-anchor="middle">7번 적음</text>
  <rect class="dt-p" x="162" y="226" width="180" height="32" rx="4"/>
  <text class="dt-t" x="252" y="247" text-anchor="middle">결제 0.3초</text>
  <rect class="dt-s" x="342" y="226" width="50" height="32" rx="4"/>
  <text class="dt-t" x="367" y="247" text-anchor="middle">완료</text>
  <text class="dt-t" x="16" y="292">둘째 클릭</text>
  <rect class="dt-x" x="190" y="272" width="132" height="32" rx="4"/>
  <text class="dt-t" x="256" y="293" text-anchor="middle">7번은 이미 있음</text>
  <text class="dt-g" x="82" y="330">결제까지 가지 못하고 바로 거절된다</text>
  <text class="dt-t" x="16" y="356">왼쪽에서 오른쪽으로 시간이 흐른다.</text>
</svg>

첫 주문은 결제가 끝난 뒤에야 저장된다. 그 0.3초 동안 들어온 둘째 요청이 최근 주문을 찾아도 아직 아무것도 없다. 두 요청의 간격을 바꿔 다섯 번씩 보내 보니 경계가 결제 시간과 맞아떨어졌다.

```text
확인 후 저장, 간격 200ms: 주문 2 2 2 2 2
확인 후 저장, 간격 250ms: 주문 2 2 2 2 2
확인 후 저장, 간격 350ms: 주문 1 1 1 1 1
확인 후 저장, 간격 400ms: 주문 1 1 1 1 1
```

간격이 0.25초면 매번 두 건, 0.35초면 매번 한 건이다. 손으로 천천히 두 번 눌러 보고 "중복 방지가 된다"고 판단하면 이 틈을 놓친다.

게다가 ③은 막지 말아야 할 주문을 막았다. 머그컵을 하나 사고 곧바로 하나 더 산 정상 주문이 거절됐다. 사람과 상품이 같다는 것만으로는 실수로 두 번 누른 것인지 정말 두 개를 원하는지 가를 수 없다.

## 3. 번호표를 결제보다 먼저 적는다

④는 화면이 주문마다 번호표를 만들어 함께 보내고, 데이터베이스의 번호표 칸에 UNIQUE 제약을 건다. 같은 번호표면 같은 주문을 다시 보낸 것이고, 번호표가 다르면 새 주문이다.

```python
db.execute("""
CREATE TABLE orders(
  ticket TEXT UNIQUE,
  item TEXT,
  status TEXT)
""")
```

서버는 결제하기 전에 번호표부터 저장해 본다. 이미 있는 번호면 UNIQUE 제약에 걸려 `IntegrityError`라는 오류가 난다. 저장해 보는 것이 곧 확인이라서, 찾아보고 저장하는 사이의 틈이 없다.

```python
async def ticket(req):
    b = await req.json()
    t = b["ticket"]
    item = b["item"]
    try:
        db.execute(ADD, (t, item))
    except IntegrityError:
        return seen(t)
    try:
        await pay(item)
    except PayError:
        db.execute(DEL, (t,))
        return reply(502)
    db.execute(DONE, (t,))
    return reply(200)
```

`ADD`는 "처리 중" 상태로 한 줄 넣는 SQL, `DONE`은 "완료"로 바꾸는 SQL, `DEL`은 그 줄을 지우는 SQL이다. `seen`은 이미 있는 주문의 상태를 보고 완료면 200, 처리 중이면 409를 돌려준다.

이 방법도 세 군데를 잘못 만들면 효과가 없거나 오히려 나빠졌다. 순서를 하나씩 틀리게 바꿔 돌린 결과다.

| 잘못 만든 곳 | 상황 | 주문 | 결제 |
|---|---|:-:|:-:|
| 누를 때 발급 | 더블클릭 | 2✗ | 2✗ |
| 결제 뒤에 저장 | 더블클릭 | 1 | 2✗ |
| 실패해도 남김 | 결제 실패 | 0✗ | 0✗ |

세 줄 모두 기대한 값은 주문 1건, 결제 1번이다.

첫 줄은 버튼을 누를 때마다 번호표를 새로 만든 경우다. 두 번 누르면 번호도 두 개라 서버에는 서로 다른 주문으로 보인다. 번호표는 화면을 열 때 한 번 만들어 두고, 그 화면에서 보내는 주문에 계속 써야 한다.

```js
const make = () =>
  crypto.randomUUID();
const opened = make();
```

둘째 줄은 결제한 뒤에 번호표를 저장한 경우다. 주문 목록에는 한 건만 보이는데 결제는 두 번 됐다. 주문 수만 세는 테스트로는 이 문제를 알 수 없다.

셋째 줄은 결제가 실패했는데 번호표를 "처리 중"으로 남겨 둔 경우다. 고객이 다시 누르면 "이미 접수된 주문"이라는 답만 받고 주문은 끝내 생기지 않는다. 이 상황에서는 중복 방지를 전혀 하지 않은 ①이 주문 1건으로 더 나았다. 그래서 위 코드는 실패하면 번호표를 지워 같은 번호로 다시 시도할 수 있게 한다.

## 4. 중복 주문을 잡는 테스트

화면의 버튼만 두 번 누르는 테스트로는 서버가 중복을 막는지 알 수 없다. 버튼이 먼저 막아 버리기 때문이다. 그래서 화면을 거치지 않고 같은 주문을 서버에 동시에 두 번 보낸다.

```python
def buy(ticket):
    body = {
        "user": "kim",
        "item": "mug",
        "ticket": ticket,
    }
    requests.post(URL, json=body)


def together(*tickets):
    pool = ThreadPoolExecutor()
    list(pool.map(buy, tickets))
```

`ThreadPoolExecutor`는 여러 일을 동시에 시키는 파이썬 표준 도구다. `together("a", "a")`라고 부르면 번호표가 같은 주문 두 개가 함께 나간다. 확인은 두 방향으로 한다. 같은 번호표는 하나로 합쳐져야 하고, 다른 번호표는 둘 다 살아야 한다.

```python
def test_same_ticket():
    together("a", "a")
    got = count()
    assert got["orders"] == 1
    assert got["charges"] == 1


def test_new_ticket():
    together("a", "b")
    got = count()
    assert got["orders"] == 2
```

`count`는 완료된 주문 수와 결제 횟수를 돌려주는 함수다. 실제 프로젝트에서는 테스트용 데이터베이스와 결제 기록을 조회하는 코드로 바꾸면 된다. 주소를 바꿔 가며 돌리니 ①과 ③의 서버는 첫 테스트에서 실패했다.

```text
FAILED test_twice.py::test_same_ticket - assert 2 == 1
```

앞의 2가 실제 값이고 뒤의 1이 기대한 값이다. ④는 둘 다 통과했다. 결제 뒤에 번호표를 저장한 서버도 똑같은 문장으로 실패했는데, 걸린 줄은 주문 수가 아니라 그다음의 `charges`였다. 이 한 줄이 없었다면 통과했을 것이다.

## 5. 번호표로도 남는 중복

번호표를 화면이 들고 있으면 화면이 새로 열릴 때 번호도 새로 생긴다. 클릭 직후 새로고침하고 다시 누르자 ④에서도 주문이 두 건이 됐다.

| 번호표 보관 | 새로고침 | 탭 두 개 |
|---|:-:|:-:|
| 화면 변수 (④) | 2✗ | 2✗ |
| 탭 저장소 | 1 | 2✗ |

탭 저장소는 `sessionStorage`라는 브라우저 기능으로, 새로고침해도 값이 남는다. 주문이 끝나면 지우고 다음 주문에 새 번호를 만들게 했더니 새로고침은 해결됐다. 탭마다 따로 저장되기 때문에 탭 두 개는 여전히 두 건이다.

탭 두 개에서 각각 누른 것이 실수인지 두 번 산 것인지는 기획에서 정할 문제다. 하나로 봐야 한다면 서버가 장바구니를 만들 때 번호표를 함께 발급하는 방법을 생각할 수 있다. 이 방법은 돌려 보지 않았다.

## 오늘 해 볼 것

- 테스트 환경에서 개발자 도구의 Network 탭을 열고 주문이나 글쓰기 버튼을 누른다. 응답을 기다리는 중에 새로고침하고 한 번 더 눌러 데이터가 몇 건 생기는지 센다.
- Network 탭의 속도 제한을 느리게 바꾸고 같은 동작을 반복한다. 실제 결제가 연결된 환경에서는 하지 않는다.
- 요청 내용에 주문마다 달라지는 값이 있는지 본다. 있다면 두 번 눌렀을 때 같은 값이 나가는지 확인한다.
- 테스트 케이스에 "같은 상품을 일부러 두 번 주문"을 넣는다. 중복 방지가 지나쳐 정상 주문을 막는지 보는 케이스다.
- 개발팀에 물어본다. 번호표는 언제 만들어지는가, 결제보다 먼저 저장되는가, 결제가 실패하면 그 번호는 어떻게 되는가.

## 마치며

버튼 막기는 더블클릭을 막았지만 답이 늦은 경우, 새로고침, 탭 두 개에서는 주문이 두 건 생겼다. 서버에서 최근 주문을 확인하는 방법은 0.3초의 틈 때문에 더블클릭을 놓쳤고, 정상적인 재주문은 막았다. 주문마다 번호표를 붙여 결제 전에 저장하자 더블클릭과 늦은 응답이 모두 한 건으로 정리됐다.

서버 하나와 메모리 데이터베이스로 한 실험이다. 0.3초라는 경계는 결제 시간을 그렇게 정했기 때문에 나온 값이라 서비스마다 다르다. 서버가 여러 대인 구성과 처리 도중 서버가 죽는 경우는 재 보지 않았다.

## 더 깊이 알고 싶다면

- 표준화: 번호표를 싣는 HTTP 헤더 `Idempotency-Key`는 아직 초안이다(09판, 2026-11-21). 초안은 첫 요청을 처리하는 중에 같은 번호가 오면 409, 같은 번호인데 내용이 다르면 422로 답하도록 권한다. 위 서버는 내용이 달라졌는지는 확인하지 않는다.
- 실패한 번호의 처리: 결제 서비스 Stripe의 API v1은 첫 응답을 저장해 두고 같은 번호에는 500 오류까지 그대로 돌려준다. 번호는 24시간이 지나면 지워질 수 있다. 결제 회사마다 규칙이 다르니, 실패한 뒤 같은 번호로 다시 보내도 되는지 문서에서 확인한다.
- 번호표가 비어 있을 때: SQLite는 빈 값(NULL)끼리는 서로 다르다고 본다. UNIQUE를 건 칸에 NULL을 두 번 넣어 보니 두 줄이 모두 저장됐다. 번호표가 없는 요청은 서버가 먼저 거절해야 한다.
- 처리 중에 멈춘 주문: 번호표를 저장하고 결제하다가 서버가 죽으면 "처리 중"인 줄이 남는다. 결제 회사에 실제 결제 여부를 물어보고 정리하는 작업이 따로 필요하다.
- 버튼을 막는 시점: 버튼을 끄기 전에 재고 확인으로 0.2초를 기다리게 했더니 ②에서도 더블클릭이 두 건이 됐다. 버튼은 누르자마자 첫 줄에서 꺼야 한다.
- 자동화 도구의 함정: Playwright의 `click`은 버튼이 켜질 때까지 기다린다. 버튼을 막은 화면에서 `click`을 두 번 부르자 둘째 호출이 제한 시간(1.5초로 설정)을 넘겨 오류가 났다. 사람처럼 누르려면 `dblclick`이나 좌표를 누르는 `mouse.click`을 쓴다.
- 사용자가 아니라 게이트웨이가 요청을 다시 보내 생기는 중복은 [유휴 연결과 502 글]({% post_url 2026-12-24-keep-alive-idle-timeout-502 %})에서, 같은 버튼을 다시 누르는 케이스를 표로 뽑는 법은 [테스트 케이스 설계 글]({% post_url 2026-12-02-test-case-design-equivalence-boundary-state-transition %})에서 다뤘다.

## 참고 자료

- [IETF, *The Idempotency-Key HTTP Header Field* 초안 09판](https://www.ietf.org/archive/id/draft-ietf-httpapi-idempotency-key-header-09.html): 409와 422를 쓰는 경우, 번호 만드는 법
- [Stripe API 문서, *Idempotent requests*](https://docs.stripe.com/api/idempotent_requests): 첫 응답 저장, 24시간 보관, API v1과 v2의 차이
- [SQLite 문서, *CREATE TABLE*](https://sqlite.org/lang_createtable.html): UNIQUE 제약과 NULL
- [Playwright 문서, *Auto-waiting*](https://playwright.dev/docs/actionability): `click`이 누르기 전에 확인하는 것
