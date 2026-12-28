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

## 주별 요약도 비공개로 (2026-12-28)

평형별 주간 요약(최저·최고·건수 등, 예전의 `SNAP`)은 공개 파일(index.html)에 두지 않는다.

- `push_weeks.py` 가 index.html 의 `SNAP` 을 Supabase `ten_weeks` 표(관리자만 읽음)로 올리고, 성공하면 파일에서 비운다.
- 관리 앱은 로그인한 뒤 `ten_weeks_get()` 으로 읽어 와 매칭 탭 계산에 쓴다. 방문자 화면은 이 숫자를 쓰지 않는다.
- 매물 상세(`ten_items`)는 이번 주와 지난주, 2주만 보관한다. 요약은 8주.
- 표·함수: `scripts/supabase/26_ten_weeks.sql`. 수집 없이 옮기기만 할 때: Actions 의 "매물 요약을 비공개 표로 옮기기".
- Actions 실행 기록은 공개이므로 수집 내용(가격·동·층)을 기록에 찍지 않는다.

## 수집 범위 넓히기 1단계 · KB시세 중단 (2026-12-28)

- KB시세는 더 받지 않는다(`KB0` 는 빈 값). 이용자가 KB부동산에서 확인한 값을 직접 넣는다. 시세조회 서버에도 접속하지 않는다.
- (2027-01-04 수집부터 성남 수정구·중원구, 용인 처인구 추가. 읍·면은 읍·면 단위 코드로 받는다)
- 수집 범위: 처음 넣은 100곳(spec.tsv, 이름을 손으로 맞춤) + 성남 분당구·용인 기흥구·수지구의 모든 단지(`make_map.py` 의 STAGE).
  넓힌 지역은 같은 동 안에서 이름이 같거나 한쪽이 다른 쪽을 포함하고 후보가 하나뿐일 때, 그리고 전용면적이 1.5㎡ 안일 때만 맞춘다(`fetch_ten.py` 의 auto_names).
- 주별 요약은 index.html 에 적지 않고(`apply_week.py --rows-out`) 바로 비공개 표로 올린다(`push_weeks.py --rows`). 올리지 못하면 실행이 실패로 끝난다.
- 관리 앱은 요약에 있는 단지의 지역 실거래 파일을 읽어 매칭 탭에 함께 보여 준다.
- 접속 거절(401·403·429)이나 차단·경고 화면을 받으면 다시 시도하지 않고 멈춘다. 지역을 더 넓힐 때는 STAGE 에 지역 코드를 더한다.

## 지역 한 번 수집 (2026-12-28)

매주 자동 수집은 성남·용인까지만 한다. 다른 지역은 상담이 필요할 때만 받는다.

- Actions > "지역 한 번 수집 (텐, 관리자 매칭 탭용)" > Run workflow > 시·구 이름을 적는다(예: `송파구`, `수원시 영통구`, 여러 곳은 쉼표).
- 그 지역의 동만 받아(`TEN_ONLY_MAP=1`) 비공개 표에 올린다. 사이트 파일은 바꾸지 않고 커밋도 없다.
- 관리 앱을 닫았다 열면 매칭 탭에 그 지역 단지가 함께 나온다. 요약은 8주, 상세는 2주 뒤 지워진다.
- 인천 일부 구(2026년 개편된 구)는 법정동 코드표(dong_all.tsv)에 없는 동이 있어 빠질 수 있다.
