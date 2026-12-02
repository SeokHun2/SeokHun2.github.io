#!/usr/bin/env bash
# 컨테이너에서 GitHub Pages와 같은 버전으로 사이트를 빌드한다. 저장소 Gemfile은 건드리지 않는다.
# 사용법: bash _automation/build.sh <작업 폴더>   → <작업 폴더>/site 에 결과
set -euo pipefail
WORK="${1:?작업 폴더를 지정하세요}"
REPO="$(cd "$(dirname "$0")/.." && pwd)"
mkdir -p "$WORK/gem"
cp "$REPO/Gemfile" "$WORK/gem/Gemfile"
# 컨테이너의 Ruby 3.3에서 github-pages가 오래된 버전(170)으로 풀리는 것을 막고, 빠진 표준 gem을 더한다
sed -i 's/gem "github-pages", group: :jekyll_plugins/gem "github-pages", ">= 228", group: :jekyll_plugins/' "$WORK/gem/Gemfile"
printf 'gem "rexml"\ngem "base64"\ngem "bigdecimal"\ngem "csv"\ngem "logger"\n' >> "$WORK/gem/Gemfile"
export LANG=C.UTF-8 LC_ALL=C.UTF-8 BUNDLE_GEMFILE="$WORK/gem/Gemfile" BUNDLE_PATH="$WORK/bundle" JEKYLL_ENV=production
bundle install --jobs 8 --quiet
cd "$REPO"
set +e
bundle exec jekyll build -d "$WORK/site" > "$WORK/build.log" 2>&1
status=$?
set -e
grep -vE "warning:|You can add|^\s+from " "$WORK/build.log" | tail -5
if [ $status -ne 0 ] || grep -qiE "^\s*(Error|Liquid Exception)|Error reading file" "$WORK/build.log"; then
  echo "BUILD FAILED (로그: $WORK/build.log)"; exit 1
fi
echo "BUILD OK → $WORK/site"
