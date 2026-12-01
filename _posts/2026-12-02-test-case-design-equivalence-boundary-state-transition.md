---
title: "테스트 케이스 설계 기본기 — 동등 분할·경계값·상태 전이표로 빠뜨린 결함 찾기"
excerpt: "'잘 되는 길'만 확인한 케이스 5개는 심어 둔 결함 6개를 하나도 잡지 못했습니다. 같은 기능에 기법을 하나씩 더해 39개 케이스로 늘리자 6개를 모두 잡았습니다. 일부러 결함을 심은 주문 시스템으로 기법별 탐지력을 재보고, 표에서 케이스를 뽑아 pytest 코드까지 옮기는 순서를 정리합니다."
categories: [QA]
tags: [테스트케이스설계, 동등분할, 경계값분석, 결정표, 상태전이테스트, ISTQB, pytest, QA기본]
permalink: /qa/test-case-design-equivalence-boundary-state-transition/
toc: true
toc_sticky: true
date: 2026-12-02 08:30:00 +0900
---

## 들어가며: 케이스 5개와 39개가 가르는 것

"테스트 다 돌렸어요." 그 말을 믿고 배포했더니, 다음 날 정확히 30,000원짜리 주문에서만 배송비 3,000원이 붙었다. 케이스를 서른 개 넘게 쓴 팀도 같은 일을 겪는다. 원인은 케이스의 **수**가 아니라 케이스가 찍은 **위치**다.

그래서 같은 기능에 기법을 하나씩 더하며 케이스를 늘려 봤다. 미니 주문 시스템에 결함 6개를 미리 심어 두고, 각 단계가 그중 몇 개를 잡는지 셌다.

| 테스트 스위트 | 케이스 수 | 잡은 결함 |
|---|---:|---:|
| 해피패스만 ("잘 되는 길" 한 번씩) | 5 | **0 / 6** |
| + 동등 분할 | 15 | 2 / 6 |
| + 경계값 | 21 | 3 / 6 |
| + 결정표(조합) | 24 | 4 / 6 |
| + 상태 전이표 | 39 | **6 / 6** |

> **핵심** — 설계 기법은 "케이스를 몇 개 쓸까"를 정하는 도구가 아니라 **"어디를 찍을까"**를 정하는 도구다. 5개에서 39개로 늘어난 케이스는 거의 전부 *아직 아무도 찍지 않은 자리*를 찍었다.

이 글은 그 자리를 찾는 순서를 다룬다.

1. **동등 분할** — 입력을 '같은 결과가 나오는 덩어리'로 나눈다
2. **경계값** — 덩어리와 덩어리 사이, 결함이 몰려 있는 선을 찍는다
3. **결정표** — 조건 두 개가 만나면 결과가 달라지는 칸을 채운다
4. **상태 전이표** — '지금 상태'가 결과를 바꾸는 기능은 전이 자체를 찍는다
5. **케이스 시트 → pytest parametrize** — 표를 코드로 옮겨 계속 돌린다

## 실측 환경: 결함을 심어 두고 재기

원리를 확인하려고 요구사항 명세를 그럭저럭 구현한 미니 주문 시스템을 만들고, 결함을 **한 번에 하나씩만** 주입했다. 각 스위트는 이전 스위트에 새 기법만 더한 누적 형태다. 그래야 "이 기법이 새로 잡은 결함"이 분리된다.

| 항목 | 값 |
|------|-----|
| 런타임 | Python 3.12.16, pytest 9.2.0 |
| 대상 | 로컬 미니 주문 시스템(배송비 계산 · 쿠폰 수량 · 주문 상태 전이) |
| 결함 | 7종 — B1~B6은 누적 측정에, B7은 2-value/3-value 비교에만 사용 |
| 판정 | 결함 1개만 심은 구현에서 스위트가 **실패하면 잡은 것**, 전부 통과하면 놓친 것 |
| 기준선 | 결함 0개(정상 구현)에서 39개 케이스 전부 통과 |

본문에서 **실측**이라고 표시한 수치는 모두 이 환경에서 나온 값이다. 실행하지 않은 도구는 "예시"로만 적었다.

---

## 1. 동등 분할: 입력을 '같이 처리되는 덩어리'로 나눈다

모든 값을 다 테스트할 수는 없다. 대신 **같은 결과가 나오는 값들을 한 덩어리로 묶고, 덩어리마다 대표값 하나씩**만 찍는다. ISTQB 용어로는 이 덩어리가 *동등 분할(equivalence partition)* 이다.

> Equivalence Partitioning (EP) divides data into partitions based on the expectation that all the elements of a given partition are to be processed in the same way by the test object. … Therefore, one test for each partition is sufficient.
> — ISTQB CTFL Syllabus v4.0.1 §4.2.1

### 만드는 순서는 세 단계다

1. **입력 목록을 적는다.** 화면·API에서 들어오는 값 전부(금액, 지역, 쿠폰 수량, 상태).
2. **처리 결과가 달라지는 지점을 찾는다.** "30,000원 이상이면 무료"라면 30,000이 그 지점이다.
3. **유효/무효 파티션 표를 채운다.** 무효(거부되어야 하는) 파티션도 반드시 한 줄씩 넣는다.

배송비 기능의 파티션 표는 이렇게 된다.

| 입력 | 파티션 | 종류 | 대표값 | 기대 결과 |
|---|---|---|---|:---|
| 상품 합계 | 0원 | 무효 | 0 | 주문 거부 |
| 상품 합계 | 1 ~ 29,999원 | 유효 | 12,000 | 배송비 3,000원 |
| 상품 합계 | 30,000원 이상 | 유효 | 45,000 | 배송비 0원 |
| 지역 | 일반 | 유효 | 일반 | 추가요금 없음 |
| 지역 | 제주·울릉도 | 유효 | 제주 | 추가요금 3,000원 |
| 쿠폰 수량 | 1 ~ 5장 | 유효 | 3 | 그대로 사용 |
| 쿠폰 수량 | 0장 이하, 6장 이상 | 무효 | 0, 8 | 거부 |

실측에서 동등 분할이 새로 잡은 결함은 두 개다. **0원 주문을 그냥 통과시키는 결함**(무효 파티션 미처리)과 **쿠폰 5장 상한이 아예 없는 결함**이다. 해피패스만 돌리던 단계에서는 둘 다 초록불이었다.

> **실무** — 동등 분할에서 가장 흔한 실수는 *무효 파티션을 빼는 것*이다. "정상 입력으로 잘 되는지"는 이미 해피패스가 본다. 동등 분할의 값은 **거부되어야 하는 입력이 정말 거부되는지**에 있다.

### 하지만 경계는 보지 않는다

대표값은 경계에서 떨어진 값을 쓴다. 그래서 "30,000원 이상"을 구현하면서 `>`로 잘못 쓴 결함은 이 단계에서 그대로 통과한다. 실측에서도 동등 분할은 그 결함을 잡지 못했다.

---

## 2. 경계값: 결함은 경계에 산다

경계값 분석(BVA)은 이름 그대로 **파티션의 경계**를 찍는 기법이다. 왜 경계인가에 대한 답은 ISTQB 문서에 그대로 적혀 있다.

> BVA focuses on the boundary values of the partitions because developers are more likely to make errors with these boundary values. Typical defects found by BVA are located where implemented boundaries are misplaced to positions above or below their intended positions or are omitted altogether.
> — ISTQB CTFL Syllabus v4.0.1 §4.2.2

`>`와 `>=`, `<`와 `<=`는 한 글자 차이지만 결과는 정반대다. 그래서 경계는 "찍으면 좋은 곳"이 아니라 **반드시 찍어야 하는 곳**이다.

### 2-value와 3-value, 몇 개를 찍을까

| 방식 | 경계 30,000원에 대해 찍는 값 | 케이스 수(경계 3개 기준) |
|---|---|---:|
| 2-value | 29,999 · **30,000** | 6 |
| 3-value | 29,999 · **30,000** · 30,001 | 9 |

두 방식의 차이는 실측에서 그대로 드러났다. 무료배송 판정을 `>=` 대신 `==`로 잘못 옮긴 결함(`total == 30000`만 무료)을 심고 **경계값 케이스만** 돌린 결과다.

| 경계값 케이스 | 케이스 수 | `>`로 오프셋된 결함 | `==`로 잘못 옮긴 결함 |
|---|---:|---:|---:|
| 2-value 만 | 6 | 잡음 | **놓침** |
| 3-value 까지 | 9 | 잡음 | **잡음** |

2-value는 29,999와 30,000만 보므로, `==` 구현에서도 두 값 모두 기대대로 나온다. 30,001을 찍는 3-value만이 "경계 위쪽도 무료여야 한다"는 사실을 확인한다. ISTQB가 드는 예시(`if (x ≤ 10)`을 `if (x = 10)`으로 구현)와 같은 구조다.

> **주의** — 경계값은 "값"이 아니라 **경계마다** 센다. 범위가 1~10이면 경계는 두 개(1과 10)이고, 3-value라면 0·1·2·9·10·11 여섯 개를 찍는다. 경계 하나만 찍고 "경계 테스트 했다"고 넘기면 위 실측의 두 번째 줄이 된다.

실제로는 이렇게 표를 코드로 옮긴다. 값과 기대값이 한 줄에 붙어 있으면 케이스 리뷰도 이 표만 보면 된다.

```python
import pytest
from order import shipping_fee

@pytest.mark.parametrize("total, expected", [
    (29_999, 3_000),   # 경계 바로 아래
    (30_000, 0),       # 경계값
    (30_001, 0),       # 경계 바로 위
])
def test_free_shipping_boundary(total, expected):
    assert shipping_fee(total, "일반") == expected
```

경계를 `>`로 잘못 구현한 상태에서 이 표를 돌리면 판정은 이렇게 갈린다. 실패 메시지에 *값*이 찍히기 때문에 개발자에게 설명할 것도 없다.

```text
$ pytest -q test_3_bva.py
.F....
E   AssertionError: assert 3000 == 0
E    +  where 3000 = shipping_fee(30000, '일반')
1 failed, 5 passed in 0.09s
```

---

## 3. 결정표: 조건 두 개가 만나면 케이스는 곱해진다

경계값은 한 번에 파라미터 하나만 움직인다. 그런데 실제 결함은 **두 조건이 같이 성립할 때** 자주 생긴다. 배송비에는 지역과 무료배송이라는 두 조건이 있고, 조합은 네 가지다.

| 규칙 | R1 | R2 | R3 | R4 |
|---|---|:---:|:---:|:---:|
| 상품 합계 30,000원 이상 (무료배송) | 아니오 | 예 | 아니오 | 예 |
| 도서산간(제주·울릉도) | 아니오 | 아니오 | 예 | 예 |
| **기대 배송비** | 3,000원 | 0원 | 6,000원 | **3,000원** |

R4가 함정이다. 무료배송이라도 도서산간 추가요금은 붙는다. 이걸 "무료면 0원 리턴"으로 구현한 결함을 심었더니 결과는 이랬다.

- 동등 분할(15케이스): **통과** — 대표값이 무료배송 × 일반이었기 때문
- 경계값(21케이스): **통과** — 경계는 일반 지역에서만 찍었기 때문
- 조합(24케이스): **실패** — 무료배송 × 도서산간 조합에서 3,000원이 아니라 0원

> **실무** — 조건이 3개만 되어도 조합은 8개, 5개면 32개로 불어난다. 전부 곱하지 말고 **두 조건씩 짝지어 모두 한 번씩** 나오게 하는 pairwise(예: PICT, allpairspy)로 줄이는 것이 보통이다. 이 실측에서는 조건이 두 개뿐이라 네 칸을 다 채웠다.

---

## 4. 상태 전이표: '지금 상태'가 결과를 바꾼다

지금까지는 입력 *값*을 봤다. 그런데 취소 버튼은 같은 클릭인데도 주문이 어느 상태에 있느냐에 따라 결과가 완전히 다르다. 값이 아니라 **상태와 이벤트**가 결과를 정하는 기능은 전이표로 설계한다.

> A state diagram models the behavior of a system by showing its possible states and valid state transitions. A transition is initiated by an event, which may be additionally qualified by a guard condition.
> — ISTQB CTFL Syllabus v4.0.1 §4.2.4

<figure style="margin:1.6em 0">
<svg viewBox="0 0 780 245" width="100%" role="img" aria-label="주문 상태 전이도: 결제대기에서 결제완료, 배송준비, 배송중, 배송완료로 이어지고 결제대기·결제완료·배송준비에서 취소로 갈 수 있으며 배송중과 배송완료에서는 취소할 수 없다">
  <defs>
    <marker id="ar" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
      <path d="M0,0 L10,5 L0,10 z" fill="#334155"/>
    </marker>
    <marker id="ar-red" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
      <path d="M0,0 L10,5 L0,10 z" fill="#dc2626"/>
    </marker>
    <style>
      .n  { font: 13px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #1e293b; font-weight: 600; }
      .e  { font: 11px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #64748b; }
      .x  { font: 11px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #dc2626; }
      .box { fill: #eef2ff; stroke: #c7d2fe; stroke-width: 1.5; }
      .box-cancel { fill: #fef2f2; stroke: #fecaca; stroke-width: 1.5; }
      .ln { stroke: #334155; stroke-width: 1.6; fill: none; }
      .ln-x { stroke: #dc2626; stroke-width: 1.6; fill: none; stroke-dasharray: 5 4; }
    </style>
  </defs>
  <rect class="box" x="43" y="29" width="104" height="38" rx="9"/>
  <text class="n" x="95" y="53" text-anchor="middle">결제대기</text>
  <rect class="box" x="193" y="29" width="104" height="38" rx="9"/>
  <text class="n" x="245" y="53" text-anchor="middle">결제완료</text>
  <rect class="box" x="343" y="29" width="104" height="38" rx="9"/>
  <text class="n" x="395" y="53" text-anchor="middle">배송준비</text>
  <rect class="box" x="493" y="29" width="104" height="38" rx="9"/>
  <text class="n" x="545" y="53" text-anchor="middle">배송중</text>
  <rect class="box" x="643" y="29" width="104" height="38" rx="9"/>
  <text class="n" x="695" y="53" text-anchor="middle">배송완료</text>
  <rect class="box-cancel" x="193" y="151" width="104" height="38" rx="9"/>
  <text class="n" x="245" y="175" text-anchor="middle" fill="#b91c1c">취소</text>
  <line class="ln" x1="147" y1="48" x2="186" y2="48" marker-end="url(#ar)"/>
  <line class="ln" x1="297" y1="48" x2="336" y2="48" marker-end="url(#ar)"/>
  <line class="ln" x1="447" y1="48" x2="486" y2="48" marker-end="url(#ar)"/>
  <line class="ln" x1="597" y1="48" x2="636" y2="48" marker-end="url(#ar)"/>
  <text class="e" x="167" y="40" text-anchor="middle">결제</text>
  <text class="e" x="317" y="40" text-anchor="middle">포장</text>
  <text class="e" x="467" y="40" text-anchor="middle">출고</text>
  <text class="e" x="617" y="40" text-anchor="middle">완료</text>
  <path class="ln" d="M95,67 C95,120 140,150 184,164" marker-end="url(#ar)"/>
  <line class="ln" x1="245" y1="67" x2="245" y2="144" marker-end="url(#ar)"/>
  <path class="ln" d="M395,67 C395,120 350,150 306,164" marker-end="url(#ar)"/>
  <text class="e" x="262" y="112">취소</text>
  <line class="ln-x" x1="545" y1="67" x2="545" y2="98" marker-end="url(#ar-red)"/>
  <text class="x" x="545" y="118" text-anchor="middle">✕ 취소 불가</text>
  <line class="ln-x" x1="695" y1="67" x2="695" y2="98" marker-end="url(#ar-red)"/>
  <text class="x" x="695" y="118" text-anchor="middle">✕ 취소 불가</text>
  <line class="ln" x1="60" y1="222" x2="92" y2="222" marker-end="url(#ar)"/>
  <text class="e" x="100" y="226">허용 전이</text>
  <line class="ln-x" x1="200" y1="222" x2="232" y2="222" marker-end="url(#ar-red)"/>
  <text class="e" x="240" y="226">일어나면 안 되는 전이 → 테스트 케이스 1건</text>
</svg>
<figcaption style="text-align:center;font-size:0.85em;color:#64748b">상태 6개 · 이벤트 5개 · 허용 전이 7개. 나머지 23칸은 '일어나면 안 되는 전이'다.</figcaption>
</figure>

### 표로 옮기면 케이스가 보인다

상태를 행, 이벤트를 열로 놓고 전이표를 채운다. 허용 칸에는 도착 상태를, 금지 칸에는 `X`를 적는다.

| 현재 상태 | 결제 | 포장 | 출고 | 배송 완료 | 취소 |
|---|:---:|:---:|:---:|:---:|:---:|
| 결제대기 | 결제완료 | X | X | X | 취소 |
| 결제완료 | X | 배송준비 | X | X | 취소 |
| 배송준비 | X | X | 배송중 | X | 취소 |
| 배송중 | X | X | X | 배송완료 | **X** |
| 배송완료 | X | X | X | X | **X** |
| 취소 | X | X | X | X | **X** |

이 표에서 케이스를 뽑는 규칙은 단순하다. **허용 칸은 한 칸당 1케이스, X 칸도 한 칸당 1케이스.** X 칸은 "오류가 나고 상태가 그대로인지"를 기대 결과로 적는다. 실측 스위트는 허용 7개와 금지 7개에 재고 복구 횟수 확인 1건을 더해 15케이스로 만들었다.

실측에서 상태 전이표가 잡은 결함은 두 개다. **배송중인 주문을 취소할 수 있게 만든 결함**(X 칸 누락)과 **이미 취소된 주문을 한 번 더 취소하면 재고가 두 번 복구되는 결함**이다.

```text
$ pytest -q test_5_state.py
E   Failed: DID NOT RAISE OrderError
FAILED test_5_state.py::test_invalid_transitions_are_rejected[취소-취소]
FAILED test_5_state.py::test_cancel_twice_restores_stock_once
2 failed, 13 passed in 0.05s
```

두 번째 결함이 특히 고약하다. 취소할 때 재고를 복구한다는 **부수 효과**는 값 케이스로는 확인할 방법이 없다. 같은 버튼을 두 번 눌러 재고가 한 번만 늘어나는지 봐야 한다.

> **실무** — 상태가 있는 기능(주문·구독·배포·워크플로·권한 승인)은 정상 흐름 그림만으로 절반이다. 전이표를 그릴 때 **X 칸을 먼저 채우면** 금지 전이가 눈에 빨리 들어온다. 여기에 "전이마다 실행되는 부수 효과"(재고, 포인트, 알림 발송 횟수)를 한 열 더 붙이면 재실행 결함까지 덮인다.

---

## 5. 케이스 1건의 형식: 기대 결과가 숫자로 적혀야 한다

기법을 알아도 케이스가 "정상 동작 확인"으로 적히면 아무것도 잡지 못한다. 같은 케이스를 두 가지로 적어 보자.

| | 나쁜 케이스 | 좋은 케이스 |
|---|---|---|
| 사전 조건 | 없음 | 결제완료 상태, 재고 0 |
| 입력 | 취소 버튼 | 취소 버튼 2회 클릭 |
| 기대 결과 | 정상 취소 | 1회차: 상태=취소, 재고 1 / 2회차: `OrderError`, 재고 1 유지 |

차이는 **판정 가능성**이다. 좋은 케이스는 실행자가 판단할 여지 없이 참/거짓이 갈린다. 판정할 여지가 있으면 그 케이스는 리뷰에서 조용히 통과하고, 결함은 배포 뒤에 나온다.

실무에서 쓰는 케이스 시트의 최소 열은 다섯 개다.

| ID | 사전 조건 | 입력 | 기대 결과 | 판정 |
|---|---|---|---|---|
| SHIP-04 | 장바구니 합계 30,000원 | 결제 요청 | 배송비 0원 | 자동 |
| SHIP-05 | 장바구니 합계 29,999원 | 결제 요청 | 배송비 3,000원 | 자동 |
| SHIP-08 | 합계 40,000원, 배송지 제주 | 결제 요청 | 배송비 3,000원 | 자동 |
| ORD-11 | 배송중 상태 | 취소 요청 | `OrderError`, 상태 유지 | 자동 |

---

## 6. 표가 곧 코드가 되게: pytest parametrize

표로 설계했다면 코드로 옮길 때 표의 모양을 유지하는 게 좋다. `pytest.mark.parametrize`가 그 역할을 한다. 케이스 한 줄이 코드 한 줄이 되고, 실패하면 어느 줄인지 바로 나온다.

```python
import pytest
from order import shipping_fee

@pytest.mark.parametrize("region, paid, free", [
    ("일반",   3_000,    0),   # R1 / R2
    ("제주",   6_000, 3_000),  # R3 / R4 — 무료배송이어도 3,000원
    ("울릉도", 6_000, 3_000),
])
def test_shipping_matrix(region, paid, free):
    assert shipping_fee(20_000, region) == paid
    assert shipping_fee(40_000, region) == free
```

상태 전이표는 표를 그대로 데이터로 만든다. 허용 전이와 금지 전이를 나란히 두고, 금지 전이는 `pytest.raises`로 판정한다.

```python
from order import OrderError

# 일어나면 안 되는 전이만 모은 표 (현재 상태, 시도할 도착 상태)
INVALID = [("배송중", "취소"), ("배송완료", "취소"), ("취소", "취소")]

@pytest.mark.parametrize("start, to", INVALID)
def test_forbidden_transition(start, to):
    order = make(start)                 # start 상태까지 이벤트를 실행해 둔다
    with pytest.raises(OrderError):
        order.cancel() if to == "취소" else order._go(to)
    assert order.state == start         # 거절됐으면 상태도 그대로여야 한다
```

---

## 7. 어떤 기법을 언제 쓰나

기법은 취향이 아니라 **요구사항의 모양**이 정한다.

| 요구사항의 모양 | 먼저 쓸 기법 | 예 |
|---|---|---|
| 숫자·범위·개수가 나온다 | 동등 분할 + 경계값 | 할인 기준 금액, 쿠폰 수량, 나이 제한 |
| 조건이 2개 이상이고 결과가 갈린다 | 결정표(조합) | 무료배송 × 도서산간, 회원등급 × 쿠폰 |
| 상태가 있고 같은 입력도 상태에 따라 다르다 | 상태 전이표 | 주문·구독·배포·심사 |
| 계산식·요율표 | 결정표 + 경계값 | 수수료, 세금, 포인트 적립 |
| 날짜·시간 | 경계값 | 마감 시각, 월말, 윤년 2월 29일 |
| 권한·역할 | 결정표 | 관리자/일반/비회원 × 리소스 소유 여부 |

기법 하나로 100%를 만들려 하지 않는다. 이 실측에서 결함 6개는 네 기법에 흩어져 있었고, **어느 하나도 6개를 다 잡지 못했다.**

---

## 8. 30분 안에 하는 순서

새 기능을 받았을 때 실제로 이 순서로 표를 만든다.

1. **값을 뽑는다** — 화면 필드, API 파라미터, 상태, 조건을 한 줄씩 적는다.
2. **파티션 표를 채운다** — 유효/무효 한 줄씩, 대표값은 경계에서 떨어뜨린다.
3. **경계를 표시한다** — 범위의 최소·최대를 찾고 2-value 또는 3-value로 값을 찍는다.
4. **결정표를 만든다** — 조건 두 개가 같이 결과를 바꾸는 칸을 채운다.
5. **전이표를 그린다** — 상태가 있으면 허용 칸과 **X 칸**을 모두 케이스로 만든다.
6. **부수 효과를 한 열 더 붙인다** — 재고·포인트·알림 발송 횟수처럼 두 번 실행되면 틀어지는 것.
7. **표를 parametrize로 옮기고, 커버리지를 리뷰 기준으로 쓴다** — 파티션 100%, 경계 100%, 전이 100%를 리뷰에서 숫자로 확인한다.

### 릴리스 전 체크리스트

- [ ] 무효 파티션마다 거부 케이스가 있는가
- [ ] 모든 경계에 양쪽 이웃 값을 찍었는가 (3-value)
- [ ] 조건이 2개 이상인 규칙에 조합 케이스가 있는가
- [ ] 상태 전이표의 X 칸이 케이스로 존재하는가
- [ ] 부수 효과(재고·포인트·발송)의 실행 횟수를 확인하는가
- [ ] 기대 결과가 숫자·상태·오류 타입으로 적혀 있는가
- [ ] 실패 메시지만 보고 개발자가 원인을 알 수 있는가

---

## 마치며

39개 케이스는 5개보다 34개 많지만, 결함을 잡은 차이는 6개 대 0개다. 케이스를 늘리는 일은 쉬웠고, 어디를 찍을지 정하는 일이 어려웠다. 그리고 그 "어디"는 대개 요구사항 문장 속에 이미 적혀 있다 — "이상", "까지", "제주·울릉도", "취소할 수 있다".

설계 기법은 그 문장을 표로 바꾸는 도구다. 표가 있으면 케이스 수를 늘리는 대신 **빈칸을 채우는** 일이 되고, 빈칸은 눈에 보인다.

---

## 참고 자료

- [ISTQB Certified Tester Foundation Level Syllabus v4.0.1](https://istqb.org/wp-content/uploads/2024/11/ISTQB%5FCTFL%5FSyllabus%5Fv4.0.1.pdf) — §4.2.1 동등 분할, §4.2.2 경계값 분석(2-value·3-value), §4.2.3 결정표, §4.2.4 상태 전이
- [pytest — Parametrizing tests](https://docs.pytest.org/en/stable/how-to/parametrize.html)

## 부록: 실측 스크립트와 주입한 결함

로컬 작업 폴더 `lab/test-design/`에 정리해 두었다.

| 파일 | 역할 |
|---|---|
| `order.py` | 요구사항을 구현한 미니 주문 시스템. `BUGS` 환경변수로 결함 주입 |
| `test_1_happy.py` | 해피패스 5케이스 |
| `test_2_ep.py` | 동등 분할 10케이스 |
| `test_3_bva.py` / `test_3b_3value.py` | 경계값 2-value 6 / 3-value 3케이스 |
| `test_4_combo.py` | 조합(결정표) 3케이스 |
| `test_5_state.py` | 상태 전이 15케이스 |
| `run.py` | 스위트 × 결함 조합을 돌려 탐지 행렬을 만드는 스크립트 |

| 결함 | 내용 | 처음 잡은 기법 |
|---|---|---|
| B1 | 무료배송 경계를 `>`로 오프셋 | 경계값 |
| B2 | 무료배송 × 도서산간에서 추가요금 누락 | 결정표(조합) |
| B3 | 쿠폰 5장 상한 미검사 | 동등 분할 |
| B4 | 0원 주문(무효 파티션) 통과 | 동등 분할 |
| B5 | 취소 후 재취소 시 재고 2회 복구 | 상태 전이표 |
| B6 | 배송중 취소 허용 | 상태 전이표 |
| B7 | 무료배송 판정을 `==`로 잘못 옮김 | 경계값 3-value |
