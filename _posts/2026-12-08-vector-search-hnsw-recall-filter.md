---
title: "벡터 검색이 정답 문서를 조용히 빠뜨릴 때 — HNSW ef_search와 필터 recall 실측"
excerpt: "실제 임베딩 2만 1천여 개로 HNSW를 재 보니 기본값 ef_search 40에서 평균 recall은 0.983인데 질의 13%는 정답 상위 10개 중 하나 이상을 놓쳤습니다. 조건이 10%인 필터를 인덱스 뒤에 걸면 10개를 달라고 해도 평균 3.97개만 돌아오고, 1%면 질의 71%가 0건입니다. 원인과 고치는 방법, recall 회귀 테스트까지 실측으로 정리합니다."
categories: [AI]
tags: [RAG, 벡터검색, HNSW, pgvector, ANN, recall, 필터검색, 회귀테스트, pytest]
permalink: /ai/vector-search-hnsw-recall-filter/
toc: true
toc_sticky: true
date: 2026-12-08 07:50:00 +0900
---

## 들어가며: 에러 없이 덜 돌려준다

[RAG 검색 품질 회귀 테스트]({% post_url 2026-12-02-rag-retrieval-eval-golden-set-korean-chunking %}) 글에서는 골든셋으로 "검색이 정답 문서를 가져오는가"를 쟀다. 그런데 벡터 DB를 쓰면 그보다 한 단계 아래에 또 하나의 오차가 있다. 대부분의 벡터 인덱스는 **근사** 최근접 이웃(ANN) 검색이다. 상위 10개를 달라고 하면, 전부 비교했을 때의 진짜 상위 10개 중 일부를 빠뜨린 채 돌려줄 수 있다.

이 오차는 에러도 경고도 남기지 않는다. 결과는 늘 10개(또는 그 이하)이고, 순서도 그럴듯하다. 여기에 "이 사용자 문서만", "이 카테고리만" 같은 필터가 붙으면 10개를 달라고 해도 4개, 0개가 돌아오는 일이 생긴다. pgvector README는 이 현상을 직접 적어 두었다.

> If a condition matches 10% of rows, with HNSW and the default `hnsw.ef_search` of 40, only 4 rows will match on average.

이 글은 실제 문서 2만 1천여 개를 실제 임베딩 모델로 벡터로 만들고, HNSW 인덱스에서 이 두 가지 오차를 직접 잰다. 요약은 다음과 같다.

| 상황 | 실측 |
|---|---:|
| ef 40, 평균 recall@10 | 0.983 |
| ef 40, 하나라도 놓친 질의 | 13.4% |
| 필터 10%, 돌아온 행 | 3.97개 |
| 필터 1%, 0건인 질의 | 71% |

모두 질의 500개의 결과이고, 정답은 전부 비교(전수 검색)한 상위 10개다. 자세한 조건은 아래에 있다.

---

## 실측 환경

| 항목 | 값 |
|---|---|
| 문서 | 파이썬 표준 라이브러리·NumPy·SciPy docstring 문단 22,012개 |
| 임베딩 | all-MiniLM-L6-v2(384차원) ONNX, 평균 풀링 후 정규화 |
| 인덱스 | hnswlib 0.8.0, 내적, M 16, ef_construction 64 |
| 질의 | 문서 중 500개를 빼서 질의로, 나머지 21,512개를 색인 |
| 정답 | 질의마다 전수 내적 상위 10개 |
| 런타임 | Python 3.13.18, NumPy 2.5.3, onnxruntime 1.29.0, pytest 9.1.1 |
| 실행 | 4코어 컨테이너, 검색은 1스레드 |

문서는 컨테이너에 설치된 패키지의 docstring을 빈 줄 기준 문단으로 나눈 것이다. 40~600자이고 글자·공백 비율이 85%를 넘는 문단만 남겼다(SciPy 10,496개, NumPy 4,463개, 나머지는 표준 라이브러리 173개 모듈). 임베딩은 Chroma가 배포하는 이 모델의 ONNX 파일로 만들었고, 모델 카드대로 256 토큰에서 자르고 평균 풀링 뒤 L2 정규화했다. 22,012개를 만드는 데 99초 걸렸다.

M 16, ef_construction 64, ef_search 40은 pgvector HNSW의 기본값과 같은 숫자로 골랐다. 다만 pgvector 자체는 돌리지 않았다. 필터 실험은 README에 적힌 동작(인덱스를 훑은 **뒤** 거르기)을 hnswlib로 똑같이 흉내 낸 것이다. 본문에서 **실측**이라고 쓴 숫자는 모두 이 환경에서 나왔다.

---

## 1. HNSW는 왜 정답을 빠뜨리나

HNSW(Hierarchical Navigable Small World)는 Malkov와 Yashunin이 2016년 arXiv에 낸 방법이다. 벡터를 점으로 보고, 가까운 점끼리 이은 그래프를 여러 층으로 쌓는다. 논문의 표현으로는 "The search procedure is an iterative greedy search starting from the top layer and finishing at the zero layer." 위층에서 질의에 더 가까운 이웃으로 옮겨 가다 더 나아질 곳이 없으면, 그 점에서 아래층 탐색을 다시 시작한다. 전체를 비교하지 않고 그래프를 따라가기 때문에 빠르고, 같은 이유로 가끔 진짜 이웃을 지나친다.

이때 한 번에 들고 다니는 후보 목록의 크기가 `ef`(pgvector에서는 `hnsw.ef_search`)다. pgvector README의 설명은 이렇다.

> Specify the size of the dynamic candidate list for search (40 by default)

> A higher value provides better recall at the cost of speed.

hnswlib 문서는 "`ef` cannot be set lower than the number of queried nearest neighbors `k`."라고 적는다. 상위 10개를 원하면 ef는 10 이상이어야 하고, 클수록 정확하지만 느리다. 그러면 "기본값 40이면 얼마나 정확한가"가 궁금해진다.

---

## 2. 실측: ef_search에 따라 얼마나 놓치나

같은 인덱스에서 ef만 바꿔 질의 500개를 돌렸다. 표의 "평균"은 recall@10의 평균, "전부"는 상위 10개를 **하나도 놓치지 않은** 질의의 비율, "0.8↓"는 3개 이상 놓친 질의의 비율이다. 지연은 질의 하나당 밀리초다.

| ef | 평균 | 전부 | 0.8↓ | ms |
|---:|---:|---:|---:|---:|
| 10 | 0.890 | 0.552 | 0.140 | 0.03 |
| 20 | 0.954 | 0.748 | 0.048 | 0.04 |
| 40 | 0.983 | 0.866 | 0.004 | 0.07 |
| 80 | 0.992 | 0.926 | 0 | 0.12 |
| 160 | 0.996 | 0.962 | 0 | 0.22 |
| 320 | 0.999 | 0.986 | 0 | 0.38 |

인덱스를 난수 시드만 바꿔 세 번 만들었을 때 ef 40의 평균은 0.981~0.984, "전부"는 0.860~0.874였다. 표는 첫 번째 시드의 값이다. 같은 질의를 NumPy로 전수 비교하면 질의당 1.59ms 걸렸다.

<svg viewBox="0 0 520 300" width="100%" role="img" aria-label="ef_search에 따른 평균 recall과 상위 10개를 모두 찾은 질의 비율. ef 10에서 평균 0.890, 모두 찾은 비율 0.552. ef 40에서 평균 0.983, 모두 찾은 비율 0.866. ef 320에서 평균 0.999, 모두 찾은 비율 0.986. 평균은 일찍 1에 붙지만 모두 찾은 비율은 천천히 오른다.">
  <style>
    .hr-t { font: 12px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #475569; }
    .hr-l { font: 600 13px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; }
    .hr-g { stroke: #e2e8f0; stroke-width: 1; }
  </style>
  <line class="hr-g" x1="60" y1="30" x2="490" y2="30"/>
  <line class="hr-g" x1="60" y1="74" x2="490" y2="74"/>
  <line class="hr-g" x1="60" y1="118" x2="490" y2="118"/>
  <line class="hr-g" x1="60" y1="162" x2="490" y2="162"/>
  <line class="hr-g" x1="60" y1="206" x2="490" y2="206"/>
  <line x1="60" y1="250" x2="490" y2="250" stroke="#94a3b8" stroke-width="1"/>
  <text class="hr-t" x="52" y="34" text-anchor="end">1.0</text>
  <text class="hr-t" x="52" y="78" text-anchor="end">0.9</text>
  <text class="hr-t" x="52" y="122" text-anchor="end">0.8</text>
  <text class="hr-t" x="52" y="166" text-anchor="end">0.7</text>
  <text class="hr-t" x="52" y="210" text-anchor="end">0.6</text>
  <text class="hr-t" x="52" y="254" text-anchor="end">0.5</text>
  <text class="hr-t" x="80" y="270" text-anchor="middle">10</text>
  <text class="hr-t" x="160" y="270" text-anchor="middle">20</text>
  <text class="hr-t" x="240" y="270" text-anchor="middle">40</text>
  <text class="hr-t" x="320" y="270" text-anchor="middle">80</text>
  <text class="hr-t" x="400" y="270" text-anchor="middle">160</text>
  <text class="hr-t" x="480" y="270" text-anchor="middle">320</text>
  <text class="hr-t" x="275" y="292" text-anchor="middle">ef_search</text>
  <polyline points="80,78.3 160,50.2 240,37.7 320,33.6 400,31.8 480,30.6" fill="none" stroke="#2563eb" stroke-width="2.5"/>
  <polyline points="80,227.1 160,140.9 240,89.0 320,62.6 400,46.7 480,36.2" fill="none" stroke="#dc2626" stroke-width="2.5"/>
  <circle cx="240" cy="37.7" r="4" fill="#2563eb"/>
  <circle cx="240" cy="89.0" r="4" fill="#dc2626"/>
  <text class="hr-l" x="240" y="22" text-anchor="middle" fill="#2563eb">0.983</text>
  <text class="hr-l" x="250" y="106" fill="#dc2626">0.866</text>
  <line x1="300" y1="196" x2="324" y2="196" stroke="#2563eb" stroke-width="2.5"/>
  <text class="hr-t" x="332" y="200">평균 recall@10</text>
  <line x1="300" y1="220" x2="324" y2="220" stroke="#dc2626" stroke-width="2.5"/>
  <text class="hr-t" x="332" y="224">10개 모두 찾은 질의</text>
</svg>

### 2.1 평균 0.98은 "대부분 맞다"가 아니다

기본값 ef 40에서 평균 recall은 0.983이다. 숫자만 보면 거의 완벽하다. 그런데 질의 단위로 보면 **500개 중 67개(13.4%)가 상위 10개 중 하나 이상을 놓쳤다.** 평균이 높은 이유는 놓친 질의도 대개 10개 중 1개만 놓쳤기 때문이다. RAG에서는 "질문 7~8개 중 하나는 근거 문서 하나가 빠진 채 LLM에게 간다"로 읽어야 한다.

평균 recall만 보고 ef를 정하면 이 꼬리가 안 보인다. ef를 80으로 올리면 놓친 질의가 7.4%, 320이면 1.4%로 줄고, 지연은 질의당 0.07ms에서 0.12ms, 0.38ms로 는다. 이 규모에서는 어느 쪽이든 1ms 아래다.

### 2.2 놓치는 건 10위만이 아니다

"놓쳐 봐야 9~10위쯤이겠지"라고 생각하기 쉽다. ef 40에서 놓친 정답 이웃 87개(질의 500개 × 10개의 1.7%)가 전수 검색에서 몇 위였는지 세어 보았다.

```text
missed ranks [5, 7, 7, 9, 4, 14, 11, 9, 14, 7]
top1 hit 0.99
```

1위부터 10위까지 고르게 흩어져 있다. 질의 500개 중 5개(1%)는 **1위 문서**를 놓쳤다. 그중 하나는 `numpy.einsum_path`의 Notes 문단을 질의로 넣은 경우다. 전수 검색 1위는 같은 함수의 예제 문단(내적 0.610)이었는데, HNSW가 돌려준 1위는 `scipy.optimize.basinhopping`의 설명 문단(0.468)이었다. 점수 차이가 작은 경계선 사례가 아니라 가장 관련 깊은 문서를 통째로 건너뛴 것이다.

---

## 3. 필터를 걸면: 인덱스 뒤에 거르기

실무 RAG는 거의 항상 필터가 붙는다. 사용자별 문서, 권한, 언어, 제품 버전 같은 조건이다. pgvector README는 기본 동작을 이렇게 설명한다.

> With approximate indexes, filtering is applied *after* the index is scanned.

인덱스는 조건을 모른 채 ef_search개의 후보를 찾고, 조건은 그다음에 걸린다. 후보 40개 중 조건을 통과한 것만 남으니, 조건이 좁을수록 남는 수가 줄어든다. 아래 그림의 ①이다.

<svg viewBox="0 0 520 300" width="100%" role="img" aria-label="필터를 거는 두 방식. 첫째, 인덱스 뒤에 거르기: HNSW가 조건을 모른 채 후보 40개를 찾고, 조건 10%를 통과한 평균 3.97개만 돌려준다. 둘째, 탐색 중에 거르기: 그래프를 따라가며 조건을 통과한 점만 결과 후보에 넣어, 10개를 채워 돌려준다.">
  <defs>
    <marker id="hf-ar" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
      <path d="M0,0 L10,5 L0,10 z" fill="#334155"/>
    </marker>
  </defs>
  <style>
    .hf-h { font: 600 14px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #1e293b; }
    .hf-t { font: 13px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #1e293b; }
    .hf-s { font: 12px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #64748b; }
    .hf-b { fill: #f8fafc; stroke: #94a3b8; stroke-width: 1.5; }
    .hf-bad { fill: #fef2f2; stroke: #dc2626; stroke-width: 1.5; }
    .hf-good { fill: #f0fdf4; stroke: #16a34a; stroke-width: 1.5; }
  </style>
  <text class="hf-h" x="20" y="28">① 인덱스 뒤에 거르기 (pgvector 기본)</text>
  <rect class="hf-b" x="20" y="44" width="140" height="64" rx="8"/>
  <text class="hf-t" x="90" y="72" text-anchor="middle">HNSW 탐색</text>
  <text class="hf-s" x="90" y="92" text-anchor="middle">조건 모름, 후보 40</text>
  <line x1="160" y1="76" x2="186" y2="76" stroke="#334155" stroke-width="1.5" marker-end="url(#hf-ar)"/>
  <rect class="hf-b" x="190" y="44" width="140" height="64" rx="8"/>
  <text class="hf-t" x="260" y="72" text-anchor="middle">WHERE 조건</text>
  <text class="hf-s" x="260" y="92" text-anchor="middle">10%만 통과</text>
  <line x1="330" y1="76" x2="356" y2="76" stroke="#334155" stroke-width="1.5" marker-end="url(#hf-ar)"/>
  <rect class="hf-bad" x="360" y="44" width="140" height="64" rx="8"/>
  <text class="hf-t" x="430" y="72" text-anchor="middle">평균 3.97개</text>
  <text class="hf-s" x="430" y="92" text-anchor="middle">10개를 달라 했는데</text>
  <text class="hf-h" x="20" y="164">② 탐색 중에 거르기 (hnswlib filter)</text>
  <rect class="hf-b" x="20" y="180" width="140" height="64" rx="8"/>
  <text class="hf-t" x="90" y="208" text-anchor="middle">HNSW 탐색</text>
  <text class="hf-s" x="90" y="228" text-anchor="middle">그래프는 그대로</text>
  <line x1="160" y1="212" x2="186" y2="212" stroke="#334155" stroke-width="1.5" marker-end="url(#hf-ar)"/>
  <rect class="hf-b" x="190" y="180" width="140" height="64" rx="8"/>
  <text class="hf-t" x="260" y="208" text-anchor="middle">통과한 점만</text>
  <text class="hf-s" x="260" y="228" text-anchor="middle">결과 후보에 넣음</text>
  <line x1="330" y1="212" x2="356" y2="212" stroke="#334155" stroke-width="1.5" marker-end="url(#hf-ar)"/>
  <rect class="hf-good" x="360" y="180" width="140" height="64" rx="8"/>
  <text class="hf-t" x="430" y="208" text-anchor="middle">10개</text>
  <text class="hf-s" x="430" y="228" text-anchor="middle">recall 0.994</text>
  <text class="hf-s" x="20" y="282">실측: 문서 21,512개, 조건 10%(2,179개), 질의 500개</text>
</svg>

두 방식은 hnswlib로 이렇게 구현했다. `post_filter`가 ①, `in_filter`가 ②다. `ok`는 문서마다 조건 통과 여부를 담은 배열이다.

```python
def post_filter(p, q, ok, ef):
    # pgvector 기본 동작 흉내
    p.set_ef(ef)
    c, _ = p.knn_query(q, k=ef)
    hit = [x for x in c[0]
           if ok[x]]
    return hit[:10]


def in_filter(p, q, ok, ef):
    p.set_ef(ef)
    c, _ = p.knn_query(
        q, k=10,
        filter=lambda x: ok[x])
    return list(c[0])
```

### 3.1 실측: 조건이 좁을수록 빈 결과가 는다

조건은 세 가지로 했다. "10%"와 "1%"는 문서마다 0~99의 난수 번호를 붙이고 그 번호로 거른 것이다. 사용자 ID처럼 내용과 상관없는 조건에 해당한다. "모듈"은 질의와 **같은 최상위 모듈**(예: `scipy`)의 문서만 남기는 조건으로, 내용과 상관있는 실제 메타데이터다. 질의마다 평균 26.2%의 문서가 통과했다.

먼저 상위 10개를 달라고 했을 때 **돌아온 행 수의 평균**이다. "뒤 40"은 ①을 ef 40으로, "뒤 400"은 ①을 ef 400으로, "중 40"은 ②를 ef 40으로 돌린 것이다.

| 방식 | 10% | 1% | 모듈 |
|---|---:|---:|---:|
| 뒤 40 | 3.97 | 0.34 | 8.64 |
| 뒤 400 | 10.00 | 3.70 | 9.56 |
| 중 40 | 10.00 | 10.00 | 9.96 |
| 전수 | 10.00 | 10.00 | 9.96 |

모듈 조건의 9.96은 통과 문서가 10개보다 적은 작은 모듈의 질의가 5개 있어서다. 조건 10%에서 ①은 평균 3.97개를 돌려줬다. README의 "평균 4개"가 그대로 재현됐다. 조건 1%에서는 질의 500개 중 **355개(71%)가 0건**이었다. ef를 400으로 열 배 올려도 1% 조건에서는 평균 3.70개에 그쳤다.

다음은 같은 조건에서 전수 검색한 상위 10개 대비 recall이다.

| 방식 | 10% | 1% | 모듈 |
|---|---:|---:|---:|
| 뒤 40 | 0.397 | 0.034 | 0.851 |
| 뒤 400 | 0.993 | 0.370 | 0.957 |
| 중 40 | 0.994 | 1.000 | 0.992 |

모듈 조건은 상황이 덜 나쁘다. 질의와 같은 모듈의 문서는 대개 질의와 가깝기 때문에, 조건을 모르고 찾은 후보 40개 안에도 많이 들어 있다. 그래도 ①에서 10개를 다 채운 질의는 77.2%였다. **조건이 내용과 무관할수록(사용자 ID, 권한, 테넌트) 인덱스 뒤 거르기는 급격히 무너진다.**

### 3.2 무엇으로 고치나

측정에서 보인 선택지는 세 가지다.

- **탐색 중에 거르기.** ②는 세 조건 모두 recall 0.99 이상이었다. pgvector는 0.8.0부터 비슷한 목적의 반복 인덱스 스캔(`hnsw.iterative_scan`)을 제공한다. README는 이를 "automatically scan more of the index until enough results are found"로 설명하고, 방문 상한 `hnsw.max_scan_tuples`의 기본값은 20,000이다. pgvector의 이 기능은 이 글에서 측정하지 않았다.
- **조건이 아주 좁으면 전수 비교.** 1% 조건의 통과 문서는 197개다. 이 197개를 NumPy로 전부 비교하는 데 질의당 0.02ms였다(두 번 실행 모두). 같은 조건에서 ②는 4.2~4.9ms였다. hnswlib는 노드마다 파이썬 함수를 불러 조건을 확인하므로 이 절댓값은 C로 짠 DB와 다르다. 다만 조건이 좁을수록 그래프를 더 오래 돌아야 한다는 방향은 10%(0.6~0.8ms)와 비교해도 보인다.
- **ef를 키우기.** 10% 조건은 ef 400으로 충분했지만 1%에서는 모자랐다. 조건의 통과 비율이 질의마다 다르면 ef 하나로 맞추기 어렵다.

---

## 4. recall 회귀 테스트로 고정하기

인덱스 설정(ef, M, 필터 방식)이나 임베딩 모델을 바꾸면 recall이 바뀐다. 이것을 CI에서 잡으려면 질의 표본과 전수 검색 정답을 두고, **평균과 함께 꼬리를 검사**한다. 아래 테스트는 평균 0.98, 3개 이상 놓친 질의 1% 이하, 모두 찾은 질의 90% 이상을 요구한다.

```python
def per_query(p, Q, gt):
    got, _ = p.knn_query(Q, k=K)
    return np.array([
        len(set(a) & set(b)) / K
        for a, b in zip(got, gt)])


@pytest.mark.parametrize(
    "ef", [40, 80])
def test_recall(data, ef):
    Q, D, gt = data
    p = build(D, ef)
    r = per_query(p, Q, gt)
    # 평균만 보지 않는다
    assert r.mean() >= 0.98
    assert (r < 0.8).mean() <= 0.01
    assert (r == 1).mean() >= 0.9
```

`data`는 2장과 같은 질의 500개와 정답을 만드는 fixture, `build`는 2장과 같은 설정으로 인덱스를 만드는 함수다. 실행 결과는 다음과 같다.

```text
FAILED test_recall.py::test_recall[40] - assert np.float64(0.866) >= 0.9
1 failed, 1 passed in 5.13s
```

ef 40은 평균(0.983)과 0.8 미만 비율(0.4%)은 통과했지만 "모두 찾은 질의 90%"에서 걸렸다. 평균만 검사했다면 통과했을 설정이다. 기준값은 이 데이터에서 정한 예시다. 자기 서비스에서는 검색 결과가 LLM 답변에 미치는 영향을 보고 정한다.

### 4.1 두 설정 비교에는 같은 질의끼리

[LLM 평가 점수의 오차 막대]({% post_url 2026-12-05-llm-eval-error-bars-paired-sample-size %}) 글에서 만든 회귀 게이트(`compare`, `verdict`)는 그 글에서 시뮬레이션 데이터로만 시험했다. 이번에는 실제 질의별 결과에 그대로 넣었다. 질의마다 "상위 10개를 모두 찾았으면 1"을 점수로 쓰고, 같은 질의끼리 짝지어 비교한다.

```text
1:40 -> 1:80 diff=+6.0%p [+3.9, +8.1] win=30 lose=0 p=1.9e-09 개선
1:40 -> 1:20 diff=-11.8%p [-14.6, -9.0] win=0 lose=59 p=3.5e-18 회귀 의심
1:40 -> 2:40 diff=-0.6%p [-1.3, +0.1] win=0 lose=3 p=0.25 동등
```

`1:40`은 "시드 1로 만든 인덱스, ef 40"이다. ef 40 → 80은 30개 질의가 나아지고 나빠진 질의는 없어 "개선"이다. ef 40 → 20은 59개 질의가 나빠져 "회귀 의심"이다. 같은 설정으로 인덱스만 다시 만든 경우(시드 1 → 2)는 3개 질의가 바뀌었고, 차이의 95% 구간 [−1.3, +0.1]%p가 허용폭 2%p 안이라 "동등"이다. 질의 500개면 인덱스를 다시 만들 때의 흔들림과 진짜 회귀를 이 게이트로 구분할 수 있었다.

---

## 체크리스트

- [ ] 벡터 검색 결과를 전수 검색 정답과 비교하는 질의 표본이 있다
- [ ] recall은 평균과 함께 "하나라도 놓친 질의 비율"을 본다
- [ ] 필터가 인덱스 뒤에 걸리는지, 탐색 중에 걸리는지 확인했다
- [ ] 좁은 조건(1% 안팎)에서 돌아오는 행 수를 재 봤다
- [ ] 조건이 아주 좁으면 전수 비교로 가는 경로가 있다
- [ ] ef·M·임베딩 모델을 바꾸면 recall 회귀 테스트가 돈다

## 마치며

벡터 인덱스의 오차는 RAG 평가 지표에 섞여 들어가 잘 드러나지 않는다. 골든셋 Recall이 떨어졌을 때 원인이 임베딩인지, 청킹인지, 인덱스의 근사 오차인지 나누려면 이 글처럼 **전수 검색을 정답으로 둔 인덱스 자체의 recall**을 따로 재 두는 것이 좋다.

이 글의 숫자는 영어 docstring 2만여 개, 384차원 모델 하나에서 나왔다. 문서 수가 수백만이 되거나 차원이 커지면 같은 ef에서 recall이 달라진다. 그 규모는 측정하지 않았다. 숫자보다는 "평균 0.98 아래에 13%의 꼬리가 있었다"와 "조건이 좁으면 빈 결과가 돌아온다"는 모양을 가져가면 된다.

## 참고 자료

- [Yu. A. Malkov, D. A. Yashunin, *Efficient and robust approximate nearest neighbor search using Hierarchical Navigable Small World graphs* (arXiv:1603.09320)](https://arxiv.org/abs/1603.09320) — HNSW 원 논문
- [pgvector README](https://github.com/pgvector/pgvector) — HNSW 기본값(m 16, ef_construction 64, ef_search 40), 필터링, 반복 인덱스 스캔(0.8.0), `hnsw.max_scan_tuples`
- [hnswlib README](https://github.com/nmslib/hnswlib) — `knn_query`의 `filter` 인자, 거리 공간
- [hnswlib *ALGO_PARAMS.md*](https://github.com/nmslib/hnswlib/blob/master/ALGO_PARAMS.md) — M, ef_construction, ef의 의미와 범위
- [sentence-transformers/all-MiniLM-L6-v2 모델 카드](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2) — 384차원, 256 토큰 자르기, 평균 풀링과 정규화

## 부록: 실측 파일

- `corpus.py`: docstring 문단 추출(22,012개)
- `embed.py`: ONNX 모델로 임베딩
- `exp_ef.py`: ef별 recall·지연, 시드 3개
- `exp_filter.py`: 필터 방식 4가지 × 조건 3가지, 놓친 순위
- `filters.py`: 본문의 `post_filter`·`in_filter`
- `test_recall.py`: recall 회귀 테스트
- `gate_real.py`: 12-05 글의 게이트를 질의별 결과에 적용

같은 시드로 `exp_filter.py`를 두 번 돌려 행 수·recall이 완전히 같음을 확인했다. 지연은 실행마다 조금씩 달라 범위로 적었다. 본문에는 핵심 부분만 실었다.
