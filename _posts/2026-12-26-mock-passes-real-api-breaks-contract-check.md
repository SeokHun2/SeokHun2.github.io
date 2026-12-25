---
title: "가짜 응답으로는 통과한 테스트가 실제 서버에서 깨지는 이유"
excerpt: "쿠폰 서버의 응답을 다섯 가지로 바꿔 봤더니 결제가 다섯 번 모두 잘못됐는데, 가짜 응답을 쓰는 테스트는 세 종류가 전부 통과했습니다. 가짜를 정교하게 만들면 어디까지 잡히는지, 실제 서버에 형식만 물어보는 짧은 계약 검사가 무엇을 잡고 무엇을 놓치는지 변경 17가지로 실측했습니다."
categories: [QA]
tags: [mock, 테스트더블, autospec, 계약테스트, API테스트, pytest, 통합테스트]
permalink: /qa/mock-passes-real-api-breaks-contract-check/
toc: true
toc_sticky: true
date: 2026-12-26 07:45:00 +0900
---

## 들어가며

쿠폰을 넣었는데 할인이 안 된다는 문의가 들어온다. 서버 로그에 오류는 없고, 쿠폰 할인을 확인하는 테스트도 전부 초록이다. (설명을 위한 예시 상황이고, 아래 숫자는 직접 돌린 결과다.)

이 테스트는 진짜 쿠폰 서버를 부르지 않는다. 느리고 가끔 죽는 서버 대신, 테스트 작성자가 적어 둔 가짜 응답을 돌려받는다. 그래서 진짜 서버의 응답이 바뀌어도 테스트는 옛날 응답을 받고 계속 통과한다.

작은 결제 코드와 쿠폰 서버를 만들어 이 상황을 재현했다. 서버나 코드를 하나씩 바꾸고, 검사 네 종류가 알아채는지 봤다.

| 검사 | 서버 | 코드 | 무해 |
|---|---:|---:|---:|
| ① Mock | 0/5 | 0/3 | 0/3 |
| ② autospec | 0/5 | 2/3 | 0/3 |
| ③ 가짜 서버 | 0/5 | 3/3 | 0/3 |
| ④ 계약 검사 | 5/5 | 3/3 | 0/3 |

칸의 숫자는 "실패로 알린 변경 / 전체 변경"이다. '서버'는 쿠폰 서버의 응답이나 주소가 바뀐 경우, '코드'는 우리 쪽 호출 코드가 바뀐 경우이고, 이 8가지는 모두 실제 결제를 망가뜨렸다. '무해'는 결제에 영향이 없는 변경이라 0이 좋은 값이다.

## 먼저 알아둘 용어

- 가짜 객체(mock): 테스트에서 진짜 서버나 데이터베이스 자리에 대신 세우는 대역이다. 무엇을 물어보면 무엇을 답할지 테스트 작성자가 미리 정해 준다. 영화 촬영장의 대역 배우와 비슷해서, 대본에 없는 일은 겪지 않는다.
- 샘플 응답: 가짜 객체가 돌려주도록 적어 둔 응답 한 건이다.
- 계약: 두 프로그램이 주고받을 데이터의 모양에 대한 약속이다. "금액은 정수로 준다", "상태는 셋 중 하나다" 같은 것이다.
- 계약 검사(contract test): 샘플 응답과 진짜 응답이 같은 약속을 지키는지 확인하는 테스트다.

## 실측 환경

| 항목 | 값 |
|---|---|
| 런타임 | Python 3.13.18 |
| 테스트 | pytest 9.1.1 |
| 가짜 객체 | 표준 `unittest.mock` |
| 쿠폰 서버 | 표준 `http.server` |
| 실행일 | 2026-12-26 |

'진짜 서버'도 이 컨테이너 안에 직접 만든 작은 서버다. 변경마다 서버를 새로 띄우고, 실제로 결제를 해 본 금액과 각 검사의 성공·실패를 함께 기록했다. 전체를 두 번 돌려 같은 결과가 나오는지도 확인했다.

## 1. 할인은 안 되는데 테스트는 통과한다

결제 코드는 쿠폰 서버에 쿠폰을 물어보고, 쓸 수 있는 쿠폰이면 금액을 뺀다.

```python
class Api:
    def __init__(self, base):
        self.base = base

    def coupon(self, code):
        path = f"/coupons/{code}"
        url = self.base + path
        with urlopen(url) as r:
            return json.load(r)


def pay(api, total, code):
    c = api.coupon(code)
    if c["status"] != "ACTIVE":
        return total
    return total - c["amount"]
```

테스트는 `Api` 자리에 가짜 객체를 넣고, 샘플 응답을 돌려주게 했다.

```python
COUPON = {
    "code": "W3000",
    "amount": 3000,
    "status": "ACTIVE",
}
```

```python
def test_pay():
    api = Mock()
    coupon = api.coupon
    coupon.return_value = COUPON
    got = pay(api, 20000, "W3000")
    assert got == 17000
```

이제 쿠폰 서버가 상태 값을 `"ACTIVE"`에서 `"active"`로 바꿨다고 하자. 진짜 서버에 연결해 결제하면 17,000원이 아니라 20,000원이 나온다. 코드가 `"active"`를 못 쓰는 쿠폰으로 보고 원래 금액을 돌려주기 때문이다. 오류가 나지 않으니 로그에도 남지 않는다.

테스트는 여전히 통과한다. 가짜 객체는 서버가 바뀐 줄 모르고 `"ACTIVE"`를 돌려준다. 이 테스트가 확인하는 것은 "서버가 내가 적은 대로 답한다면 계산이 맞다"까지이고, 서버가 정말 그렇게 답하는지는 확인한 적이 없다.

<svg viewBox="0 0 520 300" width="100%" role="img" aria-label="결제 코드 테스트와 진짜 서버의 관계. 테스트는 샘플 응답 ACTIVE를 받아 통과하고, 진짜 서버는 active로 바뀌었지만 테스트와 이어져 있지 않다. 아래의 계약 검사가 샘플 응답과 진짜 응답을 같은 규칙으로 확인해 어긋남을 찾는다.">
  <style>
    .mk-h { font: 600 14px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #1e293b; }
    .mk-t { font: 13px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #334155; }
    .mk-r { font: 600 13px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #b91c1c; }
    .mk-g { font: 600 13px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #15803d; }
    .mk-box { fill: #ffffff; stroke: #94a3b8; stroke-width: 1.2; }
    .mk-bad { fill: #fee2e2; stroke: #dc2626; stroke-width: 1.5; }
    .mk-con { fill: #dbeafe; stroke: #3b82f6; stroke-width: 1.5; }
    .mk-l { stroke: #475569; stroke-width: 1.5; fill: none; }
  </style>
  <defs>
    <marker id="mk-a" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0 L8 4 L0 8 z" fill="#475569"/></marker>
  </defs>
  <rect x="0" y="0" width="520" height="300" rx="8" fill="#f8fafc"/>
  <rect class="mk-box" x="16" y="24" width="130" height="66" rx="6"/>
  <text class="mk-h" x="81" y="52" text-anchor="middle">결제 테스트</text>
  <text class="mk-g" x="81" y="74" text-anchor="middle">통과</text>
  <rect class="mk-box" x="196" y="24" width="138" height="66" rx="6"/>
  <text class="mk-h" x="265" y="52" text-anchor="middle">샘플 응답</text>
  <text class="mk-t" x="265" y="74" text-anchor="middle">"ACTIVE"</text>
  <rect class="mk-bad" x="370" y="24" width="134" height="66" rx="6"/>
  <text class="mk-h" x="437" y="52" text-anchor="middle">진짜 서버</text>
  <text class="mk-r" x="437" y="74" text-anchor="middle">"active"</text>
  <line class="mk-l" x1="196" y1="57" x2="148" y2="57" marker-end="url(#mk-a)"/>
  <text class="mk-t" x="16" y="116">샘플만 받아 본다</text>
  <rect class="mk-con" x="196" y="182" width="308" height="58" rx="6"/>
  <text class="mk-h" x="350" y="206" text-anchor="middle">계약 검사</text>
  <text class="mk-t" x="350" y="227" text-anchor="middle">상태는 ACTIVE, USED, EXPIRED 중 하나</text>
  <line class="mk-l" x1="265" y1="90" x2="265" y2="180" marker-end="url(#mk-a)"/>
  <text class="mk-g" x="275" y="140">지킴</text>
  <line class="mk-l" x1="437" y1="90" x2="437" y2="180" marker-end="url(#mk-a)"/>
  <text class="mk-r" x="447" y="140">어긋남</text>
  <text class="mk-t" x="16" y="274">샘플과 진짜 응답을 같은 규칙으로 확인해야 둘이 달라진 것을 안다.</text>
</svg>

## 2. 가짜를 정교하게 만들면 어디까지 잡힐까

가짜 객체를 더 진짜처럼 만들면 나아질 것 같아 두 가지를 더 만들었다.

`create_autospec`은 진짜 클래스를 보고 메서드 이름과 인자까지 똑같은 가짜 객체를 만든다. 그냥 `Mock()`은 없는 메서드를 불러도 받아 주지만, 이쪽은 오류를 낸다.

```python
def test_pay():
    api = create_autospec(
        Api, instance=True)
    coupon = api.coupon
    coupon.return_value = COUPON
    got = pay(api, 20000, "W3000")
    assert got == 17000
```

가짜 서버는 한 걸음 더 나아가, 테스트 안에서 작은 HTTP 서버를 띄우고 진짜 `Api`로 접속한다. 응답은 같은 샘플을 쓰고, `/coupons/W3000`이 아닌 주소에는 404를 돌려준다. 코드는 길어서 본문에서 뺐다.

호출 코드를 세 가지로 바꿨을 때는 차이가 분명했다.

| 코드 변경 | ① | ② | ③ |
|---|:-:|:-:|:-:|
| 메서드 이름 | 놓침 | 잡음 | 잡음 |
| 인자 추가 | 놓침 | 잡음 | 잡음 |
| 주소 오타 | 놓침 | 놓침 | 잡음 |

①은 `Mock`, ②는 autospec, ③은 가짜 서버다. 메서드 이름 변경은 `Api.coupon`을 `get_coupon`으로 바꾸고 `pay`는 그대로 둔 경우다. 진짜로 결제하면 `AttributeError`가 나는데도 `Mock()` 테스트는 통과했다. 파이썬 문서도 `Mock`의 약점을 "This means your tests can all pass even though your code is broken."이라고 적는다. 주소 오타는 요청을 실제로 보내 봐야 드러나므로 ③만 잡았다.

서버 쪽 변경에서는 셋이 똑같았다.

| 서버 변경 | 실제 결제 | ①②③ |
|---|---|:-:|
| 필드 이름 | `KeyError` | 놓침 |
| 숫자를 글자로 | `TypeError` | 놓침 |
| 상태 소문자 | 20,000원 | 놓침 |
| 주소 변경 | 404 오류 | 놓침 |
| 한 겹 감싸기 | `KeyError` | 놓침 |

필드 이름은 `amount`를 `discount`로, 한 겹 감싸기는 응답 전체를 `{"data": ...}` 안에 넣은 것이다. 가짜 서버가 HTTP로 응답해도 그 내용은 결국 내가 적은 샘플이라, 진짜 서버가 바뀐 사실이 들어올 길이 없다.

그렇다고 가짜 객체를 버릴 필요는 없다. 계산이 맞는지 빠르게 확인하는 데는 충분하고, [Playwright 글]({% post_url 2026-11-28-playwright-flaky-tests-auto-waiting-and-route %})에서처럼 서버 오류 화면을 원할 때마다 만들 때도 편하다. 샘플이 아직 맞는지를 다른 검사가 맡아 주면 된다.

## 3. 샘플과 진짜 응답에 같은 규칙을 댄다

계약 검사는 결제 코드가 실제로 쓰는 두 필드만 본다. 금액은 정수여야 하고, 상태는 약속한 셋 중 하나여야 한다.

```python
STATUS = {
    "ACTIVE", "USED", "EXPIRED"}


def check(c):
    bad = []
    amount = c.get("amount")
    if type(amount) != int:
        bad.append("amount")
    status = c.get("status")
    if status not in STATUS:
        bad.append("status")
    return bad
```

이 함수를 샘플에 한 번, 테스트용 서버의 진짜 응답에 한 번 쓴다. 서버 주소는 환경 변수 `API`로 받는다.

```python
def test_sample():
    assert check(COUPON) == []


def test_real():
    api = Api(os.environ["API"])
    c = api.coupon("W3000")
    assert check(c) == []
```

상태가 소문자로 바뀐 서버를 상대로 돌린 출력에서 필요한 줄만 옮기면 이렇다.

```text
>       assert check(c) == []
E       AssertionError: assert ['status'] == []
FAILED test_contract.py::test_real - AssertionError: assert ['status'] == []
1 failed, 1 passed
```

통과한 하나는 `test_sample`, 실패한 하나는 `test_real`이다. 대괄호 안의 `status`가 약속에서 벗어난 필드라서, 샘플은 옛 약속을 지키는데 진짜 응답은 어긋났다는 것을 바로 알 수 있다.

실패했다면 먼저 서버 담당자에게 의도한 변경인지 물어본다. 의도한 변경이면 샘플과 상태 목록을 새 값으로 고친다. 이렇게 하고 다시 돌리자, 아무 말이 없던 가짜 테스트 세 종류가 전부 실패했다.

```text
FAILED test_mock.py::test_pay - assert 20000 == 17000
FAILED test_spec.py::test_pay - assert 20000 == 17000
FAILED test_fake.py::test_pay - assert 20000 == 17000
```

17,000원이어야 하는데 20,000원이 나왔다는 뜻으로, 처음 들어온 문의와 같은 증상이다. 이제 `pay`의 비교 값을 고치면 되고, 고친 뒤에는 5개가 모두 통과했다. 샘플을 테스트마다 복사하지 않고 한 파일에 두었기 때문에 한 곳만 고쳐서 셋이 함께 깨졌다.

## 4. 얼마나 엄격하게 비교할까

규칙을 적기 귀찮으면 진짜 응답이 샘플과 완전히 같은지 비교하는 방법도 있다. 두 방식을 나란히 돌렸다. 형식 검사의 규칙에 반영하지 않은 변경 6가지도 추가로 넣고, 결과를 본 뒤에도 규칙은 고치지 않은 채 채점했다. 규칙을 만들 때 염두에 둔 변경만으로 재면 점수가 좋게 나올 수밖에 없어서다.

| 변경 묶음 | 형식만 | 완전 일치 |
|---|---:|---:|
| 고장 (처음 8) | 8 | 8 |
| 무해 (처음 3) | 0 | 2 |
| 고장 (추가 5) | 2 | 4 |
| 무해 (추가 1) | 1 | 0 |

고장 줄은 클수록, 무해 줄은 작을수록 좋다. 완전 일치는 고장을 더 많이 잡았지만, 응답에 `title` 필드가 하나 늘거나 테스트용 쿠폰 금액이 5,000원으로 바뀌기만 해도 실패했다. 결제는 둘 다 정상이었다. 이런 알림이 쌓이면 진짜 고장도 같은 취급을 받기 쉽다.

추가로 넣은 고장 5가지 중 형식 검사가 놓친 셋은 이렇다.

- 금액이 -3000으로 왔다. 정수라서 통과했지만 결제 금액은 23,000원으로 올랐다.
- 금액이 15로 오고 `unit: "percent"`가 붙었다. 15% 할인이라 17,000원이 맞는데, 15원만 깎아 19,985원이 됐다.
- 만료된 쿠폰에 `EXPIRED` 대신 404를 돌려줬다. 검사가 쓸 수 있는 쿠폰 하나만 물어봐서 몰랐다.

"금액은 0보다 커야 한다"는 조건과 만료 쿠폰을 물어보는 테스트를 더하자 첫째와 셋째는 잡혔고, 처음 넣은 무해한 변경 3가지에는 여전히 조용했다. 퍼센트는 그래도 놓쳤다. 모양은 약속대로인데 숫자의 뜻이 바뀐 것이라, 결제 금액까지 확인하는 통합 테스트나 서버 팀의 변경 공지가 필요하다.

반대로 금액이 `3000.0`으로 온 경우에는 결제가 정상인데도 형식 검사가 실패했다. 소수점 금액을 받아도 되는지는 팀이 정할 약속이다.

## 오늘 해 볼 것

- 테스트 코드에서 `Mock(`, `MagicMock(`, `patch(`를 찾아, 진짜 클래스가 있는 곳은 `create_autospec`이나 `patch(..., autospec=True)`로 바꿔 본다. 바꾸자마자 실패하는 테스트가 있으면 이미 어긋나 있던 것일 수 있다.
- 외부 API 하나를 골라 우리 코드가 실제로 읽는 필드만 적는다. 그 목록이 계약 검사의 첫 규칙이 된다.
- 정상 응답만 부르지 말고 만료, 없음 같은 응답도 종류마다 한 건씩 부른다.
- 샘플 응답이 여러 테스트에 복사돼 있으면 한 파일로 모은다.
- 계약 검사는 커밋마다 도는 테스트와 나눠 하루 한 번쯤 따로 돌린다. 상대 서버가 잠깐 죽었다고 우리 배포가 막히지 않게 하려는 것이다.
- 상대 팀에 테스트용 서버와 고정된 테스트 데이터가 있는지 물어본다.

## 마치며

서버 쪽 변경 5가지는 모두 결제를 망가뜨렸는데, 가짜 응답을 쓰는 테스트는 세 종류 모두 하나도 알아채지 못했다. 가짜를 정교하게 만들어 얻은 것은 우리 쪽 호출 실수를 잡는 능력이었다. 샘플과 진짜 응답에 같은 규칙을 대는 짧은 검사를 더하자 그 5가지가 모두 드러났다.

추가로 넣은 고장 5가지는 2개만 잡았으니, 계약 검사가 통과했다고 연동이 안전하다고 말할 수는 없다. 변경 17가지는 직접 골라 넣은 것이어서 위 비율을 실제 서비스의 검출률로 읽으면 안 된다. 응답 지연, 인증 만료, 동시 요청은 재 보지 않았다.

## 더 깊이 알고 싶다면

- 얼마나 자주 돌릴까: Martin Fowler는 가짜와 진짜 서비스가 어긋나는 문제에 별도의 계약 테스트를 권한다. 매 빌드마다 돌릴 필요는 없고 하루 한 번 정도면 충분할 때가 많으며, 실패가 곧바로 빌드를 막아야 하는 것도 아니라고 설명한다. 데이터 값보다 형식을 확인하라는 조언도 같은 글에 있다.
- 서버 팀이 먼저 알게 하기: 호출하는 쪽이 필요한 필드를 적어 서버 팀에 넘기고, 서버 팀이 자기 배포 과정에서 확인하는 방식을 소비자 주도 계약(consumer-driven contract)이라고 한다. Pact가 이 방식의 도구인데, 이번에는 돌려 보지 않았다. Pact FAQ도 이 검사가 업무 규칙을 확인하는 테스트를 대신하지는 않는다고 적는다.
- AI가 만든 테스트에서 볼 곳: 2025년 커밋 1,254,878개를 분석한 MSR 2026 논문에 따르면, 테스트를 건드린 커밋 중 가짜 객체를 추가한 비율이 코딩 에이전트는 36%, 그 밖의 커밋은 26%였다. 에이전트가 만든 테스트를 리뷰할 때는 진짜 서버와 닿는 검사가 하나라도 있는지 함께 본다.
- autospec의 한계: `__init__` 안에서 만드는 속성은 클래스만 봐서는 알 수 없어, autospec 가짜에서 그 속성을 읽으면 오류가 난다. 파이썬 문서에 우회 방법이 나와 있다.
- 형식 검사를 직접 쓰기 번거로워지면 JSON Schema 같은 표준 형식으로 옮길 수 있다. `type(amount) != int`라고 쓴 것은 파이썬에서 `True`도 `int`로 통하기 때문이다(`isinstance(True, int)`는 참이다).
- 테스트가 결함을 정말 잡는지 재는 다른 방법은 [뮤테이션 테스트 글]({% post_url 2026-12-06-mutation-testing-coverage-mutmut %})에 있다. 그쪽은 우리 코드를 일부러 망가뜨리고, 여기서는 상대 서버도 망가뜨렸다.

## 참고 자료

- [Python 문서, *unittest.mock*의 Autospeccing](https://docs.python.org/3/library/unittest.mock.html): `Mock`의 약점, `create_autospec`, 한계
- [Martin Fowler, *Contract Test*](https://martinfowler.com/bliki/ContractTest.html): 가짜와 진짜의 어긋남, 실행 주기, 형식 확인
- [Pact 문서, FAQ](https://docs.pact.io/faq): 소비자 주도 계약 도구가 맡는 범위
- [Hora·Robbes, *Are Coding Agents Generating Over-Mocked Tests?*, MSR 2026](https://arxiv.org/html/2602.00409v1): 커밋 수와 가짜 객체 추가 비율
