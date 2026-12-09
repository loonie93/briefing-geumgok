-- 매물 호가 알림을 서버 푸시로 (06 다음에 실행. 여러 번 실행해도 안전)
-- 기기의 알림 주소와 조건(평형, 추천 매수가 이하 여부, 가격 구간)만 저장. 이름·연락처는 받지 않음
create table if not exists public.ask_alerts (
  endpoint   text not null,
  key        text not null,                    -- '단지id|평형키'
  sub        jsonb not null,                   -- 기기 알림 주소
  rec        boolean not null default false,   -- 추천 매수가 이하 매물
  rg         jsonb not null default '[]',      -- 가격 구간 [[최소,최대],...] (억)
  seen       jsonb not null default '[]',      -- 이미 알린 매물
  updated_at timestamptz not null default now(),
  primary key (endpoint, key)
);
alter table public.ask_alerts enable row level security;
grant select, update, delete on public.ask_alerts to service_role;

create or replace function public.sync_ask_alerts(p_sub jsonb, p_alerts jsonb) returns int
language plpgsql security definer set search_path = public as $$
declare v_ep text := p_sub->>'endpoint'; a jsonb; n int := 0;
begin
  if v_ep is null or v_ep !~ '^https://' or length(v_ep) > 1000 or p_sub->'keys'->>'p256dh' is null or p_sub->'keys'->>'auth' is null then raise exception '알림 주소가 올바르지 않아요'; end if;
  if jsonb_typeof(p_alerts) <> 'array' or jsonb_array_length(p_alerts) > 30 or length(p_alerts::text) > 8000 then raise exception '알림은 30개까지 등록할 수 있어요'; end if;
  delete from ask_alerts where endpoint = v_ep and key not in (select x->>'key' from jsonb_array_elements(p_alerts) x);
  for a in select * from jsonb_array_elements(p_alerts) loop
    if coalesce(a->>'key','') !~ '^[A-Za-z0-9_]+\|[A-Za-z0-9_.]+$' then continue; end if;
    insert into ask_alerts (endpoint, key, sub, rec, rg)
    values (v_ep, a->>'key', p_sub, coalesce((a->>'rec')::boolean, false), case when jsonb_typeof(a->'rg') = 'array' then a->'rg' else '[]'::jsonb end)
    on conflict (endpoint, key) do update set sub = excluded.sub, rec = excluded.rec, rg = excluded.rg, updated_at = now();
    n := n + 1;
  end loop;
  return n;
end $$;
revoke all on function public.sync_ask_alerts(jsonb, jsonb) from public;
grant execute on function public.sync_ask_alerts(jsonb, jsonb) to anon, authenticated;

-- 발송 함수에게 "호가 알림 조건을 대조해 달라"고 요청 (대기열 발송과 겹치지 않게 따로)
create or replace function public.push_kick_alerts() returns void
language plpgsql security definer set search_path = public as $$
begin
  perform net.http_post(
    url     := 'https://hwkckiakaxzcomukuahx.supabase.co/functions/v1/push',
    headers := jsonb_build_object('Content-Type', 'application/json',
      'Authorization', 'Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6Imh3a2NraWFrYXh6Y29tdWt1YWh4Iiwicm9sZSI6ImFub24iLCJpYXQiOjE3OTY3MjQzNTgsImV4cCI6MjExMjMwMDM1OH0.REePelvpIb947Qit3Mc6KGYIfZv68JSTKh9nrq_AtAo',
      'x-hook', (select hook::text from push_keys where id = 1)),
    body    := '{"alerts":true}'::jsonb,
    timeout_milliseconds := 60000);
exception when others then null;
end $$;

-- 소유자 매물이 승인되면 호가 알림 조건도 바로 대조
create or replace function public.listings_alerts() returns trigger
language plpgsql security definer set search_path = public as $$
begin
  if old.status = 'pending' and new.status = 'approved' then perform public.push_kick_alerts(); end if;
  return new;
end $$;
drop trigger if exists listings_alerts_upd on public.listings;
create trigger listings_alerts_upd after update of status on public.listings for each row execute function public.listings_alerts();

-- 하루 한 번 정리에 추가: 호가 알림 대조, 180일 동안 앱을 열지 않은 기기의 알림 조건 삭제
create or replace function public.push_daily() returns void
language plpgsql security definer set search_path = public as $$
begin
  update listings set status = 'expired' where status = 'approved' and expires_at <= now();
  update buyers   set status = 'expired' where status = 'approved' and expires_at <= now();
  with r as (
    update listings set reminded_at = now()
    where status = 'approved' and reminded_at is null and expires_at > now() and expires_at - now() <= interval '5 days'
    returning id, price, expires_at)
  insert into push_outbox (target, listing_id, title, body, url)
  select 'owner', id, '매물 게시가 곧 끝나요',
         public.eok(price) || ' 매물이 ' || to_char(expires_at at time zone 'Asia/Seoul', 'FMMM"월" FMDD"일"') || '에 내려가요. 눌러서 4주 연장할 수 있어요.', '/?my=' || id
  from r;
  with r as (
    update buyers set reminded_at = now()
    where status = 'approved' and reminded_at is null and expires_at > now() and expires_at - now() <= interval '5 days'
    returning id, price, expires_at)
  insert into push_outbox (target, buyer_id, title, body, url)
  select 'buyer', id, '매수 등록이 곧 끝나요',
         public.eok(price) || ' 희망 등록이 ' || to_char(expires_at at time zone 'Asia/Seoul', 'FMMM"월" FMDD"일"') || '에 끝나요. 눌러서 4주 연장할 수 있어요.', '/?buy=' || id
  from r;
  delete from buyers where closed_at < now() - interval '30 days' and status in ('rejected','withdrawn','expired');
  delete from push_outbox where created_at < now() - interval '30 days';
  delete from consults where coalesce(done_at, created_at) < now() - interval '1 year';
  delete from ask_alerts where updated_at < now() - interval '180 days';
  perform public.push_kick();
  perform public.push_kick_alerts();
end $$;
revoke all on function public.push_daily(), public.push_kick_alerts(), public.listings_alerts() from public, anon, authenticated;

select '호가 알림 설정 완료' as result;
