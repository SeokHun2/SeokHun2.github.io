---
title: "부하 테스트의 p99가 거짓말할 때 — coordinated omission과 open 모델 실측"
excerpt: "서버가 0.5초씩 세 번 멈춘 같은 실험에서, VU가 응답을 기다리는 부하 생성기는 p99를 6.3ms로, 정해진 시각에 요청을 보내는 생성기는 449ms로 기록했습니다. 70배 차이가 어디서 오는지 로컬에서 재고, k6·wrk2 설정과 pytest 합격 기준으로 막는 방법을 정리합니다."
categories: [QA]
tags: [부하테스트, 성능테스트, CoordinatedOmission, 지연시간, p99, k6, wrk2, HdrHistogram, pytest]
permalink: /qa/load-test-p99-coordinated-omission/
toc: true
toc_sticky: true
date: 2026-12-03 07:50:00 +0900
---

## 들어가며: 같은 서버, 같은 정지, 다른 p99

성능 테스트 보고서에 "p99 6ms, 목표 50ms 통과"라고 적었다. 그런데 운영에서는 사용자가 0.5초씩 멈추는 화면을 본다. 이 둘은 함께 참일 수 있다. 부하 생성기가 서버가 느려진 순간에 **요청을 덜 보내면**, 느린 구간의 표본이 통계에서 빠진다.

이 현상을 Gil Tene는 coordinated omission(조정된 누락)이라고 불렀다. 측정하는 쪽이 측정 대상과 의도치 않게 보조를 맞춰, 느린 값을 재지 않게 되는 현상이다. 이름은 어렵지만 확인은 간단하다. 같은 서버를 두 가지 방식으로 두드려 보면 된다. 아래는 서버가 500ms씩 세 번 멈추는 같은 실험의 결과다.

| 부하 방식 | 요청 수 | p99 |
|---|---:|---:|
| closed: 응답을 받고 다음 요청 | 3,577 | **6.3ms** |
| open: 정해진 시각에 요청 | 4,000 | **449.0ms** |

앞 줄의 측정은 틀린 것이 아니다. 받은 응답의 지연은 정확히 쟀다. 다만 서버가 멈춘 동안 **보내지 않은 요청 약 280개**가 통계에 없을 뿐이다. 이 글은 그 차이를 로컬에서 재고, 테스트 설계에서 막는 방법을 정리한다.

---

## 실측 환경

| 항목 | 값 |
|---|---|
| 런타임 | Python 3.13.18, numpy 2.5.3, pytest 9.1.1 |
| 머신 | Linux 6.18 컨테이너, vCPU 4개, 루프백(127.0.0.1) |
| 서버 | asyncio 단일 스레드, 요청당 CPU 1ms 점유(초당 최대 약 1,000건) |
| 장애 주입 | 첫 요청 뒤 5·10·15초에 프로세스 전체를 500ms 정지 (`time.sleep`) |
| 부하 | 20초, 목표 초당 200건. 설정마다 3회 반복, 표에는 3회의 중앙값 |
| 정지 확인 | 서버 로그의 실제 정지 길이 500.11~500.21ms, 18회 모두 |

정지는 GC 일시 정지나 DB 락 대기처럼 프로세스가 통째로 멈추는 상황을 흉내 낸 것이다. 사용률은 약 20%라서 정지가 없으면 서버는 한가하다. 본문에서 **실측**이라고 쓴 숫자는 모두 이 환경에서 나왔다. k6와 wrk2는 설치하지 않았고, 해당 코드는 "예시"로 표시했다.

---

## 1. 부하 생성기의 두 모델: closed와 open

부하 생성기는 요청을 언제 보내느냐에 따라 두 모델로 나뉜다. Schroeder 등의 NSDI '06 논문은 이렇게 정의한다. closed 모델에서는 새 요청이 **이전 요청의 완료(와 think time)로만** 생긴다. open 모델에서는 새 요청이 **완료와 무관하게** 도착한다.

k6 문서도 같은 구분을 쓴다. closed 모델에서는 이전 반복이 끝나야 다음 반복이 시작된다. open 모델은 `constant-arrival-rate`, `ramping-arrival-rate` 두 executor로 구현된다. k6 문서는 closed 모델에서 "응답이 느려지면 반복이 길어지고 새 반복의 도착률이 낮아진다"고 쓰고, 이를 coordinated omission이라 부른다.

<svg viewBox="0 0 780 286" width="100%" role="img" aria-label="서버가 500ms 멈춘 1초 구간의 타임라인. closed 모델의 VU 하나는 정지 직전에 보낸 요청 1건이 500ms를 기다리고, 정지 동안 보냈어야 할 요청 9건은 보내지 않아 기록되지 않는다. open 모델은 정지 중에도 계속 요청이 도착하고, 도착한 요청이 모두 정지가 끝날 때까지 기다려 긴 지연이 전부 기록된다.">
  <defs>
    <marker id="co-ar" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
      <path d="M0,0 L10,5 L0,10 z" fill="#334155"/>
    </marker>
    <style>
      .co-t { font: 13px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #1e293b; font-weight: 600; }
      .co-s { font: 11px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #64748b; }
      .co-r { font: 11px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #b91c1c; }
      .co-stall { fill: #fee2e2; }
      .co-ax { stroke: #94a3b8; stroke-width: 1; }
      .co-ok { stroke: #4f46e5; stroke-width: 3; }
      .co-miss { stroke: #94a3b8; stroke-width: 2; stroke-dasharray: 3 3; }
      .co-wait { fill: #f87171; }
      .co-ln { stroke: #334155; stroke-width: 1.4; fill: none; }
    </style>
  </defs>
  <rect class="co-stall" x="280" y="20" width="320" height="232"/>
  <text class="co-r" x="440" y="38" text-anchor="middle">서버 정지 500ms</text>
  <text class="co-t" x="14" y="88">closed</text>
  <text class="co-s" x="14" y="106">VU 1개의 요청</text>
  <line class="co-ax" x1="120" y1="96" x2="760" y2="96"/>
  <line class="co-ok" x1="120" y1="82" x2="120" y2="96"/>
  <line class="co-ok" x1="152" y1="82" x2="152" y2="96"/>
  <line class="co-ok" x1="184" y1="82" x2="184" y2="96"/>
  <line class="co-ok" x1="216" y1="82" x2="216" y2="96"/>
  <line class="co-ok" x1="248" y1="82" x2="248" y2="96"/>
  <rect class="co-wait" x="280" y="66" width="320" height="8" rx="2"/>
  <line class="co-ok" x1="280" y1="66" x2="280" y2="96"/>
  <line class="co-miss" x1="312" y1="82" x2="312" y2="96"/>
  <line class="co-miss" x1="344" y1="82" x2="344" y2="96"/>
  <line class="co-miss" x1="376" y1="82" x2="376" y2="96"/>
  <line class="co-miss" x1="408" y1="82" x2="408" y2="96"/>
  <line class="co-miss" x1="440" y1="82" x2="440" y2="96"/>
  <line class="co-miss" x1="472" y1="82" x2="472" y2="96"/>
  <line class="co-miss" x1="504" y1="82" x2="504" y2="96"/>
  <line class="co-miss" x1="536" y1="82" x2="536" y2="96"/>
  <line class="co-miss" x1="568" y1="82" x2="568" y2="96"/>
  <line class="co-ok" x1="632" y1="82" x2="632" y2="96"/>
  <line class="co-ok" x1="664" y1="82" x2="664" y2="96"/>
  <line class="co-ok" x1="696" y1="82" x2="696" y2="96"/>
  <line class="co-ok" x1="728" y1="82" x2="728" y2="96"/>
  <text class="co-s" x="440" y="122" text-anchor="middle">점선 9건: 보내지 않았으니 기록도 없다</text>
  <text class="co-s" x="440" y="60" text-anchor="middle">1건만 500ms로 기록</text>
  <text class="co-t" x="14" y="172">open</text>
  <text class="co-s" x="14" y="190">정해진 시각에 도착</text>
  <line class="co-ax" x1="120" y1="232" x2="760" y2="232"/>
  <line class="co-ok" x1="120" y1="218" x2="120" y2="232"/>
  <line class="co-ok" x1="152" y1="218" x2="152" y2="232"/>
  <line class="co-ok" x1="184" y1="218" x2="184" y2="232"/>
  <line class="co-ok" x1="216" y1="218" x2="216" y2="232"/>
  <line class="co-ok" x1="248" y1="218" x2="248" y2="232"/>
  <rect class="co-wait" x="280" y="152" width="320" height="5" rx="1"/>
  <rect class="co-wait" x="312" y="159" width="288" height="5" rx="1"/>
  <rect class="co-wait" x="344" y="166" width="256" height="5" rx="1"/>
  <rect class="co-wait" x="376" y="173" width="224" height="5" rx="1"/>
  <rect class="co-wait" x="408" y="180" width="192" height="5" rx="1"/>
  <rect class="co-wait" x="440" y="187" width="160" height="5" rx="1"/>
  <rect class="co-wait" x="472" y="194" width="128" height="5" rx="1"/>
  <rect class="co-wait" x="504" y="201" width="96" height="5" rx="1"/>
  <rect class="co-wait" x="536" y="208" width="64" height="5" rx="1"/>
  <rect class="co-wait" x="568" y="215" width="32" height="5" rx="1"/>
  <line class="co-ok" x1="632" y1="218" x2="632" y2="232"/>
  <line class="co-ok" x1="664" y1="218" x2="664" y2="232"/>
  <line class="co-ok" x1="696" y1="218" x2="696" y2="232"/>
  <line class="co-ok" x1="728" y1="218" x2="728" y2="232"/>
  <text class="co-s" x="610" y="160">정지 중 도착한</text>
  <text class="co-s" x="610" y="176">요청이 모두 기다리고</text>
  <text class="co-s" x="610" y="192">모두 기록된다</text>
  <line class="co-ln" x1="120" y1="268" x2="752" y2="268" marker-end="url(#co-ar)"/>
  <text class="co-s" x="120" y="282">0ms</text>
  <text class="co-s" x="740" y="282" text-anchor="end">1,000ms</text>
</svg>

그림의 closed 줄을 보면 원리가 보인다. VU는 응답을 받아야 다음 요청을 보낸다. 서버가 멈추면 VU도 함께 멈추고, 그동안 "보냈어야 할" 요청은 생기지 않는다. 결국 긴 지연은 VU당 1건씩만 남는다.

---

## 2. 실측: 같은 정지를 네 가지 방식으로 재다

부하 생성기는 세 모드로 만들었다. 아래는 핵심 루프만 줄여 옮긴 것이다(`now()`, `sleep_until()`은 시각 계산을 줄여 쓴 이름, 전체 코드는 부록 참고).

```python
# closed: k6 constant-vus + sleep, JMeter 스레드 그룹 모양
async def vu():
    while now() < dur:
        s = now()
        await one(conn)              # 응답을 받아야
        rec.append([s, s, now()])    # 다음으로 간다
        await asyncio.sleep(0.05)    # think time 50ms

# open: k6 constant-arrival-rate 모양
for k in range(int(rate * dur)):
    intended = k / rate              # 예정 시각
    await sleep_until(intended)
    create_task(fire(intended))      # 응답을 기다리지 않는다
```

세 번째 모드 `capped`는 open과 같지만 연결(VU)을 10개로 묶었다. 예정 시각에 빈 VU가 없으면 그 요청은 버린다. k6 문서가 설명하는 `maxVUs` 부족 상황을 흉내 낸 것이다. 세 번째 줄은 closed 결과를 사후 보정한 값이다(2.4절). 표의 값은 정지가 있는 실행 3회의 중앙값이다.

| 측정 방식 | 요청 수 | 평균 | p50 | p99 | 100ms&nbsp;초과 |
|---|---:|---:|---:|---:|---:|
| closed, 실제 송신 기준 | 3,577 | 5.4ms | 1.2ms | **6.3ms** | 30 |
| capped, 270건 버림 | 3,730 | 5.7ms | 1.8ms | **5.0ms** | 30 |
| closed + 사후 보정 | 3,810 | 20.1ms | 1.2ms | **421.0ms** | 234 |
| open, 예정 시각 기준 | 4,000 | 25.5ms | 1.9ms | **449.0ms** | 303 |
| open, 정지 없음 | 4,000 | 1.8ms | 1.8ms | 2.4ms | 0 |

3회 반복의 범위는 closed p99가 5.3~7.3ms, open p99가 448.3~449.7ms였다. 차이가 표본 흔들림보다 두 자릿수 크다.

<svg viewBox="0 0 780 236" width="100%" role="img" aria-label="측정 방식별 p99 막대 그래프. 서버가 500ms씩 세 번 멈춘 같은 실험에서 closed 실제 송신 기준은 6.3ms, VU 10개 상한 capped는 5.0ms로 짧고, closed에 HdrHistogram 방식 보정을 하면 421.0ms, open 예정 시각 기준은 449.0ms다. 목표선 50ms를 기준으로 앞의 둘은 통과, 뒤의 둘은 실패로 보인다.">
<style>.cb-l{font:12.5px -apple-system,"Segoe UI","Noto Sans KR",sans-serif;fill:#1e293b}.cb-v{font:11.5px -apple-system,"Segoe UI","Noto Sans KR",sans-serif;fill:#334155;font-weight:600}.cb-s{font:11px -apple-system,"Segoe UI","Noto Sans KR",sans-serif;fill:#64748b}.cb-g{stroke:#e2e8f0;stroke-width:1}.cb-goal{stroke:#dc2626;stroke-width:1.5;stroke-dasharray:5 4}.cb-lo{fill:#94a3b8}.cb-hi{fill:#4f46e5}</style>
<line class="cb-g" x1="250" y1="20" x2="250" y2="196"/>
<line class="cb-g" x1="350" y1="20" x2="350" y2="196"/>
<line class="cb-g" x1="450" y1="20" x2="450" y2="196"/>
<line class="cb-g" x1="550" y1="20" x2="550" y2="196"/>
<line class="cb-g" x1="650" y1="20" x2="650" y2="196"/>
<line class="cb-g" x1="750" y1="20" x2="750" y2="196"/>
<text class="cb-s" x="250" y="214" text-anchor="middle">0</text>
<text class="cb-s" x="350" y="214" text-anchor="middle">100</text>
<text class="cb-s" x="450" y="214" text-anchor="middle">200</text>
<text class="cb-s" x="550" y="214" text-anchor="middle">300</text>
<text class="cb-s" x="650" y="214" text-anchor="middle">400</text>
<text class="cb-s" x="750" y="214" text-anchor="middle">500ms</text>
<text class="cb-l" x="240" y="47" text-anchor="end">closed, 실제 송신 기준</text>
<rect class="cb-lo" x="250" y="32" width="6.3" height="22" rx="2"/>
<text class="cb-v" x="262" y="48">6.3</text>
<text class="cb-l" x="240" y="89" text-anchor="end">capped, VU 10개 상한</text>
<rect class="cb-lo" x="250" y="74" width="5" height="22" rx="2"/>
<text class="cb-v" x="261" y="90">5.0</text>
<text class="cb-l" x="240" y="131" text-anchor="end">closed + 사후 보정</text>
<rect class="cb-hi" x="250" y="116" width="421" height="22" rx="2"/>
<text class="cb-v" x="677" y="132">421.0</text>
<text class="cb-l" x="240" y="173" text-anchor="end">open, 예정 시각 기준</text>
<rect class="cb-hi" x="250" y="158" width="449" height="22" rx="2"/>
<text class="cb-v" x="705" y="174">449.0</text>
<line class="cb-goal" x1="300" y1="20" x2="300" y2="196"/>
<text class="cb-s" x="306" y="30" fill="#dc2626">목표 50ms</text>
</svg>

### 2.1 closed: 정지 동안 보내지 않은 요청이 사라졌다

closed 실행의 요청 수는 정지가 없을 때 3,852~3,860건, 정지가 있을 때 3,576~3,580건이었다. 약 280건이 줄었는데, 정지 1.5초 동안 보냈어야 할 양(1.5초 × 초당 약 190건)과 맞는다. 첫 번째 반복에서 첫 정지 앞뒤 1.5초 구간(4.5~6.0초)만 세면 정지가 없을 때 290건, 있을 때 196건이었다.

100ms를 넘은 요청은 세 번 모두 정확히 30건이다. VU 10개가 정지 3번에 1건씩 걸린 것이다. 그래서 p99.9와 최댓값에는 500ms가 보이지만, p99에서는 사라진다. 평균도 5.4ms라 "가끔 튀는 값이 있다" 정도로만 읽힌다.

### 2.2 open: 정지 중 도착한 요청이 모두 기다렸다

open 실행은 정지 중에도 5ms마다 요청을 보냈다. 정지 한 번에 약 100건이 쌓였고, 이들은 도착 시각에 따라 0~500ms를 기다렸다. 100ms를 넘은 요청은 302~304건으로 closed의 10배다.

부하 생성기 자체가 밀리지 않았는지도 확인했다. 예정 시각과 실제 송신 시각의 차이는 p99 1.2ms였다. 생성기가 늦게 보내서 지연이 작게 보이는 일은 없었다는 뜻이다.

### 2.3 VU가 모자란 arrival-rate: 버린 요청이 신호다

open 모델 도구를 써도 VU 상한이 낮으면 같은 함정에 빠진다. capped 실행은 정지마다 90건, 합계 270건을 버렸고, p99는 5.0ms로 closed보다도 좋아 보였다. 기준선(정지 없음)에서는 버린 요청이 0건이었다.

k6는 이 상황을 `dropped_iterations` 카운터로 알려 준다. 문서에 따르면 arrival-rate executor는 빈 VU가 없으면 반복을 버리고, 원인은 executor 설정 부족이거나 대상 시스템이 도착률을 감당하지 못하는 경우다. 즉 이 숫자가 0이 아니면 **지연 지표를 믿으면 안 된다**.

### 2.4 사후 보정은 어디까지 되돌리나

closed 결과도 사후에 보정할 수 있다. HdrHistogram의 `recordValueWithExpectedInterval`은 값이 기대 간격보다 크면, 기대 간격까지 줄어드는 값들을 추가로 기록한다. 빠진 표본을 채우는 방식이다.

```python
def hdr_correct(vals, expected):
    out = []
    for v in vals:
        out.append(v)
        m = v - expected
        while m >= expected:      # 기대 간격보다 길면
            out.append(m)         # 빠진 표본을 채운다
            m -= expected
    return out
```

기대 간격은 VU 한 바퀴(응답 약 1~2ms + think 50ms)를 반올림해 52ms로 두었다. 보정 뒤 p99는 420.1~440.1ms로 open 실측 449.0ms에 가까워졌다. 표본 수도 3,810건으로, 정지가 없는 closed 실행(3,852~3,860건)에 가까워졌다. 빠진 280건 중 약 230건이 채워진 셈이다.

보정은 기대 간격을 알아야 쓸 수 있다. think time이 무작위이거나 시나리오가 여러 단계면 값을 정하기 어렵다. 그래서 보정은 이미 받은 closed 결과를 다시 읽을 때 쓰고, 새로 설계하는 테스트는 처음부터 open 모델로 짜는 편이 낫다.

---

## 3. p99가 6ms에서 449ms로 뛴 산수

p99는 "가장 느린 1%"의 경계다. 느린 요청이 전체의 1%를 넘느냐에 따라 p99는 기준선 근처에 있거나 정지 시간 근처로 뛴다. 중간은 거의 없다.

- closed: 느린 요청 30건 ÷ 3,577건 = 0.84%. 1%에 못 미쳐 p99는 기준선 근처(6.3ms)에 남는다.
- open: 느린 요청 약 300건 ÷ 4,000건 = 7.5%. p99는 가장 느린 40번째 값이다. 300건이 0~500ms에 고르게 퍼졌다면 40번째는 약 433ms다. 정지 직후 밀린 요청을 처리하는 시간을 더하면 실측 449.0ms와 맞는다.

그래서 closed 측정의 p99는 장애가 조금만 길거나 VU가 조금만 많아도 갑자기 뛴다. 같은 서버인데 테스트 설정에 따라 결과가 "통과"와 "실패"를 오간다. 합격 기준으로 쓰기에 불안정하다.

---

## 4. 도구에서 open 모델로 설정하기

### k6: arrival-rate executor와 합격 기준 (예시)

아래는 이 환경에서 실행하지 않은 **예시**다. 옵션 이름과 의미는 k6 v2.3.x 문서와 대조했다. arrival-rate executor는 반복 간격을 스스로 맞추므로 반복 끝에 `sleep`을 넣지 않는다.

```javascript
export const options = {
  scenarios: {
    api: {
      executor: 'constant-arrival-rate',
      rate: 200,          // timeUnit마다 시작할 반복 수
      timeUnit: '1s',
      duration: '5m',
      preAllocatedVUs: 50,
      maxVUs: 300,        // 지연 × 도착률보다 넉넉하게
    },
  },
  thresholds: {
    http_req_duration: ['p(99)<50'],
    dropped_iterations: ['count<1'],  // 버린 반복 0건
  },
};
```

`maxVUs`는 "도착률 × 최악 지연"으로 어림한다. 초당 200건에 최악 0.5초면 동시에 100개가 필요하다. 이 글의 capped 실행처럼 10개로 묶으면 270건을 버리고 p99는 좋아 보인다.

### wrk2: 처리량 고정 (예시)

wrk2는 `-R`(`--rate`)로 초당 총 요청 수를 고정한다. README에 따르면 지연은 요청을 **보냈어야 할 시각**부터 잰다. 보정 전 값은 `--u_latency`로 따로 볼 수 있다. 아래는 README의 사용 예다.

```bash
wrk -t2 -c100 -d30s -R2000 http://127.0.0.1:8080/index.html
```

---

## 5. pytest 합격 기준: p99 하나로는 부족하다

합격 기준에 지연만 두면 closed나 capped 실행은 통과한다. 그래서 세 가지를 함께 본다. 버린 요청 0건, 목표 처리량의 99% 이상 달성, 예정 시각 기준 p99.

```python
@pytest.mark.parametrize("name", [
    "base-open-1", "stall-open-1",
    "stall-closed-1", "stall-capped-1"])
def test_slo(name):
    lat, dropped = load(name)       # 예정 시각 기준 ms
    assert dropped == 0, f"dropped {dropped}"
    rps = len(lat) / DUR
    assert rps >= TARGET_RPS * 0.99, f"rps {rps:.1f}"
    p99 = np.percentile(lat, 99, method="higher")
    assert p99 <= P99_MS, f"p99 {p99:.1f}ms"
```

실측 결과, 정지가 있는 세 실행은 서로 다른 이유로 모두 실패했다.

```text
FAILED test_slo.py::test_slo[stall-open-1] - AssertionError: p99 448.3ms
FAILED test_slo.py::test_slo[stall-closed-1] - AssertionError: rps 178.8
FAILED test_slo.py::test_slo[stall-capped-1] - AssertionError: dropped 270
3 failed, 1 passed in 0.08s
```

closed 실행은 p99 6.3ms로 지연 기준을 통과하지만, 처리량 기준(198건 이상)에서 걸렸다. 처리량 검사가 coordinated omission의 그림자를 잡은 셈이다. 정지 없는 기준선은 세 기준을 모두 통과했다.

---

## 6. 체크리스트

결과 보고서를 받았을 때, 그리고 테스트를 설계할 때 확인할 항목이다.

- [ ] 부하 모델이 open(도착률 고정)인가, closed(VU 수 고정)인가를 보고서에 적었는가
- [ ] 목표 처리량과 **달성한** 처리량을 함께 적었는가
- [ ] arrival-rate 도구라면 버린 요청(`dropped_iterations`)이 0인가
- [ ] 지연을 실제 송신 시각이 아니라 예정 시각부터 쟀는가
- [ ] 평균 대신 p99·p99.9·최댓값을 함께 보았는가
- [ ] closed 결과를 재해석해야 한다면 기대 간격으로 보정해 보았는가
- [ ] 부하 생성기 자체의 송신 지연(예정 대비 실제)을 확인했는가

---

## 마치며

이 실험의 closed 생성기는 버그가 없었다. 받은 응답은 정확히 쟀고, 숫자도 반복마다 거의 같았다. 문제는 **무엇을 안 쟀는지**가 결과에 드러나지 않는다는 점이다. 서버가 멈추면 생성기도 함께 쉬었고, 그 시간은 표에서 빠졌다.

그래서 부하 테스트 결과는 지연 숫자보다 먼저 "요청을 계획대로 다 보냈는가"를 확인해야 한다. 요청 수와 버린 요청 수가 맞으면 그때 p99를 읽는다. 관련해 연결이 쌓이는 쪽 문제는 [TIME_WAIT과 포트 고갈]({% post_url 2026-11-27-time-wait-and-port-exhaustion %}) 글에, 가끔 실패하는 요청을 증거로 남기는 방법은 [API 장애 재현과 버그 리포트]({% post_url 2026-11-30-api-failure-reproduction-curl-har-trace %}) 글에 정리했다.

---

## 참고 자료

- [Schroeder, Wierman & Harchol-Balter, *Open Versus Closed: A Cautionary Tale* (NSDI '06)](https://www.usenix.org/legacy/event/nsdi06/tech/full_papers/schroeder/schroeder_html/index.html) — closed·open·partly-open 모델의 정의와 동작 차이
- [giltene/wrk2 README](https://github.com/giltene/wrk2) — 처리량 고정(`-R`), 보냈어야 할 시각 기준 지연, `--u_latency`
- [Grafana k6 — Open and closed models](https://grafana.com/docs/k6/latest/using-k6/scenarios/concepts/open-vs-closed/) — arrival-rate executor와 coordinated omission
- [Grafana k6 — Dropped iterations](https://grafana.com/docs/k6/latest/using-k6/scenarios/concepts/dropped-iterations/) — 빈 VU가 없을 때 반복을 버리는 조건
- [Grafana k6 — Constant arrival rate](https://grafana.com/docs/k6/latest/using-k6/scenarios/executors/constant-arrival-rate/) — `rate`, `timeUnit`, `preAllocatedVUs`, `maxVUs`
- [Grafana k6 — Thresholds](https://grafana.com/docs/k6/latest/using-k6/thresholds/) — `p(N)`, `count` 합격 기준 문법
- [HdrHistogram `AbstractHistogram` Javadoc](https://www.javadoc.io/static/org.hdrhistogram/HdrHistogram/2.1.12/org/HdrHistogram/AbstractHistogram.html) — `recordValueWithExpectedInterval`, `copyCorrectedForCoordinatedOmission`
- [ScyllaDB, *On Coordinated Omission* (2021)](https://www.scylladb.com/2021/04/22/on-coordinated-omission/) — 용어의 유래와 벤치마크에서의 영향

## 부록: 실측 파일

로컬 작업 폴더 `lab/loadtest/`에 정리해 두었다.

| 파일 | 역할 |
|---|---|
| `server.py` | 단일 스레드 서버, 요청당 1ms, 5·10·15초에 500ms 정지 |
| `loadgen.py` | closed · open · capped 세 모드, 요청마다 예정·송신·완료 시각 기록 |
| `run.sh` | 서버를 새로 띄우고 20초 부하를 건 뒤 종료 |
| `analyze.py` | 백분위수, 100ms 초과 건수, HdrHistogram 방식 보정 |
| `test_slo.py` | 버린 요청 · 처리량 · p99 세 기준의 pytest 합격 검사 |
