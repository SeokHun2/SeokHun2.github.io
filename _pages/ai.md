---
title: "AI"
permalink: /ai/
layout: single
author_profile: true
toc: false
toc_sticky: false
comments: false
share: false
related: false
classes: wide
---

<p class="hub-lead">
  LLM이 "잘 되는 것 같다"에서 멈추지 않고, 무엇을 기준으로 잘 되는지 재는 방법을 정리합니다.
  RAG 검색과 LLM 평가, 그리고 AI 기능을 테스트하고 운영하는 과정을 QA의 눈으로 기록합니다.
</p>

<ul class="hub-topics">
  <li class="chip">LLM 평가</li>
  <li class="chip">RAG · 검색</li>
  <li class="chip">골든셋 · 회귀 테스트</li>
  <li class="chip">프롬프트</li>
  <li class="chip">AI 기능 QA</li>
</ul>

<div class="hub-section" markdown="1">

## 이 페이지에 대하여 {#about}

LLM과 RAG는 같은 요청에도 결과가 매번 조금씩 다르기 때문에, "잘 되는 것 같다"만으로는 품질을 관리할 수 없습니다. 이곳에서는 그 모호함을 숫자와 판정 규칙으로 바꾸는 방법을 다룹니다. 질문과 정답으로 꾸린 골든셋을 만들고, Recall·MRR 같은 검색 지표와 정확도·신뢰구간 같은 생성 지표를 정하고, 그 결과를 pytest 회귀 테스트로 묶어 변화를 감시하는 흐름입니다. 프롬프트 작성법처럼 사람이 결과를 읽는 데 필요한 기본기도 같이 정리합니다.

처음 오셨다면 [RAG 검색 품질을 테스트로 고정하기]({% post_url 2026-12-02-rag-retrieval-eval-golden-set-korean-chunking %}) → [LLM 평가 점수 3%p 차이는 진짜일까]({% post_url 2026-12-05-llm-eval-error-bars-paired-sample-size %}) → [벡터 검색이 정답 문서를 빠뜨릴 때]({% post_url 2026-12-08-vector-search-hnsw-recall-filter %}) 순서를 권합니다. 검색을 재고, 그 점수의 오차를 읽고, 인덱스 내부에서 생기는 누락까지 내려가는 순서입니다. 처음 시작하시는 분은 [AI 프롬프트 작성법]({% post_url 2025-03-24-AISKill %})을 먼저 읽어도 좋습니다.

측정은 Linux 컨테이너와 macOS에서 Python 3.13, numpy·scipy·pytest, onnxruntime과 pgvector·HNSW를 사용해 했습니다. 골든셋 규모가 34문항·문서 6편처럼 작은 실험이므로, 지표는 절대값보다 설정을 바꿨을 때의 변화 폭으로 읽는 것이 안전합니다. 이 한계도 각 글에 명시해 두었습니다.

</div>

<div class="hub-section" markdown="1">

## LLM 평가 {#llm-eval}

출력이 매번 달라지는 시스템을 어떻게 판정할지 다룹니다.
골든셋 설계, 정답 판정 규칙, Recall·MRR 같은 지표, 그리고 평가 결과를 CI 회귀 테스트로 묶는 방법을 실측과 함께 정리합니다.

</div>

<div class="hub-section" markdown="1">

## RAG · 검색 {#rag}

질문에 맞는 근거를 찾아 LLM에게 건네는 과정을 다룹니다.
청킹, 한국어 토크나이저, BM25와 벡터 검색, 하이브리드 검색처럼 검색 품질을 좌우하는 설정을 하나씩 바꿔 가며 확인합니다.

</div>

<div class="hub-section" markdown="1">

## AI 글 모아보기 {#ai-posts}

{% assign ai_posts = site.categories["AI"] %}
{% assign ai_count = ai_posts.size | default: 0 %}
{% if ai_count > 0 %}
<div class="entries-list">
  {% for post in ai_posts %}
    {% include archive-single.html type="list" %}
  {% endfor %}
</div>
{% else %}
<div class="hub-empty" markdown="1">
**아직 AI 카테고리로 발행된 글이 없습니다.**

새 글은 front matter에 `categories: [AI]` 를 넣으면 이 목록과 상단 **AI** 메뉴에 자동으로 모입니다.
</div>
{% endif %}

</div>
