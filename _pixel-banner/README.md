# 홈 픽셀아트 배너 소스

홈 상단 배너(`_includes/pixel-banner.html`)의 원본입니다. 밑줄로 시작하는 폴더라 Jekyll이 사이트에 올리지 않습니다.

- 만든 도구: [pixelcore](https://github.com/xikhar/pixelcore) 스킬 v0.2.0 (커밋 `d6ed15e`, MIT). WebGL2 엔진이 빛과 그림자를 계산하고
  팔레트로 픽셀을 맞춥니다. 스프라이트 이미지는 쓰지 않습니다.
- 장면: 해 질 녘 데이터센터. 전신주 사이 전선을 따라 패킷(청록·연두는 들어가는 요청, 노랑은 돌아오는 응답)이 달리고,
  창 안 서버 랙의 LED가 깜빡이며, 옥상 안테나 경고등이 2초마다 켜집니다. 8초마다 정확히 같은 장면으로 돌아오는 반복 영상입니다.
- 크기: 640×112 픽셀. 화면에서는 기기 픽셀 기준 정수 배율로만 키워 픽셀이 뭉개지지 않습니다.

| 파일 | 내용 |
|---|---|
| `brief.json` | 장면 설명(하늘·스카이라인·언덕·땅·건물·전신주·조명 위치와 색) |
| `plan.json` | `brief.json`을 pixelcore가 풀어 쓴 정확한 계획(자동 생성) |
| `main.js` | 장면을 굽고 그리는 페이지. 블로그에서는 `window.__pxBanner`로 캔버스와 30fps 제한을 받습니다 |
| `net.js` | 움직이는 부분: 전선, 패킷, 랙 LED, 경고등, 먼 건물 창문 |
| `index.html` | 단독으로 띄워 볼 때 쓰는 페이지 |

## 다시 빌드하기

```sh
git clone --depth 1 https://github.com/xikhar/pixelcore /tmp/pixelcore
S=/tmp/pixelcore/skills/pixelcore
mkdir -p /tmp/pb && cp _pixel-banner/* /tmp/pb/ && cp -r $S/assets/engine /tmp/pb/engine
node $S/scripts/refkit.mjs plan --brief /tmp/pb/brief.json --out /tmp/pb/plan.json      # brief를 고쳤을 때만
npx esbuild@0.24.2 /tmp/pb/main.js --bundle --minify --format=esm --target=es2022 \
  --banner:js="/*! Huniverse pixel banner. Engine: pixelcore (https://github.com/xikhar/pixelcore) (c) 2026 Shikhar, MIT License */" \
  --outfile=assets/pixel-banner/banner.min.js
cd /tmp/pb && node $S/scripts/serve.mjs --port 8491 --detach && \
  PX_PORT=8491 node $S/scripts/shot.mjs index.html --out "$OLDPWD/assets/pixel-banner/still.png" --view final --scale 1 --t 1.3
```

`still.png`는 스크립트가 뜨기 전과 움직임을 끈 환경에서 보이는 정지 화면이라, 장면을 바꾸면 함께 다시 찍어야 합니다.

## 무게와 동작 조건

- 정지 이미지 약 9 KB, 스크립트 585 KB(전송 시 gzip 약 215 KB). 스크립트는 배너가 화면에 보이고 브라우저가 한가할 때만 불러옵니다.
- 움직이지 않는 경우: 운영체제의 '동작 줄이기', 데이터 절약 모드, WebGL2 미지원 → 정지 이미지만 보입니다.
- 화면 밖으로 스크롤하거나 탭을 가리면 그리기를 멈춥니다. 그릴 때도 30fps로 제한합니다.
- 끄기: `_config.yml`의 `pixel_banner: false`.
