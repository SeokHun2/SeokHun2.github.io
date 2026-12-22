---
title: "혼자 돌리면 통과하는데 같이 돌리면 실패하는 테스트"
excerpt: "파일 순서대로는 모두 통과하는 테스트 6개를 가능한 순서 720가지로 전부 돌렸더니 540가지(75%)에서 실패했습니다. 코드를 그대로 두고 CI 병렬 작업자 3명으로 돌리면 20번 중 20번 실패했습니다. 앞 테스트가 남긴 상태가 뒤 테스트를 망치는 과정, 재실행이 이 버그를 가리는 이유, 범인을 이분 탐색으로 찾고 픽스처로 고치는 법을 실측으로 정리합니다."
categories: [QA]
tags: [테스트순서, 테스트격리, pytest-randomly, pytest-xdist, fixture, monkeypatch, 병렬테스트, 이분탐색]
permalink: /qa/test-order-dependency-shared-state/
toc: true
toc_sticky: true
date: 2026-12-23 07:45:00 +0900
---

## 들어가며

CI에서 테스트 하나가 빨갛게 실패했는데, 그 테스트만 골라 다시 돌리면 통과한다. 코드는 아무도 안 고쳤으니 "가끔 그러는 테스트"라며 재실행 버튼을 누르고 넘어가기 쉽다. (설명을 위한 예시 상황이고, 아래 숫자는 직접 돌린 결과다.)

이런 실패의 흔적을 따라가 보면 테스트끼리 서로 영향을 주고 있을 때가 있다. 앞에서 돈 테스트가 설정값이나 데이터를 바꿔 놓고 가면, 뒤에 도는 테스트는 그 어질러진 상태에서 시작한다. 여기서는 작은 쇼핑몰 코드와 테스트 6개로 이 상황을 만들고, 도는 순서와 코드를 바꿔 가며 언제 실패하는지 쟀다.

| 돌린 방법 | 고치기 전 | 고친 뒤 |
|---|---:|---:|
| 파일 순서 | 0/20 | 0/20 |
| 무작위 | 72/100 | 0/100 |
| 병렬 2명 | 15/50 | 0/20 |
| 병렬 3명 | 20/20 | 0/20 |

칸의 숫자는 "실패한 실행 / 전체 실행"이다. 파일에 적힌 순서로 한 줄로 돌리면 문제가 전혀 보이지 않는다.

## 먼저 알아둘 용어

- 공유 상태: 여러 테스트가 같이 쓰는 값이다. 전역 변수, 데이터베이스, 파일, 환경 변수가 여기에 든다. 여럿이 쓰는 공용 주방과 같아서, 앞사람이 치우지 않으면 뒷사람이 곤란해진다.
- 순서 의존 테스트: 코드가 같아도 어떤 순서로 도느냐에 따라 결과가 바뀌는 테스트다.
- 오염자(polluter)와 피해자(victim): 상태를 바꾸고 치우지 않는 테스트가 오염자, 그 때문에 실패하는 테스트가 피해자다. 빨갛게 표시되는 쪽은 피해자다.
- 픽스처(fixture): 테스트 앞뒤로 준비와 정리를 맡는 pytest 함수다. 테스트가 이름을 인자로 적으면 pytest가 알아서 불러 준다.
- 작업자(worker): 병렬로 돌릴 때 테스트를 나눠 받는 프로세스다. 작업자끼리는 메모리를 공유하지 않아서, 한 작업자가 바꾼 전역 변수는 다른 작업자에게 보이지 않는다.

## 실측 환경

| 항목 | 값 |
|---|---|
| 런타임 | Python 3.13.18 |
| 테스트 | pytest 9.1.1 |
| 섞기 | pytest-randomly 5.1.0 |
| 병렬 | pytest-xdist 3.9.0 |
| 재실행 | pytest-rerunfailures 16.7 |
| 컴퓨터 | Linux 컨테이너, CPU 4개 |
| 실행일 | 2026-12-23 |

문서와 논문을 인용한 부분을 빼면 숫자와 출력은 모두 이 환경에서 직접 돌린 결과다. 반복 횟수를 세는 스크립트는 측정용이라 본문에서 뺐다.

## 1. 앞 테스트가 남긴 상태가 뒤 테스트를 망친다

테스트할 코드는 배송비를 계산하고 회원 등급을 돌려준다. 무료 배송 기준과 회원 목록이 전역 변수로 있다.

```python
CONFIG = {"free_from": 50000}
USERS = {}


def fee(total):
    if total >= CONFIG["free_from"]:
        return 0
    return 3000


def sign_up(name, level):
    USERS[name] = level


def grade(name):
    return USERS.get(name)
```

테스트 6개는 이렇게 적었다.

```python
import shop


def test_fee():
    assert shop.fee(20000) == 3000


def test_free():
    assert shop.fee(60000) == 0


def test_event():
    shop.CONFIG["free_from"] = 0
    assert shop.fee(1000) == 0


def test_sign_up():
    shop.sign_up("kim", "A")
    assert "kim" in shop.USERS


def test_grade():
    assert shop.grade("kim") == "A"


def test_unknown():
    assert shop.grade("x") is None
```

문제가 두 군데 숨어 있다. `test_event`는 무료 배송 기준을 0원으로 바꾸고 되돌리지 않는다. 그 뒤에 `test_fee`가 돌면 2만 원 주문도 배송비가 0원이 되어 실패한다. 반대로 `test_grade`는 `test_sign_up`이 먼저 kim을 가입시켜 두었을 것이라고 믿는다. 그래서 혼자 돌거나 먼저 돌면 실패한다.

그런데 파일 순서로 돌리면 `test_fee`가 `test_event`보다 앞이고, `test_sign_up`이 `test_grade`보다 앞이다. 우연히 두 문제를 모두 피해 가는 순서라 6개가 전부 통과한다.

순서를 섞어 보자. `pytest-randomly`를 설치하면 실행할 때마다 테스트 순서가 무작위로 바뀌고, 시드(섞는 방법을 정하는 번호)를 주면 같은 순서를 다시 만들 수 있다. 시드 2로 돌린 결과다.

```text
test_shop.py::test_event PASSED
test_shop.py::test_unknown PASSED
test_shop.py::test_fee FAILED
test_shop.py::test_sign_up PASSED
test_shop.py::test_grade PASSED
test_shop.py::test_free PASSED
FAILED test_shop.py::test_fee - assert 0 == 3000
```

맨 위에 `test_event`가 있고 두 칸 아래에서 `test_fee`가 실패했다. 마지막 줄의 `0 == 3000`은 받아야 할 배송비 3,000원 대신 0원이 나왔다는 뜻이다. 빨간 줄에는 `test_fee`만 나오고, 원인인 `test_event`는 초록으로 통과해 있다.

<svg viewBox="0 0 520 270" width="100%" role="img" aria-label="같은 테스트 6개를 두 순서로 돌린 그림. 파일 순서에서는 test_fee가 맨 앞이라 무료 배송 기준이 5만 원일 때 돌고 통과하며, 세 번째 test_event가 기준을 0원으로 바꾼다. 시드 2 순서에서는 test_event가 맨 앞이라 처음부터 기준이 0원이 되고, 세 번째로 도는 test_fee가 실패한다.">
  <style>
    .od-h { font: 600 14px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #1e293b; }
    .od-t { font: 13px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #1e293b; }
    .od-s { font: 12px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #475569; }
    .od-r { font: 600 13px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #b91c1c; }
    .od-box { fill: #ffffff; stroke: #94a3b8; stroke-width: 1.2; }
    .od-pol { fill: #fef3c7; stroke: #d97706; stroke-width: 1.5; }
    .od-bad { fill: #fee2e2; stroke: #dc2626; stroke-width: 1.5; }
    .od-ok { fill: #dbeafe; stroke: #3b82f6; stroke-width: 1; }
    .od-zero { fill: #e2e8f0; stroke: #64748b; stroke-width: 1; }
  </style>
  <rect x="0" y="0" width="520" height="270" rx="8" fill="#f8fafc"/>
  <text class="od-h" x="14" y="26">파일 순서: 모두 통과</text>
  <rect class="od-box" x="14" y="38" width="76" height="36" rx="5"/>
  <text class="od-t" x="52" y="61" text-anchor="middle">fee</text>
  <rect class="od-box" x="97" y="38" width="76" height="36" rx="5"/>
  <text class="od-t" x="135" y="61" text-anchor="middle">free</text>
  <rect class="od-pol" x="180" y="38" width="76" height="36" rx="5"/>
  <text class="od-t" x="218" y="61" text-anchor="middle">event</text>
  <rect class="od-box" x="263" y="38" width="76" height="36" rx="5"/>
  <text class="od-t" x="301" y="61" text-anchor="middle">sign_up</text>
  <rect class="od-box" x="346" y="38" width="76" height="36" rx="5"/>
  <text class="od-t" x="384" y="61" text-anchor="middle">grade</text>
  <rect class="od-box" x="429" y="38" width="76" height="36" rx="5"/>
  <text class="od-t" x="467" y="61" text-anchor="middle">unknown</text>
  <rect class="od-ok" x="14" y="82" width="159" height="24" rx="4"/>
  <text class="od-s" x="93" y="98" text-anchor="middle">기준 50,000원</text>
  <rect class="od-zero" x="180" y="82" width="325" height="24" rx="4"/>
  <text class="od-s" x="342" y="98" text-anchor="middle">기준 0원 (event가 바꾸고 그대로 둠)</text>
  <text class="od-h" x="14" y="146">시드 2 순서: fee 실패</text>
  <rect class="od-pol" x="14" y="158" width="76" height="36" rx="5"/>
  <text class="od-t" x="52" y="181" text-anchor="middle">event</text>
  <rect class="od-box" x="97" y="158" width="76" height="36" rx="5"/>
  <text class="od-t" x="135" y="181" text-anchor="middle">unknown</text>
  <rect class="od-bad" x="180" y="158" width="76" height="36" rx="5"/>
  <text class="od-r" x="218" y="181" text-anchor="middle">fee</text>
  <rect class="od-box" x="263" y="158" width="76" height="36" rx="5"/>
  <text class="od-t" x="301" y="181" text-anchor="middle">sign_up</text>
  <rect class="od-box" x="346" y="158" width="76" height="36" rx="5"/>
  <text class="od-t" x="384" y="181" text-anchor="middle">grade</text>
  <rect class="od-box" x="429" y="158" width="76" height="36" rx="5"/>
  <text class="od-t" x="467" y="181" text-anchor="middle">free</text>
  <rect class="od-zero" x="14" y="202" width="491" height="24" rx="4"/>
  <text class="od-s" x="260" y="218" text-anchor="middle">기준 0원</text>
  <text class="od-s" x="14" y="252">fee는 기준이 50,000원일 때만 통과한다. 노란 상자가 오염자다.</text>
</svg>

6개를 늘어놓는 순서는 모두 720가지라서 하나도 빼지 않고 pytest로 돌려 봤다. 540가지(75%)에서 하나 이상 실패했고, 모두 통과한 순서는 180가지뿐이었다. 720번의 기록을 전부 대조하니 `test_fee`는 `test_event`가 앞에 있을 때만, `test_grade`는 `test_sign_up`이 뒤에 있을 때만 실패했다. 예외는 한 번도 없었다. 결과를 가른 것은 운이 아니라 두 쌍의 앞뒤 관계였던 것이다.

## 2. 병렬 실행은 순서를 바꾸는 또 하나의 방법이다

이번에는 섞지 않고 파일 순서 그대로 두고, `pytest-xdist`로 작업자 수만 바꿨다. 두 명이 나눠 받자 같은 코드가 50번 중 15번 실패했다. 실패한 실행 하나를 보면 이렇다. 줄 앞의 `gw0`, `gw1`이 작업자 이름이다.

```text
[gw1] [ 16%] PASSED test_shop.py::test_event
[gw0] [ 33%] PASSED test_shop.py::test_fee
[gw0] [ 50%] PASSED test_shop.py::test_free
[gw1] [ 66%] PASSED test_shop.py::test_sign_up
[gw0] [ 83%] FAILED test_shop.py::test_grade
[gw1] [100%] PASSED test_shop.py::test_unknown
```

`test_sign_up`은 `gw1`이, `test_grade`는 `gw0`이 맡았다. 출력에는 가입이 먼저 나오지만, 그것은 `gw1`의 메모리에서 일어난 일이라 `gw0`의 회원 목록은 여전히 비어 있다. 50번의 배치를 전부 확인하니 두 테스트가 같은 작업자에게 간 35번은 통과했고, 서로 다른 작업자에게 간 15번은 실패했다.

작업자를 3명이나 4명으로 늘리면 두 테스트가 늘 다른 작업자에게 갔고, 각각 20번 중 20번 실패했다. CI 서버의 CPU 수가 바뀌거나 병렬 옵션을 켠 날부터 테스트가 깨졌다면 이런 경우를 의심해 볼 만하다. `pytest-xdist` 문서는 기본 분배 방식을 "Sends pending tests to any worker that is available, without any guaranteed order."라고 설명한다.

같은 파일의 테스트를 한 작업자에게 몰아 주는 `--dist loadfile` 옵션을 쓰면 3명으로도 20번 모두 통과했다. 다만 이것은 원래의 순서를 되살려 문제를 다시 숨긴 것이다. 이 옵션을 켠 채로 순서를 섞자 20번 중 18번 실패했다. 급할 때의 임시 조치로만 쓴다.

## 3. 다시 돌려서 통과해도 고쳐진 것은 아니다

실패한 테스트만 다시 돌리는 `--lf`(last failed) 옵션은 디버깅할 때 편하다. 그런데 방금 `test_fee`가 실패한 직후 `pytest --lf`를 돌리면 이렇게 나온다.

```text
1 passed in 0.01s
```

`--lf`는 실패한 `test_fee`만 새 프로세스에서 돌린다. 오염자인 `test_event`가 빠졌으니 통과하는 것이 당연하다. 이 결과를 보고 "일시적인 실패였다"고 닫으면 다음에 또 만난다.

반대로 `test_grade`는 혼자 돌릴 때마다 실패한다. 이쪽은 전체를 파일 순서로 돌려야 통과한다. 실패한 테스트를 혼자 돌려 본 결과가 어느 쪽이냐에 따라 의심할 곳이 갈린다.

| 혼자 돌리면 | 의심할 곳 |
|---|---|
| 통과 | 앞에서 상태를 바꾼 테스트 |
| 실패 | 자기 준비가 빠진 그 테스트 |

실패한 테스트를 자동으로 다시 돌리는 플러그인도 써 봤다. `pytest-rerunfailures`의 `--reruns 2`를 붙여 같은 시드로 돌리면 재시도 2번이 모두 실패했다.

```text
..RRF...                                                                 [100%]
```

`R`이 재시도, `F`가 최종 실패다. 재시도는 같은 프로세스 안에서 바로 이어지므로 바뀐 설정값이 그대로 남아 있다. 자동 재시도에서는 계속 빨갛고 손으로 다시 돌리면 초록이라면, 공유 상태를 의심할 단서가 하나 더 생긴 셈이다.

## 4. 오염자를 찾아 치운다

테스트가 6개면 눈으로 찾을 수 있지만 수백 개면 어렵다. 이때는 피해자 앞에 돌았던 테스트를 반으로 나눠 가며 찾는다. 앞쪽 절반과 피해자만 돌려서 실패하면 범인은 앞쪽에, 통과하면 뒤쪽에 있다.

```python
def fails(front):
    cmd = [*PYTEST, *front, VICTIM]
    r = subprocess.run(
        cmd, capture_output=True)
    return r.returncode == 1


def find(left):
    runs = 0
    while len(left) > 1:
        half = len(left) // 2
        front = left[:half]
        runs += 1
        if fails(front):
            left = front
        else:
            left = left[half:]
        print(runs, "남은 후보",
              len(left))
    return left[0]
```

`PYTEST`는 순서를 섞지 않는 pytest 명령, `VICTIM`은 피해자의 이름, `left`는 피해자보다 앞에 돈 테스트 목록이다. 이 목록은 실패한 실행을 `-v`로 돌린 로그에서 그대로 가져오면 된다. 앞 테스트 64개 중 42번째에 오염자를 숨기고 돌린 결과다.

```text
1 남은 후보 32
2 남은 후보 16
3 남은 후보 8
4 남은 후보 4
5 남은 후보 2
6 남은 후보 1
범인: test_many.py::test_41
```

64개를 하나씩 지목하는 대신 6번 만에 찾았다(번호는 0부터라 42번째가 `test_41`이다). 오염자를 64곳에 하나씩 옮겨 가며 돌려도 64번 모두 맞혔다. 단, 오염자가 하나이고 피해자가 혼자서는 통과한다는 조건에서만 맞는 방법이다.

찾았으면 오염자가 스스로 치우게 고친다. pytest의 `monkeypatch` 픽스처로 값을 바꾸면 테스트가 끝날 때 원래 값으로 돌아간다.

```python
def test_event(monkeypatch):
    monkeypatch.setitem(
        shop.CONFIG, "free_from", 0)
    assert shop.fee(1000) == 0
```

`test_grade`는 필요한 회원을 직접 준비하게 한다. 회원 목록을 테스트마다 빈 것으로 바꿔 주는 픽스처를 만들고, 가입도 테스트 안에서 한다.

```python
@pytest.fixture
def users(monkeypatch):
    fresh = {}
    monkeypatch.setattr(
        shop, "USERS", fresh)
    return fresh
```

```python
def test_grade(users):
    shop.sign_up("kim", "A")
    assert shop.grade("kim") == "A"
```

`test_sign_up`과 `test_unknown`도 같은 픽스처를 쓰게 했다. 고칠 때마다 720가지 순서를 전부 다시 돌렸다.

| 고친 곳 | 실패한 순서 | 비율 |
|---|---:|---:|
| 없음 | 540 | 75% |
| event만 | 360 | 50% |
| 둘 다 | 0 | 0% |

오염자만 고치면 `test_fee`의 실패는 사라지지만 `test_grade`의 실패 360가지는 그대로 남는다. 두 문제는 원인이 달라서 따로 고쳐야 했다. 둘 다 고친 뒤에는 무작위 100번과 병렬 실행에서도 실패가 없었다.

## 오늘 해 볼 것

- `pip install pytest-randomly`를 하고 평소처럼 `pytest`를 몇 번 돌려 본다. 설치만 해도 순서가 섞이고, 출력 위쪽에 `Using --randomly-seed=` 줄이 나온다.
- 실패하면 그 번호를 적어 둔다. `pytest --randomly-seed=번호`로 같은 순서를 다시 만들 수 있고, 버그 리포트에도 이 명령을 적으면 다른 사람이 재현할 수 있다.
- 실패한 테스트를 혼자 돌려 보고, 3장의 표로 어느 쪽을 볼지 정한다.
- 테스트 코드에서 전역 변수, `os.environ`, 클래스 변수에 값을 바로 넣는 줄을 찾아 `monkeypatch`로 바꿀 수 있는지 본다.
- 이미 실패가 많이 나오는 프로젝트라면 `pytest -p no:randomly`로 잠시 끌 수 있다. 끈 채로 두지 말고 고칠 목록을 만들어 팀과 순서를 정한다.

## 마치며

파일 순서로만 돌릴 때 이 테스트 6개는 20번 모두 통과했지만, 가능한 순서 720가지 중 540가지에서는 실패하는 상태였다. 병렬 실행이나 무작위 순서는 버그를 만든 것이 아니라 원래 있던 의존을 드러냈다. 각 테스트가 자기 준비와 정리를 직접 하게 고치자 어느 순서로 돌려도, 작업자를 4명까지 늘려도 통과했다.

75%라는 비율은 테스트 6개에 문제를 두 쌍 심은 이번 실험의 값이라 다른 프로젝트에 옮겨 쓸 수 없다. 메모리의 전역 변수만 다뤘고, 여러 작업자가 함께 쓰는 데이터베이스나 파일은 재 보지 않았다. 그런 자원은 작업자를 나눠도 공유되므로 `monkeypatch`만으로는 풀리지 않는다.

## 더 깊이 알고 싶다면

- 실제로 얼마나 있을까: Gruber 등은 PyPI의 오픈소스 프로젝트 22,352개를 조사해 결과가 흔들리는 테스트 7,571개를 찾았고, 그중 59%의 원인이 순서 의존이었다고 보고했다("Order dependency is a much more dominant problem in Python, causing 59 % of the 7 571 flaky tests in our dataset."). JavaScript의 Jest 프로젝트를 조사한 2025년 논문은 "55 order-dependent tests across 10 projects"를 찾았고, 원인으로 공유 파일과 공유된 모의 객체(mock) 상태를 들었다.
- 이름 붙이기: 혼자 돌리면 통과하는 쪽을 victim, 혼자 돌리면 실패하는 쪽을 brittle이라고 부른다. 본문의 `test_fee`가 victim, `test_grade`가 brittle이다. 앞의 Python 연구에서는 victim이 3,168개, brittle이 738개였다. 이 구분과 함께, 상태를 되돌려 주는 다른 테스트의 코드로 수정안을 만드는 방법은 iFixFlakies 논문에 있다.
- 몇 번 섞어야 드러날까: 문제가 한 쌍뿐이면 한 번 섞을 때 드러날 확률은 1/2이고, 매번 새로 섞는다면 5번 연속 놓칠 확률은 약 3.1%(0.5⁵)다. 커밋마다 다른 시드로 돌리면 드러날 기회가 계속 생기지만, 고정한 시드 하나로만 돌리면 그 순서가 피해 가는 문제는 계속 숨는다.
- 병렬 2명의 실패율: 본문의 50번과 별도로 20번을 더 쟀을 때는 6번 실패했다. 어느 작업자가 먼저 비느냐는 그때그때의 실행 속도에 달려 있어서, 30%라는 값 자체보다 "코드가 같아도 결과가 바뀐다"는 점만 읽는 편이 안전하다.
- 이분 탐색이 틀리는 경우: 두 테스트가 함께 있어야 오염되거나, 중간에 상태를 되돌려 주는 테스트가 끼어 있으면 절반으로 나누는 순간 결과가 바뀔 수 있다. 찾은 범인과 피해자 둘만 돌려 실패하는지 마지막에 확인한다.
- 결과가 흔들리는 다른 원인은 [시간대 때문에 새벽에만 실패하는 테스트]({% post_url 2026-12-09-timezone-today-flaky-test %})와 [Playwright Flaky 테스트 줄이기]({% post_url 2026-11-28-playwright-flaky-tests-auto-waiting-and-route %})에 정리했다.

## 참고 자료

- [pytest 문서, *Flaky tests*](https://docs.pytest.org/en/9.0.x/explanation/flaky.html): 병렬 실행에서 드러나는 순서 의존, 순서를 섞는 플러그인
- [pytest-randomly (PyPI)](https://pypi.org/project/pytest-randomly): 섞는 단위, `--randomly-seed`, 끄는 방법
- [pytest-xdist 문서, *Running tests across multiple CPUs*](https://pytest-xdist.readthedocs.io/en/stable/distribution.html): `--dist load`와 `loadfile`
- [Gruber 외, *An Empirical Study of Flaky Tests in Python*](https://arxiv.org/pdf/2101.09077.pdf): 순서 의존 59%, victim과 brittle의 수
- [Shi 외, *iFixFlakies*, ESEC/FSE 2019](https://par.nsf.gov/servlets/purl/10111143): polluter, victim, brittle의 정의
- [Hashemi 외, *Detecting and Evaluating Order-Dependent Flaky Tests in JavaScript*](https://arxiv.org/html/2501.12680v1): Jest 프로젝트의 순서 의존 테스트
