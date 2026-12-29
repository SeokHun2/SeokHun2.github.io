#!/usr/bin/env python3
"""블로그 글 정적 검사기.

사용법:
    python3 _automation/check_post.py _posts/2026-12-02-xxx.md [--json]
    python3 _automation/check_post.py --all            # 2026-11 이후 글 전체를 표로

각 검사는 PASS / WARN / FAIL 중 하나를 낸다. FAIL이 하나라도 있으면 종료 코드 1.
점수는 100점에서 FAIL마다 10점, WARN마다 3점을 뺀다(하한 0).
새 규칙은 playbook.md의 '학습된 규칙'에서 자동화할 수 있는 것을 여기로 옮긴다.
"""
import datetime as dt
import glob
import json
import os
import re
import unicodedata
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CATS = {"QA": "/qa/", "Network": "/network/", "AI": "/ai/"}
KST = dt.timezone(dt.timedelta(hours=9))


def split_front_matter(raw):
    m = re.match(r"^---\n(.*?)\n---\n(.*)$", raw, re.S)
    if not m:
        return {}, raw
    fm = {}
    for line in m.group(1).splitlines():
        if ":" in line and not line.startswith(" "):
            k, v = line.split(":", 1)
            fm[k.strip()] = v.strip()
    return fm, m.group(2)


def strip_code(body):
    return re.sub(r"```.*?```", "", body, flags=re.S)


def check(path):
    raw = open(path, encoding="utf-8").read()
    fm, body = split_front_matter(raw)
    prose = strip_code(body)
    # 도해는 문단·문장 검사에서 뺀다: <figure>와 인라인 <svg>(안의 <style> 블록이 문단으로 세어지던 오탐, 2026-12-03·04)
    prose_nohtml = re.sub(r"<figure.*?</figure>|<svg.*?</svg>", "", prose, flags=re.S)
    r = []

    def add(level, cid, msg):
        r.append({"level": level, "id": cid, "msg": msg})

    # ---- front matter ----
    for k in ["title", "excerpt", "categories", "tags", "permalink", "date"]:
        if k not in fm:
            add("FAIL", "fm-missing", f"front matter에 {k} 없음")
    cats = re.findall(r"[A-Za-z]+", fm.get("categories", ""))
    if cats and cats[0] not in CATS:
        add("WARN", "fm-category", f"카테고리 {cats} 가 QA/Network/AI가 아님")
    elif cats and not fm.get("permalink", "").startswith(CATS[cats[0]]):
        add("FAIL", "fm-permalink", f"permalink {fm.get('permalink')} 가 {CATS[cats[0]]} 로 시작하지 않음")
    try:
        d = dt.datetime.strptime(fm.get("date", ""), "%Y-%m-%d %H:%M:%S %z")
        if d > dt.datetime.now(KST):
            add("FAIL", "fm-future", f"date {d} 가 미래 → Jekyll이 글을 빼고 빌드함")
        if not os.path.basename(path).startswith(d.strftime("%Y-%m-%d")):
            add("FAIL", "fm-date-name", "파일명 날짜와 front matter date가 다름")
    except ValueError:
        add("FAIL", "fm-date", f"date 형식 오류: {fm.get('date')}")
    # 따옴표 없는 숫자·참거짓 태그는 YAML이 문자열로 읽지 않아 Jekyll 레이아웃이 죽는다(2026-12-24, 태그 502)
    for tag in fm.get("tags", "").strip("[]").split(","):
        if re.fullmatch(r"[-+]?[\d_]+(\.\d*)?|true|false|yes|no|on|off|null|~", tag.strip(), re.I):
            add("FAIL", "fm-tag-type", f"태그 {tag.strip()} 가 문자열이 아님 → 빌드 실패. 따옴표나 낱말을 붙일 것")
    ex = fm.get("excerpt", "").strip('"')
    if not 80 <= len(ex) <= 260:
        add("WARN", "fm-excerpt-len", f"excerpt {len(ex)}자 (권장 80~260)")
    if ex and not re.search(r"\d", ex):
        add("WARN", "fm-excerpt-number", "excerpt에 핵심 수치가 없음")
    title = fm.get("title", "").strip('"')
    if len(title) > 70:
        add("WARN", "fm-title-len", f"제목 {len(title)}자 (검색 결과에서 잘림, 권장 70자 이하)")

    # ---- 구조 ----
    heads = re.findall(r"^(#{2,3}) (.+)$", body, re.M)
    h2 = [h for lv, h in heads if lv == "##"]
    if not any(h.startswith("들어가며") for h in h2):
        add("WARN", "st-intro", "'들어가며' 절 없음")
    if not any("참고" in h for h in h2):
        add("FAIL", "st-refs", "'참고 자료' 절 없음")
    # st-checklist(체크리스트 필수)는 2026-12-11 U-4로 삭제: 체크리스트는 내용이 있을 때만 둔다
    if len(h2) < 6:
        add("WARN", "st-sections", f"## 절이 {len(h2)}개뿐")
    if "실측" not in prose:
        add("WARN", "st-measure", "'실측' 언급 없음 — 이 블로그의 핵심 특징")
    if re.search(r"^#{1} ", prose, re.M):
        add("WARN", "st-h1", "본문에 # (h1) 제목이 있음 — 레이아웃 제목과 중복")

    # ---- 주니어 눈높이 (플레이북 U-2) ----
    # QA·Network는 2026-12-09 글부터, AI는 2026-12-29 글부터(2026-12-28 요청으로 확대)
    jr_from = {"QA": "2026-12-09", "Network": "2026-12-09", "AI": "2026-12-29"}
    if cats and os.path.basename(path) >= jr_from.get(cats[0], "9999"):
            # jr-goal(읽고 나면 목록 요구)은 2026-12-11 U-4로 삭제: 학습 목표 목록이 글마다 같은 틀로 보였다
        if not any(("용어" in h) for h in h2):
            add("WARN", "jr-glossary", "'먼저 알아둘 용어' 절 없음")
        if not any(("더 깊이" in h) for h in h2):
            add("WARN", "jr-deeper", "심화 내용을 모은 '더 깊이' 절 없음")
    if cats and cats[0] in CATS and os.path.basename(path) >= "2026-12-29":
        main = re.split(r"^## (?:더 깊이|참고 자료)", body, flags=re.M)[0]
        n_long = [c.count("\n") for c in re.findall(r"^```(?!text)\w+\n(.*?)^```", main, re.S | re.M)
                  if c.count("\n") > 25]
        if n_long:
            add("WARN", "jr-code-long", f"25줄 넘는 코드 블록 {len(n_long)}개(최장 {max(n_long)}줄) — 나누거나 '더 깊이'로 (U-2)")
        # 풀어 쓰지 않은 영어 약어: 용어 절에 있거나, 괄호로 풀었거나, 1년 차가 아는 낱말이면 뺀다
        known = set("AI QA API URL HTTP HTTPS HTML CSS JSON ID CPU GPU PC OS IP DB SQL CI CSV PDF KB MB GB TB "
                    "FAIL PASS OK GET POST PUT DELETE README KST UTC TODO UI SVG MIT USB MUST SHOULD MDN AWS".split())
        glos = re.search(r"^## [^\n]*용어[^\n]*\n(.*?)(?=^## )", main, re.S | re.M)
        glos = glos.group(1) if glos else ""
        words = re.sub(r"```.*?```|<svg.*?</svg>|<[^>]+>|`[^`]*`|\]\([^)]*\)", " ", main, flags=re.S)
        acr = []
        for w in dict.fromkeys(re.findall(r"(?<![A-Za-z0-9-])[A-Z][A-Z0-9]{1,6}(?![A-Za-z0-9])", words)):
            if re.fullmatch(r"[A-Z]\d+", w) or w in known or w in glos or re.search(rf"\(\s*{w}\b|{w}\s*\(", words):
                continue
            acr.append(w)
        if acr:
            add("WARN", "jr-acronym", f"풀어 쓰지 않은 약어 의심 {len(acr)}개: {acr[:6]} — 용어 절이나 괄호로 (U-2)")

    # ---- 문체: AI 티 (플레이북 U-4, 2026-12-11) ----
    # 11-27~12-11 16편에서 사용자가 어색하다고 한 틀을 센다. 코드 블록·SVG는 뺀 본문 기준.
    if os.path.basename(path) >= "2026-11-27":
        if " — " in title or "—" in title:
            add("WARN", "ai-title-dash", "제목에 줄표(—) — 한 구절로, 부제는 excerpt에 (U-4)")
        prose_ai = prose_nohtml
        n_dash = prose_ai.count("—")
        if n_dash > 3:
            add("WARN", "ai-dash", f"본문 줄표(—) {n_dash}개 (3개 이하, U-4)")
        # 표 칸의 굵은 글씨는 세지 않는다: 첫 적용(2026-12-11)에서 11-28 글 22곳 중 19곳이 표 안이었고,
        # 표는 모바일 폭 규칙(L-013) 때문에 손대지 않았다.
        prose_notable = "\n".join(l for l in prose_ai.splitlines() if not l.lstrip().startswith("|"))
        n_bold = len(re.findall(r"\*\*[^*\n]+\*\*", prose_notable))
        if n_bold > 8:
            add("WARN", "ai-bold", f"굵은 글씨 {n_bold}곳 (8곳 이하, U-4)")
        n_hr = len(re.findall(r"(?m)^---\s*$", prose_ai))
        if n_hr > 2:
            add("WARN", "ai-hr", f"가로줄(---) {n_hr}개 (2개 이하, U-4)")
        ban = ["들어 본 적이 있을 것이다", "먼저 결과부터 보자", "정리하면 이렇다", "번째 개념이다",
               "이 글을 읽고 나면", "가장 눈여겨볼", "다음과 같다", "살펴보자", "알아보자",
               "결론부터 말하면", "한눈에"]
        hit = [b for b in ban if b in prose_ai]
        if hit:
            add("WARN", "ai-phrase", f"상투구 {len(hit)}종: {hit[:4]} (U-4)")
        labels = re.findall(r"(?m)^\*\*([^*\n]{1,12}):\*\*", prose_ai)
        rep = sorted({l for l in labels if labels.count(l) >= 3})
        if rep:
            add("WARN", "ai-label", f"같은 굵은 라벨 3회 이상: {rep} (U-4)")
        n_tag = prose_ai.count("(실측")
        if n_tag > 3:
            add("WARN", "ai-measure-tag", f"'(실측)' 꼬리표 {n_tag}회 (3회 이하, U-4)")
        n_self = len(re.findall(r"이 글(?:은|에서|이) ", prose_ai))
        if n_self > 2:
            add("WARN", "ai-self", f"'이 글은/이 글에서' {n_self}회 (2회 이하, U-4)")

    # ---- 출처 ----
    refs_part = body.split("## 참고", 1)[1] if "## 참고" in body else ""
    refs_part = refs_part.split("\n## ", 1)[0]
    url_re = r"https?://[^\s)>\]\"']+"   # [텍스트](url), <url>, 맨 URL 모두
    ext = sorted(set(u.rstrip(".,") for u in re.findall(url_re, refs_part)))
    if len(ext) < 2:
        add("FAIL", "src-count", f"참고 자료 외부 링크 {len(ext)}개 (최소 2, 권장 3 이상)")
    elif len(ext) < 3:
        add("WARN", "src-count", f"참고 자료 외부 링크 {len(ext)}개 (권장 3 이상)")
    if any(u.startswith("http://") for u in ext):
        add("WARN", "src-http", "http:// 출처가 있음 — https 확인")
    all_ext = sorted(set(u.rstrip(".,") for u in re.findall(url_re, strip_code(body))
                         if "w3.org/2000/svg" not in u))

    # ---- 내부 링크 ----
    for name in re.findall(r"\{%\s*post_url\s+(\S+)\s*%\}", body):
        if not glob.glob(os.path.join(ROOT, "_posts", name + ".md")):
            add("FAIL", "link-post-url", f"post_url 대상 없음: {name}")
    # 코드 블록·인라인 코드에 예로 적은 src= 는 사이트의 파일이 아니다(2026-12-30 오탐)
    for src in re.findall(r"""(?:src|href)=["'](/(?:images|assets)/[^"'\n]+)["']|\]\((/(?:images|assets)/[^)\s]+)\)""", re.sub(r"`[^`\n]*`", "", strip_code(body))):
        p = next(s for s in src if s)
        if not os.path.exists(os.path.join(ROOT, p.lstrip("/"))):
            add("FAIL", "link-asset", f"이미지/파일 없음: {p}")

    # ---- 도해 ----
    svgs = re.findall(r"<svg\b[^>]*>", body)
    for s in svgs:
        if 'role="img"' not in s or "aria-label" not in s:
            add("FAIL", "fig-a11y", "SVG에 role=img 또는 aria-label 없음")
        if "viewBox" not in s:
            add("WARN", "fig-viewbox", "SVG에 viewBox 없음 — 모바일에서 안 줄어듦")
    if not svgs and not re.search(r"!\[|<img", body):
        add("WARN", "fig-none", "도해·이미지가 하나도 없음")
    ids = re.findall(r'<marker id="([^"]+)"', body)
    if len(ids) != len(set(ids)):
        add("FAIL", "fig-id-dup", "SVG marker id 중복 — 다른 도해의 화살표가 바뀜")
    # 인라인 코드 `<img>`는 설명이지 이미지가 아니다 (2026-12-27 오탐)
    for img in re.findall(r"<img\b[^>]*>", re.sub(r"`[^`\n]*`", "", body)):
        if "alt=" not in img:
            add("FAIL", "fig-alt", "img에 alt 없음")
    for m in re.findall(r"!\[([^\]]*)\]\(", body):
        if not m.strip():
            add("FAIL", "fig-alt", "마크다운 이미지에 대체 텍스트 없음")

    # ---- 코드 블록 ----
    fences = re.findall(r"^```(\S*)", body, re.M)
    if len(fences) % 2:
        add("FAIL", "code-unclosed", "닫히지 않은 코드 블록")
    opens = fences[0::2]
    if any(not f for f in opens):
        add("WARN", "code-lang", f"언어 표시 없는 코드 블록 {sum(1 for f in opens if not f)}개")
    long_lines = [l for blk in re.findall(r"```.*?```", body, re.S) for l in blk.splitlines() if len(l) > 100]
    if long_lines:
        add("WARN", "code-wide", f"100자 넘는 코드 줄 {len(long_lines)}개 — 모바일 가로 스크롤")
    # L-011: text 블록이 아닌 코드는 표시 폭 35칸(한글 2칸) 안에서 써야 모바일에서 스크롤이 없다.
    # 2026-12-07 추가: 첫 초안의 38~40칸 줄 3개를 화면 검사(code-scroll, 4개 이상)가 못 잡았다.
    # 기준은 37칸 초과: 12-04 글의 36·37칸 줄 2개는 모바일 화면 검사에서 스크롤이 없었다(오탐 방지).
    mob = []
    for lang, blk in re.findall(r"^```(\S*)\n(.*?)^```", body, re.S | re.M):
        if lang in ("text", ""):
            continue
        for l in blk.splitlines():
            w = sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in l)
            if w > 37:
                mob.append((w, l.strip()))
    if mob:
        add("WARN", "code-mobile", f"표시 폭 37칸 넘는 코드 줄 {len(mob)}개(최장 {max(mob)[0]}칸) — L-011")

    # ---- 문장·문체 ----
    text = re.sub(r"<[^>]+>|`[^`]*`|\[([^\]]*)\]\([^)]*\)", r"\1", prose_nohtml)
    lines = [l for l in text.splitlines() if l.strip() and not l.lstrip().startswith(("|", "#", "-", ">", "1", "2", "3", "4", "5", "6", "7", "8", "9"))]
    sents = [s.strip() for l in lines for s in re.split(r"(?<=[다요까])\.\s+|(?<=[.?!])\s+", l) if len(s.strip()) > 5]
    if sents:
        avg = sum(map(len, sents)) / len(sents)
        longs = [s for s in sents if len(s) > 120]
        if avg > 60:
            add("WARN", "rd-avg-sentence", f"평균 문장 길이 {avg:.0f}자 (권장 60자 이하)")
        # U-2·U-4 문장 길이: 평균 35~55자. 2026-12-09 처음엔 45자 상한만 뒀는데, 너무 짧게 끊은
        # "~다. ~다." 나열이 AI 같다는 지적(2026-12-11)으로 하한을 더했다.
        if os.path.basename(path) >= "2026-11-27" and not 35 <= avg <= 55:
            add("WARN", "jr-sentence", f"평균 문장 길이 {avg:.0f}자 (권장 35~55자, U-2·U-4)")
        if len(longs) > 3:
            add("WARN", "rd-long-sentence", f"120자 넘는 문장 {len(longs)}개, 예: {longs[0][:50]}…")
    # 근거 없는 일반화 의심 (2026-12-10 추가, 고정 원칙 1). 12-09 "원인이 시간인 경우가 많다",
    # 12-10 "경우가 많다"·"보통"·"많이 쓰는" 4곳을 리뷰로 잡았다. 실측·출처가 같은 문장에 있으면 뺀다.
    if os.path.basename(path) >= "2026-11-27":  # 12-27에 지난 글 13곳을 고쳐 날짜 조건을 앞당김
        gen_pat = re.compile(r"경우가 많|대부분|흔히|일반적으로|보통 |많이 쓰|널리 쓰")
        gen = []
        for l in text.splitlines():
            if l.lstrip().startswith(("|", "#", "- [")):
                continue
            for s_ in re.split(r"(?<=[다요까])\.\s+", l):
                if gen_pat.search(s_) and not re.search(r"실측|원문|문서에|에 따르면|RFC|https?://|\d+\s*(?:회|개|%|건|편|ms|초)", s_):
                    gen.append(s_.strip()[:40])
        if gen:
            add("WARN", "fact-generalize", f"근거 없는 일반화 의심 {len(gen)}곳 — 출처·실측을 붙이거나 관찰한 사실로: {gen[:3]}")
    paras = [p for p in re.split(r"\n\s*\n", text) if p.strip() and not p.lstrip().startswith(("|", "```"))]
    # 목록(- , 1. )은 항목 하나를 한 문단으로 센다(참고 자료 목록 오탐, 2026-12-03·04)
    units = []
    for p in paras:
        if re.match(r"\s*(?:[-*]|\d+\.)\s", p):
            units += re.split(r"\n(?=\s*(?:[-*]|\d+\.)\s)", p)
        else:
            units.append(p)
    bigp = [p for p in units if len(p) > 500]
    if bigp:
        add("WARN", "rd-long-paragraph", f"500자 넘는 문단 {len(bigp)}개")
    polite = len(re.findall(r"습니다[.\s]", text))
    if polite > 3:
        add("WARN", "style-mixed", f"본문에 '~습니다' {polite}회 — 본문은 '~다' 체")
    if re.search(r"(\b\S+\b) \1\b", text):
        dup = re.search(r"(\b\S+\b) \1\b", text).group(0)
        if not re.match(r"[\d.,]+ [\d.,]+", dup):
            add("WARN", "style-dup-word", f"같은 단어 반복: '{dup}'")
    if text.count("**") % 2:
        add("WARN", "md-bold", "** 짝이 맞지 않음")
    for bad in ["TODO", "TBD", "FIXME", "lorem", "CHART_BODY", "XXX"]:
        if bad in body:
            add("FAIL", "md-placeholder", f"남은 자리표시자: {bad}")
    # @@이름@@ 꼴 자리표시자 (2026-12-28, 초안에 @@STARS@@가 남았는데 100점이 나옴)
    for bad in sorted(set(re.findall(r"@@\w+@@", raw))):
        add("FAIL", "md-placeholder", f"남은 자리표시자: {bad}")

    # ---- 기존 글과 겹침 ----
    tags = set(re.findall(r"[^\[\],\s]+", fm.get("tags", "")))
    worst = (0, "")
    for other in glob.glob(os.path.join(ROOT, "_posts", "*.md")):
        if os.path.samefile(other, path):
            continue
        ofm, _ = split_front_matter(open(other, encoding="utf-8").read())
        ot = set(re.findall(r"[^\[\],\s]+", ofm.get("tags", "")))
        if tags and ot:
            j = len(tags & ot) / len(tags | ot)
            if j > worst[0]:
                worst = (j, os.path.basename(other))
    if worst[0] >= 0.4:
        add("WARN", "dup-topic", f"태그 유사도 {worst[0]:.2f}: {worst[1]} 와 주제가 겹칠 수 있음")

    fails = sum(1 for x in r if x["level"] == "FAIL")
    warns = sum(1 for x in r if x["level"] == "WARN")
    stats = {
        "chars": len(text), "h2": len(h2), "figures": len(svgs), "refs": len(ext),
        "external_links": len(all_ext), "code_blocks": len(opens),
        "tables": len(re.findall(r"^\|[-: |]+\|$", body, re.M)),
        "measure_mentions": prose.count("실측"),
    }
    return {"file": os.path.relpath(path, ROOT), "score": max(0, 100 - 10 * fails - 3 * warns),
            "fails": fails, "warns": warns, "stats": stats, "results": r, "external_urls": all_ext}


def main():
    args = sys.argv[1:]
    if "--all" in args:
        paths = sorted(p for p in glob.glob(os.path.join(ROOT, "_posts", "*.md")) if os.path.basename(p) >= "2026-11")
        print("| 글 | 점수 | FAIL | WARN | 글자 | 도해 | 출처 |")
        print("|---|---:|---:|---:|---:|---:|---:|")
        for p in paths:
            x = check(p)
            s = x["stats"]
            print(f"| {os.path.basename(p)[:40]} | {x['score']} | {x['fails']} | {x['warns']} | {s['chars']:,} | {s['figures']} | {s['refs']} |")
        return 0
    path = args[0]
    x = check(path)
    if "--json" in args:
        print(json.dumps(x, ensure_ascii=False, indent=1))
    else:
        print(f"{x['file']}  점수 {x['score']}  (FAIL {x['fails']}, WARN {x['warns']})")
        print("통계:", ", ".join(f"{k}={v}" for k, v in x["stats"].items()))
        for it in x["results"]:
            print(f"  [{it['level']}] {it['id']}: {it['msg']}")
        print(f"외부 링크 {len(x['external_urls'])}개 — 컨테이너에서는 대부분 막혀 있으니 WebFetch로 직접 확인할 것")
    return 1 if x["fails"] else 0


if __name__ == "__main__":
    sys.exit(main())
