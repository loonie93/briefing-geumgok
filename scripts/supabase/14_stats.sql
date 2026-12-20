-- 방문 통계: 어느 화면을 보고 어느 버튼을 눌러 접수까지 갔는지 건수만 센다.
-- 02_push.sql 다음에 실행. 여러 번 실행해도 안전.
-- 저장하는 것: 기기에서 만든 무작위 방문 번호, 종류(v 화면·c 버튼·s 접수 완료), 화면/버튼 이름, 시각.
-- 이름·연락처·계정·접속 주소(IP)는 저장하지 않는다. 180일이 지난 기록은 매일 지운다.
create table if not exists public.events (
  id  bigserial primary key,
  at  timestamptz not null default now(),
  vid text not null,
  ev  text not null check (ev in ('v','c','s')),
  k   text not null
);
create index if not exists events_at on public.events (at);
alter table public.events enable row level security;   -- 허용 규칙 없음: 아래 함수로만 넣고 읽는다

-- 기록: 누구나 호출(로그인 불필요). 한 번에 30건까지, 방문 번호 하나당 하루 1,500건까지
create or replace function public.track(p_vid text, p_ev jsonb) returns void
language plpgsql security definer set search_path = public as $$
declare n int;
begin
  if p_vid is null or p_vid !~ '^[a-z0-9]{10,32}$' then return; end if;
  if jsonb_typeof(p_ev) <> 'array' or jsonb_array_length(p_ev) > 30 then return; end if;
  select count(*) into n from events where vid = p_vid and at > now() - interval '1 day';
  if n > 1500 then return; end if;
  insert into events (vid, ev, k)
  select p_vid, x->>'e', left(x->>'k', 60)
  from jsonb_array_elements(p_ev) x
  where x->>'e' in ('v','c','s') and coalesce(x->>'k','') <> '';
end $$;
revoke all on function public.track(text, jsonb) from public;
grant execute on function public.track(text, jsonb) to anon, authenticated;

-- 조회: 관리자만. 최근 p_days일(한국 날짜 기준)과 그 직전 같은 기간
create or replace function public.admin_stats(p_days int default 14) returns json
language plpgsql stable security definer set search_path = public as $$
declare d0 date := (now() at time zone 'Asia/Seoul')::date; r json;
begin
  if not public.is_admin() then raise exception '관리자만 할 수 있어요'; end if;
  p_days := least(greatest(coalesce(p_days, 14), 1), 90);
  with e as (
    select (at at time zone 'Asia/Seoul')::date as d, vid, ev, k
    from events where at > now() - make_interval(days => p_days * 2 + 1)
  ), cur as (select * from e where d > d0 - p_days),
     prv as (select * from e where d <= d0 - p_days and d > d0 - p_days * 2)
  select json_build_object(
    'days', (select coalesce(json_agg(t order by t.d), '[]'::json) from (
       select d, count(distinct vid) as vis,
              count(distinct vid) filter (where ev = 'v' and k like 'd:%') as det,
              count(distinct vid) filter (where ev = 'c') as clk,
              count(*) filter (where ev = 's') as sub
       from cur group by d) t),
    'tot', (select json_build_object('vis', count(distinct vid),
              'det', count(distinct vid) filter (where ev = 'v' and k like 'd:%'),
              'clk', count(distinct vid) filter (where ev = 'c'),
              'sub', count(*) filter (where ev = 's')) from cur),
    'prev', (select json_build_object('vis', count(distinct vid),
              'det', count(distinct vid) filter (where ev = 'v' and k like 'd:%'),
              'clk', count(distinct vid) filter (where ev = 'c'),
              'sub', count(*) filter (where ev = 's')) from prv),
    'ev', (select coalesce(json_agg(t), '[]'::json) from (
       select ev, k, count(*) as n, count(distinct vid) as u from cur group by ev, k) t),
    'evp', (select coalesce(json_agg(t), '[]'::json) from (
       select ev, k, count(*) as n, count(distinct vid) as u from prv group by ev, k) t)
  ) into r;
  return r;
end $$;
revoke all on function public.admin_stats(int) from public;
grant execute on function public.admin_stats(int) to authenticated;

-- 180일 지난 기록 지우기 (매일 03:20 KST)
select cron.unschedule(jobname) from cron.job where jobname = 'bp-events-trim';
select cron.schedule('bp-events-trim', '20 18 * * *', $$delete from public.events where at < now() - interval '180 days'$$);

select '방문 통계 설정 완료' as result;
