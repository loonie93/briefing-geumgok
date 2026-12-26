-- 19. 방문 통계를 기기(모바일·PC)별로 나눠 보고, 방문자별 머문 시간·본 화면 수를 본다.
-- 14_stats.sql 다음에 실행. Supabase 대시보드 > SQL Editor 에 통째로 붙여 넣고 Run 하세요. 여러 번 실행해도 괜찮습니다.
-- 새로 저장하는 것: 기기 종류(m 모바일 · p PC) 한 글자. 이름·연락처·계정·접속 주소(IP)는 지금처럼 저장하지 않는다.
alter table public.events add column if not exists dv text;

create or replace function public.track(p_vid text, p_ev jsonb) returns void
language plpgsql security definer set search_path = public as $$
declare n int;
begin
  if p_vid is null or p_vid !~ '^[a-z0-9]{10,32}$' then return; end if;
  if jsonb_typeof(p_ev) <> 'array' or jsonb_array_length(p_ev) > 30 then return; end if;
  select count(*) into n from events where vid = p_vid and at > now() - interval '1 day';
  if n > 1500 then return; end if;
  insert into events (vid, ev, k, dv)
  select p_vid, x->>'e', left(x->>'k', 60), case when x->>'d' in ('m','p') then x->>'d' end
  from jsonb_array_elements(p_ev) x
  where x->>'e' in ('v','c','s') and coalesce(x->>'k','') <> '';
end $$;
revoke all on function public.track(text, jsonb) from public;
grant execute on function public.track(text, jsonb) to anon, authenticated;

-- 조회(기기별): p_dv 가 비어 있으면 전체, 'm' 모바일, 'p' PC. 돌려주는 모양은 admin_stats(p_days) 와 같다.
create or replace function public.admin_stats(p_days int, p_dv text) returns json
language plpgsql stable security definer set search_path = public as $$
declare d0 date := (now() at time zone 'Asia/Seoul')::date; r json;
begin
  if not public.is_admin() then raise exception '관리자만 할 수 있어요'; end if;
  p_days := least(greatest(coalesce(p_days, 14), 1), 90);
  if p_dv is not null and p_dv not in ('m','p') then p_dv := null; end if;
  with e as (
    select (at at time zone 'Asia/Seoul')::date as d, vid, ev, k
    from events where at > now() - make_interval(days => p_days * 2 + 1) and (p_dv is null or dv = p_dv)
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
revoke all on function public.admin_stats(int, text) from public;
grant execute on function public.admin_stats(int, text) to authenticated;

-- 방문자별: 최근에 온 순서로 300명까지. 방문 번호는 끝 6자리만 돌려준다.
create or replace function public.admin_visitors(p_days int, p_dv text) returns json
language plpgsql stable security definer set search_path = public as $$
declare d0 date := (now() at time zone 'Asia/Seoul')::date; r json;
begin
  if not public.is_admin() then raise exception '관리자만 할 수 있어요'; end if;
  p_days := least(greatest(coalesce(p_days, 14), 1), 90);
  if p_dv is not null and p_dv not in ('m','p') then p_dv := null; end if;
  select coalesce(json_agg(t), '[]'::json) into r from (
    select right(vid, 6) as id, min(at) as first, max(at) as last, max(dv) as dv,
           count(*) filter (where ev = 'v' and k !~ '^(t|i|r|dv):') as pv,
           count(*) filter (where ev = 'c') as clk,
           count(*) filter (where ev = 's') as sub,
           coalesce(sum(substring(k from 3)::int) filter (where ev = 'v' and k ~ '^t:[0-9]{1,5}$'), 0) as sec,
           min(substring(k from 3)) filter (where ev = 'v' and k like 'r:%') as src,
           count(distinct (at at time zone 'Asia/Seoul')::date) as days
    from events
    where (at at time zone 'Asia/Seoul')::date > d0 - p_days and (p_dv is null or dv = p_dv)
    group by vid order by max(at) desc limit 300) t;
  return r;
end $$;
revoke all on function public.admin_visitors(int, text) from public;
grant execute on function public.admin_visitors(int, text) to authenticated;

notify pgrst, 'reload schema';
select '기기별·방문자별 통계 설정 완료' as result;
