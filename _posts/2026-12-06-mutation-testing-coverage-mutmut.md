---
title: "커버리지 100%인데 버그를 놓치는 테스트 — 뮤테이션 테스트로 검출력 재기"
excerpt: "줄·분기 커버리지 100%인 테스트가 일부러 심은 결함 10개 중 1개만 잡았습니다. mutmut으로 코드에 작은 버그 46개를 자동으로 넣어 보니 테스트가 잡은 것은 22개(47.8%)였습니다. 살아남은 변이를 읽고 기대값과 경계값을 더해 변이 점수를 100%, 결함 검출을 10/10으로 올리는 과정과 CI 게이트를 실측으로 정리합니다."
categories: [QA]
tags: [뮤테이션테스트, mutmut, 코드커버리지, 테스트품질, pytest, 경계값분석, CI, 테스트자동화]
permalink: /qa/mutation-testing-coverage-mutmut/
toc: true
toc_sticky: true
date: 2026-12-06 07:50:00 +0900
---

## 들어가며: 커버리지 100%, 결함 검출 1/10

배송비·쿠폰·적립금을 계산하는 함수 세 개에 테스트 4개를 붙였다. `pytest --cov --cov-branch`로 재 보니 **줄 커버리지 100%, 분기 커버리지 100%**였다. 코드 리뷰라면 "테스트 충분함"으로 통과했을 숫자다.

그런데 사람이 실제로 낼 법한 결함 10개를 하나씩 심고 이 테스트를 돌리자 **1개만 실패했다.** 무료배송 기준을 `<`에서 `<=`로 바꿔도, 적립률을 잘못 복사해도 테스트는 초록색이었다. 커버리지는 코드가 **실행됐는지**를 셀 뿐, 테스트가 결과를 **제대로 확인했는지**는 세지 않기 때문이다.

이 빈틈을 재는 방법이 뮤테이션 테스트(mutation testing)다. 코드에 작은 버그를 자동으로 넣고 테스트가 그것을 잡는지 본다. 이 글은 Python 도구 mutmut으로 같은 코드를 실측하며, 살아남은 변이를 읽고 테스트를 고쳐 가는 순서를 정리한다.

| 단계 | 바꾼 것 | 커버 | 변이 | 결함 |
|---|---|---:|---:|---:|
| A | 실행만 확인 | 100% | 47.8% | 1/10 |
| B1 | 기대값 숫자로 | 100% | 67.4% | 1/10 |
| B2 | 경계값 추가 | 100% | 93.5% | 9/10 |
| B3 | 메시지 확인 | 100% | 100% | 9/10 |
| B4 | 반올림 경계 | 100% | 100% | 10/10 |

표의 "커버"는 줄·분기 커버리지, "변이"는 mutmut 변이 점수(잡은 변이 ÷ 전체 46개), "결함"은 사람이 심은 결함 10개 중 테스트가 잡은 수다(모두 실측).

## 실측 환경

| 항목 | 값 |
|---|---|
| 런타임 | Python 3.13.18, pytest 9.2.0, coverage 7.18.0, pytest-cov 7.1.0 |
| 뮤테이션 도구 | mutmut 3.10.0 (Linux, 기본 설정) |
| 대상 코드 | `shop/pricing.py` 함수 3개, 25문장·12분기 |
| 변이 수 | 46개 (모든 단계에서 같음) |
| 심은 결함 | 사람이 낼 법한 결함 10개, 하나씩 넣고 스위트마다 pytest 실행 |
| 실행 시간 | `mutmut run` 한 번에 1.60~1.94초 (초당 변이 73.83~93.08개) |

본문의 숫자는 모두 이 환경의 출력이다. 코드가 작아서 실행 시간은 실제 서비스 규모의 감을 주지 못한다. 대규모 코드베이스의 시간은 측정하지 않았다.

---

## 1. 커버리지는 '실행했다'만 센다

대상 코드는 이렇다. 5만 원 미만이면 배송비 3,000원, 도서산간이면 3,000원을 더한다. 쿠폰 `NEW`는 2만 원 이상에서 5,000원, `P10`은 10%를 깎되 최대 1만 원이다. 적립금은 등급별 비율을 곱하고 원 단위는 버린다.

```python
FREE_LIMIT = 50000
BASE_FEE = 3000
ISLAND_FEE = 3000


def shipping_fee(total, island):
    if total < 0:
        raise ValueError("total")
    fee = 0
    if total < FREE_LIMIT:
        fee = BASE_FEE
    if island:
        fee += ISLAND_FEE
    return fee


def coupon_off(total, code):
    if code == "NEW":
        if total >= 20000:
            return 5000
        return 0
    if code == "P10":
        off = total // 10
        return min(off, 10000)
    return 0


def points(paid, grade):
    rate = {"gold": 3, "vip": 5}
    pct = rate.get(grade, 1)
    return paid * pct // 100
```

첫 테스트 스위트 A는 모든 줄과 분기를 한 번씩 지나가게 만들었다. 하지만 결과는 "0보다 크다" 정도로만 확인한다. 실무에서 흔히 보는 모양이다.

```python
def test_fee_runs():
    assert fee(9000, False) > 0
    assert fee(90000, True) > 0
    assert fee(90000, False) == 0


def test_points_runs():
    assert pt(10000, "gold") > 0
    assert pt(10000, "x") > 0
```

coverage.py는 줄 커버리지에 더해 분기 커버리지도 잰다. 각 `if`의 참·거짓 양쪽으로 실제로 갔는지를 본다. 결과는 둘 다 빈틈이 없었다(실측).

```text
Name                   Stmts   Miss Branch BrPart  Cover   Missing
------------------------------------------------------------------
src/shop/pricing.py       25      0     12      0   100%
```

이 스위트가 심은 결함 10개 중 잡은 것은 "음수 검사 누락" 1개뿐이었다. 음수 입력에서 예외가 나는지는 정확히 확인했기 때문이다. 나머지 9개는 테스트가 넣지 않은 경계 입력에서만 드러나거나 값이 조금 틀리는 결함이었다. "0보다 크다"는 틀린 값도 통과시켰다.

## 2. 뮤테이션 테스트: 버그를 일부러 넣고 테스트가 잡는지 본다

뮤테이션 테스트의 생각은 단순하다. 코드에 작은 변화(변이, mutant)를 하나 넣고 테스트를 돌린다. 테스트가 실패하면 변이를 **죽였다(killed)**고 하고, 통과하면 변이가 **살아남았다(survived)**고 한다. 살아남은 변이는 "이 버그가 들어와도 테스트가 모른다"는 증거다.

<svg viewBox="0 0 520 250" width="100%" role="img" aria-label="뮤테이션 테스트 흐름. 원본 코드에 변이 하나를 적용하고 테스트를 실행한다. 테스트가 실패하면 변이는 죽고, 통과하면 살아남는다. 변이 46개마다 반복하고, 변이 점수는 죽은 수를 죽은 수와 살아남은 수의 합으로 나눈 값이다.">
  <style>
    .mf-h { font: 600 14px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #1e293b; }
    .mf-t { font: 13px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #1e293b; }
    .mf-s { font: 12px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #475569; }
    .mf-box { fill: #ffffff; stroke: #94a3b8; stroke-width: 1.2; }
    .mf-ok { fill: #dcfce7; stroke: #16a34a; stroke-width: 1.2; }
    .mf-bad { fill: #fee2e2; stroke: #dc2626; stroke-width: 1.2; }
    .mf-line { stroke: #64748b; stroke-width: 1.5; fill: none; }
  </style>
  <defs>
    <marker id="mf-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
      <path d="M0,0 L10,5 L0,10 z" fill="#64748b"/>
    </marker>
  </defs>
  <rect x="0" y="0" width="520" height="250" rx="8" fill="#f8fafc"/>
  <rect class="mf-box" x="16" y="30" width="140" height="60" rx="6"/>
  <text class="mf-h" x="86" y="56" text-anchor="middle">원본 코드</text>
  <text class="mf-s" x="86" y="76" text-anchor="middle">pricing.py</text>
  <rect class="mf-box" x="190" y="30" width="140" height="60" rx="6"/>
  <text class="mf-h" x="260" y="56" text-anchor="middle">변이 1개 적용</text>
  <text class="mf-s" x="260" y="76" text-anchor="middle">예: &lt; 를 &lt;= 로</text>
  <rect class="mf-box" x="364" y="30" width="140" height="60" rx="6"/>
  <text class="mf-h" x="434" y="56" text-anchor="middle">테스트 실행</text>
  <text class="mf-s" x="434" y="76" text-anchor="middle">pytest</text>
  <line class="mf-line" x1="156" y1="60" x2="188" y2="60" marker-end="url(#mf-arrow)"/>
  <line class="mf-line" x1="330" y1="60" x2="362" y2="60" marker-end="url(#mf-arrow)"/>
  <path class="mf-line" d="M 434 90 L 434 128" marker-end="url(#mf-arrow)"/>
  <path class="mf-line" d="M 434 108 L 265 108 L 265 128" marker-end="url(#mf-arrow)"/>
  <rect class="mf-ok" x="190" y="130" width="150" height="56" rx="6"/>
  <text class="mf-t" x="265" y="153" text-anchor="middle">테스트 실패</text>
  <text class="mf-t" x="265" y="174" text-anchor="middle">→ 죽음 (killed)</text>
  <rect class="mf-bad" x="354" y="130" width="150" height="56" rx="6"/>
  <text class="mf-t" x="429" y="153" text-anchor="middle">테스트 통과</text>
  <text class="mf-t" x="429" y="174" text-anchor="middle">→ 생존 (survived)</text>
  <text class="mf-t" x="20" y="130">변이 46개마다</text>
  <text class="mf-t" x="20" y="150">반복한다</text>
  <text class="mf-t" x="20" y="180">점수 = 죽음 ÷</text>
  <text class="mf-t" x="20" y="200">(죽음 + 생존)</text>
  <text class="mf-s" x="260" y="230" text-anchor="middle">생존한 변이 = 테스트가 모르는 버그 후보</text>
</svg>

mutmut 3은 함수 안의 코드를 바꿔 변이를 만든다. 비교 연산자 `<`를 `<=`로, 숫자 `20000`을 `20001`로, `+=`를 `=`로, 문자열을 `"XXtotalXX"`로 바꾸는 식이다. 설치하고 프로젝트 루트에서 `mutmut run`을 실행하면 된다. 이 예제에서는 소스와 테스트 위치를 설정에 적었다.

```toml
[tool.mutmut]
source_paths = ["src/"]
pytest_add_cli_args_test_selection = [
  "tests/"]
```

스위트 A로 돌린 결과는 46개 중 22개를 죽이고 24개가 살아남았다. 변이 점수 47.8%다(실측). 마지막 진행 줄은 이렇게 찍힌다. 🎉가 죽인 수, 🙁가 살아남은 수다.

```text
⠇ 46/46  🎉 22 🫥 0  ⏰ 0  🤔 0  🙁 24  🔇 0  🧙 0
```

함수 밖의 코드는 바뀌지 않는다는 점은 알아 둘 만하다. 위 코드의 `FREE_LIMIT = 50000` 같은 모듈 상수는 변이 대상이 아니었다. mutmut 문서도 함수 밖 코드를 바꾸려면 실행 방식이 다른 mutmut 2를 쓰라고 안내한다.

## 3. 살아남은 변이 24개가 말해 주는 것

살아남은 24개를 종류별로 나누면 패턴이 보인다(실측, 46개 전체를 직접 분류).

| 종류 | 예 | 수 | 생존 |
|---|---|---:|---:|
| 비교 경계 | `<` → `<=` | 3 | 3 |
| 숫자 ±1 | `20000` → `20001` | 12 | 9 |
| 산술 연산 | `//` → `/` | 5 | 4 |
| 문자열 | `"gold"` → `"GOLD"` | 11 | 7 |
| None 교체 | `fee = None` | 9 | 1 |
| 인자 삭제 | `min(10000)` | 4 | 0 |
| `==` 뒤집기 | `==` → `!=` | 2 | 0 |

아래 세 줄(None 교체, 인자 삭제, `==` 뒤집기)은 15개 중 1개만 살아남았다. 이런 변이는 예외를 내거나 다른 분기로 빠지기 때문에, "0보다 크다" 같은 약한 확인으로도 걸린다. 반면 위 세 줄(경계, 숫자, 산술)은 20개 중 16개가 살아남았다. **값이 조금 틀리는 버그**를 약한 확인은 못 잡는다.

`mutmut show`로 살아남은 변이 하나를 열어 보면 무엇을 고칠지 바로 보인다. 아래는 다음 절의 스위트 B1에서도 살아남은 변이다.

```text
# shop.pricing.x_shipping_fee__mutmut_10: survived
--- src/shop/pricing.py
+++ src/shop/pricing.py
@@ -5,5 +5,5 @@
     if total < FREE_LIMIT:
         fee = BASE_FEE
     if island:
-        fee += ISLAND_FEE
+        fee = ISLAND_FEE
     return fee
```

도서산간비를 **더하지 않고 덮어써도** 테스트가 통과한다. 도서산간 케이스를 9만 원 주문(기본 배송비 0원)으로만 확인했기 때문이다. 0원에 3,000원을 더하든 3,000원으로 덮어쓰든 결과는 같다. 기본 배송비가 붙는 주문에서 도서산간을 확인해야 둘이 갈린다.

## 4. 1단계: 기대값을 숫자로 적는다

스위트 B1은 입력은 그대로 두고 `> 0`을 정확한 기대값으로만 바꿨다.

```python
def test_fee_values():
    assert fee(9000, False) == 3000
    assert fee(90000, True) == 3000
    assert fee(90000, False) == 0


def test_points_values():
    assert pt(10000, "gold") == 300
    assert pt(10000, "x") == 100
```

변이 점수는 47.8%에서 67.4%로 올랐다(31/46, 실측). 쿠폰 할인 금액 5000을 5001로, gold 적립률 3을 4로 바꾼 변이처럼 **값 자체가 바뀌는 변이 9개**가 새로 죽었다.

그래도 심은 결함 검출은 1/10 그대로였다. 심은 결함 대부분이 경계나 특정 조합에서만 드러나는데, 입력을 바꾸지 않았기 때문이다. 살아남은 15개 중 하나는 Python 초보 함정을 보여 준다.

```text
-    return paid * pct // 100
+    return paid * pct / 100
```

정수 나눗셈 `//`를 실수 나눗셈 `/`로 바꿨는데 `pt(10000, "gold") == 300`이 통과한다. 10000 × 3 / 100은 `300.0`이고, Python에서 `300.0 == 300`은 참이기 때문이다. 나누어떨어지는 입력만 넣으면 소수점 버림이 맞는지 확인할 수 없다.

## 5. 2단계: 경계값과 나누어떨어지지 않는 값을 넣는다

[테스트 케이스 설계 기본기]({% post_url 2026-12-02-test-case-design-equivalence-boundary-state-transition %})에서 정리한 경계값 분석을 그대로 적용했다. 조건이 바뀌는 지점의 양쪽 값, 상한에 걸리는 값, 나머지가 생기는 값을 넣는다.

```python
@pytest.mark.parametrize(
    "t, isl, want", [
        (0, False, 3000),
        (49999, False, 3000),
        (50000, False, 0),
        (10000, True, 6000),
    ])
def test_fee_edges(t, isl, want):
    assert fee(t, isl) == want


@pytest.mark.parametrize(
    "t, code, want", [
        (19999, "NEW", 0),
        (20000, "NEW", 5000),
        (12345, "P10", 1234),
        (100000, "P10", 10000),
        (200000, "P10", 10000),
    ])
def test_cp_edges(t, code, want):
    assert cp(t, code) == want
```

적립금도 `12345`처럼 나누어떨어지지 않는 금액으로 gold·vip·기본 등급을 하나씩 확인했다. 테스트는 4개에서 16개가 됐고, 변이 점수는 **93.5%(43/46)**, 심은 결함은 **9/10**을 잡았다(실측).

각 케이스가 어떤 변이를 죽였는지 짝지어 보면 경계값의 효과가 분명하다.

- `(0, False, 3000)`: `total < 0`을 `total <= 0`이나 `total < 1`로 바꾼 변이를 죽인다. 0원 주문이 거부되기 때문이다.
- `(50000, False, 0)`: 무료배송 경계 `<` → `<=` 변이를 죽인다.
- `(10000, True, 6000)`: 3절의 도서산간비 덮어쓰기 변이를 죽인다.
- `(200000, "P10", 10000)`: 상한을 10000에서 10001로 바꾼 변이를 죽인다. 상한에 걸리지 않는 금액으로는 상한 숫자가 바뀌어도 모른다.

## 6. 3단계: 남은 변이를 사양으로 판단한다

남은 3개는 모두 예외 메시지를 바꾼 변이였다. `ValueError("total")`의 메시지가 `None`, `"XXtotalXX"`, `"TOTAL"`로 바뀌어도 테스트는 `ValueError`가 났는지만 봤다.

여기서는 테스트를 더하기 전에 **메시지가 사양인지**를 먼저 정해야 한다. 메시지를 화면에 보여 주거나 다른 시스템이 파싱한다면 사양이고, 로그용이라면 아니다. 사양이 아니라면 이 변이는 살려 두는 것이 맞다. mutmut은 `# pragma: no mutate` 주석이나 `do_not_mutate_patterns` 정규식으로 특정 줄을 변이 대상에서 뺄 수 있다.

이 글에서는 메시지도 사양이라고 보고 `pytest.raises`의 `match`를 썼다. 그런데 결과가 예상과 달랐다(실측).

| match | 점수 | 남음 |
|---|---:|---|
| `"total"` | 97.8% | `"XXtotalXX"` |
| `"^total$"` | 100% | 없음 |

`match`는 메시지와 **정확히 같은지**가 아니라 `re.search`로 **포함하는지**를 본다(pytest 9.2.0 docstring). 그래서 `"XXtotalXX"`도 `"total"`에 맞는다. 메시지 전체를 확인하려면 `^`와 `$`로 감싸야 한다. mutmut의 `XX...XX` 변이가 이런 느슨한 확인을 드러냈다.

## 7. 변이 점수 100%도 모든 버그를 잡지는 않는다

스위트 B3은 변이 46개를 모두 죽였다. 하지만 심은 결함 10개 중 "P10 반올림" 1개는 여전히 놓쳤다. 이 결함은 `total // 10`(버림)을 `round(total / 10)`(반올림)로 바꾼 것이다.

경계값으로 넣은 `12345`가 공교롭게 이 결함을 피해 갔다. 12345 / 10 = 1234.5인데, Python의 `round`는 두 정수와 거리가 같으면 **짝수 쪽**으로 반올림한다(공식 문서: `round(0.5)`는 0, `round(1.5)`는 2). 그래서 `round(1234.5)`는 1234가 되어 버림과 결과가 같다. `12355`를 넣으면 `round(1235.5)`가 1236이 되어 기대값 1235와 갈린다.

```python
        (200000, "P10", 10000),
        (12355, "P10", 1235),
```

이 한 줄을 더한 B4에서 결함 검출이 10/10이 됐다(실측). 이 사례가 말해 주는 것은 두 가지다.

첫째, 변이 점수는 **mutmut이 만드는 변이 종류에 대한 점수**다. mutmut은 `//`를 `/`로 바꾸지만 `round()`를 끼워 넣지는 않는다. 그래서 그 결함 모양에 대한 빈틈은 점수에 나타나지 않는다.

둘째, 그럼에도 변이 점수는 실제 결함 검출과 함께 움직였다. 이 실측에서 점수가 47.8% → 93.5%로 오를 때 결함 검출은 1/10 → 9/10이 됐다. Just 등(FSE 2014)은 5개 오픈소스 프로젝트의 실제 결함 357개로 실험했다. 그 결과 변이 검출과 실제 결함 검출 사이에 커버리지와 무관하게 통계적으로 유의한 상관이 있었다고 보고했다. 다만 이 글의 결함 10개 중 5개(`<=`, 덮어쓰기, 0원 거부, `>` 기준, `/` 나눗셈)는 mutmut 변이와 똑같은 변경이다. 그러니 이 실측의 상관은 실제보다 좋게 나왔을 수 있다.

<svg viewBox="0 0 520 345" width="100%" role="img" aria-label="단계별 변이 점수와 심은 결함 검출 비율. 줄·분기 커버리지는 다섯 단계 모두 100%. A 실행만: 변이 47.8%, 결함 1/10. B1 기대값: 67.4%, 1/10. B2 경계값: 93.5%, 9/10. B3 메시지: 100%, 9/10. B4 반올림 경계: 100%, 10/10.">
  <style>
    .mc-h { font: 600 14px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #1e293b; }
    .mc-t { font: 13px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #1e293b; }
    .mc-v { font: 600 12px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #1e293b; }
    .mc-s { font: 12px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #64748b; }
    .mc-m { fill: #2563eb; }
    .mc-b { fill: #f59e0b; }
    .mc-axis { stroke: #94a3b8; stroke-width: 1; }
  </style>
  <rect x="0" y="0" width="520" height="345" rx="8" fill="#f8fafc"/>
  <text class="mc-h" x="260" y="26" text-anchor="middle">단계별 변이 점수와 결함 검출</text>
  <rect class="mc-m" x="120" y="40" width="14" height="14"/>
  <text class="mc-t" x="140" y="52">변이 점수</text>
  <rect class="mc-b" x="250" y="40" width="14" height="14"/>
  <text class="mc-t" x="270" y="52">심은 결함 10개</text>
  <line class="mc-axis" x1="130" y1="66" x2="130" y2="312"/>
  <text class="mc-h" x="122" y="94" text-anchor="end">A 실행만</text>
  <rect class="mc-m" x="130" y="72" width="153" height="16"/>
  <text class="mc-v" x="289" y="85">47.8%</text>
  <rect class="mc-b" x="130" y="91" width="32" height="16"/>
  <text class="mc-v" x="168" y="104">1/10</text>
  <text class="mc-h" x="122" y="144" text-anchor="end">B1 기대값</text>
  <rect class="mc-m" x="130" y="122" width="216" height="16"/>
  <text class="mc-v" x="352" y="135">67.4%</text>
  <rect class="mc-b" x="130" y="141" width="32" height="16"/>
  <text class="mc-v" x="168" y="154">1/10</text>
  <text class="mc-h" x="122" y="194" text-anchor="end">B2 경계값</text>
  <rect class="mc-m" x="130" y="172" width="299" height="16"/>
  <text class="mc-v" x="435" y="185">93.5%</text>
  <rect class="mc-b" x="130" y="191" width="288" height="16"/>
  <text class="mc-v" x="424" y="204">9/10</text>
  <text class="mc-h" x="122" y="244" text-anchor="end">B3 메시지</text>
  <rect class="mc-m" x="130" y="222" width="320" height="16"/>
  <text class="mc-v" x="456" y="235">100%</text>
  <rect class="mc-b" x="130" y="241" width="288" height="16"/>
  <text class="mc-v" x="424" y="254">9/10</text>
  <text class="mc-h" x="122" y="294" text-anchor="end">B4 반올림</text>
  <rect class="mc-m" x="130" y="272" width="320" height="16"/>
  <text class="mc-v" x="456" y="285">100%</text>
  <rect class="mc-b" x="130" y="291" width="320" height="16"/>
  <text class="mc-v" x="456" y="304">10/10</text>
  <text class="mc-s" x="260" y="334" text-anchor="middle">줄·분기 커버리지는 다섯 단계 모두 100%</text>
</svg>

## 8. CI에 넣는 방법

뮤테이션 테스트의 약점은 비용이다. 변이마다 테스트를 다시 돌리므로 코드가 크면 오래 걸린다. Meta 엔지니어링 블로그도 전통적인 뮤테이션 테스트가 변이를 매우 많이 만들어 계산 비용이 크다고 지적한다. 이 예제는 변이 46개라 2초 안에 끝났지만, 실제 서비스 코드에서는 범위를 줄여야 한다.

범위를 줄이는 방법은 세 가지다.

- **중요한 모듈만**: 가격·정산·권한처럼 값이 틀리면 사고가 나는 코드에 먼저 쓴다. `mutmut run "shop.pricing.x_points*"`처럼 이름 패턴을 주면 그 함수의 변이만 돈다(이 예제에서 `points` 변이 16개만 실행되고 나머지 30개는 "not checked"로 남았다, 실측).
- **바뀐 코드만**: Google은 코드 리뷰 중 **바뀐 코드만** 변이시키고, 줄마다·리뷰마다 변이 수를 제한해 하루 5억 건 넘는 테스트를 돌리는 코드베이스에 뮤테이션 테스트를 붙였다. 2만 4천 명 넘는 개발자의 리뷰에서 평가했다.
- **실행된 줄만**: mutmut의 `mutate_only_covered_lines = true` 설정은 coverage.py가 실행됐다고 본 줄만 변이시킨다.

점수는 `mutmut export-cicd-stats`가 남기는 JSON으로 읽어 게이트를 만들 수 있다. 아래 스크립트는 변이 점수가 기준보다 낮으면 종료 코드 1로 실패한다.

```python
# 변이 점수가 기준보다 낮으면
# CI를 실패시킨다
import json
import sys

P = ("mutants/"
     "mutmut-cicd-stats.json")
MIN = float(sys.argv[1])

s = json.load(open(P))
k = s["killed"]
n = k + s["survived"]
score = k / n * 100
print(f"killed {k} / {n}"
      f" = {score:.1f}%")
if s["no_tests"]:
    print("no_tests:",
          s["no_tests"])
if score < MIN:
    sys.exit(f"FAIL: < {MIN}%")
print("OK")
```

기준 90%로 돌린 결과다(실측). 스위트 A는 실패하고 B4는 통과한다.

```text
killed 22 / 46 = 47.8%
FAIL: < 90.0%

killed 46 / 46 = 100.0%
OK
```

기준값은 처음부터 높게 잡지 않는 것이 좋다. 처음에는 현재 점수를 기준으로 두고 내려가지 않게만 막는다. 그다음 살아남은 변이를 하나씩 읽으며 테스트를 더하거나, 사양이 아닌 줄을 제외 목록에 넣는다. 살아남은 변이 중에는 원본과 동작이 똑같은 **등가 변이**도 있을 수 있다. 등가 여부를 판정하는 문제는 수학적으로 결정 불가능하다고 알려져 있어 사람이 읽고 판단해야 한다(이 예제의 46개 중에는 없었다).

최근에는 LLM으로 이 비용을 줄이는 시도가 나온다. Meta의 ACH는 특정 관심사(예: 개인정보)를 겨냥한 변이를 만들고, 그 변이를 잡는 테스트를 LLM으로 생성한다. 논문에 따르면 7개 플랫폼의 Android Kotlin 클래스 10,795개에 적용해 변이 9,095개와 테스트 571개를 만들었다. Messenger·WhatsApp 엔지니어가 생성된 테스트의 73%를 받아들였고, 36%를 개인정보와 관련 있다고 판단했다. 등가 변이를 가려내는 LLM 판정기는 정밀도 0.79·재현율 0.47이었고, 간단한 전처리를 더하면 0.95·0.96으로 올랐다고 한다.

## 9. 살아남은 변이를 처리하는 순서

1. `mutmut results`로 살아남은 변이 목록을 본다.
2. `mutmut show <이름>`으로 바뀐 줄을 읽고, **어떤 입력이면 원본과 결과가 갈리는지** 적는다.
3. 그런 입력이 있으면 그 입력과 정확한 기대값으로 테스트를 더한다. 대부분 경계값이나 나누어떨어지지 않는 값이다.
4. 갈리는 입력이 사양 밖이면(로그 메시지 등) 제외 주석이나 패턴으로 뺀다. 이유를 주석에 남긴다.
5. 갈리는 입력이 없으면 등가 변이로 보고 기록한다.
6. `mutmut run`을 다시 돌린다. mutmut은 이미 한 작업을 기억해 이어서 돌린다.

## 체크리스트

- [ ] 커버리지 100%를 "테스트 충분"의 근거로 쓰지 않는다
- [ ] 테스트의 확인문이 `> 0`, `is not None`이 아니라 정확한 기대값인가
- [ ] 조건 경계 양쪽 값, 상한에 걸리는 값을 넣었는가
- [ ] 나눗셈·반올림 로직에 나누어떨어지지 않는 값(그리고 .5로 끝나는 값)을 넣었는가
- [ ] 예외 메시지가 사양이면 `match="^...$"`로 전체를 확인하는가
- [ ] 뮤테이션 테스트는 중요 모듈이나 바뀐 코드로 범위를 좁혀 돌리는가
- [ ] CI 기준값은 현재 점수에서 시작해 내려가지 않게만 막는가

## 마치며

커버리지는 테스트가 **어디를 지나갔는지**를, 변이 점수는 테스트가 **무엇을 확인했는지**를 잰다. 이 실측에서 커버리지는 다섯 단계 내내 100%였다. 그동안 변이 점수는 47.8%에서 100%로, 심은 결함 검출은 1/10에서 10/10으로 움직였다. 커버리지만 봤다면 다섯 스위트는 구별되지 않는다.

그렇다고 변이 점수 100%가 목표는 아니다. B3은 100%였지만 반올림 결함을 놓쳤다. 살아남은 변이를 **읽는 과정**에서 경계값과 사양을 다시 묻게 되는 것이 뮤테이션 테스트의 진짜 쓸모다. 경계값을 고르는 기법은 [테스트 케이스 설계 기본기]({% post_url 2026-12-02-test-case-design-equivalence-boundary-state-transition %})에, 점수 차이를 CI 게이트로 묶는 다른 예는 [LLM 평가 점수 3%p 차이는 진짜일까]({% post_url 2026-12-05-llm-eval-error-bars-paired-sample-size %})에 정리했다.

---

## 참고 자료

- [mutmut (GitHub, README)](https://github.com/boxed/mutmut) — 함수 안 코드만 변이(밖은 mutmut 2), 이름 패턴 실행, `# pragma: no mutate`, `do_not_mutate_patterns`, `mutate_only_covered_lines`. 설치한 3.10.0의 README로 확인
- [Foster 외, *Mutation-Guided LLM-based Test Generation at Meta* (arXiv:2501.12862, 2025)](https://arxiv.org/abs/2501.12862) — ACH, 클래스 10,795개·변이 9,095개·테스트 571개, 수락 73%·개인정보 관련 36%
- [Engineering at Meta, *LLMs Are the Key to Mutation Testing and Better Compliance* (2025-09-30)](https://engineering.fb.com/2025/09/30/security/llms-are-the-key-to-mutation-testing-and-better-compliance/) — 전통적 뮤테이션 테스트의 다섯 가지 장벽, 등가 변이 판정의 결정 불가능성, 판정기 정밀도·재현율
- [Petrović, Ivanković, Fraser, Just, *Practical Mutation Testing at Scale* (arXiv:2102.11378, 2021)](https://arxiv.org/abs/2102.11378) — Google의 코드 리뷰 기반 증분 뮤테이션, 줄·리뷰당 변이 수 제한, 개발자 2만 4천 명 이상
- [Just 외, *Are Mutants a Valid Substitute for Real Faults in Software Testing?* (FSE 2014)](https://homes.cs.washington.edu/~rjust/publ/JustJIEHF2014b-abstract.html) — 실제 결함 357개, 변이 검출과 실제 결함 검출의 상관(커버리지와 무관)
- [coverage.py, *Branch coverage measurement*](https://coverage.readthedocs.io/en/latest/branch.html) — 줄 커버리지에 더한 분기 커버리지
- [pytest, `pytest.raises`](https://docs.pytest.org/en/stable/reference/reference.html#pytest-raises) — `match`는 예외 문자열에 `re.search`로 적용. 설치한 pytest 9.2.0 docstring으로 확인
- [Python, Built-in Functions: `round`](https://docs.python.org/3/library/functions.html#round) — 거리가 같으면 짝수 쪽으로 반올림

## 부록: 실측 파일

| 파일 | 역할 |
|---|---|
| `src/shop/pricing.py` | 대상 코드(본문 1절과 같음) |
| `suites/A.py` ~ `B4.py` | 단계별 테스트 스위트. `B3b.py`가 본문의 B3 |
| `run_all.sh` | 스위트마다 커버리지 → `mutmut run` → 살아남은 변이 → 게이트 |
| `seeded.py` | 결함 10개를 하나씩 심고 스위트별로 잡았는지 기록 |
| `gate.py` | 변이 점수 CI 게이트(본문 8절) |

심은 결함 10개와 스위트별 결과는 다음과 같다(실측). "변이와 같음"은 mutmut이 만드는 변이와 똑같은 변경이라는 뜻이다.

| 결함 | 같음 | A | B2 | B4 |
|---|:---:|:---:|:---:|:---:|
| 무료배송 `<` → `<=` | ○ | 놓침 | 잡음 | 잡음 |
| 도서산간비 덮어쓰기 | ○ | 놓침 | 잡음 | 잡음 |
| 음수 검사 `< -1` | | 잡음 | 잡음 | 잡음 |
| 0원 주문 거부 | ○ | 놓침 | 잡음 | 잡음 |
| NEW 기준 2000 오타 | | 놓침 | 잡음 | 잡음 |
| NEW 기준 `>` | ○ | 놓침 | 잡음 | 잡음 |
| P10 상한 누락 | | 놓침 | 잡음 | 잡음 |
| P10 반올림 | | 놓침 | 놓침 | 잡음 |
| vip 적립률 3 | | 놓침 | 잡음 | 잡음 |
| 적립금 `/` 나눗셈 | ○ | 놓침 | 잡음 | 잡음 |

B1은 A와, B3은 B2와 결과가 같다. 코드가 작은 교육용 예제이므로 변이 점수와 시간은 실제 서비스 코드에서 다르게 나온다.
