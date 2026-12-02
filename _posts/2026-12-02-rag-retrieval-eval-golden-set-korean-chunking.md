---
title: "RAG 검색 품질을 테스트로 고정하기 — 골든셋·Recall@k·MRR로 한국어 청킹과 토크나이저 비교"
excerpt: "같은 글 6편, 같은 질문 34개인데 검색 설정만 바꾸자 Recall@5가 0.29에서 0.88까지 벌어졌습니다. 이 블로그의 글로 미니 RAG 검색기를 만들고, 청크 크기·겹침·한국어 토크나이저를 하나씩 바꿔 골든셋으로 잰 결과와, 그 지표를 pytest 회귀 테스트로 묶는 순서를 정리합니다."
categories: [AI]
tags: [RAG, LLM평가, 골든셋, Recall, MRR, BM25, 청킹, 한국어토크나이저, 회귀테스트, pytest]
permalink: /ai/rag-retrieval-eval-golden-set-korean-chunking/
toc: true
toc_sticky: true
date: 2026-12-02 15:00:00 +0900
---

## 들어가며: 검색이 틀리면 LLM은 그럴듯하게 틀린다

RAG(Retrieval-Augmented Generation)는 질문이 들어오면 문서 더미에서 관련 조각(청크)을 찾아 LLM에게 함께 건넨다. 용어 자체는 [예전 글]({% post_url 2025-03-14-LLME %})에서 정리했다. 이번 글은 그다음 질문을 다룬다. **검색이 제대로 찾고 있는지 어떻게 재고, 어떻게 계속 지키는가.**

이 질문이 중요한 이유는 단순하다. 정답이 들어 있는 청크를 못 찾으면 LLM은 근거 없이 답하거나, 엉뚱한 청크를 근거로 **그럴듯하게** 틀린다. 생성 단계에서 아무리 프롬프트를 다듬어도 검색이 놓친 정보는 되살아나지 않는다.

그래서 이 블로그의 최근 글 6편을 문서로 쓰는 미니 검색기를 만들고, 사용자가 칠 법한 질문 34개에 정답 근거를 붙였다. 그리고 검색 설정만 바꿔 가며 같은 질문을 다시 던졌다.

| 설정 (청킹 × 토크나이저) | Recall@5 | MRR@10 |
|---|---:|---:|
| 고정 200자 × 공백 단어 | **0.29** | 0.23 |
| 고정 500자 × 공백 단어 | 0.44 | 0.39 |
| 고정 500자 × 문자 2-gram | 0.71 | 0.49 |
| 섹션(##·###) 단위 × 공백 단어 | 0.71 | 0.55 |
| 섹션 단위 × 문자 2-gram | **0.88** | **0.70** |

> **핵심** — 문서도, 질문도, 검색 알고리즘(BM25)도 그대로다. 바꾼 것은 **어디서 자르는가**와 **한국어를 어떤 단위로 쪼개는가** 두 가지뿐이다. 그런데 34문항 중 정답 청크를 상위 5개 안에 가져온 수가 10개에서 30개로 늘었다.

이 글은 다음 순서로 진행한다.

1. **검색만 떼어서 테스트한다** — 골든셋 형식과 정답 판정 규칙
2. **지표 세 개** — Hit@1, Recall@k, MRR이 각각 무엇을 말하는가
3. **설정 21개 실측** — 청크 크기·겹침·제목 접두어·토크나이저
4. **남은 실패 4건** — 어휘 검색이 못 넘는 벽
5. **골든셋이 먼저 잡은 전처리 버그**
6. **pytest 회귀 테스트로 고정하기**

## 실측 환경

| 항목 | 값 |
|------|-----|
| 런타임 | Python 3.13.18, pytest 9.1.1 (외부 검색 라이브러리 없이 직접 구현) |
| 문서 | 이 블로그 2026-11-27 ~ 12-02 글 6편, 전처리 후 106,666자 |
| 검색 | BM25 (`k1=1.2`, `b=0.75`, Lucene식 IDF) |
| 질문 | 34개 (글마다 5~6개), 본문 문장을 그대로 베끼지 않고 사용자 말투로 작성 |
| 판정 | 정답 근거 문자열이 **통째로** 들어 있는 청크를 정답 청크로 본다 |
| 측정하지 않은 것 | 임베딩(벡터) 검색, 리랭커, LLM 답변 품질 — 언급할 때는 "측정 안 함"으로 표시 |

본문에서 숫자로 적은 결과는 모두 이 환경의 실측값이다. BM25의 기본값은 Apache Lucene `BM25Similarity`의 기본 생성자와 같게 맞췄다(`k1 = 1.2`, `b = 0.75`, IDF는 `log(1 + (N − n + 0.5)/(n + 0.5))`).

---

## 1. 검색만 떼어서 테스트한다

RAG의 품질 문제는 보통 "답이 이상하다"로 보고된다. 하지만 그 답이 이상한 이유는 두 갈래다. **검색이 근거를 못 가져왔거나**, **근거는 가져왔는데 생성이 잘못 썼거나**. 둘을 한 번에 보면 원인이 섞인다. 그래서 검색을 먼저 떼어서 잰다.

<figure style="margin:1.6em 0">
<svg viewBox="0 0 780 214" width="100%" role="img" aria-label="검색 평가 흐름: 골든셋 질문을 검색기(전처리, 청킹, 토큰화, BM25)에 넣어 상위 5개 청크를 받고, 정답 근거 문자열이 청크 안에 있는지 판정해 Recall@5와 MRR을 계산한다. 이 값을 기준선과 비교하는 pytest가 회귀를 잡고, 설정을 하나만 바꿔 다시 잰다.">
  <defs>
    <marker id="rg-ar" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
      <path d="M0,0 L10,5 L0,10 z" fill="#334155"/>
    </marker>
    <style>
      .rg-n { font: 13px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #1e293b; font-weight: 600; }
      .rg-e { font: 11px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #64748b; }
      .rg-c { font: 11px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #3730a3; }
      .rg-box { fill: #eef2ff; stroke: #c7d2fe; stroke-width: 1.5; }
      .rg-chip { fill: #ffffff; stroke: #c7d2fe; stroke-width: 1; }
      .rg-ok { fill: #f0fdf4; stroke: #bbf7d0; stroke-width: 1.5; }
      .rg-ln { stroke: #334155; stroke-width: 1.6; fill: none; }
      .rg-dash { stroke: #6366f1; stroke-width: 1.4; fill: none; stroke-dasharray: 5 4; }
    </style>
  </defs>
  <rect class="rg-box" x="14" y="24" width="122" height="62" rx="9"/>
  <text class="rg-n" x="75" y="50" text-anchor="middle">골든셋</text>
  <text class="rg-e" x="75" y="70" text-anchor="middle">질문 + 근거 문자열</text>
  <rect class="rg-box" x="172" y="14" width="262" height="82" rx="9"/>
  <text class="rg-n" x="303" y="36" text-anchor="middle">검색기</text>
  <rect class="rg-chip" x="182" y="50" width="56" height="30" rx="6"/>
  <text class="rg-c" x="210" y="69" text-anchor="middle">전처리</text>
  <rect class="rg-chip" x="245" y="50" width="56" height="30" rx="6"/>
  <text class="rg-c" x="273" y="69" text-anchor="middle">청킹</text>
  <rect class="rg-chip" x="308" y="50" width="56" height="30" rx="6"/>
  <text class="rg-c" x="336" y="69" text-anchor="middle">토큰화</text>
  <rect class="rg-chip" x="371" y="50" width="56" height="30" rx="6"/>
  <text class="rg-c" x="399" y="69" text-anchor="middle">BM25</text>
  <rect class="rg-box" x="470" y="24" width="102" height="62" rx="9"/>
  <text class="rg-n" x="521" y="50" text-anchor="middle">상위 5개</text>
  <text class="rg-e" x="521" y="70" text-anchor="middle">청크</text>
  <rect class="rg-box" x="608" y="24" width="158" height="62" rx="9"/>
  <text class="rg-n" x="687" y="50" text-anchor="middle">판정</text>
  <text class="rg-e" x="687" y="70" text-anchor="middle">근거가 청크 안에 있나</text>
  <line class="rg-ln" x1="136" y1="55" x2="165" y2="55" marker-end="url(#rg-ar)"/>
  <line class="rg-ln" x1="434" y1="55" x2="463" y2="55" marker-end="url(#rg-ar)"/>
  <line class="rg-ln" x1="572" y1="55" x2="601" y2="55" marker-end="url(#rg-ar)"/>
  <rect class="rg-ok" x="608" y="130" width="158" height="54" rx="9"/>
  <text class="rg-n" x="687" y="153" text-anchor="middle">Recall@5 · MRR</text>
  <text class="rg-e" x="687" y="172" text-anchor="middle">문항별 순위도 남긴다</text>
  <rect class="rg-ok" x="350" y="130" width="214" height="54" rx="9"/>
  <text class="rg-n" x="457" y="153" text-anchor="middle">pytest 회귀 테스트</text>
  <text class="rg-e" x="457" y="172" text-anchor="middle">기준선보다 0.03 넘게 떨어지면 실패</text>
  <line class="rg-ln" x1="687" y1="86" x2="687" y2="123" marker-end="url(#rg-ar)"/>
  <line class="rg-ln" x1="608" y1="157" x2="571" y2="157" marker-end="url(#rg-ar)"/>
  <path class="rg-dash" d="M350,157 L303,157 L303,103" marker-end="url(#rg-ar)"/>
  <text class="rg-e" x="160" y="150">설정은 한 번에 하나만</text>
  <text class="rg-e" x="160" y="166">바꾸고 다시 잰다</text>
</svg>
<figcaption style="text-align:center;font-size:0.85em;color:#64748b">검색 평가 루프. 생성(LLM 답변)은 이 루프 밖에서 따로 잰다.</figcaption>
</figure>

### 골든셋 한 줄의 형식

골든셋은 "질문 → 정답이 있어야 할 곳"의 목록이다. 이번 실측에서는 한 줄을 이렇게 적었다.

```python
dict(id="DNS-3", doc="2026-12-01",
     q="쿠버네티스 파드에서 외부 도메인 하나 조회하면 질의가 몇 번 나가?",
     key="**최대 8번**")
```

- `q` — 본문 문장을 복사하지 않고 **사용자가 실제로 칠 말투**로 적는다. 본문과 같은 단어로 물으면 어떤 검색기든 잘 나오고, 측정이 의미를 잃는다.
- `key` — 정답의 **근거 문자열**. 본문에서 그대로 가져온 짧은 구절이다.
- 판정 — 검색된 청크 안에 `key`가 **통째로** 들어 있으면 정답 청크다.

정답을 "청크 번호"가 아니라 **근거 문자열**로 적은 데에는 이유가 있다. 청크 번호로 라벨을 달면 청크 크기를 바꿀 때마다 라벨을 전부 다시 달아야 한다. 근거 문자열은 청크를 어떻게 자르든 그대로 쓸 수 있다. 덤으로, 근거가 청크 경계에 걸려 **두 청크로 쪼개진 경우**도 자동으로 잡힌다. 어느 청크에도 통째로 들어 있지 않으면 그 질문은 검색 이전에 이미 실패다.

> **주의** — `key`는 코퍼스 전체에서 **딱 한 번만** 등장해야 한다. 두 번 나오면 엉뚱한 곳을 찾아도 정답으로 판정된다. 이번 실측에서도 처음 고른 key 하나가 본문과 요약 절에 두 번 나와서 앞뒤 문맥을 붙여 고쳤다. 이 검사는 평가를 돌리기 전에 스크립트로 한다(5절에서 이 검사가 버그를 하나 더 잡는다).

---

## 2. 지표 세 개: 무엇을 말하는가

질문 하나마다 "정답 청크가 몇 등에 나왔는가"만 기록하면 지표는 전부 그 순위에서 나온다.

| 지표 | 계산 | 답하는 질문 |
|---|---|---|
| **Hit@1** | 1등이 정답 청크인 질문의 비율 | 첫 번째 결과만 쓰는 시스템이면 몇 번 맞나 |
| **Recall@k** | 정답 청크가 상위 k개 안에 든 질문의 비율 | LLM에게 k개를 넘길 때 근거가 포함되나 |
| **MRR@10** | 질문마다 `1 / 정답 순위`(10등 밖이면 0)의 평균 | 정답이 위쪽에 있나, 간신히 걸쳤나 |

예를 들어 질문 3개의 정답 순위가 1등, 4등, 없음이면 Hit@1 = 1/3, Recall@5 = 2/3, MRR = (1 + 0.25 + 0) / 3 = 0.42다.

이번 골든셋은 질문마다 정답 근거가 하나뿐이라 Recall@k와 Hit@k가 같은 값이 된다. 정답이 여러 청크에 흩어진 질문(예: "TIME_WAIT 처방을 모두 알려줘")을 넣으면 Recall@k는 "필요한 근거 중 몇 개를 가져왔나"로 의미가 바뀐다. 처음에는 **정답이 한 곳인 질문**으로 시작하는 편이 판정이 깔끔하다.

> **실무** — RAG에서는 Recall@k가 가장 먼저 볼 지표다. LLM은 상위 k개를 한꺼번에 읽기 때문에 정답이 1등인지 4등인지보다 **k개 안에 있는지**가 답변 품질을 먼저 가른다. MRR은 k를 줄일 수 있는지 판단할 때 본다.

---

## 3. 실측: 설정 21개를 같은 골든셋으로 재다

청킹 7가지 × 토크나이저 3가지 = 21개 설정을 돌렸다. 표의 칸은 `Recall@5 / MRR@10`이다.

| 청킹 | 청크 수 | 평균 길이 | 공백 단어 | 문자 2-gram | 단어+2-gram |
|---|---:|---:|---:|---:|---:|
| 고정 200자 | 536 | 199자 | 0.29&nbsp;/&nbsp;0.23 | 0.53&nbsp;/&nbsp;0.35 | 0.47&nbsp;/&nbsp;0.30 |
| 고정 500자 | 216 | 494자 | 0.44&nbsp;/&nbsp;0.39 | 0.71&nbsp;/&nbsp;0.49 | 0.68&nbsp;/&nbsp;0.44 |
| 고정 500자 + 100자 겹침 | 269 | 494자 | 0.47&nbsp;/&nbsp;0.38 | 0.65&nbsp;/&nbsp;0.46 | 0.62&nbsp;/&nbsp;0.44 |
| 고정 1000자 | 109 | 979자 | 0.59&nbsp;/&nbsp;0.48 | 0.79&nbsp;/&nbsp;0.57 | 0.76&nbsp;/&nbsp;0.56 |
| 고정 2000자 | 57 | 1,871자 | 0.68&nbsp;/&nbsp;0.56 | 0.76&nbsp;/&nbsp;0.62 | 0.79&nbsp;/&nbsp;0.64 |
| **섹션(##·###)** | 183 | 582자 | 0.71&nbsp;/&nbsp;0.55 | **0.88&nbsp;/&nbsp;0.70** | **0.88&nbsp;/&nbsp;0.70** |
| 섹션 + 제목 접두어 | 183 | 582자 | 0.74&nbsp;/&nbsp;0.53 | 0.88&nbsp;/&nbsp;0.68 | 0.85&nbsp;/&nbsp;0.69 |

<figure style="margin:1.6em 0">
<svg viewBox="0 0 780 366" width="100%" role="img" aria-label="청킹 방식 7가지와 토크나이저 2가지 조합별 Recall@5 막대 그래프. 섹션 단위 청킹에 문자 2-gram을 쓴 조합이 0.88로 가장 높고, 고정 200자에 공백 단어가 0.29로 가장 낮다.">
<style>.rc-l{font:12.5px -apple-system,"Segoe UI","Noto Sans KR",sans-serif;fill:#1e293b}.rc-v{font:11px -apple-system,"Segoe UI","Noto Sans KR",sans-serif;fill:#334155}.rc-s{font:11px -apple-system,"Segoe UI","Noto Sans KR",sans-serif;fill:#64748b}.rc-g{stroke:#e2e8f0;stroke-width:1}</style>
<line class="rc-g" x1="190" y1="38" x2="190" y2="326"/>
<text class="rc-s" x="190" y="342" text-anchor="middle">0.00</text>
<line class="rc-g" x1="300" y1="38" x2="300" y2="326"/>
<text class="rc-s" x="300" y="342" text-anchor="middle">0.25</text>
<line class="rc-g" x1="410" y1="38" x2="410" y2="326"/>
<text class="rc-s" x="410" y="342" text-anchor="middle">0.50</text>
<line class="rc-g" x1="520" y1="38" x2="520" y2="326"/>
<text class="rc-s" x="520" y="342" text-anchor="middle">0.75</text>
<line class="rc-g" x1="630" y1="38" x2="630" y2="326"/>
<text class="rc-s" x="630" y="342" text-anchor="middle">1.00</text>
<text class="rc-l" x="178" y="62" text-anchor="end">고정 200자</text>
<text class="rc-s" x="178" y="76" text-anchor="end">top-5 ≈ 995자</text>
<rect x="190" y="50" width="129.4" height="12" rx="2" fill="#cbd5e1"/>
<text class="rc-v" x="325.4" y="60">0.29</text>
<rect x="190" y="64" width="232.9" height="12" rx="2" fill="#6366f1"/>
<text class="rc-v" x="428.9" y="74">0.53</text>
<text class="rc-l" x="178" y="102" text-anchor="end">고정 500자</text>
<text class="rc-s" x="178" y="116" text-anchor="end">top-5 ≈ 2,469자</text>
<rect x="190" y="90" width="194.1" height="12" rx="2" fill="#cbd5e1"/>
<text class="rc-v" x="390.1" y="100">0.44</text>
<rect x="190" y="104" width="310.6" height="12" rx="2" fill="#6366f1"/>
<text class="rc-v" x="506.6" y="114">0.71</text>
<text class="rc-l" x="178" y="142" text-anchor="end">고정 500자+100 겹침</text>
<text class="rc-s" x="178" y="156" text-anchor="end">top-5 ≈ 2,471자</text>
<rect x="190" y="130" width="207.1" height="12" rx="2" fill="#cbd5e1"/>
<text class="rc-v" x="403.1" y="140">0.47</text>
<rect x="190" y="144" width="284.7" height="12" rx="2" fill="#6366f1"/>
<text class="rc-v" x="480.7" y="154">0.65</text>
<text class="rc-l" x="178" y="182" text-anchor="end">고정 1000자</text>
<text class="rc-s" x="178" y="196" text-anchor="end">top-5 ≈ 4,893자</text>
<rect x="190" y="170" width="258.8" height="12" rx="2" fill="#cbd5e1"/>
<text class="rc-v" x="454.8" y="180">0.59</text>
<rect x="190" y="184" width="349.4" height="12" rx="2" fill="#6366f1"/>
<text class="rc-v" x="545.4" y="194">0.79</text>
<text class="rc-l" x="178" y="222" text-anchor="end">고정 2000자</text>
<text class="rc-s" x="178" y="236" text-anchor="end">top-5 ≈ 9,357자</text>
<rect x="190" y="210" width="297.6" height="12" rx="2" fill="#cbd5e1"/>
<text class="rc-v" x="493.6" y="220">0.68</text>
<rect x="190" y="224" width="336.5" height="12" rx="2" fill="#6366f1"/>
<text class="rc-v" x="532.5" y="234">0.76</text>
<text class="rc-l" x="178" y="262" text-anchor="end" font-weight="700">섹션(##/###)</text>
<text class="rc-s" x="178" y="276" text-anchor="end">top-5 ≈ 2,910자</text>
<rect x="190" y="250" width="310.6" height="12" rx="2" fill="#cbd5e1"/>
<text class="rc-v" x="506.6" y="260">0.71</text>
<rect x="190" y="264" width="388.2" height="12" rx="2" fill="#6366f1"/>
<text class="rc-v" x="584.2" y="274">0.88</text>
<text class="rc-l" x="178" y="302" text-anchor="end">섹션+제목 접두어</text>
<text class="rc-s" x="178" y="316" text-anchor="end">top-5 ≈ 2,910자</text>
<rect x="190" y="290" width="323.5" height="12" rx="2" fill="#cbd5e1"/>
<text class="rc-v" x="519.5" y="300">0.74</text>
<rect x="190" y="304" width="388.2" height="12" rx="2" fill="#6366f1"/>
<text class="rc-v" x="584.2" y="314">0.88</text>
<rect x="190" y="14" width="14" height="10" rx="2" fill="#cbd5e1"/><text class="rc-v" x="210" y="23">공백 단어 토큰</text>
<rect x="320" y="14" width="14" height="10" rx="2" fill="#6366f1"/><text class="rc-v" x="340" y="23">문자 2-gram 토큰</text>
<text class="rc-s" x="630" y="23" text-anchor="end">Recall@5 (34문항)</text>
</svg>
<figcaption style="text-align:center;font-size:0.85em;color:#64748b">Recall@5 (34문항). 왼쪽 회색 글씨는 상위 5개 청크를 합친 대략의 글자 수 — LLM이 매 질문마다 읽어야 하는 분량이다.</figcaption>
</figure>

표에서 읽히는 것은 네 가지다.

### 3.1 한국어는 공백으로 자르면 안 맞는다

모든 청킹 방식에서 **문자 2-gram이 공백 단어보다 높았다.** 섹션 청킹 기준으로 Recall@5가 0.71에서 0.88로 올랐다.

이유는 조사와 어미다. 공백으로 자르면 `커넥션을`, `커넥션이`, `커넥션`이 서로 다른 단어가 된다. 질문은 "커넥션을 몇 개까지 열어"인데 본문은 "연결을 하나 더 여는"이나 "connections"라고 쓰면, 겹치는 단어는 거의 없다. 같은 문장을 두 방식으로 쪼개면 이렇다.

```text
공백 단어   : ['플레이라이트는', '요소가', '멈췄다고']
문자 2-gram : ['플레', '레이', '이라', '라이', '이트', '트는', '요소', '소가', '멈췄', '췄다', '다고']
```

2-gram은 `요소가`와 `요소를`이 `요소`라는 조각을 공유하게 만든다. 형태소 분석기 없이도 어간이 대충 맞는다. 섹션 청킹에서 두 토크나이저를 문항별로 비교하면 **34문항 중 6개가 상위 5위 안으로 들어왔고, 밖으로 밀려난 문항은 0개**였다(부호 검정 기준 p ≈ 0.03).

> **실무** — 실제 서비스라면 2-gram보다 형태소 분석기를 먼저 검토한다. Elasticsearch의 nori 플러그인은 mecab-ko-dic 사전으로 한국어 형태소 분석을 한다. 다만 어느 쪽이든 **"우리 질문에서 실제로 나아지는가"**는 같은 골든셋으로 재야 한다. 이번 실측은 nori를 돌리지 않았다.

### 3.2 청크가 클수록 Recall이 오르지만, 그 값은 공짜가 아니다

고정 길이 청킹에서는 청크가 커질수록 Recall@5가 올랐다(공백 단어 기준 200자 0.29 → 2000자 0.68). 당연하다. 상위 5개가 덮는 글자 수 자체가 늘기 때문이다. 200자 청크 5개는 약 1,000자, 2000자 청크 5개는 약 9,400자로 코퍼스의 9%를 한 번에 가져온다.

그래서 **Recall은 "가져온 분량"과 함께 읽어야 한다.** 섹션 청킹은 상위 5개가 약 2,900자인데 2000자 고정 청킹(약 9,400자)보다 Recall이 높았다. LLM이 읽어야 할 분량을 3분의 1로 줄이면서 더 많이 맞힌 셈이다. 섹션 경계는 글쓴이가 이미 "한 주제가 끝나는 곳"에 그어 둔 선이기 때문이다.

### 3.3 겹침(overlap)은 쪼개짐을 없앴지만 Recall은 내렸다

고정 500자 청킹은 근거 문자열 하나가 청크 경계에 걸려 쪼개졌다. 100자 겹침을 넣자 쪼개짐은 0건이 됐다. 그런데 문자 2-gram 기준 Recall@5는 **0.71에서 0.65로 내려갔다.** 문항별로 보면 2개를 새로 맞히고 4개를 놓쳤다.

| 문항 | 겹침 없음 | 100자 겹침 |
|---|:---:|:---:|
| HTTP/3 연결은 왕복 몇 번 만에 맺어져? | 10위 밖 | **3위** |
| 재시도 옵션 켜면 서버가 실제로 받은 요청은 몇 번? | 9위 | **1위** |
| 플레이라이트는 요소가 멈췄다고 언제 판단하나요 | 5위 | 10위 밖 |
| 존재하지 않는 도메인이라는 응답은 얼마나 캐시되나요 | 2위 | 10위 밖 |
| DNS 전환 며칠 전에 TTL을 낮춰 둬야 해? | 1위 | 6위 |
| 결정표 조합이 너무 많을 때 줄이는 방법 | 5위 | 7위 |

겹침은 같은 문장을 두 청크에 넣는다. 그러면 비슷한 청크끼리 상위 5개 자리를 나눠 갖고, 정답 청크가 그 뒤로 밀리는 경우가 생긴다. 34문항에서 2건 차이는 통계적으로 의미 있는 차이라고 하기 어렵다. 하지만 **"겹침을 넣으면 좋아진다"는 직관이 이 데이터에서는 성립하지 않았다**는 것만은 분명하다. 그래서 잰다.

### 3.4 제목을 앞에 붙이는 것만으로는 달라지지 않았다

청크 앞에 `글 제목 > 섹션 제목`을 붙인 변형은 문자 2-gram 기준 Recall@5가 같았고(0.88), MRR은 조금 낮았다(0.70 → 0.68). 이번 실패 원인은 "어느 글인지 못 찾는 것"이 아니라 "같은 글 안에서 표현이 다른 것"이었기 때문이다(4절).

Anthropic의 *Contextual Retrieval* 글은 비슷해 보이지만 다른 방법을 쓴다. 제목을 붙이는 대신 **LLM이 청크마다 50~100토큰 분량의 맥락 설명을 만들어** 임베딩과 BM25 인덱스 앞에 붙인다. 그 글은 이 방법으로 상위 20개 기준 검색 실패율(1 − Recall@20)이 임베딩만 쓸 때 35%, BM25를 함께 쓰면 49%, 리랭킹까지 더하면 67% 줄었다고 보고한다. 이번 실측은 그 방법을 돌리지 않았다. 다만 **제목만 붙이는 것과 청크별 맥락을 생성하는 것은 다른 실험**이라는 점은 구분해 둔다.

---

## 4. 남은 실패 4건: 어휘 검색이 못 넘는 벽

가장 좋은 설정(섹션 × 문자 2-gram)에서도 4문항이 상위 5위 밖이었다.

| 문항 | 질문의 표현 | 본문의 표현 | 정답 순위 |
|---|---|---|:---:|
| PW-3 | 투명도가 0인 요소 | `opacity:0` | 10위 밖 |
| API-5 | 몇 **퍼센트** 확률 | `13 / 40 (32.5%)` | 10위 밖 |
| PW-1 | 요소가 **멈췄다**고 | Stable · 같은 bounding box를 연속 2 프레임 유지 | 7위 |
| TC-4 | 경계값 **2개만** 찍으면 | 2-value는 29,999와 30,000만 보므로 | 6위 |

네 건 모두 **같은 뜻을 다른 말로 쓴 경우**다. 투명도와 opacity, 퍼센트와 `%`, 멈췄다와 Stable. 글자 조각을 맞추는 BM25는 토크나이저를 아무리 바꿔도 이 간격을 넘지 못한다.

이 실패 목록이 다음 개선의 방향을 정한다.

- **동의어 사전 / 질의 확장** — `퍼센트 → %`, `투명도 → opacity`처럼 도메인 용어를 묶는다. 가장 싸고 효과가 예측 가능하다.
- **임베딩 검색과의 하이브리드** — 의미가 같은 표현을 가깝게 놓는 벡터 검색을 BM25와 합친다. (이번 실측에서는 측정 안 함)
- **질의 재작성** — LLM이 사용자 질문을 문서 쪽 용어로 다시 써서 검색한다. (측정 안 함)

어느 쪽을 고르든 **이 4문항이 골든셋에 남아 있어야** 개선 여부를 숫자로 확인할 수 있다. 실패한 문항은 지우는 것이 아니라 "현재 알려진 약점"으로 기록해 두는 자산이다.

---

## 5. 골든셋이 먼저 잡은 전처리 버그

실측 첫 실행에서 검색 지표보다 먼저 다른 경고가 떴다. 평가 전에 돌리는 key 검사(정답 근거가 코퍼스에 정확히 한 번 있는가)에서 DNS 글의 질문 2개가 **"근거 문자열 0회"**로 나온 것이다. 원본 마크다운에는 분명히 있는 문장이었다.

원인은 HTML 태그를 지우려고 넣은 정규식이었다.

```python
body = re.sub(r"<[^>]+>", " ", body)        # 버그: '<'부터 다음 '>'까지 전부 지운다
```

DNS 글에는 `dig` 출력이 들어 있고, 응답 헤더 줄은 `;; ->>HEADER<<- opcode: ...` 모양이다. 정규식은 `<<-`의 `<`를 태그의 시작으로 보고, 여러 줄 뒤에 처음 나오는 `>`까지 본문을 통째로 삼켰다. 코드 블록에 `<`가 들어간 다른 글도 마찬가지였다.

| 글 | 버그 정규식이 추가로 지운 글자 |
|---|---:|
| DNS 조회 경로와 TTL·캐시 | 1,841자 (본문의 12.5%) |
| API 장애 재현과 버그 리포트 | 988자 |
| HTTP/1.1 vs HTTP/2 vs HTTP/3 | 527자 |
| 테스트 케이스 설계 기본기 | 290자 |
| 전체 | 3,660자 (코퍼스의 3.4%) |

태그만 지우도록 고친 정규식은 이렇다.

```python
body = re.sub(r"</?[A-Za-z][^>\n]*>", " ", body)   # 영문자로 시작하는 한 줄짜리 태그만
```

흥미로운 점은 **지표만 봤다면 이 버그를 놓쳤을 가능성이 크다**는 것이다. 버그가 있는 상태의 섹션 × 2-gram Recall@5는 0.85, 고친 뒤는 0.88이었다. 1문항 차이라 "실행마다 흔들리는 정도"로 넘기기 쉽다. 하지만 사라진 두 질문은 **어떤 검색기를 써도 절대 맞힐 수 없는 질문**이었다. 인덱스에 정답이 없으니까.

> **핵심** — 검색 지표보다 먼저 "**정답 근거가 인덱스 안에 온전히 있는가**"를 테스트한다. 전처리·청킹 단계의 손실은 검색 지표에 작게, 그러나 영구적으로 나타난다.

---

## 6. pytest 회귀 테스트로 고정하기

설정을 정했으면 그 숫자를 지키는 테스트를 만든다. 청킹 규칙, 토크나이저, 전처리 정규식, 문서 추가 — 어느 것이 바뀌어도 이 테스트가 먼저 돈다.

```python
import os, pytest
import ragkit as R
from golden import CASES

TOKENIZER = os.environ.get("RAG_TOKENIZER", "문자 2-gram")
BASELINE = {"recall@5": 0.88, "mrr@10": 0.69}   # 지난 릴리스에서 잰 값
TOLERANCE = 0.03                                 # 1문항(≈0.029)까지는 흔들림으로 본다

@pytest.fixture(scope="module")
def report():
    docs = R.load_corpus()
    chunks = [c for d in docs for c in R.chunk_heading(d)]
    return R.evaluate(chunks, R.TOKENIZERS[TOKENIZER], CASES)

def test_every_answer_is_retrievable(report):
    # 정답 근거가 어떤 청크에도 통째로 들어 있지 않으면 검색 이전에 이미 실패다
    assert report["split"] == 0

@pytest.mark.parametrize("metric", ["recall@5", "mrr@10"])
def test_no_regression(report, metric):
    assert report[metric] >= BASELINE[metric] - TOLERANCE, report["per_case"]
```

기본 설정에서는 통과한다.

```text
$ pytest -q test_retrieval.py
...                                                                      [100%]
3 passed in 0.04s
```

누군가 "형태소 분석기 없이 단순하게 가자"며 토크나이저를 공백 단위로 되돌리면 이렇게 된다.

```text
$ RAG_TOKENIZER="공백 단어" pytest -q test_retrieval.py
E       assert 0.7058823529411765 >= (0.88 - 0.03)
E       assert 0.55359477124183 >= (0.69 - 0.03)
2 failed, 1 passed in 0.04s
```

실패 메시지에 문항별 순위(`per_case`)가 함께 찍히도록 해 두면, 리뷰어는 "어느 질문이 몇 위에서 몇 위로 밀렸는지"를 바로 본다. 문서 6편, 질문 34개 규모에서는 테스트 전체가 0.04초에 끝나므로 커밋마다 돌려도 부담이 없다.

### 허용 오차는 골든셋 크기로 정한다

34문항이면 한 문항이 Recall에서 약 0.029다. 허용 오차를 0으로 두면 질문 하나의 순위가 5위에서 6위로 밀리기만 해도 빌드가 깨지고, 너무 넓게 두면 진짜 회귀를 놓친다. 이번에는 **"1문항까지는 흔들림"**으로 0.03을 잡았다. 골든셋이 100문항으로 늘면 같은 기준이 0.01이 된다.

> **실무** — 기준선을 자동으로 덮어쓰지 않는다. 지표가 **올라간** 변경이라도 기준선 갱신은 사람이 리뷰하고 커밋한다. 그래야 "어느 변경에서 무엇이 좋아졌는지"가 이력으로 남는다.

---

## 7. 골든셋 만드는 순서와 체크리스트

새 RAG 기능을 받았을 때 실제로 이 순서로 시작한다.

1. **질문을 수집한다** — 실제 사용자 질문 로그가 있으면 거기서 뽑는다. 없으면 문서별로 5개씩, 본문 문장을 보지 않고 사용자 말투로 쓴다.
2. **근거 문자열을 붙인다** — 정답이 들어 있는 본문 구절을 그대로 복사한다.
3. **key 검사를 돌린다** — 코퍼스 전처리 결과에 key가 **정확히 한 번** 있는지 확인한다. 0회면 전처리 버그, 2회 이상이면 key를 더 길게.
4. **기준선을 잰다** — 지금 설정의 Recall@k, MRR, 문항별 순위를 저장한다.
5. **설정을 하나씩 바꾼다** — 청크 크기, 경계 규칙, 토크나이저를 한 번에 하나만. 문항별로 이긴 것·진 것을 표로 남긴다.
6. **실패 문항을 분류한다** — 쪼개짐 / 표현 차이 / 순위 경쟁 중 무엇인지 적는다. 다음 개선의 방향이 여기서 나온다.
7. **pytest로 고정한다** — 허용 오차는 "1문항"에서 시작한다.

### 릴리스 전 체크리스트

- [ ] 골든셋 질문이 본문 문장을 그대로 베끼지 않았는가
- [ ] 모든 key가 전처리 후 코퍼스에 정확히 한 번 있는가
- [ ] 어느 청크에도 온전히 들어가지 못한(쪼개진) 근거가 0건인가
- [ ] Recall@k를 상위 k개의 총 분량(글자·토큰)과 함께 보고하는가
- [ ] 설정 변경의 효과를 문항별 이김/짐으로 확인했는가
- [ ] 알려진 실패 문항을 지우지 않고 기록해 두었는가
- [ ] 기준선 갱신이 사람의 리뷰를 거치는가

---

## 마치며

이번 실측에서 Recall@5를 0.29에서 0.88로 올린 것은 새 모델이 아니었다. 문서를 **글쓴이가 나눈 경계에서 자르고**, 한국어를 **조사에 덜 흔들리는 단위로 쪼갠** 것이 전부였다. 반대로 겹침처럼 "당연히 좋아질 것 같은" 변경은 이 데이터에서 오히려 지표를 내렸고, 지표에 1문항 차이로만 보인 전처리 버그는 질문 두 개를 영구히 답할 수 없게 만들고 있었다.

RAG 품질은 결국 테스트 설계 문제다. 무엇을 정답으로 볼지 먼저 정하고, 설정을 하나씩 바꾸며 재고, 그 숫자를 테스트로 묶어 두면 된다. 골든셋 34줄과 테스트 파일 하나면 시작할 수 있다.

---

## 참고 자료

- [Lewis et al., *Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks* (NeurIPS 2020)](https://arxiv.org/abs/2005.11401) — RAG의 원 논문
- [Robertson & Zaragoza, *The Probabilistic Relevance Framework: BM25 and Beyond* (2009)](https://dl.acm.org/doi/10.1561/1500000019) — BM25의 이론적 배경
- [Apache Lucene — `BM25Similarity`](https://lucene.apache.org/core/10_4_0/core/org/apache/lucene/search/similarities/BM25Similarity.html) — 기본값 `k1 = 1.2`, `b = 0.75`, IDF 계산식
- [Manning, Raghavan & Schütze, *Introduction to Information Retrieval*, 8장 Evaluation in information retrieval](https://nlp.stanford.edu/IR-book/html/htmledition/evaluation-in-information-retrieval-1.html) — 검색 평가 지표의 기본
- [Anthropic, *Introducing Contextual Retrieval* (2024)](https://www.anthropic.com/news/contextual-retrieval) — 청크별 맥락 생성, 1 − Recall@20 기준 실패율 35%·49%·67% 감소 보고
- [Elastic — Korean (nori) analysis plugin](https://www.elastic.co/docs/reference/elasticsearch/plugins/analysis-nori) — mecab-ko-dic 기반 한국어 형태소 분석

## 부록: 실측 파일과 골든셋 문항

로컬 작업 폴더 `lab/rag-eval/`에 정리해 두었다.

| 파일 | 역할 |
|---|---|
| `ragkit.py` | 코퍼스 로딩·전처리, 고정 길이/섹션 청킹, 토크나이저 3종, BM25, 지표 계산 |
| `golden.py` | 골든셋 34문항 (질문 · 정답 글 · 근거 문자열) |
| `run.py` | key 검사 후 청킹 7 × 토크나이저 3 = 21개 설정을 돌려 표를 만든다 |
| `test_retrieval.py` | 기준선 대비 회귀 테스트 (`RAG_TOKENIZER`로 설정 교체) |

코퍼스로 쓴 글은 다음 6편이다. 질문은 글마다 5~6개씩 만들었다.

- [TIME_WAIT은 왜 60초를 기다리는가]({% post_url 2026-11-27-time-wait-and-port-exhaustion %}) — 6문항
- [Playwright Flaky 테스트 줄이기]({% post_url 2026-11-28-playwright-flaky-tests-auto-waiting-and-route %}) — 6문항
- [HTTP/1.1 Keep-Alive vs HTTP/2 vs HTTP/3]({% post_url 2026-11-29-http-keepalive-h2-h3-hol-blocking %}) — 5문항
- [API 장애 재현과 버그 리포트]({% post_url 2026-11-30-api-failure-reproduction-curl-har-trace %}) — 6문항
- [DNS 조회 경로와 TTL·캐시]({% post_url 2026-12-01-dns-lookup-path-ttl-cache-deploy-qa %}) — 6문항
- [테스트 케이스 설계 기본기]({% post_url 2026-12-02-test-case-design-equivalence-boundary-state-transition %}) — 5문항
