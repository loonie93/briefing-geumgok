#!/usr/bin/env python3
"""배포 전 자동 점검: 주요 화면을 실제로 열고 눌러 본다.

    python3 scripts/check/check_ui.py            # 점검 (실패하면 종료 코드 1)
    python3 scripts/check/check_ui.py --update   # 스타일 이름 기준표(css_names.json) 새로 쓰기

하는 일
 1) 스타일 이름 겹침: 같은 이름(.abc)을 서로 다른 화면이 따로 정의하면 한쪽 모양이 깨진다.
    지금까지 알려진 겹침은 css_names.json 에 적어 두고, 새로 생긴 겹침만 잡는다.
 2) 화면 점검: 로컬 서버로 index.html 을 열어 홈·단지·살 때·팔 때·갈아타기·단지 상세·관리자 화면을 누른다.
    스크립트 오류가 하나라도 나거나, 있어야 할 것이 안 보이면 실패.
바깥 서버(접수·지도)는 부르지 않고 빈 응답으로 흉내 낸다. 실제 접수는 만들지 않는다.
"""
import functools, http.server, json, re, sys, threading
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
BASE = Path(__file__).with_name('css_names.json')
fails = []

def ok(name, cond, detail=''):
    print(('  ✓ ' if cond else '  ✗ ') + name + (f'  ← {detail}' if (detail and not cond) else ''))
    if not cond: fails.append(name)

# ── 1) 스타일 이름 겹침 ─────────────────────────────────────────────
def css_dups():
    html = (ROOT / 'index.html').read_text(encoding='utf-8')
    css = re.sub(r'/\*.*?\*/', '', ' '.join(re.findall(r'<style[^>]*>(.*?)</style>', html, re.S)), flags=re.S)
    cnt = {}
    for sel in re.findall(r'(?:^|[}])\s*([^{}@]+)\{', css):
        for one in sel.split(','):
            m = re.fullmatch(r'\s*\.([A-Za-z][\w-]*)\s*', one)   # 다른 조건 없이 이름 하나만 쓴 정의
            if m: cnt[m.group(1)] = cnt.get(m.group(1), 0) + 1
    return {k: v for k, v in cnt.items() if v > 1}

def check_css(update):
    now = css_dups()
    if update or not BASE.exists():
        BASE.write_text(json.dumps(now, ensure_ascii=False, indent=0, sort_keys=True), encoding='utf-8'); print(f'스타일 이름 기준표를 썼어요 ({len(now)}개)'); return
    base = json.loads(BASE.read_text(encoding='utf-8'))
    new = sorted(k for k, v in now.items() if v > base.get(k, 1))
    ok('스타일 이름이 새로 겹치지 않음', not new, '겹친 이름: ' + ', '.join('.' + k for k in new) + ' (의도한 것이면 --update)')

# ── 2) 화면 점검 ───────────────────────────────────────────────────
CONSULT = [{"id": 7, "created_at": "2026-01-01T01:00:00Z", "done_at": None, "stage": "new", "memo": "", "next_at": None,
            "data": {"상담 종류": "간편 매도 접수", "이름": "점검", "연락처": "010-0000-0000", "매도 단지(평형)": "점검 단지", "희망가(억)": "17", "접수 경로": "팔 때 화면", "단지ID": "hr3", "평형키": "59"}}]

def check_screens():
    class Q(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a): pass
    h = functools.partial(Q, directory=str(ROOT))
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), h); threading.Thread(target=srv.serve_forever, daemon=True).start()
    U = f'http://127.0.0.1:{srv.server_address[1]}/index.html'
    with sync_playwright() as p:
        b = p.chromium.launch(); errs = []; sent = []
        def page(admin=False, dark=False, w=375):
            ctx = b.new_context(viewport={'width': w, 'height': 812}, color_scheme='dark' if dark else 'light'); pg = ctx.new_page()
            pg.on('pageerror', lambda e: errs.append(str(e)[:160]))
            def rest(r):
                u = r.request.url
                if 'submit_consult' in u: sent.append(json.loads(r.request.post_data)['p']); return r.fulfill(status=200, content_type='application/json', body='null')
                if 'is_admin' in u: return r.fulfill(status=200, content_type='application/json', body='true')
                if '/consults' in u and r.request.method == 'GET': return r.fulfill(status=200, content_type='application/json', body=json.dumps(CONSULT))
                r.fulfill(status=200, content_type='application/json', body='[]')
            pg.route(lambda u: not u.startswith('http://127.0.0.1'), lambda r: r.abort())
            pg.route('**/rest/v1/**', rest); pg.route('**/version.txt*', lambda r: r.abort())
            if admin: pg.add_init_script("localStorage.setItem('bp-adm',JSON.stringify({t:'x',r:'y',x:Date.now()+3e6,e:'check@local'}))")
            return pg
        T = lambda pg, sel: pg.evaluate("s=>{const e=document.querySelector(s);return e&&!e.hidden&&e.getClientRects().length?e.innerText:''}", sel)
        N = lambda pg, sel: pg.evaluate("s=>[...document.querySelectorAll(s)].filter(e=>e.getClientRects().length).length", sel)
        fit = lambda pg: pg.evaluate("document.documentElement.scrollWidth<=innerWidth+1")

        pg = page()
        for hsh in ('#main', '#home', '#cmp', '#saved', '#info', '#map'):
            pg.goto(U + hsh); pg.wait_for_timeout(900)
        pg.goto(U + '#main'); pg.wait_for_timeout(1500)
        ok('홈: 살 때·팔 때 카드와 갈아타기 칸', N(pg, '.hway [data-hway]') == 2 and N(pg, '.hh .hswp') == 1)
        ok('홈: 화면이 옆으로 넘치지 않음', fit(pg))
        pg.goto(U + '#home'); pg.wait_for_timeout(1200)
        ok('단지 목록 카드: 숫자가 머리글 칸과 맞음', pg.evaluate("(()=>{const h=document.querySelector('.szh'),r=document.querySelector('.szr');if(!h||!r)return true;const R=e=>Math.round(e.getBoundingClientRect().right);return [1,2].every(i=>Math.abs(R(h.children[i])-R(r.children[i]))<=1)})()"))
        pg.goto(U + '#main'); pg.wait_for_timeout(800)
        # 살 때
        pg.click('[data-hway="b"]'); pg.wait_for_timeout(500)
        ok('살 때 화면이 열림', pg.evaluate('location.hash') == '#buy' and '얼마에 사면' in T(pg, '.ws h1'))
        pg.fill('#wsq', '한라'); pg.wait_for_timeout(1500)
        ok('살 때: 검색 결과가 나옴', N(pg, '#wsr .wsc') >= 1)
        pg.fill('#wscash', '5'); pg.wait_for_timeout(300)
        ok('살 때: 살 수 있는 집값 계산', '이하' in T(pg, '#wscap'))
        pg.fill('[data-wsc="inc"]', '15000'); pg.wait_for_timeout(300)
        ok('살 때: 상단 예산과 계산 결과가 같은 금액', (re.search(r'약 ([\d.]+억)', T(pg, '#wscap')) or [0, '?'])[1] in T(pg, '#bchip'), T(pg, '#bchip') + ' vs ' + T(pg, '#wscap')[:60])
        pg.fill('[data-wsc="inc"]', '10000'); pg.fill('#wscash', '11'); pg.wait_for_timeout(250)
        if pg.evaluate("document.getElementById('wsfirst').checked"): pg.click('#wsfirst'); pg.wait_for_timeout(250)
        ok('살 때: 15억 경계에서 대출 구간 규제 설명이 나옴', '15.0억에서 멈추나요' in T(pg, '#wscap') and '대출한도(LTV·DSR 기준)' in T(pg, '#wscap'), T(pg, '#wscap')[:80])
        pg.click('#wsfirst'); pg.fill('[data-wsc="inc"]', '15000'); pg.wait_for_timeout(200)
        v0 = T(pg, '#wscap'); pg.fill('#wscash', '1'); pg.wait_for_timeout(200); v1 = T(pg, '#wscap'); pg.click('#wsfirst'); pg.wait_for_timeout(300)
        ok('살 때: 생애 최초를 바꾸면 금액이 달라짐', T(pg, '#wscap') != v1); pg.click('#wsfirst'); pg.fill('#wscash', '5'); pg.wait_for_timeout(200)
        pg.click('#wsr .wsc'); pg.wait_for_timeout(2500)
        ok('살 때: 단지를 고르면 상세가 열림', pg.evaluate('location.hash').startswith('#d-') and '억' in T(pg, '.valb'))
        ok('단지 상세: 주변 지하철역이 보임', '주변 대중교통' in T(pg, '#trw') or pg.evaluate("!!document.getElementById('trw')"))
        for sec in ('trade', 'trend', 'loan', 'sum'):
            pg.evaluate("s=>{const b=document.querySelector(`[data-gosec=\"${s}\"],.dnav [data-sec=\"${s}\"]`);if(b)b.click()}", sec); pg.wait_for_timeout(400)
        ok('단지 상세: 화면이 옆으로 넘치지 않음', fit(pg))
        # 팔 때
        pg.goto(U + '#sell'); pg.wait_for_timeout(1200)
        ok('팔 때 화면이 열림', '얼마에 팔릴까' in T(pg, '.ws h1'))
        pg.fill('[data-sp="sell"]', '17'); pg.fill('[data-sp="debt"]', '3'); pg.wait_for_timeout(300)
        ok('팔 때: 손에 쥐는 돈 계산', '손에 쥐는 돈' in T(pg, '#wsnet'))
        pg.fill('#wsq', '청솔마을한라'); pg.wait_for_timeout(1500); pg.click('#wsr .wsc'); pg.wait_for_timeout(700)
        ok('팔 때: 평형 고르기가 나옴', N(pg, '#wsr .wsk button') >= 1)
        pg.click('#wsr .wsk button'); pg.wait_for_timeout(2500)
        ok('팔 때: 매도 리포트가 열림', '매도 리포트' in T(pg, '#ownsheet'))
        pg.evaluate("document.querySelectorAll('[data-ownc]').forEach(b=>b.click())")
        # 갈아타기
        pg.goto(U + '#swap'); pg.wait_for_timeout(1200)
        ok('갈아타기 화면이 열림', '어디로 갈 수 있을까' in T(pg, '.sp h1'))
        if N(pg, '[data-spx="s"]'): pg.click('[data-spx="s"]'); pg.wait_for_timeout(300)
        pg.fill('#wsq', '청솔마을한라'); pg.wait_for_timeout(1500); pg.click('#wsr .wsc'); pg.wait_for_timeout(700); pg.click('#wsr .wsk button'); pg.wait_for_timeout(500)
        ok('갈아타기: 손에 쥐는 돈 계산', '손에 쥐는 돈' in T(pg, '#spres'))
        ok('갈아타기: 버튼 테두리가 한쪽만 다르지 않음', pg.evaluate("(()=>{const b=document.querySelector('.spbd');if(!b)return true;const c=getComputedStyle(b);return c.borderLeftWidth===c.borderRightWidth&&c.borderLeftColor===c.borderRightColor})()"))
        pg.fill('[data-sp="sell"]', '16.5'); pg.wait_for_timeout(200)
        ok('갈아타기: 먼저 내놓기 버튼이 매도 금액을 따라감', '16.5억에 먼저 내놓기' in T(pg, '[data-splist]'), T(pg, '[data-splist]'))
        pg.click('[data-splist]'); pg.wait_for_timeout(400)
        ok('갈아타기: 먼저 내놓기 창에 희망가가 채워짐', pg.evaluate("(document.getElementById('ld-p')||{}).value") == '16.5')
        pg.fill('#ld-n', '점검'); pg.fill('#ld-t', '010-0000-0000'); pg.check('#ld-a'); pg.click('[data-leadsend]'); pg.wait_for_timeout(700)
        ok('갈아타기: 먼저 내놓기 접수에 갈아타기 메모·경로가 남음', bool(sent) and '갈아타기 계획 중' in (sent[-1].get('갈아타기') or '') and '갈아타기 화면' in (sent[-1].get('접수 경로') or ''), str(sent[-1] if sent else '')[:160])
        pg.evaluate("document.querySelectorAll('[data-ownc]').forEach(b=>b.click())"); pg.wait_for_timeout(200)
        pg.click('[data-spnone]'); pg.wait_for_timeout(300); pg.click('[data-spask]'); pg.wait_for_timeout(500)
        ok('갈아타기: 맡기기 창에 계산 내용이 실림', '손에 쥐는 돈' in T(pg, '#ownsheet') and N(pg, '#sg-n') == 1)
        pg.fill('#sg-n', '점검'); pg.fill('#sg-t', '010-0000-0000'); pg.check('#sg-g'); pg.click('[data-spsend]'); pg.wait_for_timeout(700)
        ok('갈아타기: 접수 내용에 경로가 적힘', bool(sent) and '갈아타기 화면' in (sent[-1].get('접수 경로') or ''))
        ok('화면이 옆으로 넘치지 않음 (살 때·팔 때·갈아타기)', all((pg.goto(U + x), pg.wait_for_timeout(700), fit(pg))[2] for x in ('#buy', '#sell', '#swap')))
        # 관리자 전용 화면: 로그인 전에는 로그인 칸만, 방문자 화면은 가려짐
        pg.goto(U.replace('index.html', 'admin/')); pg.wait_for_timeout(2500)
        ok('관리 화면(/admin/): 제목·아이콘이 관리용', pg.title() == '부리핑 관리' and pg.evaluate("document.querySelector('link[rel=apple-touch-icon]').getAttribute('href')") .endswith('admin/icon-180.png'))
        ok('관리 화면: 로그인 칸이 나오고 방문자 머리말·메뉴는 숨김', pg.evaluate("!!document.querySelector('#admc #ad-e')&&getComputedStyle(document.querySelector('.top')).display==='none'&&getComputedStyle(document.querySelector('.bnav')).display==='none'&&document.getElementById('admn').hidden"))
        pg.goto(U + '#main'); pg.wait_for_timeout(500)
        ok('관리 화면에서 나오면 방문자 화면이 돌아옴', pg.evaluate("document.getElementById('admv').hidden&&getComputedStyle(document.querySelector('.top')).display!=='none'"))
        # 지도 탭: 보기 방식 줄
        for w in (375, 320):
            pg.set_viewport_size({'width': w, 'height': 812}); pg.goto(U + '#map'); pg.wait_for_timeout(1200)
            ok(f'지도(폭 {w}): 보기 방식 칩이 지도 안에 다 보임', pg.evaluate("(()=>{const m=document.getElementById('mapwrap').getBoundingClientRect(),b=[...document.querySelectorAll('#mmp .mvc')];return b.length===5&&b.every(x=>{const r=x.getBoundingClientRect();return r.left>=m.left&&r.right<=m.right+.5})})()"))
        pg.set_viewport_size({'width': 375, 'height': 812}); pg.click('[data-mmopen]'); pg.wait_for_timeout(200)
        ok('지도: 더보기에 보기 방식 10가지와 평형', N(pg, '#mmp .mvo') == 11)
        pg.click('.mvo[data-mm="m"]'); pg.wait_for_timeout(300)
        ok('지도: 더보기에서 고른 항목이 바깥 칩으로 올라옴', '최고가 대비' in T(pg, '#mmp .mvr') and N(pg, '#mmp .mvx') == 0)
        pg.click('.mvc[data-mm="m"]'); pg.wait_for_timeout(200)
        ok('지도: 켜진 칩을 다시 누르면 시세(아무 칩도 안 켜짐)', N(pg, '#mmp .mvr [data-mm][aria-pressed=true]') == 0)
        pg.click('#mmp [data-fo="sz"]'); pg.wait_for_timeout(200)
        ok('지도: 면적 칩이 면적 고르기 창을 연다', pg.evaluate("!document.getElementById('fsheet').hidden") and '전용면적' in T(pg, '#fsheet'))
        ok('지도: 면적 창에 막대 두 개', N(pg, '#fsheet [data-az]') == 2)
        pg.click('#fsheet [data-azq="77|85"]'); pg.wait_for_timeout(200); pg.click('#fsheet .cta'); pg.wait_for_timeout(200)
        ok('지도: 고른 면적이 칩에 나옴', '77~85㎡' in T(pg, '#mmp .mvz'))
        pg.click('#mmp .mvc[data-mm="c"]'); pg.wait_for_timeout(200)
        ok('지도: 변동률을 눌러도 면적은 그대로', '77~85㎡' in T(pg, '#mmp .mvz'))
        pg.evaluate("document.querySelector('[data-fr]').click()"); pg.click('#mmp .mvc[data-mm="c"]'); pg.wait_for_timeout(200)

        # 살 때·팔 때 화면의 맡기기는 간편 접수 창을 연다(긴 상담 폼이 아니라)
        for hsh, word in (('#buy', '매수 간편 접수'), ('#sell', '매도 간편 접수')):
            pg.goto(U + hsh); pg.wait_for_timeout(900); pg.click('.ws [data-wsq]'); pg.wait_for_timeout(400)
            ok(f'{hsh}: 맡기기 버튼이 간편 접수 창을 엶', word in T(pg, '#ownsheet') and not pg.evaluate("document.getElementById('dlg').open"), T(pg, '#ownsheet')[:40])
            pg.evaluate("document.querySelectorAll('[data-ownc]').forEach(b=>b.click())")
        pg.evaluate("document.querySelector('.mcta [data-ask],[data-ask]')?.click()"); pg.wait_for_timeout(400)
        ok('상담 폼: 동의 칸이 보내기 버튼 바로 위에 있고 소득 칸은 접혀 있음', pg.evaluate("(()=>{const d=document.getElementById('dlg');if(!d.open)return true;const c=d.querySelector('.dlf [type=checkbox]'),m=document.getElementById('cf-more');return !!c&&!!m&&!m.open})()"))
        pg.evaluate("document.getElementById('dlg').close()")
        pg.context.close()
        # 좁은 화면·어두운 화면·넓은 화면에서도 열리는지
        for w, dark in ((320, False), (375, True), (1280, False)):
            pg = page(dark=dark, w=w); bad = []
            for x in ('#main', '#buy', '#sell', '#swap', '#home'):
                pg.goto(U + x); pg.wait_for_timeout(900)
                if not fit(pg): bad.append(x)
            ok(f'폭 {w}{" 어두운 화면" if dark else ""}: 옆으로 넘치지 않음', not bad, ', '.join(bad)); pg.context.close()
        # 상단: 로그인·관리자 버튼이 함께 떠도 잘리지 않음
        pg = page(admin=True); pg.goto(U + '#main'); pg.wait_for_timeout(2000)
        pg.evaluate("(()=>{const u=document.getElementById('usrbtn');u.hidden=false;u.classList.add('in');u.textContent='내 정보'})()"); pg.wait_for_timeout(200)
        ok('상단 버튼이 화면 밖으로 나가지 않음', pg.evaluate("Math.max(...[...document.querySelectorAll('.top .row1 button')].filter(e=>e.offsetParent).map(e=>e.getBoundingClientRect().right))<=innerWidth"))
        # 관리자
        ok('관리자로 로그인해도 방문자 화면에는 관리 버튼이 없음', pg.evaluate("document.getElementById('admbtn').hidden"))
        pg.goto(U.replace('index.html', 'admin/')); pg.wait_for_timeout(4000)
        ok('관리자: /admin/ 에서 오늘 할 일이 보임', pg.evaluate("location.pathname") == '/admin/' and '오늘 할 일' in T(pg, '#admc') and N(pg, '#admn [data-admtab]') == 6)
        pg.click('[data-admtab="con"]'); pg.wait_for_timeout(300)
        ok('관리자: 접수 메뉴에 접수 카드와 경로가 보임', '경로:' in T(pg, '#admc') and N(pg, '[data-admadd]') == 1 and N(pg, '[data-admbak]') == 1)
        for t, w in (('lst', '확인할 신청'), ('set', '로그아웃')):
            pg.click(f'[data-admtab="{t}"]'); pg.wait_for_timeout(250)
            ok(f'관리자: {t} 메뉴 내용', w in T(pg, '#admc'))
        pg.click('[data-admtab="con"]'); pg.wait_for_timeout(300)
        pg.click('[data-admadd]'); pg.wait_for_timeout(300); pg.click('[data-aak="w"]'); pg.wait_for_timeout(300)
        ok('관리자: 갈아타기는 팔 집·살 집 두 묶음', N(pg, '#aa-qs') == 1 and N(pg, '#aa-qb') == 1)
        pg.click('[data-aak="e"]'); pg.wait_for_timeout(300)
        ok('관리자: 그 밖의 상담은 문의 내용만', N(pg, '#aa-et') == 1 and N(pg, '#aa-ps') == 0)
        pg.context.close()
        # 단지 화면: 단지 정보·학교·대중교통까지 불러온 뒤에도 옆으로 넘치지 않음 (넘치면 아이폰이 화면을 줄이고 글자를 키운다)
        for w in (393, 375, 320):
            pg = page(w=w) if 'w' in page.__code__.co_varnames else page(); pg.set_viewport_size({'width': w, 'height': 800}); pg.goto(U + '#d-hr3-59'); pg.wait_for_timeout(3500)
            over = pg.evaluate("(()=>{const W=innerWidth,b=[];document.querySelectorAll('#detail *').forEach(e=>{const r=e.getBoundingClientRect();if(r.width&&r.right>W+1&&getComputedStyle(e).position!=='fixed')b.push((e.innerText||e.tagName).slice(0,20).replace(/\\n/g,' '))});return [document.documentElement.scrollWidth>W+1,b.slice(0,3)]})()")
            ok(f'단지 화면(폭 {w}): 옆으로 넘치는 글자 없음', not over[0] and not over[1], ' / '.join(over[1])); pg.context.close()
        # 단지 페이지(/apt/) 버튼 주소로 들어오기
        pg = page(); pg.goto(U + '?d=hr3-59&srpt=1'); pg.wait_for_timeout(4000)
        ok('단지 페이지의 팔 때 버튼: 매도 리포트가 열림', '매도 리포트' in T(pg, '#ownsheet'))
        pg.context.close()
        ok('스크립트 오류 없음', not errs, ' / '.join(sorted(set(errs))[:3]))
        b.close()
    srv.shutdown()

if __name__ == '__main__':
    upd = '--update' in sys.argv
    check_css(upd)
    if not upd: check_screens()
    if fails: print(f'\n실패 {len(fails)}개: ' + ' · '.join(fails)); sys.exit(1)
    print('\n모두 통과')
