---
title: "새벽에만 실패하는 테스트 — 시간대(UTC·KST)가 '오늘'을 바꾼다"
excerpt: "'오늘 주문 수'를 세는 테스트가 KST 시간대에서는 하루 1,440분 중 540분(37.5%) 동안 실패하고, UTC 시간대인 CI에서는 한 번도 실패하지 않았습니다. 같은 순간이 시계마다 다른 날짜가 되는 이유, 테스트에서 '지금'과 시간대를 함께 고정하는 법, 자정·오전 9시 경계 테스트로 어느 서버에서든 버그를 잡는 법을 주니어 눈높이로 실측과 함께 정리합니다."
categories: [QA]
tags: [시간대, timezone, UTC, 날짜테스트, time-machine, pytest, 경계값분석, 플래키테스트]
permalink: /qa/timezone-today-flaky-test/
toc: true
toc_sticky: true
date: 2026-12-09 07:45:00 +0900
---

## 들어가며: 아침 9시 전에만 실패한다

이런 말을 들어 본 적이 있을 것이다. "새벽에 돌린 테스트만 빨갛고, 출근해서 다시 돌리면 초록이에요." "CI에서는 늘 통과하는데 제 PC에서만 가끔 실패해요." 코드는 그대로인데 결과가 바뀐다. 이런 테스트를 **플래키(flaky) 테스트**라고 부른다.

원인 중 하나가 시간이다. 정확히는 **시간대**다. 한국의 아침 9시 전에는 한국 날짜와 세계 기준(UTC) 날짜가 하루 어긋난다. 이때 "오늘"을 계산하는 코드가 두 날짜를 섞으면, 하루 중 정해진 시간에만 틀린다.

이 글을 읽고 나면 할 수 있는 것:

1. 시간 때문에 가끔 실패하는 테스트를 보면 **시간대부터 의심**하고, 실패하는 시간대를 계산할 수 있다.
2. 테스트 안에서 **"지금"과 시간대를 함께 고정**해, 언제 어디서 돌려도 같은 결과가 나오게 만들 수 있다.
3. **자정과 오전 9시 경계**를 넣은 테스트로, 시간대가 다른 CI에서도 이 버그를 잡을 수 있다.

먼저 결과부터 보자. "오늘 들어온 주문 수"를 세는 함수와 그 테스트를 KST 하루 1,440분 동안 1분 간격으로 돌렸다(실측). 표의 왼쪽은 테스트를 돌린 컴퓨터의 시간대다.

| 시간대 | 실패 | 비율 |
|---|---:|---:|
| UTC | 0분 | 0% |
| KST | 540분 | 37.5% |
| LA | 480분 | 33.3% |

UTC 컴퓨터에서는 한 번도 실패하지 않았다. 그래서 CI만 보면 버그가 없어 보인다. 하지만 4장에서 보듯이, UTC 서버에서는 실제 서비스 화면의 "오늘"이 틀린다.

---

## 먼저 알아둘 용어

- **UTC(협정 세계시)**: 세계 공통 기준 시계다. 이 글의 예제 서비스는 주문 시각을 UTC로 저장한다. 비유하면 모든 지점이 함께 보는 본사 시계다.
- **KST(한국 표준시)**: UTC보다 9시간 빠르다. 서울이 오전 9시일 때 UTC는 0시(자정)다. 서울 0시는 UTC로 **전날** 15시다.
- **시간대(TZ)**: 같은 순간을 어느 지역 시계로 읽을지 정하는 설정이다. 리눅스에서는 `TZ` 환경 변수로 프로그램 하나만 다른 시간대로 돌릴 수 있다.
- **naive 시각과 aware 시각**: 시간대 꼬리표가 없는 시각과 있는 시각이다. "9시"는 naive, "서울 9시"는 aware다. 꼬리표가 없으면 컴퓨터마다 다르게 읽힌다.
- **시각 고정**: 테스트 안에서 "지금"을 정해진 시각으로 묶는 것이다. 멈춘 시계 앞에서 사진을 찍는 것과 같다. 언제 찍어도 같은 사진이 나온다.
- **경계값**: 결과가 바뀌는 바로 그 지점과 그 양옆 값이다. 자세한 기법은 [테스트 케이스 설계 기본기]({% post_url 2026-12-02-test-case-design-equivalence-boundary-state-transition %})에 정리했다.

---

## 실측 환경

| 항목 | 값 |
|---|---|
| 런타임 | Python 3.13.18 |
| 테스트 | pytest 9.1.1, time-machine 3.6.0 |
| 컴퓨터 | Linux 컨테이너, 기본 시간대 Etc/UTC |
| 시간대 바꾸기 | 명령 앞에 `TZ=...` |

본문에서 **실측**이라고 쓴 숫자와 출력은 모두 이 환경에서 나왔다. 이 글을 쓴 컨테이너도 기본 시간대가 UTC였다. 내 노트북과 CI 서버의 시간대가 같다는 보장은 없다는 뜻이다.

---

## 1. 같은 순간, 다른 날짜

첫 번째 개념이다. **한 순간은 하나지만, 그 순간의 날짜는 시계마다 다르다.**

<svg viewBox="0 0 520 260" width="100%" role="img" aria-label="KST 12월 9일 하루를 UTC 시계로 읽은 그림. KST 0시부터 8시 59분까지 9시간은 UTC로 12월 8일 15시부터 23시 59분이라 날짜가 하루 이르다. KST 오전 9시가 UTC 자정이고, 그 뒤 15시간은 두 시계의 날짜가 12월 9일로 같다.">
  <style>
    .tz-h { font: 600 14px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #1e293b; }
    .tz-t { font: 13px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #1e293b; }
    .tz-s { font: 12px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #64748b; }
    .tz-r { font: 600 13px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #b91c1c; }
    .tz-same { fill: #dbeafe; stroke: #3b82f6; stroke-width: 1.2; }
    .tz-diff { fill: #fee2e2; stroke: #dc2626; stroke-width: 1.2; }
    .tz-cut { stroke: #b91c1c; stroke-width: 1.5; stroke-dasharray: 4 3; }
  </style>
  <rect x="0" y="0" width="520" height="260" rx="8" fill="#f8fafc"/>
  <text class="tz-h" x="260" y="26" text-anchor="middle">같은 하루를 두 시계로 읽으면</text>
  <text class="tz-s" x="80" y="54">00:00</text>
  <text class="tz-s" x="238" y="54" text-anchor="middle">09:00</text>
  <text class="tz-s" x="500" y="54" text-anchor="end">24:00</text>
  <text class="tz-h" x="16" y="80">KST</text>
  <rect class="tz-same" x="80" y="60" width="420" height="30" rx="4"/>
  <text class="tz-t" x="290" y="80" text-anchor="middle">12월 9일</text>
  <line class="tz-cut" x1="238" y1="94" x2="238" y2="126"/>
  <text class="tz-h" x="16" y="150">UTC</text>
  <rect class="tz-diff" x="80" y="130" width="158" height="30" rx="4"/>
  <text class="tz-r" x="159" y="150" text-anchor="middle">12월 8일</text>
  <rect class="tz-same" x="238" y="130" width="262" height="30" rx="4"/>
  <text class="tz-t" x="369" y="150" text-anchor="middle">12월 9일</text>
  <text class="tz-s" x="80" y="178">15:00</text>
  <text class="tz-s" x="238" y="178" text-anchor="middle">00:00</text>
  <text class="tz-s" x="500" y="178" text-anchor="end">15:00</text>
  <rect class="tz-diff" x="80" y="200" width="14" height="14"/>
  <text class="tz-t" x="102" y="212">날짜가 다른 9시간 (KST 00:00~08:59)</text>
  <text class="tz-s" x="80" y="240">이 9시간에는 KST "오늘"과 UTC "오늘"이 다르다</text>
</svg>

그림의 위 막대는 서울 시계, 아래 막대는 UTC 시계다. 둘은 같은 순간을 가리킨다. 서울이 0시부터 8시 59분일 때, UTC는 아직 **전날** 15시부터 23시 59분이다. 이 빨간 9시간 동안은 "오늘"이 몇 월 며칠인지부터 두 시계가 다르다.

직접 확인해 보자. `date` 명령 앞에 `TZ=`를 붙이면 그 시간대로 지금 시각을 보여 준다.

```bash
TZ=Asia/Seoul date
TZ=UTC date
```

이 글을 쓰던 아침에 같은 순간 두 번 실행한 결과다(실측).

```text
Wed Dec  9 07:49:07 KST 2026
Tue Dec  8 22:49:07 UTC 2026
```

**읽는 법:** 두 줄의 시·분·초(`07:49:07`, `22:49:07`)는 9시간 차이다. 중요한 것은 날짜다. 한 줄은 `Dec  9`, 다른 줄은 `Dec  8`이다. 같은 순간인데 날짜가 다르다.

---

## 2. 버그가 숨어 있는 코드

"오늘 들어온 주문 수"를 세는 함수다. 주문 시각은 UTC로 저장되어 있다.

```python
from datetime import date


def today_count(orders):
    # orders: UTC 시각 목록
    today = date.today()
    return sum(
        1 for t in orders
        if t.date() == today
    )
```

얼핏 문제없어 보인다. 하지만 두 날짜의 기준 시계가 다르다.

- `date.today()`는 **이 프로그램을 돌리는 컴퓨터의 시간대**로 오늘 날짜를 준다.
- `t.date()`는 주문 시각 `t`가 가진 시간대, 즉 **UTC**로 날짜를 준다.

KST 컴퓨터에서 오전 9시 전이면 앞의 것은 9일, 뒤의 것은 8일이 된다. 방금 들어온 주문도 "오늘 주문"에서 빠진다.

테스트는 이렇다. 방금 들어온 주문 하나를 넣으면 1이 나와야 한다.

```python
from datetime import datetime, UTC
from orders import today_count


def test_new_order():
    now = datetime.now(UTC)
    assert today_count([now]) == 1
```

같은 순간, 시간대만 바꿔 두 번 돌렸다(실측, KST 07:49 무렵).

```bash
TZ=Asia/Seoul date
TZ=Asia/Seoul pytest -q
TZ=UTC date
TZ=UTC pytest -q
```

출력은 필요한 줄만 남겼다.

```text
Wed Dec  9 07:49:09 KST 2026
E       assert 0 == 1
1 failed in 0.01s
Tue Dec  8 22:49:10 UTC 2026
1 passed in 0.00s
```

**읽는 법:** 첫 번째(KST)는 `1 failed`, 두 번째(UTC)는 `1 passed`다. 실패 메시지의 `assert 0 == 1`은 "1개를 기대했는데 0개가 나왔다"는 뜻이다. 방금 만든 주문 시각은 UTC로 `Dec  8` 22시 49분이다(아래 `date` 줄). 서울은 이미 9일인데, 주문은 UTC 기준 8일로 읽혔다.

### 하루 1,440분을 모두 돌려 보기

한 번 실패한 것으로는 "언제 실패하는지"를 모른다. 그래서 KST 12월 8일 0시부터 1분씩 시각을 옮겨 가며 같은 테스트를 1,440번 돌렸다. 시각 옮기기는 3장의 time-machine으로 했다. 이때 시간대는 건드리지 않고, 컴퓨터의 시간대(`TZ`)만 세 가지로 바꿨다(실측).

```text
TZ=UTC tzname=('UTC', 'UTC')
fail 0/1440 = 0.0%
TZ=Asia/Seoul tzname=('KST', 'KST')
fail 540/1440 = 37.5%
  KST 00:00~08:59
TZ=America/Los_Angeles tzname=('PST', 'PDT')
fail 480/1440 = 33.3%
  KST 09:00~16:59
```

**읽는 법:** `fail 540/1440`은 1,440분 중 540분 동안 실패했다는 뜻이다. 그 아래 줄이 실패한 시간 구간이다. KST 컴퓨터에서는 1장 그림의 빨간 9시간(00:00~08:59)과 정확히 같다. 로스앤젤레스(LA) 컴퓨터에서는 실패 시간이 KST 9시~17시로 옮겨 갔다. 시간대가 다르면 실패하는 시간도 달라진다.

1,440분을 도는 데 걸린 시간은 0.004~0.005초였다(시각을 옮기고 테스트를 부르는 반복문만 잼, 12회). 같은 실험을 두 번 돌려 출력이 한 글자도 다르지 않음도 확인했다.

---

## 3. 테스트에서 "지금"과 시간대를 함께 고정한다

두 번째 개념이다. 시간에 따라 결과가 바뀌는 코드는, 테스트에서 **"지금"을 정해 두고** 돌려야 한다. 파이썬에서는 [time-machine](https://time-machine.readthedocs.io/) 라이브러리가 이 일을 한다. `date.today()`, `datetime.now()`, `time.time()` 같은 표준 함수가 정해 둔 시각을 돌려주게 만든다.

중요한 점이 하나 있다. 시각만 고정하면 시간대는 여전히 컴퓨터마다 다르다. time-machine은 목적지 시각에 `ZoneInfo` 시간대(또는 `UTC`)를 붙이면 **시간대도 그 지역으로 바꿔 준다.** 직접 확인한 코드다.

```python
import time
from datetime import datetime, date
from datetime import UTC
from zoneinfo import ZoneInfo
import time_machine as tm

KST = ZoneInfo("Asia/Seoul")
n = datetime(2026, 12, 9, 7, 45,
             tzinfo=KST)
print("before", time.tzname)
for name, dest in [
        ("ZoneInfo", n),
        ("UTC", n.astimezone(UTC)),
        ("float", n.timestamp())]:
    with tm.travel(dest, tick=False):
        print(name, time.tzname,
              date.today())
print("after", time.tzname)
```

LA 시간대 컴퓨터(`TZ=America/Los_Angeles`)에서 돌린 결과다(실측).

```text
before ('PST', 'PDT')
ZoneInfo ('KST', 'KST') 2026-12-09
UTC ('UTC', 'UTC') 2026-12-08
float ('PST', 'PDT') 2026-12-08
after ('PST', 'PDT')
```

**읽는 법:** 세 줄 모두 **같은 순간**(KST 12월 9일 7시 45분)으로 이동했다. 그런데 `date.today()`가 다르다.

- `ZoneInfo`로 이동하면 시간대가 KST로 바뀌고 오늘은 `2026-12-09`다.
- `UTC`로 이동하면 시간대가 UTC로 바뀌고 오늘은 `2026-12-08`이다.
- 숫자(`float`)로 이동하면 시간대는 컴퓨터 그대로(PST)이고 오늘은 `2026-12-08`이다.
- 블록을 나오면(`after`) 원래 시간대로 돌아온다.

UTC 컴퓨터에서 돌려도 `ZoneInfo`와 `UTC` 줄은 똑같았다. `float` 줄의 시간대만 컴퓨터를 따라 UTC로 바뀌었다. 정리하면, **목적지에 `ZoneInfo`를 붙여야 테스트 결과가 컴퓨터 시간대와 무관해진다.** `tick=False`는 이동한 뒤 시계를 멈춰 두라는 옵션이다. 기본값은 시계가 계속 흐른다.

---

## 4. 고치기: 서비스의 "오늘" 기준을 코드에 적는다

고치는 방법은 간단하다. "오늘"을 어느 시간대 기준으로 볼지 **코드에 직접 적는다.** 한국 서비스라면 보통 KST일 것이다. 이것은 기술이 아니라 사양의 문제다. 기획자나 선배에게 먼저 확인한다.

```python
from datetime import datetime
from zoneinfo import ZoneInfo

KST = ZoneInfo("Asia/Seoul")


def today_count(orders):
    now = datetime.now(KST)
    today = now.date()
    return sum(
        1 for t in orders
        if t.astimezone(KST).date()
        == today
    )
```

바뀐 곳은 두 군데다. 지금 시각을 `datetime.now(KST)`로 KST 기준으로 받는다. 주문 시각도 `astimezone(KST)`로 KST로 바꾼 뒤 날짜를 비교한다. 이제 두 날짜의 시계가 같다.

2장의 1,440분 실험을 고친 코드로 다시 돌렸다. 세 시간대 모두 `fail 0/1440 = 0.0%`였다(실측).

### CI가 통과해도 안심할 수 없는 이유

고치기 전 코드는 UTC 컴퓨터에서 테스트가 늘 통과했다. 그러면 UTC 서버에서는 괜찮을까? 아니다. **어제** KST 오전 10시에 들어온 주문을, 오늘 KST 8시와 9시에 세어 봤다. 서버는 UTC다(실측).

```python
import sys
from datetime import datetime, UTC
from zoneinfo import ZoneInfo
import time_machine as tm
sys.path.insert(0, "bug")
from orders import today_count

KST = ZoneInfo("Asia/Seoul")
# 어제(12/8) 오전 10시 KST 주문
o = datetime(2026, 12, 8, 10,
             tzinfo=KST)
for h in (8, 9):
    n = datetime(2026, 12, 9, h,
                 tzinfo=KST)
    ts = n.timestamp()
    with tm.travel(ts, tick=False):
        got = today_count(
            [o.astimezone(UTC)])
    print(f"KST {h:02d}:00 -> {got}")
```

```text
KST 08:00 -> 1
KST 09:00 -> 0
```

**읽는 법:** 어제 주문이므로 둘 다 0이어야 한다. 그런데 오전 8시에는 1이 나왔다. UTC 서버에서는 "오늘"이 서울 오전 9시에야 바뀐다. 한국 사용자는 아침 9시 전까지 어제 주문을 "오늘 주문"으로 보게 된다. 2장의 테스트는 이 버그를 못 잡았다. "방금 들어온 주문"만 확인했기 때문이다.

---

## 5. 자정과 오전 9시 경계를 테스트한다

세 번째 개념이다. 날짜 버그는 **날짜가 바뀌는 경계**에서 드러난다. KST 서비스라면 경계가 둘이다. 서울 자정(0시)과, UTC 자정인 서울 오전 9시다. 두 경계의 바로 앞뒤 시각을 테스트에 넣는다.

```python
from datetime import datetime as dt
from zoneinfo import ZoneInfo
import pytest
from orders import today_count

KST = ZoneInfo("Asia/Seoul")
UTC = ZoneInfo("UTC")


def kst(s):
    t = dt.fromisoformat(s)
    return t.replace(tzinfo=KST)


# (주문 시각, 지금, 기대 개수)
CASES = [
    ("12-08 23:59:59",
     "12-09 00:00:00", 0),
    ("12-09 00:00:00",
     "12-09 00:00:01", 1),
    ("12-09 08:59:59",
     "12-09 08:59:59", 1),
    ("12-09 09:00:00",
     "12-09 23:59:59", 1),
]


@pytest.mark.parametrize(
    "order, now, want", CASES)
def test_kst_day(
        time_machine,
        order, now, want):
    o = kst("2026-" + order)
    n = kst("2026-" + now)
    # ZoneInfo 시각으로 이동하면
    # 시간대도 KST로 고정된다
    time_machine.move_to(
        n, tick=False)
    got = today_count(
        [o.astimezone(UTC)])
    assert got == want
```

`time_machine`은 time-machine이 pytest에 넣어 주는 픽스처(fixture, 테스트에 자동으로 넘겨지는 준비물)다. 테스트가 끝나면 시각과 시간대가 원래대로 돌아온다. `CASES`의 네 줄은 이렇게 읽는다.

1. 어제 23:59:59 주문을 오늘 0시에 세면 0개다(자정 경계 바로 앞).
2. 오늘 0시 정각 주문은 1개다(자정 경계 바로 뒤).
3. 오늘 8:59:59 주문은 1개다(오전 9시 경계 바로 앞, 버그가 사는 곳).
4. 오늘 9시 정각 주문은 1개다(오전 9시 경계 바로 뒤).

고치기 전 코드에 2장의 테스트와 함께 돌렸다. 컴퓨터 시간대를 KST와 UTC로 바꿔 가며 같은 순간에 실행했다(실측).

```text
$ TZ=Asia/Seoul date; TZ=Asia/Seoul pytest -q
Wed Dec  9 07:49:07 KST 2026
FAILED test_boundary.py::test_kst_day[12-09 00:00:00-12-09 00:00:01-1] - asse...
FAILED test_boundary.py::test_kst_day[12-09 08:59:59-12-09 08:59:59-1] - asse...
FAILED test_new_order.py::test_new_order - assert 0 == 1
3 failed, 2 passed in 0.02s
$ TZ=UTC date; TZ=UTC pytest -q
Tue Dec  8 22:49:07 UTC 2026
FAILED test_boundary.py::test_kst_day[12-09 00:00:00-12-09 00:00:01-1] - asse...
FAILED test_boundary.py::test_kst_day[12-09 08:59:59-12-09 08:59:59-1] - asse...
2 failed, 3 passed in 0.01s
```

**읽는 법:** `FAILED`로 시작하는 줄이 실패한 테스트다. 대괄호 안이 `CASES`의 값이다. 경계 테스트 2개(2번, 3번 줄)는 **KST에서도 UTC에서도** 똑같이 실패했다. 시각과 시간대를 모두 고정했기 때문이다. 반면 `test_new_order`는 KST에서만 실패했다. 돌린 시각(07:49)과 컴퓨터에 따라 결과가 바뀌는 테스트다.

고친 코드에서는 두 시간대 모두 `5 passed`였다(실측).

```text
$ TZ=Asia/Seoul pytest -q
5 passed in 0.01s
$ TZ=UTC pytest -q
5 passed in 0.01s
```

---

## 6. 주니어가 오늘 해 볼 수 있는 것

**하나, 시간대 꼬리표 없는 "지금"을 찾는다.** 아래 명령은 `date.today()`, `utcnow`, 괄호가 빈 `datetime.now()`를 찾는다. 결과가 나온 줄이 모두 버그는 아니다. "이 날짜는 어느 시간대 기준인가?"를 물어볼 목록이다.

```bash
grep -rnE \
  'date\.today\(\)|utcnow' \
  --include='*.py' .
grep -rn 'datetime\.now()' \
  --include='*.py' .
```

이 글의 실험 폴더에서 돌린 결과다(실측). 고치기 전 코드의 6번째 줄이 잡혔다. 둘째 줄은 3장의 확인 코드다. 시각을 고정해 둔 안쪽이라 문제가 아니다.

```text
./bug/orders.py:6:    today = date.today()
./tzcheck.py:17:              date.today())
```

**둘, 테스트를 두 시간대로 돌려 본다.** 결과가 다르면 시간대에 기대는 테스트가 있다는 신호다.

```bash
TZ=UTC pytest -q
TZ=Asia/Seoul pytest -q
```

**셋, 선배에게 물어본다.**

- 우리 서비스의 "오늘"과 "이번 달"은 어느 시간대 기준인가요?
- DB에 저장하는 시각은 UTC인가요, KST인가요?
- CI 서버와 운영 서버의 시간대는 무엇인가요?

시간 때문에 가끔 실패하는 테스트의 다른 원인(기다림, 순서)은 [Playwright Flaky 테스트]({% post_url 2026-11-28-playwright-flaky-tests-auto-waiting-and-route %}) 글에 정리했다.

---

## 체크리스트

- [ ] 가끔 실패하는 테스트가 있으면 실패한 **시각**과 돌린 컴퓨터의 **시간대**를 먼저 적는다
- [ ] 서비스의 "오늘" 기준 시간대를 사양으로 확인했다
- [ ] 코드의 "지금"에는 시간대가 붙어 있다(`datetime.now(KST)` 처럼)
- [ ] 저장된 UTC 시각은 서비스 시간대로 바꾼 뒤 날짜를 비교한다
- [ ] 테스트는 "지금"과 시간대를 함께 고정한다(`ZoneInfo`를 붙인 시각으로 이동)
- [ ] 자정과 오전 9시(UTC 자정) 앞뒤 1초를 경계값으로 넣었다
- [ ] 테스트를 `TZ=UTC`와 `TZ=Asia/Seoul` 두 번 돌려 결과가 같은지 본다

## 마치며

같은 순간도 시계에 따라 날짜가 다르다. 한국에서는 매일 아침 9시 전 9시간이 그렇다. 이 실측에서 버그 있는 코드의 테스트는 KST 컴퓨터에서 하루의 37.5% 동안 실패했고, UTC 컴퓨터에서는 한 번도 실패하지 않았다. 하지만 UTC 서버에서도 화면의 "오늘"은 아침 9시까지 틀렸다.

그래서 "CI가 초록이다"는 "버그가 없다"가 아니다. "지금"과 시간대를 고정하고, 날짜가 바뀌는 경계 앞뒤를 테스트에 넣자. 그러면 어느 서버에서 언제 돌려도 같은 결과가 나오고, 버그는 매번 잡힌다.

---

## 더 깊이 알고 싶다면

- **`date.today()`의 정의.** 파이썬 문서는 "Return the current local date."라고 설명하고, `date.fromtimestamp(time.time())`과 같다고 적는다. "local"이 곧 컴퓨터의 시간대다.
- **`datetime.utcnow()`는 피한다.** 파이썬 3.12부터 사용 중단(deprecated)으로 표시됐다. 문서는 "Use `datetime.now()` with `UTC` instead."라고 안내한다. 이 함수는 UTC 시각을 꼬리표 없는(naive) 값으로 준다. 문서는 naive 값이 많은 메서드에서 지역 시각으로 다뤄진다고 경고한다. Python 3.13.18에서 경고를 오류로 바꿔 실행하면 `DeprecationWarning: datetime.datetime.utcnow() is deprecated and scheduled for removal in a future version.`이 난다(실측).
- **time-machine의 시간대 바꾸기.** 문서에 따르면 시간대를 바꾸는 일은 `time.tzset()`으로 한다. 그래서 "This will be done by calling time.tzset(), so it is only available on Unix." 즉 윈도우에서는 시간대 고정이 되지 않는다. 문서는 Django의 시간대 설정처럼 다른 곳의 "현재 시간대"에는 영향이 없다고도 적는다.
- **서머타임(일광 절약 시간).** LA는 겨울에 PST(UTC−8), 여름에 PDT(UTC−7)를 쓴다. 2장 실험은 12월이라 PST 기준 480분이 나왔다. 여름 날짜로는 측정하지 않았다. 서머타임이 있는 지역의 사용자가 있다면 전환일도 경계값이다.
- **시간대 데이터.** `zoneinfo`는 IANA 시간대 데이터베이스를 쓴다. 문서에 따르면 시스템의 시간대 데이터를 먼저 쓰고, 없으면 PyPI의 `tzdata` 패키지를 쓴다. 윈도우처럼 시스템 데이터가 없는 곳을 위해 `tzdata`를 의존성에 넣으라고 권한다.
- **CI 예약 실행도 UTC다.** GitHub Actions 문서는 "By default, scheduled workflows run in UTC."라고 적는다. 야간 빌드 시각을 cron으로 정할 때도 9시간 차이를 계산해야 한다. 문서에 따르면 IANA 시간대 문자열로 `timezone`을 따로 지정할 수도 있다.

## 참고 자료

- [Python 문서, `datetime`](https://docs.python.org/3/library/datetime.html) — `date.today()`의 정의, `datetime.utcnow()` 사용 중단(3.12)과 naive 값 경고
- [Python 문서, `zoneinfo`](https://docs.python.org/3/library/zoneinfo.html) — IANA 시간대 데이터베이스, 시스템 데이터와 `tzdata` 패키지
- [time-machine 문서, Usage](https://time-machine.readthedocs.io/en/stable/usage.html) — `travel`·`move_to`, `tick`, `ZoneInfo` 목적지의 시간대 바꾸기(`time.tzset()`, 유닉스 전용)
- [time-machine (GitHub)](https://github.com/adamchainz/time-machine) — 설치한 3.6.0의 저장소
- [GitHub Docs, *Events that trigger workflows*: `schedule`](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows) — 예약 실행은 기본 UTC, `timezone` 지정

## 부록: 실측 파일

| 파일 | 역할 |
|---|---|
| `bug/orders.py` | 고치기 전 코드(2장) |
| `fix/orders.py` | 고친 코드(4장) |
| `test_new_order.py` | 방금 들어온 주문 테스트(2장) |
| `test_boundary.py` | 경계 테스트(5장) |
| `sweep.py` | 하루 1,440분 실험(2장) |
| `tzcheck.py` | 시간대 고정 확인(3장) |
| `server_utc.py` | UTC 서버의 어제 주문(4장) |
