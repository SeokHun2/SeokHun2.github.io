#!/usr/bin/env python3
"""글의 코드·출력 블록 줄이 실측 원본에 그대로 있는지 확인한다 (플레이북 L-007).

사용법:
    python3 _automation/quote_check.py <글.md> <원본 파일 또는 폴더> [...]
        [--skip bash,sh] [--min 4]

- 글의 ``` 블록에서 빈 줄이 아닌 줄을 하나씩 꺼내, 주어진 원본 파일들 중 하나에
  부분 문자열로 들어 있는지 본다(앞뒤 공백 포함, grep -F와 같다).
- 폴더를 주면 그 아래 텍스트 파일(.txt .py .sh .js .mjs .md .html .log .json .toml .yml .yaml .csv)을 모두 읽는다.
- --skip: 검사하지 않을 블록 언어(기본 bash,sh,console). 실행 방법을 줄여 적은 명령 블록은
  원본이 없으니 빼고, 글 본문에서 "실행한 명령에서 무엇을 뺐다"를 따로 적는다.
- --min: 이보다 짧은 줄(기본 4자, 공백 제외)은 건너뛴다. "}" 같은 줄이 아무 데나 맞는 것을 막는다.
- 원본에 없는 줄이 하나라도 있으면 종료 코드 1.

검사기(check_post.py)와 달리 실측 원본이 있어야 하므로 게시 전 수동 단계에서 돌린다.
"""
import argparse
import os
import re
import sys

TEXT_EXT = (".txt", ".py", ".sh", ".js", ".mjs", ".md", ".html", ".log", ".json",
            ".toml", ".yml", ".yaml", ".csv")


def load_sources(paths):
    out = {}
    for p in paths:
        if os.path.isdir(p):
            for d, _, files in os.walk(p):
                for f in files:
                    if f.endswith(TEXT_EXT):
                        fp = os.path.join(d, f)
                        out[fp] = open(fp, encoding="utf-8", errors="replace").read()
        else:
            out[p] = open(p, encoding="utf-8", errors="replace").read()
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("post")
    ap.add_argument("sources", nargs="+")
    ap.add_argument("--skip", default="bash,sh,console")
    ap.add_argument("--min", type=int, default=4)
    a = ap.parse_args()
    skip = {x for x in a.skip.split(",") if x}
    body = open(a.post, encoding="utf-8").read()
    src = load_sources(a.sources)
    found = missing = skipped = 0
    for lang, block in re.findall(r"^```(\w*)\n(.*?)^```", body, re.S | re.M):
        if lang in skip:
            skipped += 1
            continue
        for line in block.splitlines():
            if len(line.strip()) < a.min:
                continue
            if any(line in t for t in src.values()):
                found += 1
            else:
                missing += 1
                print(f"MISS [{lang or '-'}] {line}")
    print(f"found {found}, missing {missing}, skipped blocks {skipped}, sources {len(src)}")
    sys.exit(1 if missing else 0)


if __name__ == "__main__":
    main()
