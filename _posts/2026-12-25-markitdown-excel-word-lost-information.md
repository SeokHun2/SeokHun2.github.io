---
title: "엑셀·워드를 마크다운으로 바꿔 AI에 넣을 때 사라지는 것들"
excerpt: "별 20만 개짜리 변환 도구 MarkItDown에 병합 셀, 숨긴 시트, 자동 번호가 든 문서를 넣어 봤습니다. 확인한 17개 항목 중 그대로 전달된 것은 3개였고, PDF를 거치면 10개로 늘지만 이미 지운 금액이 되살아났습니다."
categories: [AI]
tags: [MarkItDown, RAG, 문서전처리, 엑셀, 워드, 마크다운, LLM, 오픈소스]
permalink: /ai/markitdown-excel-word-lost-information/
toc: true
toc_sticky: true
date: 2026-12-25 07:48:00 +0900
---

## 들어가며

사내 규정과 매출 보고서를 AI에게 읽히려고 마크다운으로 바꿨다고 하자. 변환은 오류 없이 끝났는데 "제3조가 뭐야?"라고 물으면 엉뚱한 조항이 나오고, 보고서에서 숨겨 둔 원가 시트의 숫자가 답변에 섞인다. 모델을 의심하기 쉽지만, 모델이 받은 글을 열어 보면 이미 원본과 다르다.

이런 변환을 해 주는 도구 가운데 하나가 마이크로소프트의 [MarkItDown](https://github.com/microsoft/markitdown)이다. 2026-12-25 기준 GitHub 별이 204,257개이고, 엑셀·워드·PDF 같은 파일을 명령 하나로 마크다운으로 바꿔 준다. 실무 문서에 있을 법한 장치를 넣은 엑셀 파일과 워드 파일을 하나씩 만들고, 사람이 화면에서 보는 내용이 변환 뒤에도 같은 뜻으로 남는지 17개 항목으로 확인했다.

| 변환 방법 | 엑셀 | 워드 | 합계 |
|---|---:|---:|---:|
| 그대로 변환 | 1/10 | 2/7 | 3/17 |
| PDF를 거쳐 변환 | 7/10 | 3/7 | 10/17 |
| 손질한 뒤 변환 | 10/10 | 7/7 | 17/17 |

항목은 문제가 생길 만한 것만 골랐으니 이 비율을 도구의 평균 품질로 읽으면 안 된다. 마지막 줄의 만점도 같은 항목을 보며 고친 결과라서, 처음 보는 문서에서는 어떻게 되는지 뒤에서 따로 확인했다.

## 먼저 알아둘 용어

- 마크다운: `#`은 제목, `|`는 표처럼 기호 몇 개로 구조를 나타내는 텍스트 형식이다. 그림이나 색은 담지 못한다.
- RAG: 문서를 조각내어 저장해 두고, 질문과 관련 있는 조각을 찾아 모델에게 함께 건네는 방식이다.
- 표시 형식: 엑셀에서 셀에 저장된 값은 그대로 두고 보이는 모양만 바꾸는 설정이다. 값은 0.153인데 화면에는 15.3%로 보인다.
- NaN: 파이썬에서 "값 없음"을 나타내는 표시다.

## 엑셀에서 생긴 일

보고서에는 12월 매장별 매출이 있다. 지역 칸은 병합했고, 매장 코드는 다섯 자리로, 매출은 "천원"을 붙여 보이게 했다. 폐점한 잠실점 줄에는 취소선을 그었다. 이 파일을 변환한 결과다.

```text
| 12월 지역별 매출 | Unnamed: 1 | Unnamed: 2 | Unnamed: 3 | Unnamed: 4 | Unnamed: 5 |
| --- | --- | --- | --- | --- | --- |
| 지역 | 매장 | 코드 | 매출 | 성장률 | 비고 |
| 서울 | 강남점 | 17 | 1200 | 0.153 | NaN |
| NaN | 홍대점 | 23 | 950 | -0.042 | NaN |
| NaN | 잠실점 | 31 | 870 | 0.08 | 폐점 |
| 부산 | 서면점 | 48 | 640 | 0.021 | NaN |
| NaN | 해운대점 | 52 | 710 | 0.115 | NaN |
| 합계 | NaN | NaN | 4370 | NaN | NaN |
| NaN | NaN | NaN | NaN | NaN | NaN |
| 내부 메모: 2월 인상 검토 | NaN | NaN | NaN | NaN | NaN |
```

첫 줄의 `Unnamed`는 제목 "12월 지역별 매출"이 여섯 칸을 병합한 것이라, 이름 없는 칸이 다섯 개 생긴 흔적이다. 진짜 머리글인 "지역, 매장, 코드"는 데이터 줄로 밀려났다.

지역 칸을 보면 `서울`은 강남점 줄에만 있고 홍대점과 잠실점은 `NaN`이다. 엑셀은 병합한 칸의 값을 왼쪽 위 한 칸에만 저장하기 때문이다. 문서를 줄 단위로 찾거나 "서울 매출"만 골라 더하면 세 매장 중 하나만 걸린다.

화면에 `00017`, `1,200천원`, `15.3%`로 보이던 값은 `17`, `1200`, `0.153`이 됐다. MarkItDown은 엑셀을 pandas로 읽는데, 이 과정에서 저장된 값만 가져오고 표시 형식은 옮기지 않는다. 단위가 통째로 없어져서 1200이 원인지 천원인지 글만 보고는 알 수 없다.

비고 칸의 `N/A`도 `NaN`이 되어 빈칸과 같아졌다. pandas는 `N/A`, `NA`, `None`, `null` 같은 글자를 기본으로 "값 없음"으로 읽는다. 테스트 결과표처럼 "해당 없음"과 "아직 안 적음"이 다른 문서라면 뜻이 바뀐다. 잠실점의 취소선과 강남점 매출에 달아 둔 "부가세 별도 금액" 메모는 흔적 없이 빠졌다.

### 숨긴 것은 오히려 나온다

위 출력의 마지막 줄에는 숨긴 행에 적어 둔 내부 메모가 보인다. 그 아래에는 숨긴 시트도 이어졌다.

```text
## 원가
| 매장 | 원가율 |
| --- | --- |
| 강남점 | 0.61 |
```

엑셀에서 숨기기는 화면에서만 가리는 기능이고 내용은 파일에 그대로 있다. 사람이 열어 확인할 때는 보이지 않으니, 변환 결과를 보지 않고 사내 챗봇에 올리면 모르고 공개하게 된다. 숨긴 시트 문제는 문서 변환 API를 파는 Nutrient도 [12월 11일 글](https://hackernoon.com/i-hid-a-sheet-in-an-excel-file-three-of-four-tools-showed-it-to-the-llm)에서 다뤘는데, 시험한 네 가지 방법 중 PDF로 인쇄한 것만 숨긴 시트를 내보내지 않았다고 한다.

### 프로그램이 만든 엑셀의 합계

합계 4370은 살아남았지만 조건이 있다. 같은 파일을 파이썬 라이브러리 openpyxl로 만들고 곧바로 변환하면 이 줄이 달라진다.

```text
| 합계 | NaN | NaN | NaN | NaN | NaN |
```

MarkItDown은 수식을 계산하지 않고 파일에 저장된 마지막 계산 결과를 읽는다. openpyxl은 수식 글자만 쓰고 계산은 하지 않으므로 읽을 결과가 없다. LibreOffice로 열어 다시 저장하자 `4370`이 나왔고, 앞의 표와 출력은 모두 다시 저장한 파일로 만든 것이다. 서버에서 자동으로 만든 보고서를 바로 넣는 구조라면 합계부터 확인하는 것이 좋다.

## 워드에서 바뀐 조항 번호

규정 문서는 번호를 직접 치지 않고 워드의 자동 번호 기능으로 `제1조`, `제2조`를 붙였다. 장 제목이 바뀌어도 번호는 이어진다. 변환하면 제2장은 이렇게 된다.

```text
## 제2장 신청

1. 환불은 ~~14일~~ 7일 안에 신청한다.
2. 배송비는 ~~회사가~~ 고객이 낸다.
3. 제3조는 제품 불량이면 적용하지 않는다.
4. 환불 한도는 30만 원이다. 초안 메모: 한도는 법무 확인 전
```

"제○조"라는 모양이 일반 목록 번호로 바뀌었고, 장 제목에서 목록이 끊기면서 번호가 1부터 다시 시작했다. 원래 제3조였던 배송비 조항은 이제 2번이다. 반대로 변환된 글에서 "제3조"를 검색하면 한 줄만 나오는데, 배송비가 아니라 예외를 정한 제4조다.

<svg viewBox="0 0 520 330" width="100%" role="img" aria-label="워드 화면과 변환 결과의 조항 번호 비교. 워드 화면에서는 제2조 환불, 제3조 배송비, 제4조 불량 예외로 이어진다. 변환한 마크다운에서는 제2장부터 1번 환불, 2번 배송비, 3번 불량 예외로 다시 시작한다. 제3조라는 글자는 3번 줄에만 남아 있어 검색하면 불량 예외 조항이 나온다.">
  <style>
    .mk-h { font: 600 14px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #1e293b; }
    .mk-b { font: 13px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #1e293b; }
    .mk-s { font: 12px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #475569; }
    .mk-g { fill: #ffffff; stroke: #94a3b8; stroke-width: 1.2; }
    .mk-ok { fill: #dcfce7; stroke: #16a34a; stroke-width: 1.4; }
    .mk-bad { fill: #fee2e2; stroke: #dc2626; stroke-width: 1.4; }
    .mk-q { fill: #e0e7ff; stroke: #6366f1; stroke-width: 1.2; }
    .mk-a { stroke: #16a34a; stroke-width: 1.8; fill: none; }
    .mk-r { stroke: #dc2626; stroke-width: 1.8; fill: none; }
  </style>
  <defs>
    <marker id="mk-mg" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="#16a34a"/></marker>
    <marker id="mk-mr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="#dc2626"/></marker>
  </defs>
  <rect x="0" y="0" width="520" height="330" rx="8" fill="#f8fafc"/>
  <text class="mk-h" x="20" y="28">워드 화면</text>
  <text class="mk-h" x="325" y="28">변환한 마크다운</text>
  <rect class="mk-g" x="20" y="42" width="175" height="34" rx="5"/>
  <text class="mk-b" x="30" y="64">제1조 적용 범위</text>
  <rect class="mk-g" x="20" y="102" width="175" height="34" rx="5"/>
  <text class="mk-b" x="30" y="124">제2조 환불 기간</text>
  <rect class="mk-ok" x="20" y="146" width="175" height="34" rx="5"/>
  <text class="mk-b" x="30" y="168">제3조 배송비</text>
  <rect class="mk-g" x="20" y="190" width="175" height="34" rx="5"/>
  <text class="mk-b" x="30" y="212">제4조 불량 예외</text>
  <text class="mk-s" x="20" y="94">제2장</text>
  <rect class="mk-g" x="325" y="42" width="175" height="34" rx="5"/>
  <text class="mk-b" x="335" y="64">1. 적용 범위</text>
  <text class="mk-s" x="325" y="94">제2장, 번호가 다시 1부터</text>
  <rect class="mk-g" x="325" y="102" width="175" height="34" rx="5"/>
  <text class="mk-b" x="335" y="124">1. 환불 기간</text>
  <rect class="mk-g" x="325" y="146" width="175" height="34" rx="5"/>
  <text class="mk-b" x="335" y="168">2. 배송비</text>
  <rect class="mk-bad" x="325" y="190" width="175" height="34" rx="5"/>
  <text class="mk-b" x="335" y="212">3. 제3조는 불량이면…</text>
  <rect class="mk-q" x="190" y="272" width="140" height="38" rx="6"/>
  <text class="mk-b" x="260" y="296" text-anchor="middle">"제3조" 찾기</text>
  <path class="mk-a" d="M240,272 L240,163 L196,163" marker-end="url(#mk-mg)"/>
  <path class="mk-r" d="M280,272 L280,207 L324,207" marker-end="url(#mk-mr)"/>
</svg>

자동 번호는 본문 글자가 아니라 서식 정보로 저장된다. 파일 안의 문단에는 "배송비는 …"만 있고 "제3조"라는 글자는 없다. 변환기는 "번호 목록"이라는 표시만 보고 1, 2, 3을 새로 매겼다.

표에서도 줄이 밀렸다. "일반" 등급을 세로로 병합한 수수료 표의 결과다.

```text
| 등급 | 기간 | 수수료 |
| 일반 | 7일 안 | 없음 |
| 7일 뒤 | 10% |
| VIP | 14일 안 | 없음 |
```

`7일 뒤` 줄에는 칸이 두 개뿐이다. 첫 칸인 등급 자리에 "7일 뒤"가, 기간 자리에 "10%"가 들어갔다. 엑셀처럼 빈 표시라도 남았다면 눈치챌 텐데, 여기서는 값이 옆 칸의 뜻으로 읽힌다.

머리글에 적은 "2027-01-01 시행"과 법무팀이 단 댓글은 사라졌고, 숨긴 글자로 남긴 "초안 메모"는 본문에 붙어 나왔다. 잘 된 것도 있다. 취소선은 `~~14일~~`로 남았고, 변경 추적으로 지운 "50만 원"은 빠지고 새로 넣은 "30만 원"만 남았다.

## PDF로 바꿔서 넣으면

화면에 보이는 대로 넣고 싶다면 PDF로 저장한 뒤 변환하는 방법이 먼저 떠오른다. LibreOffice로 PDF를 만들어 MarkItDown에 넣자 `00017`, `1,200천원`, `제3조`가 돌아왔고 숨긴 시트와 숨긴 글자도 빠졌다. 그런데 제2장이 이렇게 나왔다.

```text
제2조 환불은 14  일 7일 안에 신청한다.
제3조 배송비는 회사가 고객이 낸다.
제4조 제3조는 제품 불량이면 적용하지 않는다.
[제5조] 환불 한도는 50  만 원  30  만 원이다.
```

취소선은 글자 위에 그은 선일 뿐이라 텍스트를 뽑으면 없어진다. "14일 7일 안에", "회사가 고객이 낸다"처럼 지운 말과 남긴 말이 나란히 섰다. 변경 추적으로 지운 "50만 원"까지 되살아났는데, 변경 표시가 켜진 채 PDF로 내보냈기 때문이다. 한도를 묻는 질문에 두 금액이 모두 근거로 들어간다.

항목별로 비교하면 두 방법이 잃는 정보가 서로 다르다. ○는 원하는 상태로 남은 것이고, 숨긴 내용과 지운 금액은 나오지 않아야 ○다.

| 항목 | 그대로 | PDF | 손질 |
|---|:---:|:---:|:---:|
| 병합한 지역 | × | × | ○ |
| 코드 앞자리 0 | × | ○ | ○ |
| 단위(천원) | × | ○ | ○ |
| 퍼센트 | × | ○ | ○ |
| N/A와 빈칸 구분 | × | ○ | ○ |
| 합계 값 | ○ | ○ | ○ |
| 셀 메모 | × | × | ○ |
| 엑셀 취소선 | × | × | ○ |
| 숨긴 시트 | × | ○ | ○ |
| 숨긴 행 | × | ○ | ○ |
| 조 번호 | × | ○ | ○ |
| 머리글 시행일 | × | ○ | ○ |
| 병합한 등급 | × | × | ○ |
| 워드 댓글 | × | × | ○ |
| 워드 취소선 | ○ | × | ○ |
| 지운 금액 | ○ | × | ○ |
| 숨긴 글자 | × | ○ | ○ |

취소선이나 변경 추적이 있는 개정 문서는 PDF로 돌리면 더 위험하다. 지운 내용을 원본에서 완전히 없애고 변경을 모두 반영한 확정본으로 다시 PDF를 만들자 "환불은 7일 안에", "한도는 30만 원"만 남았다. 확정된 보고서이고 숫자 모양이 중요하다면 PDF 쪽이 낫다.

## 변환하기 전에 원본을 손질하기

보이는 모양을 값으로 바꿔 적은 사본을 만들고, 그 사본을 변환하는 방법이다. 엑셀은 openpyxl로 셀마다 아래 함수를 적용했다. 표시 형식, 취소선, 메모를 글자로 옮긴다.

```python
NUM = (int, float)

def shown(c):
    v, f = c.value, c.number_format
    unit = re.search('"(.+)"', f)
    num = isinstance(v, NUM)
    if v == "N/A":
        v = "[N/A]"
    elif num and f == "0.0%":
        v = f"{v:.1%}"
    elif num and set(f) == {"0"}:
        v = f"{v:0{len(f)}d}"
    elif num and unit:
        v = f"{v:,}{unit[1]}"
    if v and c.font.strike:
        v = f"~~{v}~~"
    if c.comment:
        note = c.comment.text
        v = f"{v} ({note})"
    return v
```

병합한 칸은 병합을 풀고 같은 값을 채운다. 가로로 병합한 제목까지 채우면 같은 제목이 여섯 번 나오므로 세로 병합만 다룬다.

```python
def fill_merged(s):
    for m in list(s.merged_cells):
        top = s.cell(*m.top[0])
        name = top.value
        s.unmerge_cells(str(m))
        if m.min_col != m.max_col:
            continue
        for r, c in m.cells:
            s.cell(r, c, name)
```

숨긴 시트와 행을 지우는 처리까지 더하자 변환 결과가 이렇게 바뀌었다. `NaN`으로 남은 칸은 원래 비어 있던 칸이다.

```text
| 지역 | 매장 | 코드 | 매출 | 성장률 | 비고 |
| 서울 | 강남점 | 00017 | 1,200천원 (부가세 별도 금액) | 15.3% | [N/A] |
| 서울 | 홍대점 | 00023 | 950천원 | -4.2% | NaN |
| 서울 | ~~잠실점~~ | ~~00031~~ | ~~870천원~~ | ~~8.0%~~ | ~~폐점~~ |
| 부산 | 서면점 | 00048 | 640천원 | 2.1% | NaN |
| 부산 | 해운대점 | 00052 | 710천원 | 11.5% | NaN |
```

워드는 python-docx로 자동 번호를 본문 글자로 바꿨다. `num_id`는 "제○조" 번호 묶음의 식별자인데, 문서마다 다르므로 파일에서 먼저 찾아야 한다. 가지 번호(제3조의2)나 장마다 1조부터 시작하는 문서는 이 코드로 처리하지 못한다.

```python
def add_number(doc, num_id):
    n = 0
    for p in doc.paragraphs:
        pr = p._p.pPr
        np = None
        if pr is not None:
            np = pr.numPr
        if np is None:
            continue
        if np.numId.val != num_id:
            continue
        n += 1
        pr.remove(np)
        r = p.runs[0]
        old = r.text
        r.text = f"제{n}조 {old}"
```

댓글은 손질하지 않아도 옵션으로 꺼낼 수 있다. MarkItDown이 워드 변환에 쓰는 mammoth는 문서에 "By default, comments are ignored."라고 적어 두었고, 스타일 규칙을 넘기면 글 끝에 댓글을 모아 준다.

```python
from markitdown import MarkItDown

md = MarkItDown()
out = md.convert(
    "fixed.docx",
    style_map="comment-reference"
              " => sup")
print(out.markdown)
```

### 처음 보는 서식에서는

손질 코드를 만들 때 고려하지 않은 다섯 가지를 새 파일에 넣어 봤다. `₩1,200`, 소수점 없는 `15%`, `12월 25일`로 보이는 날짜, 괄호로 표시한 음수, 숨긴 열이다. 첫 줄이 그대로 변환한 결과, 둘째 줄이 손질한 결과다.

```text
| 1200 | 0.15 | 2026-12-25 | -300 | 비공개 |
| 1200 | 0.15 | 2026-12-25 | -300 | 비공개 |
```

하나도 달라지지 않았다. 날짜와 음수는 뜻이 남았지만 원화 표시와 퍼센트는 없어졌고, 숨긴 열은 그대로 나왔다. 위 코드는 완성된 해결책이 아니라, 우리 팀 문서에 쓰인 서식을 하나씩 추가해 가는 출발점으로 보는 편이 맞다.

## 변환 결과를 검사하기

서식을 전부 예상할 수 없으니 변환한 뒤의 검사가 필요하다. 문서마다 꼭 있어야 할 문자열과 절대 나오면 안 되는 문자열을 몇 개씩 적어 둔다.

```python
MUST = [
    "00017", "950천원",
    "제3조 배송비"]
NEVER = ["원가율", "초안 메모"]

def problems(text):
    lost = [s for s in MUST
            if s not in text]
    leak = [s for s in NEVER
            if s in text]
    return lost, leak
```

같은 두 문서를 그대로 변환했을 때와 손질했을 때의 결과다.

```text
== 그대로
사라짐: ['00017', '950천원', '제3조 배송비']
새어 나옴: ['원가율', '초안 메모']
== 손질
사라짐: []
새어 나옴: []
```

있어야 할 문자열은 사람이 원본 화면을 보고 골라야 한다. 변환된 글에서 고르면 이미 없어진 것을 알아챌 수 없다. [RAG 검색 품질을 테스트로 고정하는 글]({% post_url 2026-12-02-rag-retrieval-eval-golden-set-korean-chunking %})에서는 정답 근거가 색인 안에 온전히 있는지 먼저 확인했는데, 원본이 엑셀이나 워드라면 그 확인을 변환 직후로 앞당기는 셈이다.

이미 문서를 넣어 운영하고 있다면 다음부터 확인하면 된다.

- [ ] 변환된 글에서 `NaN`과 `Unnamed`를 찾아, 병합한 칸이나 비어 있는 합계인지 본다.
- [ ] 원본에 숨긴 시트·행·열이 있는지 본다. 있으면 지운 사본을 넣는다.
- [ ] 규정 문서에서 "제3조"를 검색해 실제 제3조가 나오는지 본다.
- [ ] 취소선이나 변경 추적이 남은 문서는 확정본으로 만든 뒤 PDF로 바꾼다.

## 측정 조건과 한계

- MarkItDown 0.1.10(2026-12-03 업로드), mammoth 1.13.1, pandas 3.1.2, openpyxl 3.1.5, python-docx 1.2.0, Python 3.13.18, LibreOffice 24.2.7.2에서 실측했다. 같은 과정을 두 번 돌려 출력이 같은 것을 확인했다.
- 문서 두 개는 파이썬으로 직접 만든 것이고 실제 회사 문서가 아니다. 마이크로소프트 오피스로 저장한 파일은 시험하지 않았다.
- PDF 결과는 만드는 프로그램과 설정에 따라 달라진다. 변경 표시를 끄고 내보내는 경우는 재지 않았다.
- 변환된 글을 언어 모델에 넣어 답을 채점하지는 않았다. 여기서 확인한 것은 모델에 도착하는 글까지다.
- MarkItDown의 다른 형식(파워포인트, 이미지)과 클라우드 문서 인식 연동은 다루지 않았다.

## 마치며

MarkItDown은 저장된 글자와 값을 빠르게 꺼내 준다. 병합, 표시 형식, 자동 번호처럼 화면에는 보이지만 글자로 저장되지 않은 정보는 그 과정에서 빠졌고, 숨긴 내용은 반대로 드러났다. 이번 두 문서에서는 17개 중 14개가 원본 화면과 달라졌고, PDF를 거치면 10개까지 살릴 수 있었지만 지운 금액이 되살아났다.

그래서 변환 방법을 고르기 전에 문서의 종류를 먼저 보는 것이 좋겠다. 개정 이력이 남은 규정이라면 원본에서 바로 변환하면서 조 번호를 글자로 바꾸고, 숫자 보고서라면 단위와 병합부터 손질한다. 어느 쪽이든 있어야 할 문자열 몇 개를 변환 직후에 찾아보는 검사는 같이 두기를 권한다.

## 참고 자료

- [MarkItDown (GitHub)](https://github.com/microsoft/markitdown), [PyPI](https://pypi.org/project/markitdown/): 0.1.10, 엑셀·워드 변환 동작은 설치된 패키지의 소스로 확인
- [mammoth (PyPI)](https://pypi.org/project/mammoth/): 댓글을 기본으로 무시한다는 설명과 `comment-reference` 규칙
- [pandas.read_excel](https://pandas.pydata.org/docs/reference/api/pandas.read_excel.html): 기본으로 NaN이 되는 문자열 목록
- [openpyxl reader](https://openpyxl.readthedocs.io/en/stable/api/openpyxl.reader.excel.html): `data_only` 옵션과 저장된 수식 결과
- [I Hid a Sheet in an Excel File](https://hackernoon.com/i-hid-a-sheet-in-an-excel-file-three-of-four-tools-showed-it-to-the-llm): Nutrient, 2026-12-11, 숨긴 시트 비교. 문서 변환 제품을 파는 회사의 글이다
