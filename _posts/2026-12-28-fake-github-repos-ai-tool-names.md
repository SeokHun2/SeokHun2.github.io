---
title: "GitHub에서 AI 도구를 검색하면 가짜 저장소가 맨 위에 나올 때"
excerpt: "AI 도구 이름을 베낀 저장소 192개를 이름으로 검색해 봤습니다. 115개가 첫 10개 안에, 23개는 맨 위에 나왔습니다. 별이 많은 순으로 정렬하면 맨 위에 나온 가짜가 46개로 늘었습니다. 별 대신 무엇을 보고 진짜를 찾을지 정리했습니다."
categories: [AI]
tags: [GitHub, 오픈소스, 공급망보안, 가짜저장소, ClickFix, LLM, PyPI, AI도구]
permalink: /ai/fake-github-repos-ai-tool-names/
toc: true
toc_sticky: true
date: 2026-12-28 07:50:00 +0900
---

## 들어가며

팀에서 LLM 모니터링 도구 HoneyHive를 써 보기로 해서 GitHub에 `honeyhive`를 검색했다고 하자. 맨 위에 별 438개짜리 저장소가 나온다. 설명도 그럴듯하고 토픽도 스무 개나 달려 있어서 그대로 들어가 설치 안내를 따르기 쉽다. 그런데 이 저장소는 만든 지 일주일도 되지 않았고, 올린 사람은 HoneyHive와 이름이 전혀 다른 개인 계정이다.

오늘 글감을 찾으려고 최근 인기 AI 저장소를 검색하다가 이상한 묶음을 만났다. Xinference, Arize Phoenix, Pydantic AI처럼 파이썬으로 알려진 프로젝트들이 전부 Rust 저장소로, 같은 날 만들어져, 별 440개 안팎을 달고 줄지어 있었다. 12월 22일 하루에 만들어진 것만 추려도 669개였고, 그중 192개가 AI와 개발 도구의 이름을 쓰고 있었다.

이 192개의 이름을 하나씩 GitHub 검색 API에 넣고, 기본 정렬에서 그 저장소가 몇 번째에 나오는지 쟀다.

| 나온 순서 | 저장소 수 |
|---|---:|
| 맨 위 | 23 |
| 2~5번째 | 65 |
| 6~10번째 | 27 |
| 11~100번째 | 61 |
| 100번째 밖 | 16 |

115개, 그러니까 열 개 중 여섯 개가 첫 열 줄 안에 들어왔다. 검색 결과가 적은 이름일수록 위로 올라왔다. 맨 위에 나온 23개는 결과 수의 중앙값이 30건이었고, 100번째 밖으로 밀린 16개는 약 3만 건이었다. LangChain이나 vLLM은 뒤쪽이고, 덜 알려진 도구가 앞쪽이다.

## 먼저 알아둘 용어

- 별(star)과 포크(fork): 별은 "좋아요"에 가까운 표시이고, 포크는 저장소를 내 계정으로 복사해 가는 것이다. 코드를 고치거나 기여하려는 사람이 포크를 만든다.
- GitHub Pages: 저장소에 넣은 파일을 `계정.github.io` 주소의 웹사이트로 보여 주는 기능이다. 누구나 만들 수 있으므로 주소에 github가 들어 있어도 GitHub가 보증하는 사이트가 아니다.
- ClickFix: 웹페이지가 "이 명령을 복사해 실행하세요"라고 안내해, 사용자가 자기 손으로 악성 명령을 실행하게 만드는 수법이다.
- PyPI: `pip install`이 패키지를 받아 오는 공식 저장소다. 패키지마다 소스 코드 주소를 적는 칸이 있다.

## 하루에 수백 개씩 생긴 저장소

별이 200개 이상인데 포크가 하나도 없는 새 저장소를 날짜별로 세어 봤다. 12월 16일부터 21일까지는 하루 0~3개뿐이었다.

<svg viewBox="0 0 520 280" width="100%" role="img" aria-label="2026년 12월 10일부터 27일까지 날짜별로, 별이 200개 이상이고 포크가 0인 새 저장소 수를 나타낸 막대그래프. 13일 431개, 14일 440개, 15일 393개, 22일 668개로 나흘에 몰려 있다. 10일은 104개, 24일은 115개이고 나머지 날은 0개에서 16개 사이다.">
  <style>
    .gs-h { font: 600 14px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #1e293b; }
    .gs-n { font: 600 12px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #1e293b; }
    .gs-s { font: 12px -apple-system, "Segoe UI", "Noto Sans KR", sans-serif; fill: #475569; }
    .gs-f { fill: #dc2626; }
    .gs-g { fill: #94a3b8; }
    .gs-ax { stroke: #94a3b8; stroke-width: 1; }
  </style>
  <rect x="0" y="0" width="520" height="280" rx="8" fill="#f8fafc"/>
  <text class="gs-h" x="20" y="28">별 200개 이상, 포크 0개인 새 저장소 수</text>
  <rect class="gs-g" x="44.0" y="206.7" width="20" height="25.3"/>
  <text class="gs-n" x="54.0" y="200.7" text-anchor="middle">104</text>
  <text class="gs-s" x="54.0" y="250" text-anchor="middle">10</text>
  <rect class="gs-g" x="69.6" y="228.1" width="20" height="3.9"/>
  <rect class="gs-g" x="95.2" y="230.5" width="20" height="1.5"/>
  <rect class="gs-f" x="120.8" y="127.3" width="20" height="104.7"/>
  <text class="gs-n" x="130.8" y="121.3" text-anchor="middle">431</text>
  <text class="gs-s" x="130.8" y="250" text-anchor="middle">13</text>
  <rect class="gs-f" x="146.4" y="125.1" width="20" height="106.9"/>
  <text class="gs-n" x="156.4" y="119.1" text-anchor="middle">440</text>
  <text class="gs-s" x="156.4" y="250" text-anchor="middle">14</text>
  <rect class="gs-f" x="172.0" y="136.6" width="20" height="95.4"/>
  <text class="gs-n" x="182.0" y="130.6" text-anchor="middle">393</text>
  <text class="gs-s" x="182.0" y="250" text-anchor="middle">15</text>
  <rect class="gs-g" x="197.6" y="230.5" width="20" height="1.5"/>
  <rect class="gs-g" x="223.2" y="230.5" width="20" height="1.5"/>
  <rect class="gs-g" x="248.8" y="230.5" width="20" height="1.5"/>
  <text class="gs-s" x="258.8" y="250" text-anchor="middle">18</text>
  <rect class="gs-f" x="351.2" y="69.8" width="20" height="162.2"/>
  <text class="gs-n" x="361.2" y="63.8" text-anchor="middle">668</text>
  <text class="gs-s" x="361.2" y="250" text-anchor="middle">22</text>
  <rect class="gs-g" x="376.8" y="230.5" width="20" height="1.5"/>
  <rect class="gs-g" x="402.4" y="204.1" width="20" height="27.9"/>
  <text class="gs-n" x="412.4" y="198.1" text-anchor="middle">115</text>
  <text class="gs-s" x="412.4" y="250" text-anchor="middle">24</text>
  <rect class="gs-g" x="453.6" y="230.5" width="20" height="1.5"/>
  <rect class="gs-g" x="479.2" y="230.5" width="20" height="1.5"/>
  <text class="gs-s" x="489.2" y="250" text-anchor="middle">27</text>
  <line class="gs-ax" x1="36" y1="232" x2="504" y2="232"/>
  <text class="gs-s" x="20" y="270">2026년 12월, 만든 날(UTC) 기준. 빨강은 본문에서 다룬 나흘</text>
</svg>

빨간 나흘을 합치면 1,932개다. 이 가운데 Rust 저장소이고, 토픽이 정확히 스무 개이고, 라이선스를 알 수 없고, 홈페이지가 자기 계정의 GitHub Pages인 것만 엄격하게 고르니 1,878개가 남았다. 계정도 1,878개로, 한 계정에 하나씩이다. 별은 같은 날 만든 것끼리 거의 같아서 14일 묶음은 609~632개, 22일 묶음은 428~445개였다. 사람들이 제각각 눌렀다면 나오기 어려운 모양이다.

이름은 AI 도구만이 아니었다. 13일부터 15일까지는 Adobe, Autodesk, 음악 제작 소프트웨어가 많았고 22일에 AI 도구가 대거 들어왔다. 확인한 192개에는 LangChain, LiteLLM, vLLM, DSPy, Ollama용 앱, Claude Code와 Cursor용 규칙 모음까지 섞여 있다.

여기까지는 검색 결과로 본 겉모습이고, 저장소나 연결된 페이지에는 들어가 보지 않았다. 무엇을 퍼뜨리는지는 보안 쪽 조사가 알려 준다. BleepingComputer는 [12월 7일 기사](https://www.bleepingcomputer.com/news/security/hackers-flood-github-with-fake-windows-apps-in-clickfix-attacks/)에서 11월에 생긴 비슷한 가짜 저장소들을 다뤘다. README가 GitHub Pages에 만든 가짜 다운로드 페이지로 보내고, 그 페이지는 PowerShell 명령을 붙여 넣으라고 시킨다. 실행하면 비밀번호 같은 정보를 훔치는 악성코드가 깔린다.

보안 회사 Neo는 [12월 26일 글](https://www.neo.ai/blog/fake-ai-agent-skills-github-campaign)에서 같은 수법의 새 저장소를 1,934개 이상 찾았고, 오디오 플러그인과 CAD, AI 개발 도구로 위장했으며, 그날까지 모두 열려 있었다고 밝혔다. 내가 센 묶음과 규모와 종류가 비슷하지만 목록을 맞춰 본 것은 아니다. 이 글의 1,878개는 28일 아침에 검색된 것이니, 그때까지도 지워지지 않은 상태였다.

## 별 대신 볼 것

검색 결과가 미심쩍으면 별이 많은 순으로 다시 정렬해 보게 된다. 첫 열 줄 안에 나왔던 115개로 해 보니 오히려 나빠졌다. 맨 위에 나온 가짜가 23개에서 46개로 늘었고, 66개는 순위가 올랐으며 내려간 것은 5개뿐이었다.

덜 알려진 도구라면 별 440개로도 1등을 차지할 수 있다. 맥용 AI 앱 BoltAI를 검색하면 가짜가 별 437개로 맨 위에 있고, 바로 아래에 있는 `BoltAI` 계정의 저장소는 별이 26개다. 별이 많은 쪽을 고르면 틀린다.

별을 사고파는 일은 예전부터 있었다. 2019~2024년 GitHub 기록을 분석한 [카네기멜런대 등의 논문](https://arxiv.org/abs/2412.13459)은 가짜로 의심되는 별을 약 600만 개로 추정했고, 2024년 7월에는 인기 저장소의 16.66%에서 별 부풀리기 흔적이 나왔다고 적었다.

이번 묶음에서 눈에 띄게 다른 것은 포크였다. 별이 수백 개인데 포크가 없다. "포크가 별의 1%보다 적으면 의심한다"는 규칙을 만들고, 규칙을 정할 때 보지 않은 정상 저장소에도 적용해 봤다.

| 대상 | 의심 | 전체 |
|---|---:|---:|
| 가짜 AI 도구 | 192 | 192 |
| 나흘 전체 | 1,878 | 1,878 |
| 공식 저장소 | 0 | 40 |
| 새 AI 저장소 | 7 | 83 |

공식 저장소는 앞의 검색 결과에 나온 것 중 PyPI에 소스 주소로 적혀 있고 별이 300개 이상인 40개다. 포크 비율이 가장 낮은 곳도 5.2%라서 1%와는 거리가 멀었다. 마지막 줄은 12월에 만들어진 별 300개 이상의 AI 저장소인데, 7개가 의심으로 걸렸다. 이 7개가 가짜라는 증거는 없다. 갓 화제가 된 저장소는 구경하고 별만 누른 사람이 많아 포크가 적을 수 있다.

반대로 이 규칙을 피하기도 쉽다. 보안 회사 SafeDep이 찾은 [다른 가짜 저장소 171개](https://cybersecuritynews.com/171-fake-github-repositories/)는 계정 약 291개가 별과 포크를 함께 눌러 줬다. 포크가 0이면 멈춰 설 이유로는 충분하지만, 포크가 있다고 안심할 수는 없다.

## 공식 자료에서 거꾸로 찾아가기

겉모습으로 가짜를 골라내려 하기보다, 공식 문서나 회사 사이트에서 출발해 거기 걸린 GitHub 링크를 누르는 쪽이 확실하다. 검색 결과를 거치지 않으니 순위나 별에 속을 일이 없다.

파이썬 도구라면 PyPI에 적힌 소스 주소와 지금 보고 있는 저장소를 비교하는 것으로 줄일 수 있다. 아래 스크립트는 저장소 이름과 패키지 이름을 받아 둘을 맞춰 본다.

```python
import json, re, sys
from urllib.request import urlopen

GH = ("https://api.github.com/"
      "search/repositories"
      "?q=repo:")
PY = "https://pypi.org/pypi/"
PAT = (r"github\.com/"
       r"([\w.-]+/[\w.-]+)")

def get(url):
    return json.load(urlopen(url))

def official(pkg):
    d = get(f"{PY}{pkg}/json")
    i = d["info"]
    u = i["project_urls"] or {}
    text = " ".join(u.values())
    text = text.lower()
    ms = re.findall(PAT, text)
    return set(ms)

def main(repo, pkg):
    d = get(GH + repo)
    r = d["items"][0]
    s = r["stargazers_count"]
    f = r["forks_count"]
    day = r["created_at"][:10]
    print("별", s, "포크", f)
    print("생성", day)
    links = official(pkg)
    print("PyPI:", *sorted(links))
    same = repo.lower() in links
    print("일치" if same
          else "불일치")

main(sys.argv[1], sys.argv[2])
```

`langchain`이라는 같은 이름으로 진짜와 가짜를 넣은 결과다. 가짜의 계정 이름은 가렸다.

```text
$ python3 check_repo.py langchain-ai/langchain langchain
별 151262 포크 25404
생성 2022-10-17
PyPI: langchain-ai/langchain
일치

$ python3 check_repo.py (가짜 계정)/langchain langchain
별 434 포크 0
생성 2026-12-22
PyPI: langchain-ai/langchain
불일치
```

192개 이름을 PyPI에서 찾아보니 89개에 패키지가 있었고, 그중 69개에 GitHub 주소가 적혀 있었다. 이 69개 중 가짜 저장소를 가리키는 것은 하나도 없었다. 다만 결과를 읽을 때 조심할 점이 두 가지 있다.

첫째, 불일치가 곧 가짜는 아니다. MetaGPT의 저장소는 `FoundationAgents` 계정에 있는데 PyPI에는 옛 주소가 남아 있다.

```text
$ python3 check_repo.py FoundationAgents/MetaGPT metagpt
별 71874 포크 9176
생성 2023-06-30
PyPI: geekan/metagpt
불일치
```

이럴 때는 별 수나 만든 날보다 PyPI에 적힌 옛 주소를 브라우저에서 열어 보는 것이 빠르다. 저장소를 옮겼다면 GitHub가 새 주소로 보내 준다.

둘째, PyPI에서도 이름만 같다고 그 제품은 아니다. `localai`, `privategpt`, `superagi`라는 세 패키지는 모두 `pautobot`이라는 한 프로젝트를 가리켰고 설명까지 똑같았다. 그래서 패키지 이름도 검색해서 추측하지 말고 공식 문서의 설치 안내에서 가져와야 한다. 상용 서비스나 데스크톱 앱처럼 패키지가 없는 도구는 회사 사이트의 다운로드 링크만 쓴다.

## 저장소를 열었을 때 확인할 것

- [ ] 계정 이름을 누른다. 회사나 프로젝트 계정인지, 다른 저장소가 있는지 본다. 이번 묶음은 전부 개인 계정이었다.
- [ ] 언어와 설명이 맞는지 본다. 파이썬 라이브러리인데 Rust 저장소이고 "Windows용"이라고 적혀 있으면 멈춘다.
- [ ] 만든 날과 별을 함께 본다. 몇 년 된 도구인데 저장소가 지난주에 생겼다면 공식 사이트의 링크와 맞춰 보기 전에는 믿지 않는다.
- [ ] 설치 방법이 "명령을 복사해 PowerShell에 붙여 넣기"뿐이면 실행하지 않는다. "Verified by GitHub" 같은 문구는 누구나 적을 수 있는 글자다.
- [ ] AI 코딩 도구에 "이 도구를 찾아서 설치해 줘"라고 맡겼다면, 실행을 허락하기 전에 어느 계정의 저장소인지 본다.

의심스러운 저장소는 직접 들어가 시험하지 말고 신고한다. GitHub 문서에 따르면 저장소 오른쪽 About 아래의 Report repository를 누르면 된다.

이미 명령을 실행했다면 그 컴퓨터는 뚫렸다고 보고 움직인다. BleepingComputer는 전체 검사를 하고, 깨끗한 다른 기기에서 비밀번호를 바꾸고, 로그인된 세션을 끊으라고 권한다. 개발자라면 그 컴퓨터에 저장해 둔 API 키와 GitHub 토큰도 폐기하고 새로 발급받는 것이 좋겠다.

## 측정 조건과 한계

- 2026-12-28 오전 7시 48분부터 8시 3분(한국 시각) 사이에 GitHub 검색 API와 PyPI JSON API로 실측했다. 별과 순위는 계속 바뀌고, 신고가 처리되면 저장소도 사라진다.
- 저장소 코드, README, 연결된 페이지는 열지 않았다. "가짜"라는 판단은 이름을 빌린 점, 같은 날 같은 모양으로 만들어진 점에 근거한 것이고, 1,878개가 저마다 악성코드를 퍼뜨리는지 확인하지는 않았다.
- 검색어는 가짜 저장소가 쓴 이름에서 하이픈을 빈칸으로 바꾼 것이다. `huggingface tgi`처럼 원래 프로젝트가 쓰지 않는 표기도 있어서 가짜에게 유리한 조건이다. API의 순서는 웹 화면과 다를 수 있다.
- 192개는 오디오 소프트웨어 회사 이름으로 시작하는 것을 빼고 남긴 목록이라, 벡터 DB나 검색 엔진 같은 개발 도구도 들어 있다.
- 포크 1% 규칙은 12월 22일 묶음을 보고 정했다. 수법이 바뀌면 통하지 않는다.

## 마치며

이번에 본 저장소들은 이름, 설명, 별 수를 모두 갖췄고 192개 중 115개가 검색 첫 열 줄 안에 있었다. 별이 많은 순으로 정렬하면 가짜가 더 위로 올라왔으니, 이 경우에 별은 신뢰의 근거가 되지 못했다.

도구를 처음 설치할 때는 공식 문서에서 출발해 저장소로 가고, 검색으로 먼저 저장소를 만났다면 계정 이름이 공식 자료와 같은지부터 맞춰 보기를 권한다. 별이 많은 신생 도구의 코드를 실행하지 않고 먼저 살펴보는 방법은 [PyBot 코드를 정적으로 분석한 글]({% post_url 2026-12-11-pybot-rule-based-chatbot-code-analysis %})에 적어 두었다.

## 참고 자료

- [Hackers flood GitHub with fake Windows apps](https://www.bleepingcomputer.com/news/security/hackers-flood-github-with-fake-windows-apps-in-clickfix-attacks/): BleepingComputer, 2026-12-07, ClickFix 과정과 대응 방법
- [Fake Claude Code and OpenHands skills turned hostile](https://www.neo.ai/blog/fake-ai-agent-skills-github-campaign): Neo, 2026-12-26, 1,934개 이상의 가짜 설치 저장소
- [Hackers Create 171 Fake GitHub Repositories](https://cybersecuritynews.com/171-fake-github-repositories/): Cyber Security News, 2026-12-15, SafeDep 조사 인용
- [Six Million (Suspected) Fake Stars in GitHub](https://arxiv.org/abs/2412.13459): He 외, v2 2025-09-06, 가짜 별의 규모
- [Transferring a repository](https://docs.github.com/en/enterprise-cloud@latest/repositories/creating-and-managing-repositories/transferring-a-repository): GitHub 문서, 옮긴 저장소의 옛 주소 처리
- [Reporting abuse or spam](https://docs.github.com/en/communities/maintaining-your-safety-on-github/reporting-abuse-or-spam): GitHub 문서, 저장소 신고 방법
- [GitHub 검색 API](https://docs.github.com/en/rest/search/search), [PyPI JSON API](https://docs.pypi.org/api/json/): 실측에 쓴 두 API
