#!/usr/bin/env python3
"""실측을 돌리기 전에, 본문에 실을 코드 파일을 검사한다 (플레이북 L-011).

사용법:
    python3 _automation/precheck.py <본문에 실을 코드 파일>...

- 표시 폭 35칸(한글 2칸)을 넘는 줄: 모바일에서 옆으로 스크롤된다. 실측을 마친 뒤
  줄이면 전부 다시 돌려야 하므로 먼저 줄인다.
- 표준 라이브러리와 같은 파일 이름(enum.py 등): 같은 폴더의 스크립트가 표준 모듈
  대신 그 파일을 불러와 엉뚱한 오류로 죽는다.
- 파일의 일부만 본문에 실으면 그 앞뒤에 "본문 시작", "본문 끝"이라고 적은 주석 줄을 둔다.
  표시가 있는 파일은 그 사이의 줄만 폭을 잰다(측정용 긴 줄에 가려 놓치지 않게).
- 하나라도 걸리면 종료 코드 1.
"""
import sys
import unicodedata
from pathlib import Path

LIMIT = 35


def width(line):
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in line)


def main(paths):
    bad = 0
    for p in map(Path, paths):
        if p.suffix == ".py" and p.stem in sys.stdlib_module_names:
            print(f"{p}: 표준 모듈 '{p.stem}'과 이름이 겹침")
            bad += 1
        text = p.read_text(encoding="utf-8")
        inside = "본문 시작" not in text
        for no, line in enumerate(text.splitlines(), 1):
            if "본문 시작" in line or "본문 끝" in line:
                inside = "본문 시작" in line
                continue
            if inside and width(line) > LIMIT:
                print(f"{p}:{no}: {width(line)}칸  {line.strip()}")
                bad += 1
    print(f"문제 {bad}개")
    return 1 if bad else 0


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    sys.exit(main(sys.argv[1:]))
