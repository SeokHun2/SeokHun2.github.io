#!/usr/bin/env python3
"""문체 수정 전후 대조: 말투만 바꾸고 사실은 그대로인지 확인한다 (U-4, 2026-12-11).

사용법: python3 _automation/style_diff.py <수정 전 글> <수정 후 글>
코드 블록, SVG, 표, 링크·post_url, front matter(title·excerpt 제외)가 같아야 PASS.
본문 숫자는 수정 전후 개수를 비교해 빠지거나 새로 생긴 숫자를 보여 준다(사람이 확인).
"""
import collections, re, sys

def parts(raw):
    m = re.match(r"^---\n(.*?)\n---\n(.*)$", raw, re.S)
    fm, body = m.group(1), m.group(2)
    fmd = {l.split(":", 1)[0]: l.split(":", 1)[1].strip() for l in fm.splitlines() if ":" in l and not l.startswith(" ")}
    code = re.findall(r"```.*?```", body, re.S)
    svg = re.findall(r"<svg.*?</svg>", body, re.S)
    rest = re.sub(r"```.*?```|<svg.*?</svg>", "", body, flags=re.S)
    tables = [l for l in rest.splitlines() if l.lstrip().startswith("|")]
    links = sorted(re.findall(r"\]\(([^)\s]+)\)|(https?://[^\s)>\]\"']+)", rest))
    links = sorted(a or b for a, b in links)
    posturl = sorted(re.findall(r"post_url\s+(\S+)", rest))
    prose = "\n".join(l for l in rest.splitlines() if not l.lstrip().startswith("|"))
    prose = re.sub(r"\]\([^)]*\)|`[^`]*`|https?://\S+", "", prose)
    nums = collections.Counter(re.findall(r"\d[\d,.]*", prose))
    return fmd, code, svg, tables, links, posturl, nums

a, b = (parts(open(p, encoding="utf-8").read()) for p in sys.argv[1:3])
bad = []
for k in set(a[0]) | set(b[0]):
    if k not in ("title", "excerpt", "last_modified_at") and a[0].get(k) != b[0].get(k):
        bad.append(f"front matter {k}: {a[0].get(k)} → {b[0].get(k)}")
for i, name in [(1, "코드 블록"), (2, "SVG"), (3, "표 줄"), (4, "링크"), (5, "post_url")]:
    if a[i] != b[i]:
        sa, sb = collections.Counter(a[i]), collections.Counter(b[i])
        bad.append(f"{name} 다름: 빠짐 {sum((sa-sb).values())}개, 생김 {sum((sb-sa).values())}개 "
                   f"예: {[x[:60] for x in (sa-sb)][:2]} / {[x[:60] for x in (sb-sa)][:2]}")
gone, new = a[6] - b[6], b[6] - a[6]
print(sys.argv[2], "FAIL" if bad else "PASS")
for x in bad:
    print("  [FAIL]", x)
if gone or new:
    print("  [확인] 본문 숫자 빠짐:", dict(gone), " 생김:", dict(new))
sys.exit(1 if bad else 0)
