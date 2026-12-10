---
title: "About"
permalink: /about/
layout: single
author_profile: true
toc: true
toc_sticky: true
toc_label: "목차"
comments: false
share: false
related: false
last_modified_at: 2026-12-10
---

<p class="hub-lead">
  <strong>Huniverse</strong>는 소프트웨어 품질(QA)과 네트워크, AI 품질을 직접 재현하고 측정해 기록하는 개인 기술 블로그입니다.
  새로 알게 된 개념을 그대로 옮겨 적기보다, <em>왜 그렇게 동작하는지</em>와 <em>어디서 자주 틀리는지</em>를
  명령어·코드·측정값과 함께 남깁니다.
</p>

<div class="hub-section" markdown="1">

## 누가 씁니까 {#who}

이석훈(Seok Hun)이 씁니다. 소프트웨어 품질을 확인하는 일을 직업으로 합니다.

- **하는 일** — 2025년 2월부터 소프트웨어 품질인증·시험을 수행하는 기관에서 연구원으로 일하며, 인증 심사와 시험 방법, 품질 기준을 다룹니다. 재학 중에는 Unity·VR 프로젝트를 직접 만들며 클라이언트 개발과 시스템 기획을 다뤘고, 그 기록이 이 블로그의 초기 글입니다.
- **배운 곳** — 성결대학교 미디어소프트웨어학과를 2025년 2월에 졸업했습니다.
- **주로 쓰는 도구** — Python, pytest, Playwright, Selenium, curl, Wireshark·tcpdump, k6·wrk2, mutmut, Invicti(웹 취약점 점검), Unity/C#.
- **관심사** — 테스트 설계와 자동화, 네트워크 지연·장애의 원인 추적, LLM·RAG 품질을 어떻게 재고 지킬지.

직함이나 소속보다 **어떤 문제를 어떤 절차로 확인했는지**가 이 블로그의 근거라고 생각합니다. 그래서 글마다 측정 환경과 재현 절차를 먼저 밝힙니다.

</div>

<div class="hub-section" markdown="1">

## 무엇을 씁니까 {#what}

- **QA** — 테스트 전략과 테스트 케이스 설계(경계값·동등 분할·상태 전이), 자동화와 CI(Playwright·pytest·API 테스트), 커버리지와 뮤테이션 테스트, 부하 테스트 지표 읽기, 버그 리포트와 회귀 방지
- **Network** — TCP 연결·종료와 커널 설정(TIME_WAIT, backlog, Nagle), HTTP/1.1·HTTP/2·HTTP/3, DNS와 TTL, TLS 인증서, 패킷 분석과 지연 측정 절차
- **AI** — LLM 평가(골든셋·Recall·MRR·신뢰구간), RAG 검색 품질과 벡터 인덱스, 평가를 CI 회귀 테스트로 묶는 방법

주제별 모음과 읽는 순서는 [QA]({{ '/qa/' | relative_url }}) · [Network]({{ '/network/' | relative_url }}) · [AI]({{ '/ai/' | relative_url }}) 페이지에 정리해 두었습니다.

</div>

<div class="hub-section" markdown="1">

## 어떤 환경에서 재나 {#environment}

글에 적는 숫자는 모두 본문에 함께 적은 환경에서 나온 출력입니다. 대표적으로 이렇게 씁니다.

| 항목 | 사용한 것 |
|---|---|
| 실행 환경 | Linux 컨테이너, macOS 노트북 |
| 언어·런타임 | Python 3.12·3.13, Node.js 22 |
| 테스트 | pytest, Playwright, coverage, mutmut, time-machine |
| 네트워크 | curl 8.x, `ss`·`nstat`, tcpdump, Wireshark, k6·wrk2 |
| AI | numpy·scipy, onnxruntime, pgvector(HNSW) |

실험이 작은 규모이거나 특정 커널·버전에 의존하는 경우에는 결론을 일반화하기 어렵다는 점을 글 안에 **한계**로 적어 둡니다. 숫자를 인용하실 때는 그 표와 한계를 함께 봐 주세요.

</div>

<div class="hub-section" markdown="1">

## AI 도구를 쓰는 방식 {#ai-policy}

글의 구조를 잡고 초안을 다듬는 데 AI 도구를 사용합니다. 다만 다음 원칙을 지킵니다.

- **측정값은 직접 확인한 것만 싣습니다.** 본문에 나오는 명령, 코드, 로그, 수치는 실제로 실행해 얻은 출력이며, 재현 절차도 함께 적습니다.
- **사람이 읽고 고칩니다.** 게시 전 문장과 근거를 확인하고, 틀린 부분은 제보를 받아 수정합니다.
- **날짜만 바꾸지 않습니다.** 내용이 실질적으로 바뀌었을 때만 수정일을 기록합니다. 오래된 내용을 최신처럼 보이게 하지 않습니다.
- **출처를 밝힙니다.** 다른 자료를 참고한 부분은 링크로 표시하고, 직접 측정한 부분과 구분합니다.

</div>

<div class="hub-section" markdown="1">

## 연결 {#contact}

- GitHub — [@SeokHun2](https://github.com/SeokHun2)
- Notion — [hun2.notion.site](http://hun2.notion.site)
- YouTube — [채널](https://youtube.com/channel/UCefvo-jzz86YXTLWRl0JDGA)
- RSS — [feed.xml]({{ '/feed.xml' | relative_url }})
- 이메일 — [lswjjhlsh49@gmail.com](mailto:lswjjhlsh49@gmail.com)

오류 제보나 질문은 [연락처]({{ '/contact/' | relative_url }}) 페이지를 참고해 주세요. 글의 명령어나 수치가 틀렸다는 제보는 실행 환경과 함께 보내 주시면 재현해 보고 고칩니다.

</div>
