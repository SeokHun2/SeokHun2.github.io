---
title: "가중치 없는 챗봇 PyBot 뜯어보기 — 에이전트가 쓴 규칙 63만 줄을 재 봤다"
excerpt: "Hugging Face의 PyBot은 모델 없이 규칙만으로 답하는 챗봇입니다. 코드 63만 6천여 줄을 실행하지 않고 재 보니, 정규식 패턴이 1천 줄마다 16.7개로 파이썬 표준 라이브러리의 27배였고, 주석 줄 2,401곳이 '예전에 이렇게 잘못 답했다'를 적고 있었습니다. 규칙 기반 시스템이 커질 때 무엇이 쌓이는지 숫자로 정리합니다."
categories: [AI]
tags: [PyBot, 규칙기반챗봇, HuggingFace, 에이전트스웜, 오픈소스, 정적분석, AST, 정규식]
permalink: /ai/pybot-rule-based-chatbot-code-analysis/
toc: true
toc_sticky: true
date: 2026-12-11 07:50:00 +0900
---

## 들어가며: 모델이 없는 챗봇이 화제다

11월 중순 Hugging Face가 [huggingface/pybot](https://github.com/huggingface/pybot) 저장소를 공개했다. 2026-11-12에 만들어졌고, 2026-12-11 기준 GitHub 별은 1,324개다(GitHub API로 확인). 이 챗봇에는 신경망 가중치가 없다. PyPI 페이지의 README는 이렇게 소개한다.

> A chatbot written entirely in plain Python — no weights, no training, just rules — built by a swarm of over 1,000 agents.

사람이 아니라 에이전트 1,000여 개가 규칙을 썼다는 점이 화제가 됐다. README에 따르면 코드는 "Around 640,000 lines of code and zero dependencies"다.

이 글은 PyBot을 설치하고 코드를 직접 잰다. 다만 이 글을 쓴 컨테이너에서는 **PyBot 실행이 막혔다**. 자동 모드 권한 검사가 새로 받은 패키지의 실행을 거부했다. 우회하지 않고, 코드를 실행하지 않는 정적 분석만 했다. 그래서 대화 품질과 응답 시간은 **측정 안 함**이다.

이 글을 읽고 나면 할 수 있는 것:

- PyBot이 한 줄의 입력에 답을 고르는 구조(모듈 → 중재자)를 설명할 수 있다.
- 파이썬 코드베이스를 실행하지 않고 정규식 밀도, 주석 비율, 중복 함수 비율을 잴 수 있다.
- 규칙 기반 시스템이 커질 때 코드에 무엇이 쌓이는지 숫자로 말할 수 있다.

요약은 다음과 같다. 비교 대상은 같은 컨테이너의 파이썬 3.13 표준 라이브러리다.

| 지표 | PyBot | 표준 |
|---|---:|---:|
| 정규식/1천 줄 | 16.7 | 0.6 |
| 주석 줄 % | 24.0 | 6.0 |
| 데이터 줄 % | 30.9 | 8.2 |
| if/1천 줄 | 54.3 | 56.0 |
| 중복 함수 % | 0.2 | 3.5 |

정규식은 표준 라이브러리보다 27.3배 촘촘했다. 반면 `if` 밀도는 거의 같았고, 똑같은 함수를 복사한 비율은 오히려 낮았다. 지표의 뜻과 재는 방법은 3장에 있다.

---

## 먼저 알아둘 용어

- **규칙 기반 챗봇**: 사람이 적어 둔 규칙(이런 말이 오면 이렇게 답한다)으로 답하는 챗봇이다. 1960년대 ELIZA가 이 방식이었다. 요리책처럼 상황별 답이 미리 적혀 있다고 보면 된다.
- **가중치(weights)**: 신경망이 학습으로 얻은 숫자 묶음이다. LLM의 "지식"은 여기에 들어 있다. PyBot에는 이것이 없고, 지식이 파이썬 코드와 데이터로 들어 있다.
- **정규식(regular expression)**: 글자 패턴을 찾는 짧은 식이다. `\bfridge\b`는 "fridge"라는 낱말을 찾는다. PyBot은 사용자 문장을 이것으로 읽는다.
- **모듈과 중재자(arbiter)**: PyBot에서 답을 내는 단위가 모듈이다. 여러 모듈이 저마다 답 후보를 내면, 중재자 하나가 그중 하나를 고른다. 회의에서 여러 사람이 의견을 내고 사회자가 하나를 고르는 모습이다.
- **AST(Abstract Syntax Tree, 추상 구문 트리)**: 소스 코드를 문법 구조대로 나눈 나무 모양 자료다. 파이썬의 `ast` 모듈로 만들고, 코드를 실행하지 않고도 함수·`if`·호출을 셀 수 있다.
- **에이전트 스웜(agent swarm)**: 여러 AI 에이전트가 한 저장소에서 나눠 일하는 방식이다. PyBot의 README는 에이전트 1,000여 개가 5,000개 넘는 버전을 쓰고 평가했다고 적었다.

---

## 실측 환경

| 항목 | 값 |
|---|---|
| 대상 | PyPI `pybot-hf` 0.1.2 |
| 원본 커밋 | `24cbc0439e07` |
| 비교 | Python 3.13.18 표준 라이브러리 |
| 도구 | `ast`, `os`, `hashlib`(표준만) |
| 실행 | 4코어 컨테이너 |

PyPI에서 `PyBot`이라는 이름은 다른 프로젝트다. 그 패키지는 0.1 하나뿐인 IRC 봇이다. Hugging Face의 PyBot은 **`pybot-hf`**로 설치한다. 패키지 안의 `pybot.py`는 `bot/` 폴더가 저장소의 어느 커밋에서 왔는지를 `SOURCE_COMMIT`으로 적어 둔다.

표준 라이브러리에서는 `test`, `tests`, `idlelib`, `site-packages` 폴더를 뺐다. 그래도 표준 라이브러리는 PyBot보다 2.7배 크고(171만 6천여 줄), 성격도 다르다. 앱이 아니라 범용 라이브러리이고, 자동 생성한 코덱 파일도 들어 있다. 그래서 이 비교는 "사람이 쓴 코드 일반"과의 비교가 아니다. 숫자의 크기를 읽기 위한 기준점으로만 쓴다.

측정은 2026-12-11 07:58(KST)에 돌렸다. 본문에서 **실측**이라고 쓴 숫자는 모두 이 환경에서 나왔다.

---

## 1. PyBot은 한 줄에 어떻게 답하나

첫 번째 개념이다. **PyBot은 모듈 여러 개가 답 후보를 내고, 중재자가 그중 하나를 고른다.** 이 구조는 `bot/runtime.py` 맨 위의 설명에 적혀 있다.

```text
Every turn runs the modules in bot/modules/ in descending PRIORITY (default 0), then by
filename, in three phases:
```

세 단계를 그림으로 그리면 다음과 같다.

<svg viewBox="0 0 520 290" width="100%" role="img" aria-label="PyBot의 한 턴 흐름. 입력 한 줄이 들어오면 1단계 observe에서 모듈들이 기억만 갱신하고, 2단계 respond에서 모듈 97개가 답 후보를 낸다. 3단계 arbiter가 후보 중 하나를 고르면 그 답이 나가고 고른 모듈의 기억이 대화 기억으로 남는다. PRIORITY가 0 미만인 fallback 모듈 41개는 다른 후보가 없을 때만 답한다.">
  <style>
    .pb-h { font: 600 14px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #1e293b; }
    .pb-b { font: 600 13px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #1e293b; }
    .pb-s { font: 12px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #475569; }
    .pb-box { fill: #e0e7ff; stroke: #6366f1; stroke-width: 1.2; }
    .pb-end { fill: #dcfce7; stroke: #16a34a; stroke-width: 1.2; }
    .pb-ar { stroke: #334155; stroke-width: 1.5; }
  </style>
  <defs>
    <marker id="pb-m" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="#334155"/></marker>
  </defs>
  <rect x="0" y="0" width="520" height="290" rx="8" fill="#f8fafc"/>
  <text class="pb-h" x="260" y="26" text-anchor="middle">한 줄이 답이 되기까지 (bot/runtime.py)</text>
  <rect class="pb-end" x="20" y="50" width="130" height="56" rx="6"/>
  <text class="pb-b" x="85" y="74" text-anchor="middle">입력 한 줄</text>
  <text class="pb-s" x="85" y="94" text-anchor="middle">사용자 문장</text>
  <rect class="pb-box" x="195" y="50" width="130" height="56" rx="6"/>
  <text class="pb-b" x="260" y="74" text-anchor="middle">① observe</text>
  <text class="pb-s" x="260" y="94" text-anchor="middle">기억만 갱신</text>
  <rect class="pb-box" x="370" y="50" width="130" height="56" rx="6"/>
  <text class="pb-b" x="435" y="74" text-anchor="middle">② respond</text>
  <text class="pb-s" x="435" y="94" text-anchor="middle">모듈 97개가 후보</text>
  <rect class="pb-box" x="370" y="160" width="130" height="56" rx="6"/>
  <text class="pb-b" x="435" y="184" text-anchor="middle">③ arbiter</text>
  <text class="pb-s" x="435" y="204" text-anchor="middle">후보 중 하나</text>
  <rect class="pb-end" x="195" y="160" width="130" height="56" rx="6"/>
  <text class="pb-b" x="260" y="184" text-anchor="middle">답 한 줄</text>
  <text class="pb-s" x="260" y="204" text-anchor="middle">고른 쪽 기억이 남음</text>
  <line class="pb-ar" x1="150" y1="78" x2="194" y2="78" marker-end="url(#pb-m)"/>
  <line class="pb-ar" x1="325" y1="78" x2="369" y2="78" marker-end="url(#pb-m)"/>
  <line class="pb-ar" x1="435" y1="106" x2="435" y2="159" marker-end="url(#pb-m)"/>
  <line class="pb-ar" x1="370" y1="188" x2="326" y2="188" marker-end="url(#pb-m)"/>
  <text class="pb-s" x="20" y="252">PRIORITY 높은 순으로 후보가 오고, 0 미만(fallback)</text>
  <text class="pb-s" x="20" y="272">41개는 다른 후보가 없을 때만 답한다 (arbiter.py)</text>
</svg>

쉽게 풀면 이렇다. 사용자가 한 줄을 치면, 먼저 모든 모듈이 그 줄을 보고 기억(이름, 주제 등)을 갱신한다(①). 다음으로 각 모듈이 답 후보를 내거나 건너뛴다(②). 마지막으로 `arbiter.py`의 중재자가 후보 하나를 고른다(③). 중재자 설명에는 "answers only when nothing else does"라는 규칙이 있다. PRIORITY가 0 미만인 모듈(fallback)은 다른 후보가 없을 때만 답한다는 뜻이다.

### 직접 확인: 모듈은 몇 개이고 무엇을 하나

모듈 파일을 실행하지 않고 AST로 읽어, `PRIORITY` 값과 `respond` 함수가 있는지 셌다. 실측 출력의 앞부분이다.

```text
modules 109
respond 97
observe_only 4
answers_decl 11
```

읽는 법:

- `modules 109`: `bot/modules/`의 모듈 파일 수다(`__init__.py` 제외).
- `respond 97`: 그중 답 후보를 내는 함수가 있는 모듈이다. 그림의 ②단계에 참여한다.
- `observe_only 4`: 기억만 갱신하고 답은 내지 않는 모듈이다.
- `answers_decl 11`: 자기가 잘 아는 주제를 `ANSWERS`로 밝힌 모듈이다. 중재자는 주제가 맞는 쪽을 먼저 고른다.

PRIORITY가 0 미만인 모듈은 41개(37.6%)였다. 가장 높은 PRIORITY는 `understand`(10000), `intent`(9500), `safety`(9000) 순이었다. 문장을 이해하는 모듈과 안전 모듈이 맨 앞에 선다.

---

## 2. 설치와 크기: 모델 대신 코드 41MB

두 번째로 크기를 쟀다. 새 가상환경에 설치하는 시간을 세 번 쟀다(pip 캐시 없음).

```text
run1 install_s=1.4 bot_MB=41
run2 install_s=0.9 bot_MB=41
run3 install_s=1.0 bot_MB=41
```

읽는 법: 설치는 0.9~1.4초였다. PyPI 메타데이터에 의존 패키지가 하나도 없어서(`requires_dist` 비어 있음), 받는 것은 이 패키지 하나다. `bot_MB=41`은 설치된 `bot/` 폴더의 디스크 크기(MB)다. PyPI 메타데이터의 wheel 파일은 12,933,628바이트(약 12.9MB)다.

README는 네 부분과 모듈의 줄 수를 표로 적었다. 실제 파일의 줄 수와 대조했다.

```text
understanding  25,000  25,026  +0.1%
memory        109,000 109,319  +0.3%
knowledge     317,000 316,853  -0.0%
compose       104,000 104,287  +0.3%
modules        81,000  80,926  -0.1%
```

읽는 법: 가운데 열이 README의 숫자, 오른쪽 열이 실측이다. 차이는 모두 ±0.3% 안이었다. README 숫자는 반올림한 값으로 보면 맞다. 전체는 528개 파일, 636,551줄이었다.

가장 큰 부분은 `knowledge`(지식 베이스)다. README는 이것을 "Knowledge base: facts about the world, kept as data"라고 적었다. 실측에서도 `knowledge`의 50.1%가 데이터 줄이었다. 데이터 줄이란 모듈 맨 바깥에서 목록·사전·튜플·집합 리터럴을 변수에 넣는 문장이 차지하는 줄이다. 가장 긴 함수도 여기에 있었다. `knowledge/home_craft.py`의 `entries()`가 10,959줄이다.

---

## 3. 코드 63만 줄을 실행하지 않고 재기

세 번째 개념이다. **코드를 실행하지 않아도, AST로 바꾸면 "어떤 코드인가"를 셀 수 있다.** 파이썬 문서는 `ast.parse()`를 "Parse the source into an AST node."라고 설명한다. `compile()`에 AST만 달라는 플래그를 준 것과 같다고 적혀 있다. 코드를 실행하는 `exec()`는 부르지 않는다.

### 무엇을 셌나

- **정규식 패턴**: `re.compile("...")`, `re.search("...", ...)`처럼 `re` 함수에 문자열 리터럴을 바로 넘긴 호출. 서로 다른 패턴 수를 1천 줄당으로 나눴다.
- **`if` 문**: 갈림길의 수. 1천 줄당으로 나눴다.
- **주석 줄**: 공백을 빼고 `#`로 시작하는 줄의 비율.
- **데이터 줄**: 2장에서 설명한 리터럴 대입 문장의 줄 비율.
- **중복 함수**: 5줄 이상인 함수 중, 몸체의 AST가 다른 함수와 똑같은 것의 비율.

정규식 호출을 고르는 함수는 이렇다. 변수에 담아 넘긴 패턴은 세지 않으므로, 이 숫자는 최솟값이다.

```python
# re.xxx("...") 꼴만 센다
def re_pattern(n):
    f = n.func
    if not (isinstance(f, A)
            and f.attr in RE_FUNCS):
        return None
    v = f.value
    if getattr(v, "id", 0) != "re":
        return None
    if not n.args:
        return None
    a = n.args[0]
    if isinstance(a, C) and \
       isinstance(a.value, str):
        return a.value
    return None
```

중복 함수는 함수 몸체를 AST 문자열로 바꾼 뒤 해시로 비교했다. 변수 이름만 바꾼 복사본도 잡도록, 지역 이름을 지운 비교(`loose`)도 함께 했다.

```python
def body_key(fn, loose=False):
    body = fn.body
    if loose:  # 지역 이름 지우기
        body = [Blank().visit(
            copy.deepcopy(s))
            for s in body]
    text = "".join(
        ast.dump(s) for s in body)
    return hashlib.sha1(
        text.encode()).hexdigest()
```

전체 측정은 스크립트 하나로 돌렸다. 두 번 돌려 결과 파일이 같은지도 비교했다(시각을 적은 `env.txt` 말고는 같았다).

```bash
python3 -m venv v
v/bin/pip install pybot-hf==0.1.2
SP=v/lib/python3.13/site-packages
bash run_all.sh $SP/bot \
  /usr/local/lib/python3.13 \
  v/bin/pip
```

### 결과: 정규식은 27배, 복사는 더 적다

`summary.txt`의 실측 출력이다.

```text
              bot    stdlib
lines   636,551.0 1,716,091.0
re/1k        16.7       0.6
if/1k        54.3      56.0
data%        30.9       8.2
cmt%         24.0       6.0
dup%          0.2       3.5
loose%        0.3       4.4
fn_med       13.0       8.0
re ratio 27.3x
```

읽는 법:

- `re/1k`: 1천 줄당 서로 다른 정규식 패턴 수다. PyBot 16.7, 표준 라이브러리 0.6으로 27.3배(`re ratio`)다. PyBot 전체로는 서로 다른 패턴이 10,652개였다.
- `if/1k`: 1천 줄당 `if` 문 수다. 54.3과 56.0으로 거의 같다. 갈림길이 유난히 많은 코드는 아니었다.
- `cmt%`, `data%`: 주석 줄과 데이터 줄 비율이다. 둘 다 PyBot이 4배 안팎 높다.
- `dup%`, `loose%`: 몸체가 똑같은 함수의 비율이다. PyBot이 더 낮다.
- `fn_med`: 함수 길이의 중앙값(줄)이다. PyBot 13줄, 표준 라이브러리 8줄이다.

<svg viewBox="0 0 520 350" width="100%" role="img" aria-label="PyBot과 파이썬 표준 라이브러리의 정적 지표 비교 막대그래프. 1천 줄당 정규식 패턴은 16.7 대 0.6, 주석 줄 비율은 24.0% 대 6.0%, 데이터 줄 비율은 30.9% 대 8.2%, 1천 줄당 if 문은 54.3 대 56.0, 중복 함수 비율은 0.2% 대 3.5%다. 막대 길이는 줄마다 큰 값을 기준으로 그렸다.">
  <style>
    .pc-h { font: 600 14px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #1e293b; }
    .pc-b { font: 600 13px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #1e293b; }
    .pc-s { font: 12px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #475569; }
    .pc-v { font: 600 12px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #1e293b; }
    .pc-bot { fill: #6366f1; }
    .pc-std { fill: #cbd5e1; }
  </style>
  <rect x="0" y="0" width="520" height="350" rx="8" fill="#f8fafc"/>
  <text class="pc-h" x="260" y="26" text-anchor="middle">PyBot과 표준 라이브러리 (실측)</text>
  <rect class="pc-bot" x="190" y="38" width="12" height="12"/>
  <text class="pc-s" x="208" y="49">PyBot</text>
  <rect class="pc-std" x="270" y="38" width="12" height="12"/>
  <text class="pc-s" x="288" y="49">표준 라이브러리</text>
  <text class="pc-b" x="20" y="82">정규식 패턴</text>
  <text class="pc-s" x="20" y="98">1천 줄당</text>
  <rect class="pc-bot" x="190" y="68" width="230" height="14"/>
  <text class="pc-v" x="426" y="80">16.7</text>
  <rect class="pc-std" x="190" y="86" width="8.3" height="14"/>
  <text class="pc-v" x="204" y="98">0.6</text>
  <text class="pc-b" x="20" y="134">주석 줄</text>
  <text class="pc-s" x="20" y="150">전체 줄 대비 %</text>
  <rect class="pc-bot" x="190" y="120" width="230" height="14"/>
  <text class="pc-v" x="426" y="132">24.0</text>
  <rect class="pc-std" x="190" y="138" width="57.5" height="14"/>
  <text class="pc-v" x="253" y="150">6.0</text>
  <text class="pc-b" x="20" y="186">데이터 줄</text>
  <text class="pc-s" x="20" y="202">전체 줄 대비 %</text>
  <rect class="pc-bot" x="190" y="172" width="230" height="14"/>
  <text class="pc-v" x="426" y="184">30.9</text>
  <rect class="pc-std" x="190" y="190" width="61" height="14"/>
  <text class="pc-v" x="257" y="202">8.2</text>
  <text class="pc-b" x="20" y="238">if 문</text>
  <text class="pc-s" x="20" y="254">1천 줄당</text>
  <rect class="pc-bot" x="190" y="224" width="223" height="14"/>
  <text class="pc-v" x="419" y="236">54.3</text>
  <rect class="pc-std" x="190" y="242" width="230" height="14"/>
  <text class="pc-v" x="426" y="254">56.0</text>
  <text class="pc-b" x="20" y="290">중복 함수</text>
  <text class="pc-s" x="20" y="306">5줄 이상 함수 중 %</text>
  <rect class="pc-bot" x="190" y="276" width="13.1" height="14"/>
  <text class="pc-v" x="209" y="288">0.2</text>
  <rect class="pc-std" x="190" y="294" width="230" height="14"/>
  <text class="pc-v" x="426" y="306">3.5</text>
  <text class="pc-s" x="20" y="336">막대 길이는 줄마다 큰 값을 기준으로 그렸다.</text>
</svg>

정리하면, PyBot의 "규칙"은 `if`보다 **정규식과 데이터 목록**에 담겨 있다. 문장은 정규식으로 읽고, 답과 키워드는 데이터 목록에 둔다. 복사해 붙인 함수가 적은 것은 예상과 달랐다. 에이전트가 쓴 코드라 복사가 많을 것이라고 짐작했는데, 실측은 반대였다.

---

## 4. 주석 2,401줄이 적은 것: "예전에 이렇게 틀렸다"

주석 비율 24.0%는 무엇으로 채워졌을까. 주석을 읽다 보면 "was answered"라는 말이 계속 나온다. 이 문구가 든 주석 줄을 셌더니 PyBot은 2,401줄, 표준 라이브러리는 0줄이었다.

예를 하나 보자. 꿈 이야기에 답하는 `modules/dreams.py`의 주석과 그 아래 정규식이다(원문 그대로).

```text
# The house broken into is not the house on fire: "i dreamt my house got robbed" was answered with
# "A fire in a dream usually reads as worry about the place", which is a whole different scene.
A_BREAK_IN = re.compile(r"\b(?:robbed|robbery|burglar|burglars|burgled|intruder|break(?:ing)? in|"
                        r"broke in|broken into|house was broken)\b")
```

읽는 법: "집에 도둑이 든 꿈"이라는 말에 "불이 난 꿈"의 답을 했던 적이 있다. 그래서 도둑 관련 낱말을 따로 잡는 정규식 `A_BREAK_IN`을 새로 만들었다. 주석은 그 이유를 적은 것이다.

이런 주석이 정말 "틀린 답의 기록"인지 확인하려고, 2,401줄 중 20줄을 무작위로 뽑아(시드 20261211) 직접 읽었다. 20줄 모두 예전의 빗나간 답이나 불완전한 답을 적고 있었다. 두 가지를 옮긴다.

- `"my fridge stopped cooling" was answered with "let it cool on the worktop"` — 냉장고가 안 시원하다는 말에 "조리대에서 식히라"고 답했다(`knowledge/freshness.py`).
- `"how much light does a cactus need" was answered with how often to water it.` — 선인장 빛을 물었는데 물 주기를 답했다(`knowledge/garden.py`).

PyBot에서 틀린 답을 고친 방법은 위 예처럼 규칙을 하나 더 넣는 것이었다. 그 흔적이 주석 2,401줄과 정규식 1만여 개로 남았다. 실패 사례가 주석에만 있고 자동 테스트가 아니라는 점은 아쉽다. 설치된 패키지에는 테스트 파일이 없다(측정에서 `test` 폴더를 뺀 것과 별개로, `bot/` 안에 테스트 폴더 자체가 없다). 저장소에 테스트가 있는지는 확인하지 않았다.

---

## 5. 대조 실험: 검출기가 제대로 세나

"PyBot은 중복 함수가 적다"는 결론에는 다른 설명이 있을 수 있다. 검출기가 둔해서 못 잡았을 수도 있다. 그래서 **결과를 알고 있는 코드를 넣어** 검출기를 시험했다.

`understanding` 폴더를 복사하고 파일 하나를 넣었다. 그 파일에는 몸체가 같은 함수 두 개(`a`, `b`), 변수 이름만 바꾼 복사본 하나(`c`), `re` 호출 세 개(서로 다른 패턴 2개)가 있다. 실측 출력이다.

```text
== before
  re_calls    330
  re_patterns 313
  dup_funcs   0
  dup_groups  0
  dup_loose   0
  dup_pct     0.0
== after
  re_calls    333
  re_patterns 315
  dup_funcs   2
  dup_groups  1
  dup_loose   3
  dup_pct     0.4
```

읽는 법: `re_calls`는 3, `re_patterns`는 2 늘었다. 넣은 그대로다. 똑같은 함수(`dup_funcs`)는 `a`, `b` 두 개를 잡았다. 이름을 지운 비교(`dup_loose`)는 `c`까지 세 개를 잡았다. 검출기는 넣은 만큼 정확히 셌다. 그러니 PyBot의 낮은 중복률은 검출기 탓이 아니다.

다만 이 검출기는 **몸체 전체가 같은 함수**만 잡는다. 함수 안의 몇 줄만 비슷한 경우는 세지 않는다. "부분 복사도 적다"는 말은 이 실측으로는 할 수 없다.

---

## 6. 실무에서 가져갈 것

PyBot을 쓰려는 사람보다, 규칙과 LLM 사이에서 고민하는 사람에게 쓸모 있는 숫자다.

- **규칙은 설명이 된다.** README에 따르면 `-v` 옵션은 답마다 그 답을 낸 모듈과 걸린 시간을 보여 준다. 답이 틀리면 어느 모듈의 어느 규칙인지 바로 찾을 수 있다. LLM은 답이 가중치에서 나오므로 이렇게 파일과 줄을 짚을 수 없다. 이 옵션은 실행하지 못해 확인하지 않았다.
- **규칙은 틀린 사례마다 자란다.** 이 글의 실측으로는 정규식 1만 652개, "was answered" 주석 2,401줄이 쌓였다. 규칙 기반을 고를 때는 이 유지 비용을 함께 계산해야 한다.
- **실패 사례는 테스트로 남겨야 한다.** 주석으로 남긴 실패 사례는 다시 깨져도 아무도 모른다. 주석 하나하나가 회귀 테스트 후보다. 입력 문장과 "이 답이 나오면 안 된다"를 짝으로 적으면 된다.
- **품질 숫자는 측정 방법과 함께 읽는다.** README는 SmolTalkBench 승률이 0%에서 26%로 올랐다고 적었다. 이 승률은 "where an LLM judge compares each reply with a reference answer" 방식이다. LLM 심판의 판정이므로, [LLM 평가 점수의 오차 막대]({% post_url 2026-12-05-llm-eval-error-bars-paired-sample-size %}) 글에서 다룬 표본 크기와 오차를 함께 봐야 한다. 이 글에서는 승률을 재현하지 않았다.

### 오늘 해 볼 수 있는 것

- [ ] `pip install pybot-hf`로 설치하고 `pybot -v`로 답마다 어느 모듈이 답했는지 본다(실행이 허용된 환경에서).
- [ ] 이 글의 `codestats.py`를 내 프로젝트에 돌려 정규식 밀도와 주석 비율을 잰다.
- [ ] 우리 코드의 주석 중 "예전에 이렇게 틀렸다"를 적은 것을 찾아 테스트로 옮긴다.
- [ ] 규칙 기반 기능의 정규식·키워드 목록 크기를 분기마다 재서 늘어나는 속도를 본다.

---

## 측정 안 한 것

- **대화 품질, 응답 시간, 시작 시간.** README는 "PyBot takes a few seconds to start"와 "about a second to reply"라고 적었다. 이 컨테이너에서는 `pybot` 실행이 자동 모드 권한 검사에서 거부돼 재지 못했다.
- **SmolTalkBench 승률.** 재현하지 않았다.
- **GitHub 저장소의 다른 파일.** 이 세션의 GitHub 접근은 블로그 저장소로 한정돼 있다. 그래서 PyPI 패키지 안의 파일만 분석했다. 원본 커밋은 `24cbc0439e07`이다.

---

## 마치며

PyBot은 "LLM 없이 어디까지 가나"를 보여 주는 실험이다. 코드를 재 보니 그 답의 모양이 보였다. 문장은 정규식 1만여 개로 읽고, 지식은 데이터 목록으로 쌓고, 틀릴 때마다 규칙과 주석이 하나씩 늘었다. 에이전트 1,000여 개가 쓴 코드인데도 똑같은 함수 복사는 표준 라이브러리보다 적었다.

규칙 기반은 설명할 수 있고 의존성이 없다. 대신 실패 사례 하나가 규칙 하나가 된다. 어느 쪽을 고르든, 실패 사례를 테스트로 남기는 습관은 같다.

---

## 더 깊이 알고 싶다면

- **`ast.literal_eval()`과 신뢰할 수 없는 코드.** 모듈의 `PRIORITY` 값은 `ast.literal_eval()`로 읽었다. 파이썬 문서는 이 함수가 "specifically designed not to execute Python code"라고 하면서도, 작은 입력으로 메모리나 C 스택을 소진시킬 수 있어 "Calling it on untrusted data is thus not recommended."라고 적는다. 받은 코드를 분석할 때는 별도 프로세스와 시간 제한을 두는 편이 안전하다.
- **정규식 개수를 최솟값으로 본 이유.** 변수에 담은 패턴(`re.compile(PAT)`)과 문자열을 이어 붙여 만든 패턴(`r"\b(?:" + ... + ")"`)은 세지 않았다. 실제 PyBot 코드에 둘 다 있다. `modules/answers.py`의 `HOW_TO = re.compile(_HOW_TO_SHAPES)`가 전자, `understanding/breeds.py`의 `BREED_RE`가 후자의 예다.
- **AST 중복 비교의 한계.** `ast.dump()` 문자열이 같아야 같다고 본다. 문장 순서만 바뀐 함수나 함수의 일부만 같은 경우는 잡지 못한다. 부분 중복까지 보려면 토큰 단위로 비교하는 복사 검출 도구가 필요하다.
- **중재자의 규칙.** `bot/modules/arbiter.py`는 5,532줄이고, 맨 위 설명에 "the specialist beats the generalist" 같은 선택 규칙을 적어 두었다. 주제를 밝힌 모듈(`ANSWERS`)이 일반 모듈보다 먼저 뽑힌다.

## 참고 자료

- [huggingface/pybot (GitHub)](https://github.com/huggingface/pybot) — 2026-11-12 생성, Apache-2.0, 2026-12-11 기준 별 1,324개(GitHub API)
- [pybot-hf (PyPI)](https://pypi.org/project/pybot-hf/) — 0.1.2(2026-11-18 업로드), README의 줄 수 표·SmolTalkBench 승률·명령 옵션
- [PyBot (PyPI, 다른 프로젝트)](https://pypi.org/project/PyBot/) — 같은 이름의 IRC 봇 0.1, 이름 혼동 주의
- [Python 문서, `ast`](https://docs.python.org/3/library/ast.html) — `ast.parse()`, `ast.literal_eval()`의 설명과 경고

## 부록: 실측 파일

| 파일 | 역할 |
|---|---|
| `codestats.py` | 줄·정규식·if·주석·데이터·중복 세기 |
| `summary.py` | 1천 줄당 값·비율 계산 |
| `modinfo.py` | 모듈 PRIORITY·hook 세기 |
| `bigfn.py` | 가장 긴 함수 |
| `control.sh` | 검출기 대조 실험(5장) |
| `install.sh` | 설치 시간 3회 |
| `sample_answered.py` | "was answered" 무작위 20줄 |
| `run_all.sh` | 전체 실측을 한 번에 |
