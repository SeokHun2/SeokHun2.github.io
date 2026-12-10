---
title: "Network"
permalink: /network/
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
  "느린데요"에서 멈추지 않고, 어느 계층에서 무엇이 잘못됐는지 확인하는 과정을 정리합니다.
  TCP/IP와 HTTP의 동작 원리, 패킷을 직접 뜯어보는 분석, 그리고 실제 장애를 좁혀가는 트러블슈팅 기록입니다.
</p>

<ul class="hub-topics">
  <li class="chip">TCP/IP</li>
  <li class="chip">HTTP · HTTPS</li>
  <li class="chip">DNS</li>
  <li class="chip">패킷 분석</li>
  <li class="chip">Wireshark · tcpdump</li>
  <li class="chip">트러블슈팅</li>
</ul>

<div class="hub-section" markdown="1">

## 이 페이지에 대하여 {#about}

네트워크 문제는 "느리다"는 말에서 시작해 "어느 계층에서, 무엇이, 몇 밀리초를 더했는가"로 끝나야 합니다. 이곳에서는 애플리케이션 코드는 그대로인데 응답 시간만 바뀌는 상황을 중심으로 기록합니다. TCP의 연결·종료 과정과 커널 설정, HTTP 버전에 따른 전송 방식, DNS와 TLS처럼 요청이 나가기 전에 거치는 단계, 그리고 그 단계를 눈으로 확인하는 패킷 분석 절차입니다. 증상 → 가설 → 확인 명령 → 측정값 → 처방 순서로 정리합니다.

처음 오셨다면 [TIME_WAIT과 포트 고갈]({% post_url 2026-11-27-time-wait-and-port-exhaustion %}) → [Nagle과 지연 ACK의 40ms]({% post_url 2026-12-04-nagle-delayed-ack-40ms %}) → [listen backlog와 SYN 드롭]({% post_url 2026-12-07-listen-backlog-syn-drop %}) 순서를 권합니다. 연결을 맺고(backlog), 보내고(Nagle), 끊는(TIME_WAIT) 세 지점에서 생기는 대표적인 지연을 차례로 보게 됩니다. 그 뒤에 [HTTP/1.1·HTTP/2·HTTP/3 비교]({% post_url 2026-11-29-http-keepalive-h2-h3-hol-blocking %}), [DNS TTL과 캐시]({% post_url 2026-12-01-dns-lookup-path-ttl-cache-deploy-qa %}), [TLS 인증서 체인]({% post_url 2026-12-10-tls-certificate-chain-name-expiry %})를 읽으면 배포·환경 전환에서 생기는 문제까지 이어집니다.

측정은 Linux 컨테이너와 macOS에서 curl 8.x, `ss`·`nstat`, tcpdump·Wireshark, Python 3.13의 `socket`·`http.server`, Node.js 22로 했습니다. 지연 수치는 하드웨어와 커널 버전에 따라 달라지므로, 본문의 값은 "이 설정에서 이런 차이가 난다"는 방향으로 읽고 직접 재현해 보시길 권합니다. 재현에 쓴 스크립트와 설정값도 글마다 함께 적어 두었습니다.

</div>

<div class="hub-section" markdown="1">

## TCP/IP & HTTP {#tcpip}

3-way handshake부터 혼잡 제어, TIME_WAIT, HTTP/1.1과 HTTP/2 · HTTP/3의 차이까지 —
"왜 이 요청이 이렇게 동작하는가"를 설명할 수 있도록 계층별로 정리합니다.
TLS 핸드셰이크와 인증서, DNS 조회 순서도 같은 맥락에서 다룹니다.

</div>

<div class="hub-section" markdown="1">

## 패킷 분석 {#packet}

Wireshark와 tcpdump로 실제 트래픽을 보고 읽는 연습을 기록합니다.
필터 문법, 재전송(retransmission)과 RST 패킷 해석, 지연이 발생하는 지점 찾기, 캡처 파일을 남기는 습관까지 실습 위주로 다룹니다.

</div>

<div class="hub-section" markdown="1">

## 트러블슈팅 {#troubleshooting}

증상에서 원인까지 좁혀가는 순서를 남깁니다.
연결은 되는데 응답이 없는 경우, 간헐적으로 끊기는 경우, 특정 환경에서만 느린 경우처럼 재현이 어려운 문제를 계층별로 확인하는 절차를 정리합니다.

</div>

<div class="hub-section" markdown="1">

## Network 글 모아보기 {#network-posts}

{% assign net_posts = site.categories["Network"] %}
{% assign net_count = net_posts.size | default: 0 %}
{% if net_count > 0 %}
<div class="entries-list">
  {% for post in net_posts %}
    {% include archive-single.html type="list" %}
  {% endfor %}
</div>
{% else %}
<div class="hub-empty" markdown="1">
**아직 Network 카테고리로 발행된 글이 없습니다.**

새 글은 front matter에 `categories: [Network]` 를 넣으면 이 목록과 상단 **Network** 메뉴에 자동으로 모입니다.
그 밖의 글은 [전체 아카이브]({{ '/categories/' | relative_url }})에서 볼 수 있습니다.
</div>
{% endif %}

</div>
