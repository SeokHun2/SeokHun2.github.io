---
title: "브라우저는 되는데 API만 인증서 오류 — 체인·이름·만료를 실측으로"
excerpt: "중간 인증서를 빠뜨린 서버에 curl·Python·Node는 모두 실패했지만 Chromium 158은 인증서 속 주소에서 중간 인증서를 받아 와 접속에 성공했습니다. 인증서 오류의 세 가지 원인(체인·이름·기간)을 로컬 서버 5개와 클라이언트 4종으로 재현하고, 오류 메시지 읽는 법과 만료 30일 전에 잡는 테스트를 주니어 눈높이로 정리합니다."
categories: [Network]
tags: [TLS, 인증서, 중간인증서, SAN, 인증서만료, openssl, curl, 트러블슈팅]
permalink: /network/tls-certificate-chain-name-expiry/
toc: true
toc_sticky: true
date: 2026-12-10 07:45:00 +0900
---

## 들어가며: 브라우저로 열면 잘 되는데요

이런 말을 들어 본 적이 있을 것이다. "브라우저로 열면 멀쩡한데, 테스트 코드에서만 SSL 오류가 나요." "어제까지 되던 API가 오늘 아침부터 전부 실패해요." 서버 코드는 그대로다. 이럴 때 먼저 의심해 볼 곳 중 하나가 **인증서**다.

인증서 오류는 메시지가 길고 낯설다. 그래서 `verify=False`로 꺼 버리고 넘어가기 쉽다. 이 글은 대표적인 원인 세 가지(체인·이름·기간)를 직접 재현한다. 메시지 몇 단어로 셋을 구분하는 법도 정리한다.

이 글을 읽고 나면 할 수 있는 것:

1. 인증서 오류 메시지를 보고 **체인·이름·기간** 중 무엇이 문제인지 구분할 수 있다.
2. `openssl` 명령 한 줄로 서버가 **무엇을 보내는지** 확인할 수 있다.
3. 인증서가 **만료되기 30일 전에** 알려 주는 테스트를 만들 수 있다.

먼저 결과부터 보자. 실험용 인증 기관을 만들고, 설정이 다른 HTTPS 서버 5개를 띄웠다. 그리고 클라이언트 4종으로 접속했다(실측). O는 접속 성공, X는 인증서 오류다.

| 서버 | curl | Py | Node | 브라우저 |
|---|:-:|:-:|:-:|:-:|
| ① 정상 | O | O | O | O |
| ② 중간 빠짐 | X | X | X | **O** |
| ③ 이름 다름 | X | X | X | X |
| ④ 만료 | X | X | X | X |
| ⑤ 곧 만료 | O | O | O | O |

Py는 Python requests, 브라우저는 Chromium이다. ②번 줄이 이 글의 출발점이다. **브라우저만 성공했다.** ⑤번은 모두 성공했지만, 20일 뒤에는 ④번이 된다.

---

## 먼저 알아둘 용어

- **TLS**: HTTPS의 "S"다. 주고받는 내용을 암호화하고, 상대 서버가 진짜인지 확인한다. 예전 이름인 SSL이 오류 메시지에 아직 남아 있다.
- **인증서**: 서버의 신분증이다. "이 공개 키의 주인은 `api.example.com`"이라는 내용과 유효 기간이 적혀 있다.
- **CA(인증 기관)**: 인증서에 서명해 주는 기관이다. 신분증을 발급하는 관청에 비유할 수 있다.
- **루트 인증서와 중간 인증서**: 루트는 맨 위 CA의 인증서다. OS나 브라우저에 **미리 설치**되어 있다. 루트와 서버 인증서 사이에는 **중간 인증서**가 낄 수 있다. 이 글의 실험도 그렇게 만들었다.
- **인증서 체인**: 서버 인증서 → 중간 인증서 → 루트로 이어지는 서명의 고리다. 고리가 하나라도 빠지면 확인에 실패한다.
- **SAN(주체 대체 이름)**: 인증서에 적힌 "이 인증서를 쓸 수 있는 도메인 이름" 목록이다. 접속한 주소가 이 목록에 있어야 한다.

---

## 실측 환경

| 항목 | 값 |
|---|---|
| 서버 | Python 3.13.18 `ssl` + `http.server` |
| curl | 8.5.0 (OpenSSL 3.0.13) |
| Python | requests 2.34.2 (OpenSSL 3.5.9) |
| Node | v22.23.5 `fetch` |
| 브라우저 | Chromium 158 (Playwright 1.63) |
| 인증서 | 실험용 루트·중간 CA를 직접 만듦 |

모든 서버는 한 컴퓨터(`localhost`)에서 돌렸다. 실험용 루트 인증서는 클라이언트마다 믿도록 설정했다. curl은 `--cacert`, Python은 `verify=`, Node는 `NODE_EXTRA_CA_CERTS`, Chromium은 사용자 인증서 저장소(NSS)를 썼다. 인증서는 2026-12-10 07:54(KST)에 만들었다. 본문에서 **실측**이라고 쓴 출력은 모두 이 환경에서 나왔다.

서버 5개의 설정은 다음과 같다.

- ① 8443: 서버 인증서 + 중간 인증서(정상)
- ② 8444: 서버 인증서만(중간 빠짐)
- ③ 8445: `www.lab.test`용 인증서
- ④ 8446: 열흘 전에 만료된 인증서
- ⑤ 8447: 20일 뒤 만료되는 인증서

②~⑤의 인증서도 이름이나 기간 말고는 ①과 같은 CA가 서명했다.

---

## 1. 체인: 서버가 중간 인증서를 빠뜨리면

첫 번째 개념이다. **서버는 자기 인증서와 함께 중간 인증서도 보내야 한다.** 클라이언트는 루트만 가지고 있기 때문이다.

<svg viewBox="0 0 520 300" width="100%" role="img" aria-label="인증서 체인 그림. 정상 서버는 서버 인증서와 중간 인증서를 보내고, 클라이언트는 미리 가진 루트 인증서까지 서명을 따라가 확인한다. 중간 인증서를 빠뜨린 서버는 고리가 끊겨 curl, Python, Node는 실패하지만, Chromium은 인증서 안의 AIA 주소에서 중간 인증서를 받아 와 성공했다.">
  <style>
    .ch-h { font: 600 14px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #1e293b; }
    .ch-b { font: 600 13px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #1e293b; }
    .ch-s { font: 12px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #475569; }
    .ch-r { font: 600 13px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #b91c1c; }
    .ch-g { font: 600 13px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #15803d; }
    .ch-sent { fill: #dbeafe; stroke: #3b82f6; stroke-width: 1.2; }
    .ch-have { fill: #dcfce7; stroke: #16a34a; stroke-width: 1.2; }
    .ch-miss { fill: #fff; stroke: #dc2626; stroke-width: 1.5; stroke-dasharray: 5 4; }
    .ch-ar { stroke: #334155; stroke-width: 1.5; }
    .ch-arx { stroke: #dc2626; stroke-width: 1.5; stroke-dasharray: 4 3; }
  </style>
  <defs>
    <marker id="ch-m" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="#334155"/></marker>
    <marker id="ch-mx" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="#dc2626"/></marker>
  </defs>
  <rect x="0" y="0" width="520" height="300" rx="8" fill="#f8fafc"/>
  <text class="ch-h" x="260" y="26" text-anchor="middle">서명을 따라 루트까지 이어져야 한다</text>
  <text class="ch-b" x="20" y="58">① 정상 (8443)</text>
  <text class="ch-s" x="500" y="58" text-anchor="end">화살표: 서명해 준 쪽 → 받은 쪽</text>
  <rect class="ch-sent" x="20" y="68" width="140" height="52" rx="6"/>
  <text class="ch-b" x="90" y="90" text-anchor="middle">서버 인증서</text>
  <text class="ch-s" x="90" y="108" text-anchor="middle">localhost</text>
  <rect class="ch-sent" x="190" y="68" width="140" height="52" rx="6"/>
  <text class="ch-b" x="260" y="90" text-anchor="middle">중간 인증서</text>
  <text class="ch-s" x="260" y="108" text-anchor="middle">Lab Intermediate CA</text>
  <rect class="ch-have" x="360" y="68" width="140" height="52" rx="6"/>
  <text class="ch-b" x="430" y="90" text-anchor="middle">루트 인증서</text>
  <text class="ch-s" x="430" y="108" text-anchor="middle">Lab Root CA</text>
  <line class="ch-ar" x1="190" y1="94" x2="161" y2="94" marker-end="url(#ch-m)"/>
  <line class="ch-ar" x1="360" y1="94" x2="331" y2="94" marker-end="url(#ch-m)"/>
  <text class="ch-s" x="175" y="140" text-anchor="middle">서버가 보낸다</text>
  <text class="ch-s" x="430" y="140" text-anchor="middle">클라이언트에 미리 있다</text>
  <text class="ch-b" x="20" y="178">② 중간 빠짐 (8444)</text>
  <rect class="ch-sent" x="20" y="188" width="140" height="52" rx="6"/>
  <text class="ch-b" x="90" y="210" text-anchor="middle">서버 인증서</text>
  <text class="ch-s" x="90" y="228" text-anchor="middle">localhost</text>
  <rect class="ch-miss" x="190" y="188" width="140" height="52" rx="6"/>
  <text class="ch-r" x="260" y="210" text-anchor="middle">중간 인증서</text>
  <text class="ch-r" x="260" y="228" text-anchor="middle">보내지 않음</text>
  <rect class="ch-have" x="360" y="188" width="140" height="52" rx="6"/>
  <text class="ch-b" x="430" y="210" text-anchor="middle">루트 인증서</text>
  <text class="ch-s" x="430" y="228" text-anchor="middle">Lab Root CA</text>
  <line class="ch-arx" x1="190" y1="214" x2="161" y2="214" marker-end="url(#ch-mx)"/>
  <line class="ch-arx" x1="360" y1="214" x2="331" y2="214" marker-end="url(#ch-mx)"/>
  <text class="ch-r" x="20" y="266">curl · Python · Node: 고리가 끊겨 실패</text>
  <text class="ch-g" x="20" y="288">Chromium: AIA 주소에서 중간을 받아 와 성공</text>
</svg>

### 증상: 클라이언트마다 다른 오류 메시지

②번 서버(8444)에 curl로 접속했다. 실험용 루트는 `--cacert`로 믿게 했다.

```bash
curl -sS \
  --cacert certs/root.pem \
  https://localhost:8444/
```

```text
curl: (60) SSL certificate problem: unable to get local issuer certificate
```

**읽는 법:** `unable to get local issuer certificate`를 보면 된다. "이 인증서에 서명한 쪽(issuer)을 내 컴퓨터에서 못 찾겠다"는 뜻이다. 루트는 있는데 그 사이의 중간을 못 찾은 것이다. 같은 서버에 다른 클라이언트로 접속한 결과는 다음과 같다(실측).

```text
8444 FAIL unable to get local issuer certificate
8444 FAIL UNABLE_TO_VERIFY_LEAF_SIGNATURE
8444 OK 200
```

첫 줄은 Python requests, 둘째 줄은 Node `fetch`의 오류 코드, 셋째 줄은 Chromium이다. Python의 실제 메시지는 `[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed:`로 시작한다. 모든 경우에 같은 앞부분이라 출력에서는 뺐다. 메시지는 달라도 원인은 같다. Node의 `UNABLE_TO_VERIFY_LEAF_SIGNATURE`는 "맨 아래(서버) 인증서의 서명을 확인할 수 없다"는 뜻이다. 서명한 쪽을 못 찾았으니 서명을 확인할 수 없는 것이다.

### 서버가 보낸 것을 직접 본다

`openssl s_client`는 서버에 TLS로 접속해서 받은 인증서를 그대로 보여 준다. 출력이 길어서 필요한 줄만 `grep`으로 골랐다.

```bash
openssl s_client \
  -connect localhost:8444 \
  -servername localhost \
  -verify_hostname localhost \
  -CAfile certs/root.pem \
  </dev/null 2>/dev/null \
  | grep -E "s:|i:|Verify ret"
```

정상 서버(8443)와 중간이 빠진 서버(8444)의 출력이다(실측).

```text
== 8443
 0 s:CN = localhost
   i:CN = Lab Intermediate CA
 1 s:CN = Lab Intermediate CA
   i:CN = Lab Root CA
Verify return code: 0 (ok)
== 8444
 0 s:CN = localhost
   i:CN = Lab Intermediate CA
Verify return code: 21 (unable to verify the first certificate)
```

**읽는 법:**

- 맨 앞 숫자(`0`, `1`)가 서버가 보낸 인증서의 순서다. 8443은 2장, 8444는 1장이다.
- `s:`는 이 인증서의 주인(subject), `i:`는 서명한 쪽(issuer)이다.
- 한 줄의 `i:`가 다음 줄의 `s:`와 같아야 고리가 이어진다. 8443은 `Lab Intermediate CA`로 이어진다.
- 8444는 0번의 `i:`가 가리키는 인증서가 목록에 없다. 그래서 `Verify return code`가 0이 아니다.

### 그런데 브라우저는 왜 성공했나

Chromium은 ②번에서도 성공했다. 실험용 서버 인증서에는 **AIA**라는 항목을 넣어 두었다. "내 중간 인증서는 이 주소에 있다"는 안내다. 이 글에서는 `http://127.0.0.1:8080/inter.cer`로 정했다. 그 주소의 서버 로그에 Chromium의 요청이 찍혔다(실측, 8444만 접속).

```text
8444 OK 200
AIA 127.0.0.1 "GET /inter.cer HTTP/1.1" 200 -
```

**읽는 법:** 둘째 줄이 Chromium이 중간 인증서 파일을 받아 간 기록이다. 빠진 고리를 브라우저가 **스스로 채운** 것이다.

정말 이 때문인지 확인하려고 AIA 주소의 서버를 끄고 새 브라우저로 다시 접속했다. 그러자 Chromium도 실패했다(실측).

```text
8444 FAIL net::ERR_CERT_AUTHORITY_INVALID
aia log lines: 0
```

정리하면 이렇다. 브라우저는 빠진 중간 인증서를 채워 줄 때가 있다. curl·Python·Node는 이번 실험에서 채우지 않았다. 그래서 **"브라우저로는 된다"는 서버 설정이 맞다는 증거가 아니다.** Firefox는 방식이 다르다. Mozilla는 신뢰된 중간 인증서를 미리 내려받아 두는 방식을 쓴다고 밝혔다(참고 자료). 이것은 직접 측정하지 않았다.

**고치는 법:** 서버 설정에서 인증서 파일을 **서버 인증서 + 중간 인증서**를 이어 붙인 파일로 바꾼다. 예를 들어 Let's Encrypt 인증서를 받는 도구 certbot은 파일을 여러 개 만든다. 문서에 따르면 `cert.pem`은 서버 인증서만, `fullchain.pem`은 서버 인증서 뒤에 중간 인증서까지 담는다. 서버 설정에 `cert.pem`을 넣으면 ②번이 된다. 이 실험에서는 서버에 `good-chain.pem`(두 장을 이어 붙인 파일)을 주자 ①번처럼 모두 성공했다.

---

## 2. 이름: 인증서의 이름표와 접속 주소가 다르면

두 번째 개념이다. **접속한 주소가 인증서의 SAN 목록에 있어야 한다.** 체인이 완벽해도 이름이 다르면 실패한다.

③번 서버(8445)는 `www.lab.test`용 인증서를 쓰고, 클라이언트는 `localhost`로 접속했다. 네 클라이언트 모두 실패했다(실측). 오류 메시지는 다음과 같다. 위에서부터 curl, Python, Node, Chromium이다.

```text
curl: (60) SSL: no alternative certificate subject name matches target host name 'localhost'
8445 FAIL Hostname mismatch, certificate is not valid for 'localhost'.
8445 FAIL ERR_TLS_CERT_ALTNAME_INVALID
8445 FAIL net::ERR_CERT_COMMON_NAME_INVALID
```

**읽는 법:** `subject name`, `Hostname mismatch`, `ALTNAME`, `COMMON_NAME`이 보이면 이름 문제다. 메시지 끝의 `'localhost'`가 내가 접속한 이름이다.

인증서에 실제로 어떤 이름이 들어 있는지 보자.

```bash
openssl s_client \
  -connect localhost:8445 \
  </dev/null 2>/dev/null \
  | openssl x509 -noout \
    -subject -ext subjectAltName
```

```text
subject=CN = www.lab.test
X509v3 Subject Alternative Name: 
    DNS:www.lab.test
```

**읽는 법:** `DNS:` 뒤가 이 인증서로 접속할 수 있는 이름이다. 여기에 `localhost`가 없으니 실패한다. 이름이 여러 개면 쉼표로 이어져 나온다.

실무에서 자주 보는 경우는 이렇다.

- `example.com`용 인증서인데 `www.example.com`으로 접속한다(또는 그 반대).
- 스테이징 서버에 운영 도메인 인증서를 그대로 올렸다.
- 도메인 대신 IP 주소로 접속한다. IP로 접속하려면 인증서에 그 IP가 따로 들어 있어야 한다.
- 와일드카드 `*.example.com`은 `a.b.example.com`처럼 두 단계 아래에는 맞지 않는다. RFC 9525는 와일드카드가 "one label"(점으로 나뉜 한 칸)에만 맞는다고 적는다.

`-subject` 줄의 `CN`(Common Name)은 예전에 이름을 적던 자리다. 지금 기준에서는 SAN만 본다. 자세한 근거는 끝의 "더 깊이" 절에 모았다.

---

## 3. 기간: 만료, 그리고 곧 만료

세 번째 개념이다. **인증서에는 유효 기간이 있고, 지나면 모든 클라이언트가 거부한다.** ④번 서버(8446)의 오류 메시지다(실측). 위에서부터 curl, Python, Node, Chromium이다.

```text
curl: (60) SSL certificate problem: certificate has expired
8446 FAIL certificate has expired
8446 FAIL CERT_HAS_EXPIRED
8446 FAIL net::ERR_CERT_DATE_INVALID
```

**읽는 법:** `expired`, `DATE`가 보이면 기간 문제다. 만료는 메시지가 가장 알기 쉽다. 문제는 **만료되기 전에는 아무 오류도 없다**는 점이다. ⑤번 서버(8447)는 20일 뒤 만료되지만, 네 클라이언트 모두 아무 경고 없이 성공했다.

### 인증서 수명은 점점 짧아진다

브라우저와 CA가 함께 정하는 규칙(CA/Browser Forum 기본 요건)이 공개 인증서의 최대 수명을 단계적으로 줄이고 있다. 2026년 3월 15일부터 이미 200일이다(기본 요건 2.3.2판 기준).

<svg viewBox="0 0 520 240" width="100%" role="img" aria-label="공개 TLS 인증서 최대 수명 막대그래프. 2026년 3월 14일까지 398일, 2026년 3월 15일부터 200일, 2027년 3월 15일부터 100일, 2029년 3월 15일부터 47일.">
  <style>
    .lt-h { font: 600 14px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #1e293b; }
    .lt-t { font: 13px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #1e293b; }
    .lt-v { font: 600 13px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #1e293b; }
    .lt-s { font: 12px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #64748b; }
    .lt-old { fill: #cbd5e1; }
    .lt-now { fill: #3b82f6; }
    .lt-next { fill: #93c5fd; }
  </style>
  <rect x="0" y="0" width="520" height="240" rx="8" fill="#f8fafc"/>
  <text class="lt-h" x="260" y="26" text-anchor="middle">공개 인증서의 최대 수명 (발급일 기준)</text>
  <text class="lt-t" x="20" y="66">~ 2026-03-14</text>
  <rect class="lt-old" x="150" y="50" width="300" height="24" rx="3"/>
  <text class="lt-v" x="458" y="66">398일</text>
  <text class="lt-t" x="20" y="106">2026-03-15 ~</text>
  <rect class="lt-now" x="150" y="90" width="151" height="24" rx="3"/>
  <text class="lt-v" x="309" y="106">200일 (지금)</text>
  <text class="lt-t" x="20" y="146">2027-03-15 ~</text>
  <rect class="lt-next" x="150" y="130" width="75" height="24" rx="3"/>
  <text class="lt-v" x="233" y="146">100일</text>
  <text class="lt-t" x="20" y="186">2029-03-15 ~</text>
  <rect class="lt-next" x="150" y="170" width="35" height="24" rx="3"/>
  <text class="lt-v" x="193" y="186">47일</text>
  <text class="lt-s" x="20" y="222">출처: CA/Browser Forum 기본 요건 2.3.2판, 막대 길이는 일수에 비례</text>
</svg>

무료 인증서를 발급하는 Let's Encrypt는 지금 90일 인증서를 기본으로 준다. 공지에 따르면 2027년 2월 10일에 기본값을 64일로, 2028년 2월 16일에 45일로 줄인다. 같은 공지는 "갱신을 사람이 손으로 하는 것은 권하지 않는다"고 적었다. 수명이 짧아질수록 갱신이 잦아지고, 자동 갱신이 한 번 멈추면 금방 만료된다. **만료 감시가 테스트의 일이 되는 이유다.**

### 만료일을 확인하는 명령

```bash
openssl s_client \
  -connect localhost:8447 \
  </dev/null 2>/dev/null \
  | openssl x509 -noout \
    -enddate -checkend 2592000
echo "exit=$?"
```

```text
notAfter=Dec 29 22:54:43 2026 GMT
Certificate will expire
exit=1
```

**읽는 법:**

- `notAfter`가 만료 시각이다. `GMT`는 UTC와 같으니, 한국 시각은 9시간을 더한다(12월 30일 07:54).
- `-checkend 2592000`은 "지금부터 2,592,000초(30일) 안에 만료되는가"를 묻는다.
- `Certificate will expire`와 `exit=1`은 "30일 안에 만료된다"는 뜻이다. 여유가 있으면 `exit=0`이 나온다. 이 종료 코드를 CI나 알림 스크립트에서 쓰면 된다.

---

## 4. 세 가지를 한 번에 검사하는 테스트

세 가지를 매번 손으로 확인하기는 번거롭다. 파이썬으로 작은 검사 함수를 만들었다. 서버가 **보낸 인증서 수**, **남은 일수**, **검증 결과**를 돌려준다. `get_unverified_chain()`은 파이썬 3.13에 새로 들어온 메서드다.

```python
def sent_chain(host, port):
    # 검증 없이: 서버가 보낸 것
    ctx = new()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    with tls(ctx, host, port) as t:
        c = t.get_unverified_chain()
    return c


def verify(host, port):
    # 실제 클라이언트처럼 검증
    ctx = new(cafile=CA)
    try:
        with tls(ctx, host, port):
            return "ok"
    except VerifyErr as e:
        return e.verify_message


def check(host, port):
    chain = sent_chain(host, port)
    leaf = load(chain[0])
    end = leaf.not_valid_after_utc
    left = end - datetime.now(UTC)
    ok = verify(host, port)
    return {"sent": len(chain),
            "days_left": left.days,
            "verify": ok}
```

`new`, `tls`, `load`는 파일 위쪽에 정의한 짧은 도우미다(부록의 `certcheck.py`). 다섯 서버에 돌린 결과다(실측).

```text
2026-12-09 22:54:47 UTC
8443 2 89 ok
8444 1 89 unable to get local issuer certificate
8445 2 89 Hostname mismatch, certificate is not valid for 'localhost'.
8446 2 -11 certificate has expired
8447 2 19 ok
```

**읽는 법:** 한 줄에 포트, `sent`, `days_left`, `verify` 순서로 찍었다.

- `sent`가 1이면 중간 인증서가 빠졌을 가능성이 크다(8444).
- `days_left`가 음수면 이미 만료다(8446).
- 8447은 `verify`가 `ok`다. 지금 접속하는 클라이언트는 아무 문제를 못 느낀다. `days_left`만이 위험을 알려 준다.
- 20일·열흘로 만들었는데 19·-11로 나온다. `.days`가 날짜를 내림하기 때문이다. 만든 지 몇 분이 지나 19일 23시간 남짓이 19가 됐다.

이 함수를 pytest 테스트로 감쌌다. 기준은 "만료 30일 전"이다.

```python
@param("port", PORTS)
def test_cert(port):
    r = check(HOST, port)
    assert r["verify"] == "ok", r
    assert r["sent"] >= 2, r
    assert r["days_left"] >= MIN, r
```

`PORTS`는 다섯 포트, `MIN`은 30이다. 결과는 `4 failed, 1 passed`였다(실측). 클라이언트 4종이 모두 통과시킨 8447도 이 테스트에서는 실패한다.

```text
>       assert r["days_left"] >= MIN, r
E       AssertionError: {'sent': 2, 'days_left': 19, 'verify': 'ok'}
E       assert 19 >= 30
```

**읽는 법:** `>` 표시가 실패한 줄이다. `assert 19 >= 30`은 "남은 19일이 기준 30일보다 적다"는 뜻이다. 실제 서비스라면 이때 갱신이 제대로 돌고 있는지 확인하면 된다.

`sent >= 2`는 이 실험처럼 중간 인증서를 쓰는 구성을 가정한 규칙이다. 루트가 서버 인증서에 직접 서명한 구성이라면 1장이 정상이니 기준을 바꾼다.

---

## 5. 하지 말아야 할 것: 검증 끄기

오류가 나면 검증을 끄는 옵션이 먼저 눈에 띈다. curl의 `-k`, requests의 `verify=False`, Node의 `NODE_TLS_REJECT_UNAUTHORIZED=0` 같은 것이다. curl `-k`로 ②·③·④번에 접속해 봤다(실측).

```text
hello
8444 exit=0
hello
8445 exit=0
hello
8446 exit=0
```

중간이 빠진 서버도, 이름이 다른 서버도, 만료된 서버도 "성공"이다. 테스트가 초록이 되는 대신 **문제를 볼 눈이 사라진다.** 서버는 그대로이니, 검증을 끄지 않은 앱과 사용자는 여전히 오류를 본다. 검증을 끈 테스트는 이 글의 세 가지 문제를 하나도 잡지 못했다.

사내 CA처럼 정말로 따로 믿어야 할 인증서가 있다면, 끄지 말고 그 루트를 **추가로 믿게** 한다. 이 글의 실험에서 쓴 `--cacert`, `verify=`, `NODE_EXTRA_CA_CERTS`가 그 방법이다.

---

## 6. 주니어가 오늘 해 볼 수 있는 것

**오류 메시지로 먼저 분류한다.** 아래 단어가 보이면 해당 절로 간다.

- `issuer`, `first certificate`, `LEAF_SIGNATURE`, `AUTHORITY_INVALID` → 1장 체인
- `subject name`, `Hostname mismatch`, `ALTNAME`, `COMMON_NAME` → 2장 이름
- `expired`, `DATE_INVALID` → 3장 기간

**우리 서비스 도메인에 세 명령을 돌려 본다.** 1장의 `grep` 명령, 2장의 `-ext subjectAltName`, 3장의 `-checkend`다. `localhost:8444`를 `내도메인:443`으로 바꾸고, `-servername`과 `-verify_hostname`도 같은 도메인으로 바꾼다. 공개 인증서라면 `-CAfile` 줄은 지운다. 그러면 시스템이 믿는 루트를 쓴다.

**선배에게 물어볼 질문:**

- 우리 인증서는 누가, 어떤 도구로 갱신하나요? 갱신이 실패하면 누가 알림을 받나요?
- 스테이징·개발 서버의 인증서도 같은 방식으로 관리하나요?
- 테스트 코드에 `verify=False`가 남아 있는 곳이 있나요?

curl로 연결 단계별 시간을 재는 법은 [API 장애 재현과 버그 리포트]({% post_url 2026-11-30-api-failure-reproduction-curl-har-trace %})에, TLS 핸드셰이크가 연결 시간에 더하는 몫은 [HTTP Keep-Alive와 HTTP/2·3]({% post_url 2026-11-29-http-keepalive-h2-h3-hol-blocking %})에 정리했다.

---

## 체크리스트

- [ ] 인증서 오류 메시지의 핵심 단어로 체인·이름·기간 중 무엇인지 먼저 분류했다
- [ ] `openssl s_client`로 서버가 보내는 인증서가 2장 이상이고 `i:`→`s:`가 이어지는지 봤다
- [ ] "브라우저로는 된다"를 서버 설정이 맞다는 근거로 쓰지 않았다
- [ ] 접속 주소가 인증서의 `DNS:` 목록에 있는지 확인했다
- [ ] 만료일을 확인하고, 30일 전에 알려 주는 검사(`-checkend` 또는 테스트)를 두었다
- [ ] 테스트 코드에서 검증 끄기(`-k`, `verify=False`) 대신 필요한 루트를 추가로 믿게 했다

---

## 마치며

이 글에서 다룬 인증서 오류는 세 가지다. 고리가 끊겼거나(체인), 이름표가 다르거나(이름), 기간이 지났다(기간). 루트 자체를 믿지 않는 경우(사내 CA, 자체 서명)나 인증서 폐기는 다루지 않았다. 오류 메시지의 단어 몇 개만 알면 어느 쪽인지 바로 고를 수 있다.

이번 실험에서 가장 눈여겨볼 줄은 ②번이다. 브라우저는 빠진 중간 인증서를 스스로 받아 와 성공했고, 나머지는 모두 실패했다. 사람이 브라우저로 확인한 "정상"과 앱·테스트 코드가 겪는 "정상"은 다를 수 있다. 그리고 ⑤번처럼 아직 아무도 실패하지 않을 때가, 만료를 막을 수 있는 유일한 때다.

---

## 더 깊이 알고 싶다면

- **이름 확인에서 CN을 보지 않는 근거.** RFC 9525(Service Identity in TLS)는 RFC 6125를 대체했다. 원문은 "The Common Name RDN MUST NOT be used to identify a service"라고 적고, 이름은 subjectAltName의 dNSName으로만 확인하라고 한다.
- **OpenSSL 오류 20과 21.** OpenSSL 헤더(`x509_vfy.h`)에서 20은 `X509_V_ERR_UNABLE_TO_GET_ISSUER_CERT_LOCALLY`, 21은 `X509_V_ERR_UNABLE_TO_VERIFY_LEAF_SIGNATURE`다. 같은 ②번 서버에 `openssl s_client`와 Node는 21 계열을, curl·Python은 20의 메시지(`unable to get local issuer certificate`)를 보였다(실측). 같은 서버 인증서 파일을 `openssl verify`로 검사하면 `error 20`이 나왔다. 어느 경로에서 20이 21로 바뀌는지는 소스로 확인하지 않았다. 실무에서는 둘 다 "중간 인증서 빠짐"으로 읽으면 된다.
- **Chromium의 AIA 요청 시점.** 만료된 ④번 서버만 따로 접속했을 때도 AIA 요청이 1번 찍혔다(실측). ④번은 중간 인증서를 보냈는데도 그랬다. 검증이 실패하면 다른 경로를 찾아보는 것으로 보이지만, 소스로 확인하지는 않았다.
- **Firefox의 방식.** Mozilla 보안 블로그(2020)는 Firefox가 신뢰된 Web PKI 중간 인증서를 미리 내려받아 둔다고 설명한다. 원문은 이렇게 받은 인증서가 "local cache"에 들어가며 "are not imbued with trust"라고 적는다. 신뢰는 여전히 루트에서 온다는 뜻이다.
- **`get_unverified_chain()`과 세션 재사용.** 파이썬 문서에 따르면 세션을 재사용한 연결에서는 인증서를 다시 주고받지 않는다. 그때 목록은 세션에 저장된 값을 담는다. 이 글의 검사 함수는 매번 새 연결을 맺으므로 해당하지 않는다.
- **Let's Encrypt의 선택형 프로필.** 공지에 따르면 2026년 5월 13일부터 `tlsserver` 프로필을 고르면 45일 인증서를 받을 수 있다. 갱신 시점은 ARI(ACME Renewal Information)를 쓰거나, 수명의 약 3분의 2 지점에서 갱신하라고 권한다. "60일마다 갱신" 같은 고정 주기는 45일 인증서에 맞지 않는다고 적었다.

## 참고 자료

- [CA/Browser Forum, Baseline Requirements (BR.md)](https://github.com/cabforum/servercert/blob/main/docs/BR.md) — 2.3.2판의 Relevant Dates: 2026-03-15 200일, 2027-03-15 100일, 2029-03-15 47일
- [CA/Browser Forum, Ballot SC081v3](https://cabforum.org/2025/04/11/ballot-sc081v3-introduce-schedule-of-reducing-validity-and-data-reuse-periods/) — 398일에서 47일로 줄이는 일정의 투표 결과
- [Let's Encrypt, *Decreasing Certificate Lifetimes to 45 Days*](https://letsencrypt.org/2025/12/02/from-90-to-45/) — 2027-02-10 64일, 2028-02-16 45일, ARI 권장
- [Mozilla Security Blog, *Preloading Intermediate CA Certificates into Firefox*](https://blog.mozilla.org/security/2020/11/13/preloading-intermediate-ca-certificates-into-firefox/) — Firefox의 중간 인증서 미리 받기
- [RFC 9525, *Service Identity in TLS*](https://www.rfc-editor.org/rfc/rfc9525.html) — SAN으로만 이름 확인, CN 사용 금지
- [Certbot 문서, *Where are my certificates?*](https://eff-certbot.readthedocs.io/en/stable/using.html#where-are-my-certificates) — `cert.pem`(서버 인증서만)과 `fullchain.pem`(중간 인증서 포함)의 차이
- [Python 문서, `ssl`](https://docs.python.org/3/library/ssl.html) — `get_unverified_chain()`(3.13), `SSLCertVerificationError.verify_message`

## 부록: 실측 파일

| 파일 | 역할 |
|---|---|
| `mkcerts.py` | 루트·중간 CA와 서버 인증서 5종 만들기 |
| `servers.py` | HTTPS 서버 5개 + AIA 서버 |
| `pyclient.py` | Python requests 접속 |
| `nodeclient.mjs` | Node `fetch` 접속 |
| `chromeclient.js` | Chromium 접속 |
| `certcheck.py` | 체인·남은 일수·검증 검사(4장) |
| `test_certs.py` | 만료 30일 전 테스트(4장) |
| `run_all.sh` | 전체 실측을 한 번에 |
