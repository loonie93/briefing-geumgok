# 텐(ten.co.kr) 주간 갱신

매주 월요일, 텐 매물광장의 매매 확인매물과 시세조회(KB시세 참조)를 받아 `index.html` 에 반영한다.

- **매물**: GitHub Actions(`매물·KB시세 주간 갱신 (텐)`, `.github/workflows/update-ten.yml`)가 매주 월요일 00:00(KST)에 `fetch_ten.py` 로 받아 자동 반영한다. 컴퓨터가 필요 없다.
- **KB시세**: 시세조회 서버(sub2.tencom.co.kr)가 해외 접속에 응답하지 않아 GitHub 서버에서는 받지 못한다. 국내 컴퓨터의 브라우저에서 아래 순서로 받아 반영한다. 그 주에 못 받으면 지난 KB시세가 유지된다.

아래는 브라우저로 직접 받을 때의 순서다(KB시세, 또는 GitHub 실행이 실패한 주의 매물).

## 파일

- `spec.tsv`: 단지ID, 동, KB시세 단지명, 매물광장 단지명, 평형키@전용면적. 단지명이 바뀌면 여기를 고친다.
- `kb.js`: KB시세 수집. 시세조회 화면에서 실행하면 `window.KBOUT` 에 결과가 담긴다.
- `listings.js`: 매매 매물 수집. 매물광장 목록 화면에서 실행하면 `window.LOUT` 에 결과가 담긴다.
- `fetch_ten.py`: 브라우저 없이 받는 서버용 수집기(`kb.js`, `listings.js` 와 같은 규칙). GitHub Actions 가 쓴다.
- `push_items.py`: 받은 매물 상세를 관리자용 비공개 표에 올린다(공개 파일에는 넣지 않는다).
- `apply_week.py`: 받은 결과를 `index.html` 의 `SNAP`(주별 매물 구간)과 `KB0`(KB시세 기본값)에 반영한다.
- `make_js.py`: `spec.tsv` 를 끼워 넣은 실행용 코드를 출력한다(직접 붙여 넣어 실행할 때).

## 순서

1. 브라우저에서 `https://sub2.tencom.co.kr/etc/index.aspx?mgbn=0302` 를 열고 그 페이지에서 아래를 실행한다.

   ```js
   const B='https://buriping.com/scripts/ten/';const [s,j]=await Promise.all(['spec.tsv','kb.js'].map(f=>fetch(B+f+'?t='+Date.now()).then(r=>r.text())));(0,eval)(j.replace('__SPEC__',()=>s.replace(/[\\`]/g,'\\$&')))
   ```

   `KBOUT.end` 가 1이 되면 `KBOUT.date`(시세기준일), `KBOUT.lines`, `KBOUT.miss`, `KBOUT.err` 를 읽는다.
2. `https://nhp.ten.co.kr/Pages/maemul/maemul_List.aspx?rletTypeNm=아파트&cortarNo=4113500000` 을 열고 같은 방식으로 `listings.js` 를 실행한다. `LOUT.end` 가 1이 되면 `LOUT.meta`, `LOUT.lines`, `LOUT.err` 를 읽는다. 2~3분 걸린다.
3. `KBOUT.lines` 를 `kb.txt`, `LOUT.lines` 를 `w.txt` 에 한 줄에 하나씩 옮겨 적고 아래를 실행한다.

   ```sh
   python3 scripts/ten/apply_week.py --week <그 주 월요일> --listings w.txt --check <keys,cs,ni,nt> --kb kb.txt --kbdate <시세기준일>
   python3 scripts/build_seo.py
   ```

   `--check` 는 `LOUT.meta` 의 네 값이다. 옮겨 적다 틀리면 검산에서 멈춘다.
4. 화면이 오류 없이 뜨는지 확인하고 커밋·푸시한다.

## 알아둘 점

- 매물은 같은 동·같은 층·같은 가격을 한 건으로 센다. 목록은 낮은 호가부터 8건만 담고 중앙값(`m`)은 전체로 계산한다.
- 매물 상세(평형마다 낮은 호가 8건의 호가·동·층)는 2026-12-28부터 관리자만 읽을 수 있는 Supabase 표 `ten_items` 에 올린다(`push_items.py`, 확인 코드는 GitHub 시크릿 `TEN_INGEST_TOKEN`, 표와 함수는 `scripts/supabase/25_ten_items.sql`). 8주가 지나면 지운다. 관리 앱 매칭 탭에서 줄을 펼칠 때만 보인다.
- 매물 상세(동·층·호가 목록)는 `index.html` 에 남기지 않는다(2026-12-20부터). 수집한 8건은 `r1`(가장 낮은 호가)·`r2`(두 번째로 낮은 호가, 저층은 ÷0.96 환산) 두 숫자를 계산하는 데만 쓰고 버린다. 실제 매물은 관리자 화면의 '텐에서 이 지역 매물 보기'로 열어 확인한다.
- 수집 범위(추천 단지·14개 동)는 넓히지 않는다. 넓히려면 텐의 허락(제휴·자료 제공)을 먼저 받는다.
- 텐에 매물이 없는 평형은 그 주 기록을 넣지 않는다. 용인(동천·죽전·마북·보정)은 텐 매물이 적다.
- 시세조회의 시세기준일은 KB 원본보다 늦게 바뀔 수 있다. 기준일이 지난주와 같으면 KB시세는 그대로 둔다.
- `KBOUT.miss` 에 단지가 나오면 KB 단지명이 바뀐 것이다. `spec.tsv` 의 셋째 칸을 고친다.
- `LOUT.names` 는 동별 매물광장 단지명과 건수다. 매칭이 안 되는 단지가 생기면 여기서 이름을 찾아 `spec.tsv` 의 넷째 칸을 고친다.
