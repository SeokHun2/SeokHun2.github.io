---
title: "DNS 조회 경로와 TTL·캐시: 배포·QA 환경 전환에서 옛 서버로 붙는 시간 줄이기"
excerpt: "레코드를 새 서버 IP로 바꿨는데 클라이언트는 계속 옛 서버로 붙습니다. TTL 10초는 7.08초, TTL 60초는 60.58초 뒤에야 바뀌었습니다. 이름 하나를 풀 때 거치는 계층과 각 계층의 캐시, 부정 캐싱(NXDOMAIN)이 만드는 함정을 dig 실습으로 재고, 배포·QA 환경 전환 절차로 정리합니다."
categories: [Network]
tags: [DNS, TTL, 캐시, dig, 부정캐싱, 배포, 환경전환, QA, resolv.conf, systemd-resolved, CoreDNS]
permalink: /network/dns-lookup-path-ttl-cache-deploy-qa/
toc: true
toc_sticky: true
date: 2026-12-01 08:30:00 +0900
---

## 들어가며

QA 환경의 API 주소를 새 서버로 옮겼고 권한 서버도 이미 새 IP를 답하는데, 테스트 클라이언트는 계속 옛 서버로 붙는다.

이럴 때 원인은 대개 코드보다 캐시 쪽에 있다. DNS는 "지금 값"을 물어보는 시스템이라기보다, 값과 함께 "이 값을 몇 초 동안 믿어도 되는지(TTL)"를 배포하는 시스템이기 때문이다.

로컬에 권한 서버와 캐시 리졸버를 세우고 같은 시나리오를 재 봤더니, 새 서버로 붙기까지 걸린 시간이 TTL에 따라 이렇게 달랐다.

| 시나리오 | 레코드 교체 후 클라이언트가 새 서버로 붙기까지 |
|------|:---:|
| A 레코드 TTL **10초** | **7.08초** (1초 간격 확인, 캐시에 6초 남아 있던 상태) |
| A 레코드 TTL **60초** | **60.58초** |
| TTL **0초** | 다음 질의 즉시 (캐시에 남지 않음) |
| `curl --resolve`로 호스트 고정 | **즉시** (DNS를 아예 보지 않음) |

> 배포 후 "왜 아직 옛 서버냐"의 답은 거의 항상 *아직 남은 TTL*이다. 문제는 그 TTL이 한 곳에만 있지 않고 클라이언트·OS·리졸버·애플리케이션 런타임마다 따로 남는다는 점이다.

여기서는 이름 하나를 풀 때 실제로 거치는 계층과 각 계층이 값을 붙잡는 시간을 재 보고, 배포·QA 전환에서 그 시간을 줄이거나 우회하는 절차를 정리한다.

## 실측 환경

컨테이너 안에서 `dig`(BIND 9.20.30)로 직접 질의하고, 파이썬 `dnslib`으로 권한 서버와 TTL을 지키는 캐시 리졸버를 세워 측정했다.

| 항목 | 값 |
|------|------|
| 질의 도구 | `dig` 9.20.30-1~deb13u1-Debian |
| 클라이언트 | `curl` 8.14.1, Python 3.12.16, `dnslib` 0.9.26 |
| 실험 존 | `qa.internal.test` (권한 서버 `127.0.0.1:5353`, 캐시 리졸버 `127.0.0.1:5300`) |
| 레코드 | A `127.0.0.2`(v1) → 배포 시 `127.0.0.3`(v2), TTL 10 / 60 / 0 |
| SOA | `... 2026120101 3600 600 86400 30` — 마지막 30이 MINIMUM(부정 캐시 TTL) |
| 컨테이너의 실제 리졸버 | `/etc/resolv.conf` → `nameserver 1.1.1.1`, `1.0.0.1`, `options timeout:2 attempts:2` |

캐시 리졸버는 정답은 레코드 TTL 동안, 부정답은 RFC 2308 규칙(SOA TTL과 MINIMUM 중 작은 값) 동안 저장하고, 응답할 때 남은 시간으로 TTL을 깎아서 돌려준다. 서버 쪽에는 질의 로그를 남겨 MISS/HIT를 셌다.

## 1. 이름 하나를 풀 때 거치는 다섯 계층

`ping api.qa.example.com` 한 줄에도 여러 프로그램이 순서대로 개입한다.

| 순서 | 계층 | 실제로 하는 일 | 캐시를 갖는가 | 값이 바뀌면 누가 늦는가 |
|:---:|------|------|:---:|------|
| 1 | 애플리케이션 | `getaddrinfo()` 호출. HTTP 클라이언트·런타임이 결과를 또 저장 | **예** (런타임별) | JVM·브라우저·커넥션 풀 |
| 2 | NSS / glibc 리졸버 | `/etc/nsswitch.conf` 순서대로 `files`(`/etc/hosts`) → `dns` 조회 | **아니오** | — |
| 3 | 로컬 스텁·캐시 | `systemd-resolved`(127.0.0.53), `nscd`, 컨테이너면 보통 없음 | **예** | OS·컨테이너 |
| 4 | 재귀 리졸버 | ISP·공용(1.1.1.1)·사내 리졸버. 루트→TLD→권한 서버를 대신 따라감 | **예** (핵심) | 사내·공용 리졸버 |
| 5 | 권한 서버 | 존 파일의 값을 TTL과 함께 응답 | 아니오 (권한 데이터) | 없음 (즉시 반영) |

"레코드를 바꿨다"는 것은 5번 계층이 바뀌었다는 뜻일 뿐이고, 클라이언트가 보는 값은 1~4번의 캐시가 차례로 만료된 뒤에야 바뀐다.

### 1.1 앱이 보는 경로와 dig가 보는 경로는 다르다

같은 이름을 `getent`(앱이 쓰는 경로)와 `dig`(DNS를 직접 보는 경로)로 각각 확인했다.

```text
$ getent hosts example.com
2606:4700:10::ac42:93f3 example.com
2606:4700:10::6814:179a example.com

$ getent ahostsv4 example.com | head -3
104.20.23.154   STREAM example.com
104.20.23.154   DGRAM
104.20.23.154   RAW
```

`getent hosts`는 여기서 IPv6 주소만 보여 줬고, `ahosts`는 소켓 타입별로 IPv4 주소를 나열했다. 같은 이름을 같은 순간에 풀었는데도 명령에 따라 보이는 값과 형식이 다르다. 반면 `dig`는 A와 AAAA를 따로 묻는다.

> "코드에서는 되는데 서버에서는 안 된다"의 상당수는 `/etc/hosts`, NSS 순서, IPv6 우선 정책처럼 DNS 서버가 답하지 않는 계층에서 갈린다. 그래서 진단은 `getent ahosts <이름>`으로 시작하는 편이 빠르다.

### 1.2 재귀 플래그를 끄면 리졸버의 캐시가 보인다

`+norecurse`(RD=0)로 물으면 리졸버는 재귀 조회를 하지 않고 자기 캐시에 있는 것만 답하므로, 캐시에 들어 있는지를 눈으로 확인할 수 있다.

```text
$ dig @1.1.1.1 example.com A +norecurse +noall +comments +answer
;; ->>HEADER<<- opcode: QUERY, status: NOERROR, id: 585
;; flags: qr ra ad; QUERY: 1, ANSWER: 2, AUTHORITY: 0, ADDITIONAL: 1
example.com.   51   IN   A   172.66.147.243
```

응답 플래그에 `rd`가 없고 답은 2건이다. TTL 51초는 존 설정값(300초)에서 줄어든 값, 즉 남은 51초이니 이 답은 캐시에서 나왔다.

같은 명령을 한 번도 물어본 적 없는 이름으로 보내면 이렇게 된다.

```text
;; ->>HEADER<<- opcode: QUERY, status: SERVFAIL
; EDE: 0 (Other): (no local cache to fulfill non recursion (RD=0) request)
```

리졸버가 "네가 재귀를 막았는데 내 캐시에 그 이름은 없다"고 그대로 말해 주는데(EDE, RFC 8914), 캐시 미스와 권한 실패를 구분하는 가장 빠른 신호다.

### 1.3 루트에서 내려오는 경로는 환경에 따라 관측이 막힌다

`dig +trace`는 루트 서버부터 직접 질의하며 위임(delegation)을 따라간다.

```text
$ dig +trace example.com A
.                       515135  IN  NS  a.root-servers.net.
;; Received 525 bytes from 1.1.1.1#53(1.1.1.1) in 8 ms
;; communications error to 170.247.170.2#53: connection refused
```

첫 홉(루트 NS 목록)은 리졸버 캐시에서 받았지만, 그다음 루트 서버로의 직접 질의는 이 환경에서 막혀 있었다. 실제 QA·사내망에서도 아웃바운드 53/UDP가 막혀 있으면 같은 일이 생긴다.

> `+trace`가 실패했다고 "DNS가 깨졌다"로 읽으면 안 된다. 위임을 따라가는 질의는 보안 정책으로 차단되는 경우가 흔하고, 그때는 재귀 리졸버에 묻는 질의(1.2)만으로 충분하다.

## 2. TTL은 '약속'이 아니라 '남은 시간'이다

RFC 1034는 TTL을 이렇게 정의한다.

> The meaning of the TTL field is a time limit on how long an RR can be kept in a cache. This limit does not apply to authoritative data in zones; it is also timed out, but by the refreshing policies for the zone. … While short TTLs can be used to minimize caching, and a zero TTL prohibits caching, the realities of Internet performance suggest that these times should be on the order of days for the typical host. If a change can be anticipated, the TTL can be reduced prior to the change to minimize inconsistency during the change, and then increased back to its former value following the change.
> (RFC 1034 §3.6)

마지막 문장이 중요하다. TTL을 미리 낮춰 두고 변경한 뒤 끝나면 되돌리라는 절차를 표준이 직접 권고하고 있다.

### 2.1 캐시는 TTL을 깎아서 응답한다

캐시 리졸버를 통해 같은 이름을 두 번 물었다(3.4초 간격).

```text
$ dig @127.0.0.1 -p 5300 qa.internal.test A +noall +answer
qa.internal.test.   10   IN   A   127.0.0.2     # MISS: 권한 서버 값 그대로
qa.internal.test.    6   IN   A   127.0.0.2     # 3.4초 뒤: 남은 시간으로 깎임
```

이 숫자가 언제 만료되는지 알려 주는 계기판 역할을 한다. 같은 리졸버에 반복 질의했는데 TTL이 줄지 않고 매번 같은 값이라면 캐시보다는 권한 서버에서 온 응답일 가능성이 크다.

### 2.2 캐시는 한 벌이 아니다

공용 리졸버 1.1.1.1에 같은 이름을 10초에 걸쳐 세 번 물었다(각 질의 응답에서 A 레코드 한 줄씩 발췌).

```text
example.com.   111  IN  A  172.66.147.243
example.com.    89  IN  A  104.20.23.154      (5초 뒤)
example.com.   176  IN  A  172.66.147.243     (다시 5초 뒤)
```

시간이 흘렀는데 TTL이 줄지 않고 오히려 늘었다. 캐시 하나 대신 여러 인스턴스(애니캐스트 PoP·캐시 샤드)가 응답하고 인스턴스마다 값을 채운 시각이 다르다고 보면 자연스럽게 설명된다.

> "리졸버 한 곳에서 확인했으니 전파됐다"는 결론은 위험하다. 같은 IP라도 질의마다 다른 인스턴스가 답할 수 있고, 사내 리졸버·ISP 리졸버·클라이언트 OS 캐시는 더 따로 논다.

## 3. 배포: 레코드를 바꿔도 캐시는 옛 IP를 준다

권한 서버 레코드를 v1(`127.0.0.2`)에서 v2(`127.0.0.3`)로 바꾸고, 세 곳을 동시에 확인했다. TTL은 10초다.

```text
$ dig @127.0.0.1 -p 5353 qa.internal.test A +noall +answer   # 권한 서버
qa.internal.test.   10   IN   A   127.0.0.3

$ dig @127.0.0.1 -p 5300 qa.internal.test A +noall +answer   # 캐시 리졸버
qa.internal.test.    6   IN   A   127.0.0.2
```

권한 서버는 이미 v2를 주지만 캐시는 6초가 남아 v1을 계속 준다. 이 상태에서 클라이언트가 실제로 어느 서버에 접속하는지 봤다.

| 시점 | 리졸버가 준 IP | 실제 접속한 서버 |
|------|:---:|:---:|
| 배포 직전 | 127.0.0.2 | v1 |
| 배포 직후 (캐시 6초 남음) | 127.0.0.2 | **v1 (옛 서버)** |
| 7.08초 뒤 | 127.0.0.3 | v2 |
| `curl --resolve`로 고정 | (질의 안 함) | v2 |

TTL을 60초로 올려 같은 실험을 반복하니 전환까지 60.58초가 걸렸다. 교체 지연은 레코드에 남아 있던 TTL과 거의 같다.

### 3.1 TTL 0은 만능이 아니다

TTL 0은 "지금 이 트랜잭션에만 쓰고 캐시하지 말라"는 뜻이다(RFC 1034: *a zero TTL prohibits caching*). 측정에서도 세 번 연속 질의가 모두 캐시 MISS로 권한 서버까지 갔다.

| TTL | 전환 속도 | 대가 |
|:---:|------|------|
| 0 | 즉시 | 매 요청이 권한 서버까지 감. 트래픽·지연·장애 전파 위험 |
| 60 | 1분 내 | 배포 창에는 적합. 평시 유지에는 잦은 질의 |
| 300~3600 | 수 분~1시간 | 평시 기본값. 배포 직후 지연을 감수 |
| 86400 | 하루 | 거의 바꾸지 않는 고정 인프라 |

그래서 실무 절차는 배포 24~48시간 전에 TTL을 60초로 낮추고, 배포·검증을 마친 뒤 TTL을 원래 값으로 되돌리는 순서가 된다. RFC 1034가 권고한 그대로다.

## 4. 부정 캐싱: 없는 이름은 더 오래 남는다

레코드가 *없다*는 답도 캐시되는데, 이쪽이 더 고약하다. 새 서브도메인을 배포 직전에 만들면 그 전에 들어온 NXDOMAIN이 캐시에 남아 있기 때문이다.

권한 서버가 `new.qa.internal.test`에 NXDOMAIN을 답하게 두고, 그 뒤에 레코드를 추가했다.

```text
$ dig @127.0.0.1 -p 5300 new.qa.internal.test A
;; ->>HEADER<<- opcode: QUERY, status: NXDOMAIN
;; AUTHORITY SECTION:
qa.internal.test.  30  IN  SOA  ns1.qa.internal.test. admin.qa.internal.test. 2026120101 3600 600 86400 30
```

부정답의 TTL은 SOA 레코드가 나른다. RFC 2308 §5는 그 값을 SOA.MINIMUM과 SOA TTL 중 작은 값으로 정하고, §6은 캐시에서 꺼낼 때 SOA TTL을 저장된 시간만큼 깎아 내보내야 한다고 규정한다.

| 시점 | 권한 서버 | 캐시 리졸버 |
|------|:---:|:---:|
| 레코드 추가 직후 | A 127.0.0.3 (NOERROR) | **NXDOMAIN** |
| +29.68초 | A 127.0.0.3 | A 127.0.0.3 |

레코드가 생겼는데도 29.68초 동안 "그런 이름 없다"가 유지됐다. 실제 인터넷에서는 이 값이 훨씬 커서, 존재하지 않는 이름을 재귀 질의하면 루트 SOA가 TTL 86,400으로 돌아온다.

```text
$ dig @1.1.1.1 zz-dnscheck-20261201.test A +noall +comments +authority
;; ->>HEADER<<- opcode: QUERY, status: NXDOMAIN, id: 44440
;; flags: qr rd ra ad; QUERY: 1, ANSWER: 0, AUTHORITY: 1, ADDITIONAL: 1

;; AUTHORITY SECTION:
.               86400   IN   SOA   a.root-servers.net. nstld.verisign-grs.com. 2026113002 1800 900 604800 86400
```

> RFC 2308은 리졸버가 부정답을 1~3시간 정도로 제한해 캐시하도록 권고하고, 하루를 넘기는 값을 문제로 본다. 그 상한을 넘겨 잡아 두는 리졸버도 있으니 새 이름은 전환 직전에 만들지 말고 미리 만들어 두는 편이 안전하다.

예외도 하나 있다. SERVFAIL 같은 실패 응답은 캐시하지 않는 것이 기본이고, 캐시하더라도 5분을 넘기지 못한다(RFC 2308 §7.1).

## 5. 클라이언트 계층은 각자 다른 시간을 붙잡는다

DNS 리졸버만 봐서는 부족하다. 그 위에서 애플리케이션과 런타임이 값을 한 겹 더 붙잡는다.

| 계층 | 기본 동작 | 근거·설정 |
|------|------|------|
| glibc 리졸버 | 호출마다 `resolv.conf`의 서버에 질의. 캐시는 별도 데몬(nscd) 몫 | `resolv.conf(5)` — `ndots` 기본 1, `timeout` 기본 5초, `attempts` 기본 2, nameserver 최대 3 |
| systemd-resolved | 127.0.0.53 스텁에서 캐시·DNSSEC 검증 | `resolvectl flush-caches`로 비움 |
| JVM | 양성 30초, 음성 10초 캐시 (구현값, `-1`=영구) | `networkaddress.cache.ttl` / `networkaddress.cache.negative.ttl` (`java.security`) |
| CoreDNS (K8s) | 최대 3600초(정답)·1800초(부정답) | `cache` 플러그인. `serve_stale` 기본 1시간 |
| 브라우저 | 자체 DNS 캐시 유지 | Chrome은 `chrome://net-internals/#dns`에서 확인·삭제 |

JVM의 이 값은 시스템 속성이 아니라 보안 속성이다. Oracle 문서는 같은 뜻의 Oracle JDK 전용 시스템 속성 `sun.net.inetaddr.ttl`은 "can be set as a command-line option"이라고 하면서, 권장하는 방법은 보안 속성 `networkaddress.cache.ttl`이라고 적는다. 그래서 명령줄에서 급히 바꿀 때는 `-Dsun.net.inetaddr.ttl=`을 쓰고, 이미지에 고정할 때는 `java.security`를 고친다.

CoreDNS에는 함정이 하나 더 있다. `serve_stale`이 켜져 있으면 만료된 값을 계속 내주고(기본 1시간), `keepttl`을 쓰면 캐시가 남은 시간을 깎지 않는다. CoreDNS 문서는 이 조합이 "다운스트림이 옛 답을 쓰게 만들 수 있다"고 경고한다.

### 5.1 Kubernetes에서는 질의 자체가 늘어난다

파드의 `/etc/resolv.conf`는 대개 이렇게 생겼다.

```text
nameserver 10.32.0.10
search <namespace>.svc.cluster.local svc.cluster.local cluster.local
options ndots:5
```

`ndots:5`는 "점이 5개 미만이면 절대 질의를 하지 말고 search를 먼저 붙여라"는 뜻이다. 그래서 `api.qa.example.com`(점 3개) 한 번이 search 목록 3개 × A/AAAA + 절대 질의로 늘어나 최대 8번의 질의가 된다.

> 외부 API 주소를 다룰 때는 FQDN 끝에 점을 찍거나(`api.qa.example.com.`), 파드 `dnsConfig`의 `ndots`를 2로 낮춘다. QA 전환 후 "가끔 5초씩 느리다"는 증상이 ndots와 search 조합에서 나오는 경우가 많다.

## 6. 그래서 배포·QA 전환은 이렇게 한다

### 6.1 DNS로 스위치하지 않는다

DNS는 클라이언트 캐시를 통제할 수 없어서 전환 스위치로 쓰기에 나쁘다. 전환은 리버스 프록시나 로드밸런서에서 하는 편이 정확한데, 클라이언트는 같은 이름을 계속 보고 뒤에서 어느 업스트림으로 보낼지는 프록시가 정하기 때문이다. DNS는 "프록시를 가리키는 한 줄"로만 유지한다. 프록시 뒤에서 클라이언트 IP·Host 헤더가 어떻게 바뀌는지는 [API 장애 재현 글]({{ '/qa/api-failure-reproduction-curl-har-trace/' | relative_url }})의 `--resolve` 절과 이어진다.

신규 리전이나 신규 인프라처럼 DNS를 꼭 바꿔야 한다면 이렇게 진행한다.

1. D-2일: 해당 레코드 TTL을 60초로 낮춘다. 남은 캐시가 새 TTL로 갈아치워질 때까지 기다린다(기존 TTL만큼).
2. D-1일: 각 리졸버에서 TTL이 60으로 내려갔는지 확인한다.
3. 당일: 레코드를 교체하고, 권한 서버 → 캐시 리졸버 → 클라이언트 순으로 확인한다.
4. 검증 후: TTL을 원래 값으로 되돌린다(이때도 남은 60초를 기다린 뒤).

### 6.2 확인은 계층별로 한 번씩

| 확인 대상 | 명령 | 보는 것 |
|------|------|------|
| 권한 서버 | `dig @<권한IP> api.qa.example.com A` | 새 값이 즉시 보이는가 |
| 재귀 리졸버 | `dig @1.1.1.1 api.qa.example.com A` | TTL이 줄어드는 값인가(캐시) |
| 로컬 스텁 | `dig @127.0.0.53 api.qa.example.com A` | OS 캐시가 갱신됐는가 |
| 앱 경로 | `getent ahosts api.qa.example.com` | AAAA/A 순서, hosts 우선 여부 |
| 실제 접속 | `curl -sS -o /dev/null -w '%{http_code} %{remote_ip}\n' http://api.qa.example.com/health` | 어느 IP로 붙었는가 |

`curl`의 `%{remote_ip}`는 DNS가 준 값이 아니라 실제로 연결한 IP를 보여 주기 때문에, 전환 검증에서는 이 한 줄이 가장 정직하다.

### 6.3 캐시를 비우는 명령

| 환경 | 명령 |
|------|------|
| systemd-resolved | `sudo resolvectl flush-caches` (확인: `resolvectl statistics`) |
| nscd | `sudo nscd -i hosts` |
| Windows | `ipconfig /flushdns` |
| macOS | `sudo dscacheutil -flushcache; sudo killall -HUP mDNSResponder` |
| Chrome | `chrome://net-internals/#dns` → Clear host cache |
| JVM / 컨테이너 | 재시작 (속성은 시작 시에만 읽음) |

직접 돌려 보고 수치를 인용한 것은 `dig`·`getent`·`curl`, 그리고 `dnslib`으로 세운 랩이다. `resolvectl`, `ipconfig`, `dscacheutil`, 브라우저 내부 캐시, 도커·쿠버네티스 설정은 각 플랫폼 문서를 기준으로 적었고 이 환경에서 실행하지는 않았다.

### 6.4 QA에서는 '고정'이 '전파'보다 빠르다

테스트가 환경 전환에 흔들린다면 DNS를 믿기보다 호스트를 고정하는 편이 낫다. 대상 서버를 명시하니 "옛 서버로 붙어 실패"와 "코드가 실패"가 분리된다.

```text
# DNS를 우회해 특정 서버로 고정 (Host 헤더는 그대로 qa.internal.test)
$ curl -sS --resolve qa.internal.test:8080:127.0.0.3 \
       -o /dev/null -w '%{http_code} %{remote_ip}\n' http://qa.internal.test:8080/
200 127.0.0.3
```

같은 명령의 응답 본문은 `{"version": "v2", "listen": "127.0.0.3", "host_header": "qa.internal.test:8080"}`이었으니, 이름은 그대로 두고 접속 대상만 바꾼 것이 확인된다.

같은 목적으로 쓸 수 있는 수단은 상황마다 다르다.

| 상황 | 수단 |
|------|------|
| 로컬 PC에서 한 번만 | `curl --resolve`, `dig @서버` |
| 도커 컴포즈 | `extra_hosts: ["api.qa.example.com:10.0.3.7"]` |
| 쿠버네티스 파드 | `hostAliases`(파드 단위 `/etc/hosts`), 또는 `dnsConfig`로 nameserver·ndots 조정 |
| E2E 스위트 전체 | 테스트 전용 리졸버(예: 테스트용 CoreDNS)로 이름 고정 |

## 7. 진단 체크리스트

증상별로 첫 명령을 정해 두면 대화가 빨라진다.

| 증상 | 첫 명령 | 확인할 것 |
|------|------|------|
| "배포했는데 옛 서버로 붙는다" | `dig @리졸버 <이름>` | TTL이 남은 시간인가(캐시) / 원래 값인가(권한) |
| "어떤 클라이언트만 다르다" | `getent ahosts <이름>` | hosts 파일, IPv6 우선, search 도메인 |
| "새 서브도메인이 안 된다" | `dig @리졸버 <새이름>` | NXDOMAIN인가, SOA TTL이 얼마인가 |
| "가끔 5초씩 느리다" | `dig <이름>`의 `Query time`, 파드 `resolv.conf` | ndots·search 확장, `attempts`×`timeout` |
| "타임아웃만 난다" | `dig @1.1.1.1 <이름> +norecurse` | 캐시 미스인지(EDE), 53/UDP 차단인지 |
| "리졸버는 맞는데 앱이 다르다" | 앱 로그의 접속 IP, `curl -w '%{remote_ip}'` | JVM·브라우저·커넥션 풀 캐시 |

## 마치며

DNS 값을 제대로 바꿨는데도 옛 서버로 붙는 것은, 계층마다 그 값을 언제까지 믿을지 서로 다르게 알고 있어서다. 권한 서버는 즉시 바뀌지만 캐시는 TTL만큼, 런타임은 자기 기본값만큼 옛 값을 더 붙잡는다.

그래서 전환은 DNS 대신 프록시에서 하고, DNS를 바꿔야 한다면 TTL을 미리 낮췄다가 바꾼 뒤 되돌린다. 검증은 리졸버별 `dig`와 앱 경로 `getent`, 그리고 실제 접속 IP로 한다. 다만 수치는 `dnslib`으로 세운 로컬 랩에서 잰 값이고, 런타임과 플랫폼별 캐시 동작은 문서를 기준으로 적었다는 점은 감안해야 한다.

## 참고 자료

- RFC 1034, Domain Names: Concepts and Facilities, §3.6 (TTL의 의미, 변경 전 TTL 조정 권고): https://www.rfc-editor.org/rfc/rfc1034.html
- RFC 2308, Negative Caching of DNS Queries, §5 (부정 TTL = min(SOA.MINIMUM, SOA TTL), 1~3시간 상한 권고), §6, §7.1: https://www.rfc-editor.org/rfc/rfc2308.html
- RFC 8914, Extended DNS Errors (EDE): https://www.rfc-editor.org/rfc/rfc8914.html
- resolv.conf(5), `ndots`·`timeout`·`attempts` 기본값, search 확장, nameserver 최대 3개: https://man7.org/linux/man-pages/man5/resolv.conf.5.html
- systemd-resolved.service(8), 127.0.0.53 스텁 리졸버, 캐시·검증, `/etc/hosts` 합성: https://www.freedesktop.org/software/systemd/man/latest/systemd-resolved.service.html
- resolvectl(1), `query`, `statistics`, `flush-caches`: https://www.freedesktop.org/software/systemd/man/latest/resolvectl.html
- Java Networking (JDK), `networkaddress.cache.ttl` 기본 30초, `networkaddress.cache.negative.ttl` 기본 10초: https://docs.oracle.com/en/java/javase/25/core/java-networking.html
- Oracle, Networking Properties (JDK 8), `sun.net.inetaddr.ttl`은 `networkaddress.cache.ttl`과 같은 뜻의 명령줄 속성: https://docs.oracle.com/javase/8/docs/technotes/guides/net/properties.html
- CoreDNS cache 플러그인, 정답 3600초/부정답 1800초 상한, `serve_stale`, `keepttl` 주의: https://coredns.io/plugins/cache/
- Kubernetes, DNS for Services and Pods (`ndots:5`, search 목록): https://kubernetes.io/docs/concepts/services-networking/dns-pod-service/
- curl man page, `--resolve`, `--write-out`의 `remote_ip`: https://curl.se/docs/manpage.html

## 부록: 실측 환경과 스크립트

| 파일 | 역할 |
|------|------|
| `origin.py` | `qa.internal.test` 권한 서버(5353). 질의마다 `state/zone.json`을 다시 읽어 레코드 교체를 즉시 반영, 질의 JSONL 로그 |
| `cache.py` | TTL을 지키는 캐시 리졸버(5300). 정답은 레코드 TTL, 부정답은 RFC 2308 규칙으로 저장하고 남은 TTL로 깎아 응답 |
| `servers.py` | DNS가 가리키는 두 대의 HTTP 서버(v1 `127.0.0.2:8080`, v2 `127.0.0.3:8080`) |
| `client.py` | 리졸버에 물어본 IP로 직접 접속하는 최소 클라이언트(어느 IP로 붙었는지 기록) |
| `measure.py` | 양성 TTL 감소, 배포 전환, 부정 캐싱, TTL 0, TTL 60, 공용 리졸버 비교 |
| `run.sh` | 서버 기동과 측정을 한 번에 실행 |

측정값 원본은 `out/results.json`에 남는다. TTL 60 시나리오는 1초 간격으로 접속을 시도해 전환 시점을 재기 때문에, 보고된 초는 실제 만료 시점보다 최대 1초 늦다.
