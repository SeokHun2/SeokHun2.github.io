---
title: "긴 로그를 줄여서 AI에 물으면 원인 줄이 빠질 때"
excerpt: "천 줄짜리 서버 로그를 압축 도구 Headroom으로 줄이면 분량이 1.5%만 남습니다. 그런데 장애 상황 12가지 중 9가지에서 원인을 알려 주는 줄이 함께 빠졌습니다. 드물게 나온 줄을 따로 챙기는 짧은 함수를 더하자 놓친 상황이 2가지로 줄었습니다."
categories: [AI]
tags: [Headroom, LLM, 로그분석, 컨텍스트압축, 토큰, 장애분석, 오픈소스]
permalink: /ai/log-compression-drops-root-cause-line/
toc: true
toc_sticky: true
date: 2027-01-02 18:05:00 +0900
---

## 들어가며

주문 결제가 실패해서 서버 로그를 AI에 붙여 넣고 "왜 실패했지?"라고 물었다고 하자. 로그가 길면 요금이 늘고, 너무 길면 아예 들어가지 않는다. 그래서 끝부분만 잘라 넣거나 `ERROR`가 있는 줄만 골라 넣게 된다. 그러면 AI는 "결제 서버가 응답하지 않았습니다"처럼 오류 줄에 이미 적힌 말을 되풀이하는데, 5분쯤 앞줄에는 누군가 대기 시간을 30초에서 3초로 줄였다는 기록이 있었다.

이런 로그를 자동으로 줄여 주는 도구 가운데 요즘 많이 보이는 것이 [Headroom](https://github.com/headroomlabs-ai/headroom)이다. AI에 보내기 직전에 로그나 JSON을 짧게 만들어 주는 파이썬 라이브러리이고, 2027-01-02 기준 GitHub 별이 82,948개다. 장애 상황 12가지를 심은 로그를 만들어 네 가지 방법으로 줄인 다음, 원인을 알려 주는 줄이 남아 있는지 확인했다.

| 방법 | 원인 남음 | 평균 줄 | 토큰 |
|---|---:|---:|---:|
| 전체 그대로 | 12/12 | 1,005 | 100% |
| 끝 200줄 | 2/12 | 200 | 19.8% |
| 오류·경고만 | 3/12 | 6 | 0.6% |
| Headroom | 3/12 | 15 | 1.5% |
| 드문 줄만 | 10/12 | 2 | 0.2% |

마지막 줄은 뒤에서 만들 짧은 함수다. 점수가 높아 보이지만, 모양이 단순한 연습용 로그라서 나온 결과이기도 하다. 진짜 로그에 써 보면 다른 문제가 나오는데, 그 이야기도 뒤에서 한다.

## 먼저 알아둘 용어

- 토큰: AI 모델이 글을 읽는 단위다. 글을 잘게 자른 조각이라고 보면 되고, 요금과 한 번에 넣을 수 있는 분량이 이 개수로 정해진다.
- 로그 레벨: 줄마다 붙는 중요도 표시다. `DEBUG`, `INFO`, `WARN`, `ERROR` 순서로 심각해지고, `INFO`는 "정상적으로 이런 일이 있었다"는 뜻이다.
- 원인 줄과 증상 줄: 증상 줄은 "결제 실패"처럼 겉으로 드러난 일을 적은 줄이고, 원인 줄은 "설정을 바꿨다"처럼 그 일이 왜 생겼는지 알려 주는 줄이다.
- 해시: 내용을 바탕으로 만든 짧은 이름표다. 물건을 맡기고 받는 보관증 번호처럼, 이 번호로 원본을 다시 찾을 수 있다.

## 레벨로 고르면 INFO가 빠진다

Headroom은 모델을 부르지 않고 내 컴퓨터 안에서 로그를 줄인다. `pip install headroom-ai`로 설치했고 12초 걸렸다. 이름이 `headroom`인 패키지는 다른 프로젝트이니 `-ai`를 빼면 안 된다.

아래는 AI가 도구를 불러 로그를 읽은 상황을 흉내 내서, 그 로그를 Headroom에 넘기는 함수다. 가운데의 메시지 세 개는 질문, 도구 호출, 도구가 돌려준 로그 순서이고 `compress`가 이 중 로그만 줄인다.

```python
from headroom import compress

def shrink(log):
    call = {
        "id": "c1",
        "type": "function",
        "function": {
            "name": "read_log",
            "arguments": "{}"}}
    r = compress([
        {"role": "user",
         "content":
            "왜 실패했지?"},
        {"role": "assistant",
         "content": None,
         "tool_calls": [call]},
        {"role": "tool",
         "tool_call_id": "c1",
         "content": log},
    ], model="gpt-4o")
    last = r.messages[-1]
    return last["content"]
```

연습용 로그는 주문 서버의 기록 1,000줄이다. 701번째 줄에 `INFO config pay_timeout 30s -> 3s`라는 설정 변경을, 851번째 줄에 결제 실패 오류를 넣었다. 줄인 결과는 이렇다.

```text
2027-01-02 09:28:36 DEBUG cache hit key=item:10
2027-01-02 09:28:37 DEBUG cache hit key=item:494
2027-01-02 09:28:40 INFO item 168 viewed by user 476
2027-01-02 09:28:42 ERROR order 1850 payment failed: no answer
2027-01-02 09:28:44 DEBUG cache hit key=item:43
2027-01-02 09:28:47 INFO item 242 viewed by user 388
2027-01-02 09:28:49 INFO GET /api/items/14 200 24ms
[993 lines omitted: 844 INFO]
[1000 lines compressed to 7. Retrieve more: hash=1174cc5d75703002d746ec7f]
```

오류 줄과 그 앞뒤 세 줄씩이 남았고 나머지 993줄은 숫자로만 적혔다. 설정 변경은 빠진 `INFO` 844줄 안에 들어 있다. 오류만 보면 "결제 서버가 응답하지 않았다"까지는 알 수 있어도, 기다리는 시간이 3초로 짧아졌다는 사실은 짐작할 근거가 없다.

<svg viewBox="0 0 520 262" width="100%" role="img" aria-label="1,000줄 로그에서 방법마다 남기는 구간을 나타낸 그림. 원인인 설정 변경은 701번째 줄, 증상인 결제 오류는 851번째 줄에 있다. 끝 200줄은 801번째부터 남겨 오류만 들어가고, Headroom은 848번째부터 854번째까지 일곱 줄만 남겨 역시 오류만 들어간다. 드문 줄만 고르면 701번째와 851번째 두 줄이 남는다.">
  <style>
    .lc-h { font: 600 14px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #1e293b; }
    .lc-b { font: 13px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #1e293b; }
    .lc-c { font: 600 12px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #b45309; }
    .lc-e { font: 600 12px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #b91c1c; }
    .lc-s { font: 12px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #475569; }
    .lc-bg { fill: #e2e8f0; }
    .lc-k { fill: #6366f1; }
    .lc-vc { stroke: #d97706; stroke-width: 1.6; stroke-dasharray: 4 3; }
    .lc-ve { stroke: #dc2626; stroke-width: 1.6; stroke-dasharray: 4 3; }
  </style>
  <rect x="0" y="0" width="520" height="262" rx="8" fill="#f8fafc"/>
  <text class="lc-h" x="16" y="26">방법마다 남기는 구간 (보라색)</text>
  <text class="lc-c" x="362" y="54" text-anchor="end">701 설정 변경</text>
  <text class="lc-e" x="411" y="54">851 결제 오류</text>
  <text class="lc-b" x="16" y="88">끝 200줄</text>
  <rect class="lc-bg" x="120" y="74" width="380" height="20" rx="3"/>
  <rect class="lc-k" x="424" y="74" width="76" height="20"/>
  <text class="lc-b" x="16" y="134">Headroom</text>
  <rect class="lc-bg" x="120" y="120" width="380" height="20" rx="3"/>
  <rect class="lc-k" x="440.5" y="120" width="6" height="20"/>
  <text class="lc-b" x="16" y="180">드문 줄만</text>
  <rect class="lc-bg" x="120" y="166" width="380" height="20" rx="3"/>
  <rect class="lc-k" x="383.5" y="166" width="5" height="20"/>
  <rect class="lc-k" x="440.5" y="166" width="5" height="20"/>
  <line class="lc-vc" x1="386" y1="60" x2="386" y2="202"/>
  <line class="lc-ve" x1="443" y1="60" x2="443" y2="202"/>
  <text class="lc-s" x="120" y="218">1번째 줄</text>
  <text class="lc-s" x="500" y="218" text-anchor="end">1,000번째 줄</text>
  <text class="lc-s" x="16" y="246">두 점선이 모두 보라색에 걸려야 원인과 증상이 함께 전달된다.</text>
</svg>

정말 레벨 때문인지 보려고 설정 변경 줄에서 한 가지씩만 바꿔 다시 줄였다.

| 바꾼 것 | 원인 줄 |
|---|---|
| 그대로(INFO, 오류 150줄 앞) | 사라짐 |
| 레벨만 `WARN`으로 | 남음 |
| 위치만 오류 3줄 앞으로 | 남음 |
| 위치만 오류 4줄 앞으로 | 사라짐 |

같은 내용인데 `WARN`이라는 낱말이 붙으면 남고, 아니면 오류 앞뒤 세 줄 안에 있을 때만 남았다. 질문을 "pay_timeout 설정이 바뀐 적이 있어?"로 바꿔도 결과는 한 글자도 달라지지 않았다. 적어도 이 로그에서는 무엇을 묻는지가 고르는 데 쓰이지 않았다는 뜻이다.

설정 변경, 배포, 기능 스위치를 켠 기록은 누군가 의도한 정상 작업이라 `INFO`로 남는 것이 자연스럽다. 장애의 원인이 될 수 있는 줄이 가장 안 중요해 보이는 표시를 달고 있는 셈이다.

## 드물게 나온 줄을 따로 챙긴다

서버 로그는 비슷한 줄의 반복이다. 연습용 로그도 "주문 저장", "상품 조회" 같은 다섯 가지 모양이 거의 전부를 채운다. 그렇다면 레벨 대신 모양을 세어, 몇 번 안 나온 줄을 남기는 방법이 있다.

아래 함수는 날짜와 시각을 떼고, 숫자가 들어간 낱말을 모두 `#`으로 바꿔 줄의 모양을 만든다. `order 1850 saved in 23ms`와 `order 1851 saved in 41ms`는 둘 다 `order # saved in #`이 되어 같은 모양으로 세어진다.

```python
import re
from collections import Counter

def shape(line):
    msg = line.split(" ", 2)[-1]
    return re.sub(r"\S*\d\S*", "#",
                  msg)

def rare_lines(log, most=3):
    lines = log.splitlines()
    n = Counter(map(shape, lines))
    return [x for x in lines
            if n[shape(x)] <= most]
```

같은 모양이 세 번 이하인 줄만 돌려준다. 앞의 로그에 쓰면 딱 두 줄이 나온다.

```text
2027-01-02 09:23:41 INFO config pay_timeout 30s -> 3s
2027-01-02 09:28:42 ERROR order 1850 payment failed: no answer
```

`split`의 2는 앞의 두 칸(날짜, 시각)을 떼어 낸다는 뜻이라서, 시각이 한 칸으로 적히는 로그라면 1로 바꿔야 한다. 처음에는 숫자만 `#`으로 바꿨는데, 줄 끝에 `req=6a1f09c2` 같은 요청 번호가 붙은 로그에서는 1,000줄 중 950줄이 "드문 줄"로 나왔다. 번호에 영문자가 섞여 줄마다 모양이 달라졌기 때문이고, 숫자가 든 낱말을 통째로 바꾸자 다시 두 줄이 됐다.

원인이 어디에 적혔는지에 따라 나눠 보면 어디서 갈리는지 보인다. 열은 차례로 끝 200줄, 오류·경고만, Headroom, 드문 줄만이다. ○는 원인 줄이 남은 것이고, 아래 여섯 줄은 함수를 고치는 데 쓰지 않은 상황이다.

| 원인 | 끝 | 오류 | Headroom | 드문 |
|---|:---:|:---:|:---:|:---:|
| 오류 줄 | ○ | ○ | ○ | ○ |
| 경고 줄 | × | ○ | ○ | ○ |
| 긴 오류 | ○ | × | ○ | ○ |
| 설정 변경 | × | × | × | ○ |
| 배포 | × | × | × | ○ |
| 앞선 기록 | × | × | × | ○ |
| 섞인 오류 | × | ○ | × | ○ |
| 한글 기록 | × | × | × | ○ |
| 스위치 | × | × | × | ○ |
| 표시 없음 | × | × | × | ○ |
| 연결 수 | × | × | × | × |
| 느린 조회 | × | × | × | × |

Headroom이 잘한 곳은 "긴 오류"다. 파이썬 오류가 60줄 넘게 이어지면 `ERROR`로 고를 때는 첫 줄만 남지만, Headroom은 중간의 비슷한 줄을 접고 마지막의 `KeyError: 'coupon_id'`를 남겼다.

"섞인 오류"는 이미지 변환 오류 60개 사이에 DB 로그인 실패가 하나 섞인 로그다. Headroom은 기본값으로 오류를 10개까지만 남기는데 그 10개가 모두 이미지 오류였다. "한글 기록"은 `재고 서버 응답 없음, 주문 저장 실패`처럼 레벨 없이 한글로만 적은 줄이고, 이것도 남지 않았다.

드문 줄도 마지막 두 상황은 놓쳤다. 연결 수가 `31/50`에서 `50/50`까지 차오르는 기록은 같은 모양이 20번 나오고, 평소 8~30ms 걸리던 조회가 29초로 늘어난 줄은 숫자를 지우는 순간 평범한 줄이 된다. 값이 문제인 원인은 모양을 세어서는 찾을 수 없고, 그래프나 숫자 기준이 필요하다.

그래서 드문 줄만 쓰기보다 둘을 이어 붙이는 쪽을 권한다. 드문 줄은 원인 후보를 주고 Headroom은 오류의 앞뒤 상황을 준다. 합치면 평균 17줄, 원본의 1.6%이고 점수는 드문 줄만 쓸 때와 같은 10/12였다.

## 줄인 뒤에도 원본으로 돌아갈 수 있게

연습용 로그는 일부러 단순하게 만든 것이라 진짜 로그에도 써 봤다. 파이썬 3.13에서 오래된 `numpy==1.26.4`를 설치하다 실패한 `pip`의 자세한 로그로, 4,576줄이고 토큰으로는 약 62만 개다. 끝에 나오는 오류는 이렇다.

```text
ERROR: No matching distribution found for numpy==1.26.4
```

배포본이 없다는 말이지만 그 버전은 있다. 로그 중간에는 이 버전의 파이썬 3.12용 파일이 지금 쓰는 파이썬과 맞지 않아 건너뛰었다는 줄이 있다. 이 줄을 기준으로 세면 결과가 나쁘다. 끝 200줄, 오류만, Headroom, 드문 줄, 둘을 합친 것까지 모두 놓쳤다. 비슷한 "건너뜀" 줄이 수천 개라 드물지도 않고, 오류 표시도 없기 때문이다.

대신 오류에 나온 낱말로 원본을 다시 찾으면 바로 나온다. 아래는 찾은 줄과 전체 개수를 돌려주는 함수다.

```python
def find(log, word, most=50):
    lines = log.splitlines()
    hit = [x for x in lines
           if word in x]
    return len(hit), hit[:most]
```

`find(log, "numpy-1.26.4-")`로 35줄이 나왔고, 파일 이름에 `cp39`, `cp310`, `cp311`, `cp312`가 보인다. `cp312`는 파이썬 3.12용이라는 표시다. `cp313`은 없다. 이 정도면 사람도 AI도 "파이썬 버전이 맞지 않는다"는 답에 닿을 수 있다.

개수를 함께 돌려주는 데는 이유가 있다. 앞의 "느린 조회" 로그에서 `query`를 찾으면 100줄이 걸리는데, 앞의 50줄만 받으면 29초짜리는 그 뒤에 있어서 빠진다. "100개 중 50개"라고 알려 줘야 더 좁혀서 다시 찾을 수 있다.

Headroom도 이 점을 고려해 만들어졌다. 줄인 결과의 마지막 줄에 있는 해시가 원본의 보관증이고, 실제로 꺼내 보니 지워진 설정 변경 줄이 그대로 있었다. 문서에 따르면 중계 서버 방식(`headroom proxy`)으로 쓸 때는 AI가 이 해시로 원본을 꺼내는 도구를 함께 받는다. 위의 `shrink`처럼 `compress`만 부르면 안내 문구만 전달되니, 꺼내는 기능은 직접 연결해야 한다.

보관 기간도 있다. 기본은 30분이고, 3초로 줄여 시험하자 4초 뒤에는 꺼낼 수 없었다. 원본은 내 컴퓨터의 `~/.headroom/ccr_store.db` 파일에 저장되는데, 내 계정만 읽을 수 있게 되어 있지만 로그 내용은 암호화되지 않은 채 들어 있다. 고객 정보가 섞인 로그라면 이 파일도 로그와 똑같이 다뤄야 한다.

## 오늘 해 볼 것

지난 장애 중에 원인을 이미 아는 것을 하나 고른다. 그때의 로그를 지금 쓰는 방법으로 줄인 다음, 원인 줄이 남았는지 아래 함수로 확인한다.

```python
def lost(text, must):
    return [s for s in must
            if s not in text]
```

`must`에는 답을 알려면 꼭 있어야 하는 글자를 적는다. 설정 변경 로그에 `["30s -> 3s"]`를 넣었더니 Headroom은 빠진 것이 있다고, 드문 줄은 없다고 나왔다.

```text
['30s -> 3s']
[]
```

두세 건만 모아 두어도 도구를 바꾸거나 버전을 올릴 때 다시 돌려 볼 수 있다. 문서를 찾아 AI에 함께 건네는 방식(RAG)을 다룬 [검색 품질을 테스트로 고정하는 글]({% post_url 2026-12-02-rag-retrieval-eval-golden-set-korean-chunking %})에서 정답 근거가 검색되는지 확인한 것과 같은 방식이다.

로그를 AI에 넘길 때는 이런 점도 챙긴다.

- [ ] 오류가 난 시각과 함께, 그 전에 있었던 배포·설정 변경 시각을 질문에 직접 적는다.
- [ ] 줄인 로그를 넣었다면 "일부만 골라낸 로그"라고 알리고, 부족하면 어떤 낱말로 더 찾을지 물어보게 한다.
- [ ] 팀에서 설정 변경과 배포를 어느 로그에 어떤 모양으로 남기는지 물어본다. 오류 로그와 다른 곳에 있다면 그쪽을 먼저 붙인다.

## 측정 조건과 한계

- headroom-ai 0.47.0(2026-12-31 업로드), Python 3.13.18, Linux 컨테이너에서 실측했다. 외부 연결을 막는 `HEADROOM_OFFLINE=1`을 켰고, 선택 설치인 텍스트 압축 모델은 쓰지 않았다. 같은 과정을 두 번 돌려 출력이 같았다.
- 토큰은 `cl100k_base`라는 공개된 계산 방식으로 셌다. 모델마다 실제 개수는 다르다.
- 상황 12가지는 직접 골라 만든 것이고, 원인이 `INFO`에 있는 경우를 일부러 많이 넣었다. 12개 중 몇 개라는 점수를 Headroom의 평균 품질로 읽으면 안 된다.
- 줄인 로그를 AI에 넣어 답을 채점하지는 않았다. 확인한 것은 원인 줄이 AI에 도착하는지까지다. 중계 서버 방식도 돌려 보지 않았다. 문서에 따르면 이 방식은 익명 사용 통계를 기본으로 보내며 `HEADROOM_BEACON=off`로 끌 수 있다.

## 더 깊이 알고 싶다면

줄인 로그가 실제 진단에 어떤 영향을 주는지는 2026년 5월에 나온 논문 [LogDx-CI](https://arxiv.org/abs/2605.28876)가 쟀다. GitHub Actions에서 실패한 실제 로그 35건을 11가지 방법으로 줄인 뒤 모델에게 원인을 묻고 채점했다.

| 넣은 것 | 점수 | 토큰 |
|---|---:|---:|
| 전체 로그 | 0.353 | 약 27.5만 |
| 끝 200줄 | 0.614 | 약 0.6만 |
| `grep`으로 고른 줄 | 0.639 | 약 8.8만 |
| `grep`과 끝부분 혼합 | 0.666 | 약 2.0만 |

전체를 넣은 쪽이 가장 낮으니 줄이는 것 자체는 도움이 된다. 여기서 끝 200줄의 점수가 내 실험보다 훨씬 좋은 것은 로그의 종류가 달라서라고 본다. 빌드 로그는 실패하면 거기서 멈춰 끝에 단서가 모이지만, 서버 로그는 오류가 난 뒤에도 다른 사용자의 기록이 계속 쌓인다. 논문은 AI가 도구로 로그를 더 찾아볼 수 있을 때 방법 사이의 점수 차이가 약 7분의 1로 줄었다고도 적었다. 원본으로 돌아갈 길을 남겨 두는 편이 좋다는 쪽의 근거다.

Headroom의 기본값은 설치된 패키지의 `log_compressor.py`에서 볼 수 있다. 오류 10개(`max_errors`), 경고 5개(`max_warnings`), 오류 앞뒤 3줄(`error_context_lines`), 전체 100줄(`max_total_lines`)이다.

## 마치며

로그를 줄이는 도구는 눈에 띄는 줄을 남기도록 만들어져 있고, 장애의 원인은 평범한 `INFO` 한 줄일 때가 있었다. 이번 12가지 상황에서 Headroom은 9가지를 놓쳤고, 드문 줄을 함께 넣으면 2가지로 줄었다. 진짜 `pip` 로그에서는 어느 방법도 통하지 않아 원본을 다시 찾아야 했다.

어떤 도구를 쓰든 줄인 결과만 넘기고 끝내지 말고, 원본에서 낱말로 다시 찾을 방법을 같이 두기를 권한다. 내 로그에 맞는 방법인지는 원인을 아는 지난 장애 로그로 직접 재 보는 것이 빠르다.

## 참고 자료

- [Headroom (GitHub)](https://github.com/headroomlabs-ai/headroom), [PyPI](https://pypi.org/project/headroom-ai/): 0.47.0, Apache 2.0, 기본값과 저장 방식은 설치된 패키지로 확인
- [Headroom 문서: Text & Log Compression](https://docs.headroomlabs.ai/docs/text-and-logs): 로그에서 남기는 줄과 버리는 줄
- [Headroom 문서: Reversible Compression](https://docs.headroomlabs.ai/docs/ccr): 해시로 원본을 되찾는 방식과 보관 기간
- [LogDx-CI: Benchmarking Log Reduction Tools for LLM Root-Cause Diagnosis](https://arxiv.org/abs/2605.28876): Bowen Qin, 2026-05-26, 실제 CI 로그 35건 비교
