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
