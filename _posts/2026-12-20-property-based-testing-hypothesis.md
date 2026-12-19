---
title: "예시 테스트 4개가 놓친 버그를 속성 기반 테스트로 찾기"
excerpt: "문자열을 바이트 한도에 맞춰 나누는 함수에 버그 3개를 넣었더니, 손으로 고른 예시 테스트 4개는 1개만 잡았습니다. Hypothesis로 속성 3개를 적자 3개를 모두 잡았고, 실패한 입력은 '000\\x80'(4바이트 한도)처럼 가장 짧은 모양으로 줄여서 보여 줬습니다. 속성을 고르는 법, 입력이 자동으로 줄어드는 원리, 시드 20개로 잰 검출 횟수와 CI에서 챙길 설정을 주니어 눈높이로 정리합니다."
categories: [QA]
tags: [속성기반테스트, property-based-testing, Hypothesis, pytest, UTF-8, 경계값분석, 테스트설계]
permalink: /qa/property-based-testing-hypothesis/
toc: true
toc_sticky: true
date: 2026-12-20 07:45:00 +0900
---

## 들어가며

메시지를 외부 API로 보내는 기능이 있다고 하자. 받는 쪽이 한 번에 일정 바이트까지만 받기 때문에, 긴 메시지는 잘라서 여러 번 보낸다. 테스트 4개가 모두 초록이었는데 운영에서는 가끔 "길이 초과"로 거절된다. 실패한 메시지를 열어 보면 영어도 한글도 아닌 글자가 하나씩 끼어 있다. (이 상황은 설명을 위한 예시이고, 아래 숫자는 모두 직접 돌린 결과다.)

손으로 고른 예시는 내가 떠올린 입력만 검사한다. 여기서는 입력을 도구가 만들게 하고 사람은 "결과가 늘 지켜야 할 성질"만 적는 속성 기반 테스트(property-based testing)를 Python의 Hypothesis로 해 본다. 자르는 함수에 버그 3개를 일부러 넣고, 예시 테스트 4개와 속성 3개가 각각 몇 개를 잡는지 쟀다.

| 버그 | 예시 4개 | 속성 3개 |
|---|:-:|:-:|
| B1 | 통과 | 잡음 |
| B2 | 잡음 | 잡음 |
| B3 | 통과 | 잡음 |

## 먼저 알아둘 용어

- 바이트와 UTF-8: 컴퓨터는 글자를 바이트로 저장한다. UTF-8에서는 영어 한 글자가 1바이트, 한글 한 글자가 3바이트이고, 글자에 따라 2바이트나 4바이트도 된다. 글자 수와 바이트 수가 다르다는 것이 오늘 버그의 출발점이다.
- 예시 기반 테스트: "입력이 이것이면 결과는 저것"을 사람이 하나씩 적는 평소의 테스트다. 시험 문제를 출제자가 직접 고르는 것과 같다.
- 속성(property): 어떤 입력이든 결과가 지켜야 할 성질이다. 예를 들어 "잘린 조각을 다시 이어 붙이면 원래 문자열이 된다"는 입력이 무엇이든 참이어야 한다.
- 생성기(strategy): 테스트 입력을 무작위로 만들어 주는 부품이다. `st.text()`는 아무 문자열이나, `st.integers(4, 20)`은 4~20 사이 정수를 만든다.
- 축소(shrinking): 실패한 입력을 찾으면 도구가 그 입력을 조금씩 줄이고 단순하게 바꿔 가며, 여전히 실패하는 가장 작은 입력을 찾아 주는 과정이다. 긴 재현 절차를 최소 재현 절차로 줄이는 일을 자동으로 해 준다.

## 실측 환경

| 항목 | 값 |
|---|---|
| 런타임 | Python 3.13.18 |
| 테스트 | pytest 9.1.1, Hypothesis 6.177.1 |
| 컴퓨터 | Linux 컨테이너 |
| 실행 시각 | 2026-12-20 07:49 KST |

문서를 인용한 부분을 빼면 본문의 숫자와 출력은 모두 이 환경에서 직접 돌린 결과다. 버그 버전을 바꿔 끼우는 `conftest.py`와 시드 20개를 돌리는 스크립트는 측정용이라 본문에서 뺐고, 명령도 측정용 옵션을 빼고 적었다.

## 1. 예시 테스트 4개가 모두 통과한 버그

자르는 함수는 이렇다. 글자를 하나씩 담다가, 다음 글자를 넣으면 한도를 넘는 순간 지금까지 담은 조각을 내보낸다.

```python
def size(ch):
    return len(ch.encode("utf-8"))


def split_bytes(text, limit):
    out, buf, used = [], "", 0
    for ch in text:
        n = size(ch)
        if used + n > limit:
            out.append(buf)
            buf, used = "", 0
        buf += ch
        used += n
    if buf:
        out.append(buf)
    return out
```

여기에 실제로 있을 법한 실수 3개를 하나씩 넣었다. B1은 "한글은 3바이트, 나머지는 1바이트"라고 가정해서 글자 크기를 셌다.

```python
def size_b1(ch):
    if "가" <= ch <= "힣":
        return 3
    return 1
```

B2는 비교 연산자를 `>=`로 써서 조각을 한도보다 1바이트 덜 채운다.

```python
if used + n >= limit:
```

B3은 보기 좋게 하려고 조각마다 앞뒤 공백을 지운다.

```python
out.append(buf.strip())
```

예시 테스트는 영어, 짝이 맞게 나뉘는 경우, 한글, 빈 문자열을 넣었다. 손으로 고르기 쉬운 네 가지다.

```python
CASES = [
    ("hello", 10, ["hello"]),
    ("abcd", 2, ["ab", "cd"]),
    ("안녕하세요", 6,
     ["안녕", "하세", "요"]),
    ("", 5, []),
]
```

B1 버전에 이 테스트를 돌린 결과다.

```text
4 passed in 0.01s
```

4개가 모두 통과했다. B1의 가정은 영어와 한글에서는 맞기 때문에, 이 두 가지만 넣은 예시로는 차이가 드러나지 않는다. B3은 예시에 공백이 하나도 없어서 역시 4개가 모두 통과했고, 예시 테스트가 잡은 것은 조각 크기가 눈에 보이게 달라지는 B2 하나였다.

## 2. 속성을 적고 입력은 도구에 맡기기

입력을 고르는 대신, 어떤 입력이든 결과가 지켜야 할 성질을 세 가지 적었다.

- 이어 붙이면 원래 문자열이 된다(`test_join`).
- 모든 조각은 한도 이하의 바이트다(`test_fit`).
- 마지막을 뺀 조각은 꽉 차 있다. 다음 조각의 첫 글자까지 넣으면 한도를 넘는다(`test_full`).

Hypothesis에서는 `@given`에 생성기를 넘기면, 그 생성기가 만든 입력으로 테스트 함수를 여러 번 부른다.

```python
from hypothesis import given
import hypothesis.strategies as st
from splitter import split_bytes

texts = st.text()
limits = st.integers(4, 20)


def nbytes(s):
    return len(s.encode("utf-8"))


@given(texts, limits)
def test_join(text, lim):
    parts = split_bytes(text, lim)
    assert "".join(parts) == text


@given(texts, limits)
def test_fit(text, lim):
    parts = split_bytes(text, lim)
    for p in parts:
        assert nbytes(p) <= lim


@given(texts, limits)
def test_full(text, lim):
    parts = split_bytes(text, lim)
    pairs = zip(parts, parts[1:])
    for a, b in pairs:
        nxt = nbytes(b[:1])
        used = nbytes(a) + nxt
        assert used > lim
```

한도를 4 이상으로 둔 것도 사양을 정한 것이다. UTF-8 글자는 최대 4바이트라서, 한도가 3이면 4바이트 글자는 어떤 방법으로도 한 조각에 넣을 수 없다. 속성을 적다 보면 이렇게 "이 함수는 어떤 입력까지 책임지는가"를 먼저 정하게 된다.

검사 쪽은 바이트 수를 셀 때 함수 안의 `size`를 쓰지 않고 `encode`로 직접 센다. 검사하는 쪽이 검사받는 코드를 빌려 쓰면 같은 실수를 같이 하기 때문이다.

<svg viewBox="0 0 520 300" width="100%" role="img" aria-label="Hypothesis가 테스트를 돌리는 흐름. 속성 3개를 적으면 입력을 기본 최대 100개까지 만들어 속성을 검사한다. 참이면 다음 입력으로 가고, 거짓이면 입력을 더 단순하게 줄이는 축소를 거쳐 최소 반례를 보고한다. 실패한 입력은 .hypothesis 폴더에 저장되어 다음 실행이 그 입력부터 다시 돌린다.">
  <style>
    .pb-h { font: 600 14px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #1e293b; }
    .pb-t { font: 13px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #1e293b; }
    .pb-s { font: 12px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #64748b; }
    .pb-m { font: 12px ui-monospace, SFMono-Regular, Menlo, monospace; fill: #b91c1c; }
    .pb-box { fill: #ffffff; stroke: #94a3b8; stroke-width: 1.2; }
    .pb-bad { fill: #fee2e2; stroke: #dc2626; stroke-width: 1.2; }
    .pb-ln { stroke: #475569; stroke-width: 1.5; fill: none; }
  </style>
  <defs>
    <marker id="pb-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
      <path d="M0,0 L10,5 L0,10 z" fill="#475569"/>
    </marker>
  </defs>
  <rect x="0" y="0" width="520" height="300" rx="8" fill="#f8fafc"/>
  <text class="pb-h" x="260" y="24" text-anchor="middle">Hypothesis가 테스트 하나를 돌리는 순서</text>
  <rect class="pb-box" x="16" y="44" width="140" height="48" rx="6"/>
  <text class="pb-t" x="86" y="65" text-anchor="middle">속성 3개</text>
  <text class="pb-s" x="86" y="83" text-anchor="middle">사람이 적는 부분</text>
  <rect class="pb-box" x="190" y="44" width="140" height="48" rx="6"/>
  <text class="pb-t" x="260" y="65" text-anchor="middle">입력 만들기</text>
  <text class="pb-s" x="260" y="83" text-anchor="middle">기본 최대 100개</text>
  <rect class="pb-box" x="364" y="44" width="140" height="48" rx="6"/>
  <text class="pb-t" x="434" y="65" text-anchor="middle">속성 검사</text>
  <text class="pb-s" x="434" y="83" text-anchor="middle">모두 참인가?</text>
  <line class="pb-ln" x1="156" y1="68" x2="188" y2="68" marker-end="url(#pb-arrow)"/>
  <line class="pb-ln" x1="330" y1="68" x2="362" y2="68" marker-end="url(#pb-arrow)"/>
  <path class="pb-ln" d="M400,92 V114 H260 V94" marker-end="url(#pb-arrow)"/>
  <text class="pb-s" x="300" y="134" text-anchor="middle">참이면 다음 입력, 다 참이면 통과</text>
  <line class="pb-ln" x1="470" y1="92" x2="470" y2="168" marker-end="url(#pb-arrow)"/>
  <text class="pb-s" x="476" y="134">거짓</text>
  <rect class="pb-bad" x="330" y="170" width="174" height="48" rx="6"/>
  <text class="pb-t" x="417" y="191" text-anchor="middle">축소</text>
  <text class="pb-s" x="417" y="209" text-anchor="middle">더 단순한 입력으로 재시도</text>
  <line class="pb-ln" x1="330" y1="194" x2="288" y2="194" marker-end="url(#pb-arrow)"/>
  <rect class="pb-bad" x="16" y="170" width="270" height="48" rx="6"/>
  <text class="pb-t" x="151" y="191" text-anchor="middle">가장 작은 실패 입력 보고</text>
  <text class="pb-m" x="151" y="209" text-anchor="middle">text='000\x80', lim=4</text>
  <line class="pb-ln" x1="151" y1="218" x2="151" y2="242" marker-end="url(#pb-arrow)"/>
  <rect class="pb-box" x="16" y="244" width="270" height="44" rx="6"/>
  <text class="pb-t" x="151" y="263" text-anchor="middle">.hypothesis 폴더에 저장</text>
  <text class="pb-s" x="151" y="280" text-anchor="middle">다음 실행은 이 입력부터 돌린다</text>
</svg>

B1 버전에 속성 테스트를 돌리면 `test_fit`이 실패하고, pytest는 실패한 입력을 이렇게 보여 준다.

```text
E           AssertionError: assert 5 <= 4
E            +  where 5 = nbytes('000\x80')
E           Failing test case: test_fit(
E               text='000\x80',
E               lim=4,
E           )
```

`Failing test case` 아래의 두 줄이 Hypothesis가 찾아 준 반례다. 한도 4바이트에 `'000\x80'`을 넣었더니 조각 하나가 5바이트가 됐다는 뜻이다. `\x80`은 화면에 보이지 않는 제어 문자로, UTF-8로는 2바이트다. B1은 이 글자를 1바이트로 세서 4바이트짜리 조각에 들어간다고 판단했다.

## 3. 실패한 입력이 짧아지는 이유

무작위로 만든 입력을 그대로 보여 주면 어느 글자가 문제인지 사람이 다시 찾아야 하는데, 축소 단계가 그 일을 대신한다. 같은 실행의 통계(`--hypothesis-show-statistics`)를 보면 두 단계가 나뉘어 있다.

```text
  - during generate phase (0.01 seconds):
    - 8 passing, 2 failing, and 0 invalid test cases
  - during shrink phase (0.03 seconds):
    - 21 passing, 19 failing, and 0 invalid test cases
    - Tried 40 shrinks of which 18 were successful
```

생성 단계(generate)에서 입력 10개를 만들어 실패를 찾았고, 축소 단계(shrink)에서 40번 줄여 보며 그중 18번은 실패가 유지된 채로 더 작아졌다. 출력은 필요한 줄만 남겼다. 0.04초 남짓한 시간에 도구가 사람 대신 최소 재현 입력을 만든 셈이다.

시드(무작위 순서를 정하는 값)를 1부터 20까지 바꿔 20번 돌렸을 때, B1의 반례 20개는 모두 한도가 4였다. 문자열은 `'000\x80'`이 11번, 4바이트 글자 하나를 넣은 `'0𐀀'`이 6번으로, 어느 쪽이든 "1바이트가 아닌데 1바이트로 센 글자"가 문제라는 점을 바로 보여 준다. B3의 반례는 공백 `' '`(10번), 커서를 줄 맨 앞으로 돌리는 제어 문자 `'\r'`(7번), `'\x85'`(3번)이었다. 셋 다 `strip()`이 지우는 글자다.

## 4. 어떤 속성을 적느냐가 잡는 버그를 정한다

속성 3개가 버그를 하나씩 잡았는지, 시드 20개로 각각 세어 봤다. 표의 숫자는 20번 중 실패를 찾은 횟수이고, 괄호 안은 실패를 찾은 실행에서 생성 단계가 만든 입력 수의 중앙값이다.

| 버그 | join | fit | full |
|---|:-:|:-:|:-:|
| 정상 | 0 | 0 | 0 |
| B1 | 0 | 20&nbsp;(10) | 0 |
| B2 | 0 | 0 | 20&nbsp;(10) |
| B3 | 20&nbsp;(18) | 0 | 19&nbsp;(101) |

세 가지가 보인다. 먼저, 버그마다 그것을 잡는 속성이 따로 있었다. 이어 붙이기(join)만 적었다면 B1과 B2는 놓쳤다. 다음으로, 정상 버전은 속성 3개 × 20번 모두 통과했다. 속성이 너무 엄격해서 정상 코드를 실패로 만드는 일은 없었다는 뜻이다.

마지막으로 B3의 `test_full`은 20번 중 19번만 잡았고, 잡은 실행에서도 생성 단계 입력이 중앙값 101개로 기본 상한 근처까지 갔다. 반례 19개를 보면 모두 공백류 글자가 조각의 맨 앞이나 맨 끝에 걸려 있었다(`'0000 '`, `'000\x85'`, `' 𐀀'` 등). `strip()`은 앞뒤 공백만 지우니 공백이 조각 가운데에 있으면 아무 일도 없고, 이 속성은 조각이 둘 이상이어야 검사할 것이 생긴다. 조각 하나짜리 `' '`로도 실패하는 `test_join`보다 조건이 까다롭다. 기본 설정인 100개로는 운에 따라 놓칠 수 있다는 것이 숫자로 보인다. 같은 B3을 `test_join`은 20번 모두, 입력 18개 안팎에서 잡았다. 잡기 쉬운 속성이 하나 있으면 이런 운에 덜 기댄다.

예시 테스트가 잡은 B2를 속성 쪽에서는 `test_full`만 잡았다는 점도 기억해 둘 만하다. "조각이 한도 이하"라는 속성은 덜 채운 조각을 문제로 보지 않는다. 결국 속성 기반 테스트도 적은 성질만 검사하므로, 예시 테스트를 지우고 바꾸는 도구가 아니라 옆에 더하는 도구로 쓰는 편이 맞다.

## 5. 다시 돌리면 바로 실패하는 이유와 CI 설정

같은 폴더에서 B1 테스트를 두 번 돌리면 두 번째 실행의 통계가 다르다.

```text
  - during reuse phase (0.00 seconds):
    - 0 passing, 1 failing, and 0 invalid test cases
```

첫 실행에서 찾은 실패 입력이 `.hypothesis` 폴더에 저장되어 있다가, 두 번째 실행의 재사용 단계(reuse)에서 첫 입력으로 다시 쓰였다. 그래서 새 입력을 만들기 전에 바로 실패했다. 설치한 Hypothesis 6.177.1의 설정 설명에는 저장 위치가 이렇게 적혀 있다.

```text
        working directory under ``.hypothesis/examples``. If this location is
```

이 동작은 버그를 고칠 때 편하다. 고쳤다고 생각하고 다시 돌리면 방금 실패한 입력부터 확인해 주기 때문이다. 다만 CI는 실행마다 새 컨테이너에서 시작하는 경우가 있어서, 이 폴더가 남지 않으면 재사용도 없다.

CI에서 챙길 설정이 하나 더 있다. 같은 설명에서 `derandomize`(입력을 테스트 함수마다 고정된 순서로 만들기)의 기본값을 보면 CI에서는 켜진다.

```text
        The default is ``False``. If running on CI, the default is ``True`` instead.
```

고정된 순서는 같은 커밋에서 결과가 흔들리지 않게 해 주지만, 4장에서 `test_full`이 시드 20개 중 1개에서 B3을 놓친 것처럼 고정된 순서가 하필 그런 순서라면 CI는 매번 같은 곳에서 놓친다. 같은 설명은 커밋마다 도는 빠르고 고정된 테스트와 "a longer non-deterministic nightly testing run"을 설정 묶음(profile)으로 나눠 쓰는 방법을 소개하고, `max_examples` 설명에는 "Hypothesis may miss uncommon bugs with default settings"라고 적혀 있다. 밤마다 도는 실행에서만 입력 수를 늘리면 커밋마다 도는 CI 시간은 그대로 두면서 드문 버그를 찾을 기회를 늘릴 수 있다.

## 오늘 해 볼 것

- 우리 코드에서 "변환하고 되돌리기"가 있는 함수를 하나 찾는다. 인코딩·디코딩, 직렬화·역직렬화, 자르기·이어 붙이기가 좋다. "되돌리면 원래대로"가 가장 쓰기 쉬운 첫 속성이다.
- 속성을 적기 전에 함수가 책임지는 입력 범위(빈 값, 최소 한도, 허용 문자)를 팀에 물어보고, 생성기의 범위로 옮긴다.
- 검사 쪽 계산은 검사받는 코드를 빌리지 말고 따로 한다. 여기서는 `size` 대신 `encode`로 셌다.
- 실패한 반례는 예시 테스트의 `CASES`에 한 줄로 옮겨 두면, 무작위 순서와 상관없이 매번 확인된다.

## 마치며

예시 테스트 4개는 영어와 한글만 떠올린 사람의 시야만큼만 검사했고, 그 시야 밖의 버그 2개를 놓쳤다. 속성 3개를 적자 Hypothesis가 제어 문자, 4바이트 글자, 공백 문자처럼 떠올리지 못한 입력을 만들어 버그 3개를 모두 잡았고, 반례도 1~4글자로 줄여서 보여 줬다.

한계도 분명했다. 어떤 버그를 잡을지는 어떤 속성을 적었느냐에 달려 있었고, 드문 입력에서만 실패하는 속성(B3의 `test_full`)은 기본 100개로 20번 중 1번 버그를 놓쳤다. 이번 실험은 함수 하나와 일부러 넣은 버그 3개로 잰 것이라, 실제 서비스 코드에서 검출률이 이 숫자와 같다고 볼 수는 없다.

## 더 깊이 알고 싶다면

- UTF-8의 글자 길이: RFC 3629는 "are encoded using sequences of 1 to 4 octets."라고 적고, 코드 포인트 범위별 바이트 수를 표로 준다. U+0080~U+07FF가 2바이트, U+0800~U+FFFF가 3바이트, U+10000 이상이 4바이트다. 본문의 `\x80`(U+0080)은 2바이트, `𐀀`(U+10000)은 4바이트, `가`(U+AC00)는 3바이트로 나왔다.
- 테스트 횟수: Hypothesis 튜토리얼은 "By default, Hypothesis will stop after generating 100 test cases."라고 적는다. 4장 표의 생성 단계 입력 수는 통계 출력의 passing과 failing을 더한 값이라 100을 조금 넘는 실행이 있었다. "How many times will Hypothesis run my test?" 문서는 실패를 찾으면 축소 단계에서 테스트를 더 부르고, 최소 반례를 한 번 더 돌려 결과가 흔들리지 않는지 확인한다고 설명한다("it will always run the minimal failing test case one additional time to check for flakiness.").
- 실무에서 어려운 점: 펜실베이니아 대학과 Jane Street 연구진의 ICSE 2024 논문 *Property-Based Testing in Practice*는 Jane Street에서 속성 기반 테스트를 써 온 사람들을 인터뷰했다("We recruited 31 participants and carried out 30 interviews"). 약점으로 "the relative complexity of writing properties and random data generators"를 꼽았고, 한 참가자는 "I think the most common failure mode is actually not knowing what properties to test."라고 답했다. 이번 실험에서 속성 하나만 적었다면 버그 2개를 놓친 것과 같은 이야기다.
- 경계값과의 관계: 사람이 고르는 경계값 분석은 [테스트 케이스 설계 기본기]({% post_url 2026-12-02-test-case-design-equivalence-boundary-state-transition %})에, 테스트가 버그를 얼마나 잡는지 재는 다른 방법은 [뮤테이션 테스트]({% post_url 2026-12-06-mutation-testing-coverage-mutmut %})에 정리했다. 일부러 넣은 버그 3개로 잰 오늘의 실험은 뮤테이션 테스트를 손으로 작게 한 것과 같다.

## 참고 자료

- [Hypothesis 문서, *Configuring test settings*](https://hypothesis.readthedocs.io/en/latest/tutorial/settings.html): 기본 100개, `settings.database`
- [Hypothesis 문서, *How many times will Hypothesis run my test?*](https://hypothesis.readthedocs.io/en/latest/explanation/test-case-count.html): 축소 단계와 최소 반례 재실행
- [Hypothesis 저장소 (GitHub)](https://github.com/HypothesisWorks/hypothesis): 설치한 6.177.1의 `_settings.py` 설명(`max_examples`, `database`, `derandomize`)
- [RFC 3629, UTF-8](https://www.rfc-editor.org/rfc/rfc3629): 글자당 1~4바이트, 범위별 바이트 수 표
- [Goldstein 외, *Property-Based Testing in Practice*, ICSE 2024](https://cis.upenn.edu/~bcpierce/papers/icse24-pbt-in-practice): Jane Street 인터뷰 30번, 속성 작성의 어려움
