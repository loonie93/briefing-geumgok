-- 관심 단지 소식 알림 · 우리 집 주간 리포트 (07_ask_alerts.sql 다음에 실행. 여러 번 실행해도 안전)
-- 기기의 알림 주소와 대상(단지 또는 평형)만 저장한다. 이름·연락처·계정은 받지 않는다.
--   kind 'fav' : key = 단지ID           → 새 실거래가 나오거나 적정 기준가가 1% 이상 바뀌면 알림
--   kind 'own' : key = '단지ID|평형키'  → 매주 그 평형의 적정 기준가를 알림
-- 발송은 Edge Function(push)이 사이트의 watch.json과 대조해서 한다. 그 함수도 새 코드로 다시 배포해야 한다.
create table if not exists public.watch_subs (
  endpoint   text not null,
  kind       text not null check (kind in ('fav','own')),
  key        text not null,
  sub        jsonb not null,                 -- 기기 알림 주소
  seen       jsonb not null default '{}',    -- 마지막으로 알린 주·실거래
  updated_at timestamptz not null default now(),
  primary key (endpoint, kind, key)
);
alter table public.watch_subs enable row level security;   -- 허용 규칙 없음: 아래 함수와 발송 함수만 다룬다
grant select, update, delete on public.watch_subs to service_role;

-- 기기가 자기 목록을 통째로 맞춘다(빈 목록이면 모두 해제). 로그인 없이 호출
create or replace function public.sync_watch(p_sub jsonb, p_items jsonb) returns int
language plpgsql security definer set search_path = public as $$
declare v_ep text := p_sub->>'endpoint'; a jsonb; n int := 0;
begin
  if v_ep is null or v_ep !~ '^https://' or length(v_ep) > 1000 or p_sub->'keys'->>'p256dh' is null or p_sub->'keys'->>'auth' is null then raise exception '알림 주소가 올바르지 않아요'; end if;
  if jsonb_typeof(p_items) <> 'array' or jsonb_array_length(p_items) > 40 or length(p_items::text) > 8000 then raise exception '알림은 40개까지 받을 수 있어요'; end if;
  delete from watch_subs where endpoint = v_ep
    and (kind, key) not in (select x->>'kind', x->>'key' from jsonb_array_elements(p_items) x);
  for a in select * from jsonb_array_elements(p_items) loop
    if a->>'kind' = 'fav' and coalesce(a->>'key','') !~ '^[A-Za-z0-9_]{1,40}$' then continue; end if;
    if a->>'kind' = 'own' and coalesce(a->>'key','') !~ '^[A-Za-z0-9_]{1,40}\|[A-Za-z0-9_.]{1,12}$' then continue; end if;
    if a->>'kind' not in ('fav','own') then continue; end if;
    insert into watch_subs (endpoint, kind, key, sub) values (v_ep, a->>'kind', a->>'key', p_sub)
    on conflict (endpoint, kind, key) do update set sub = excluded.sub, updated_at = now();
    n := n + 1;
  end loop;
  return n;
end $$;
revoke all on function public.sync_watch(jsonb, jsonb) from public;
grant execute on function public.sync_watch(jsonb, jsonb) to anon, authenticated;

-- 누군가 알림을 켜 둔 단지ID 목록(중복 없이). 주간 갱신 때 이 단지들만 계산해 watch.json에 담는다. 누가 켰는지는 내보내지 않는다
create or replace function public.watch_keys() returns json
language sql stable security definer set search_path = public as $$
  select coalesce(json_agg(id), '[]'::json) from (select distinct split_part(key, '|', 1) as id from watch_subs limit 5000) t
$$;
revoke all on function public.watch_keys() from public;
grant execute on function public.watch_keys() to anon, authenticated;

-- 하루 한 번 정리: 180일 동안 앱을 열지 않은 기기의 알림 대상 삭제 (매일 03:25 KST)
select cron.unschedule(jobname) from cron.job where jobname = 'bp-watch-trim';
select cron.schedule('bp-watch-trim', '25 18 * * *', $$delete from public.watch_subs where updated_at < now() - interval '180 days'$$);

select '관심 단지 알림 설정 완료' as result;
