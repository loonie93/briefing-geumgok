-- 부리핑 푸시 알림 설정 (01_setup.sql 다음에 실행. 여러 번 실행해도 안전합니다)
create extension if not exists pg_net;
create extension if not exists pg_cron;

-- 1) 서명 열쇠와 호출 확인값: 발송 함수만 읽음 (행 단위 규칙을 켜고 허용 규칙을 두지 않음)
create table if not exists public.push_keys (
  id   int primary key default 1 check (id = 1),
  pub  text,
  priv jsonb,
  hook uuid not null default gen_random_uuid()
);
alter table public.push_keys enable row level security;
insert into public.push_keys (id) values (1) on conflict do nothing;

create or replace function public.push_pubkey() returns text
language sql stable security definer set search_path = public as $$ select pub from push_keys where id = 1 $$;

-- 2) 보낼 알림 대기열
create table if not exists public.push_outbox (
  id         bigserial primary key,
  created_at timestamptz not null default now(),
  target     text not null check (target in ('admin','owner')),
  listing_id uuid references public.listings(id) on delete cascade,
  title      text not null,
  body       text not null,
  url        text not null,
  sent_at    timestamptz,
  tries      int not null default 0,
  last       text
);
alter table public.push_outbox enable row level security;

alter table public.listings add column if not exists reminded_at timestamptz;

-- 3) 발송 함수 깨우기
create or replace function public.push_kick() returns void
language plpgsql security definer set search_path = public as $$
begin
  perform net.http_post(
    url     := 'https://hwkckiakaxzcomukuahx.supabase.co/functions/v1/push',
    headers := jsonb_build_object('Content-Type', 'application/json',
      'Authorization', 'Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6Imh3a2NraWFrYXh6Y29tdWt1YWh4Iiwicm9sZSI6ImFub24iLCJpYXQiOjE3OTY3MjQzNTgsImV4cCI6MjExMjMwMDM1OH0.REePelvpIb947Qit3Mc6KGYIfZv68JSTKh9nrq_AtAo',
      'x-hook', (select hook::text from push_keys where id = 1)),
    body    := '{}'::jsonb);
exception when others then null;   -- 알림 실패가 등록·승인을 막지 않게
end $$;

create or replace function public.eok(p numeric) returns text
language sql immutable as $$ select trim(trailing '.' from trim(trailing '0' from to_char(p, 'FM9990.00'))) || '억' $$;

-- 4) 매물 상태가 바뀔 때 알림 만들기
create or replace function public.listings_push() returns trigger
language plpgsql security definer set search_path = public as $$
declare u text := '/?my=' || new.id;
begin
  if tg_op = 'INSERT' then
    if new.status = 'pending' then
      insert into push_outbox (target, listing_id, title, body, url)
      values ('admin', new.id, '새 매물 등록 신청', public.eok(new.price) || ' · ' || new.dong || '동 · 눌러서 확인해 주세요', '/?admin=1');
    end if;
  elsif new.status is distinct from old.status then
    if old.status = 'pending' and new.status = 'approved' then
      insert into push_outbox (target, listing_id, title, body, url)
      values ('owner', new.id, '매물이 게시됐어요', public.eok(new.price) || ' 매물이 ' || to_char(new.expires_at at time zone 'Asia/Seoul', 'FMMM"월" FMDD"일"') || '까지 4주 동안 보여요.', u);
    elsif old.status = 'pending' and new.status = 'rejected' then
      insert into push_outbox (target, listing_id, title, body, url)
      values ('owner', new.id, '매물 등록이 반려됐어요', '사유: ' || coalesce(new.reject_reason, '확인이 어려웠어요'), u);
    elsif old.status = 'approved' and new.status = 'expired' then
      insert into push_outbox (target, listing_id, title, body, url)
      values ('owner', new.id, '게시 기간이 끝나 매물을 내렸어요', '2주 안에는 눌러서 4주 더 올릴 수 있어요.', u);
    else
      return new;
    end if;
  else
    return new;
  end if;
  perform public.push_kick();
  return new;
end $$;
drop trigger if exists listings_push_ins on public.listings;
create trigger listings_push_ins after insert on public.listings for each row execute function public.listings_push();
drop trigger if exists listings_push_upd on public.listings;
create trigger listings_push_upd after update of status on public.listings for each row execute function public.listings_push();

-- 5) 하루 한 번: 기한 지난 매물 내리기, 만료 5일 전 알림
create or replace function public.push_daily() returns void
language plpgsql security definer set search_path = public as $$
begin
  update listings set status = 'expired' where status = 'approved' and expires_at <= now();
  with r as (
    update listings set reminded_at = now()
    where status = 'approved' and reminded_at is null and expires_at > now() and expires_at - now() <= interval '5 days'
    returning id, price, expires_at)
  insert into push_outbox (target, listing_id, title, body, url)
  select 'owner', id, '매물 게시가 곧 끝나요',
         public.eok(price) || ' 매물이 ' || to_char(expires_at at time zone 'Asia/Seoul', 'FMMM"월" FMDD"일"') || '에 내려가요. 눌러서 4주 연장할 수 있어요.', '/?my=' || id
  from r;
  delete from push_outbox where created_at < now() - interval '30 days';
  perform public.push_kick();
end $$;

create or replace function public.push_retry() returns void
language plpgsql security definer set search_path = public as $$
begin
  if exists (select 1 from push_outbox where sent_at is null and tries < 5) then perform public.push_kick(); end if;
end $$;

-- 연장하면 다음 만료 때 다시 알릴 수 있게
create or replace function public.extend_listing(p_id uuid, p_token uuid) returns timestamptz
language plpgsql security definer set search_path = public as $$
declare v timestamptz;
begin
  update listings l set expires_at = greatest(l.expires_at, now()) + interval '28 days', status = 'approved', extended = l.extended + 1, reminded_at = null
  from listing_private p
  where p.listing_id = l.id and l.id = p_id and p.owner_token = p_token
    and l.status in ('approved','expired') and l.approved_at is not null
    and l.expires_at - now() <= interval '5 days'
    and now() - l.expires_at <= interval '14 days'
  returning l.expires_at into v;
  if v is null then raise exception '지금은 연장할 수 없어요'; end if;
  return v;
end $$;

-- 6) 고객 기기의 알림 주소 저장 (등록 때 받은 열쇠로)
create or replace function public.set_listing_push(p_id uuid, p_token uuid, p_push jsonb) returns void
language plpgsql security definer set search_path = public as $$
begin
  update listing_private set push_sub = p_push where listing_id = p_id and owner_token = p_token;
  if not found then raise exception '매물을 찾지 못했어요'; end if;
end $$;

revoke all on function public.push_kick(), public.push_daily(), public.push_retry(), public.listings_push() from public, anon, authenticated;
revoke all on function public.set_listing_push(uuid,uuid,jsonb), public.push_pubkey() from public;
grant execute on function public.set_listing_push(uuid,uuid,jsonb), public.push_pubkey() to anon, authenticated;

-- 관리자 기기 등록 직후 보내는 시험 알림
create or replace function public.admin_test_push() returns void
language plpgsql security definer set search_path = public as $$
begin
  if not public.is_admin() then raise exception '관리자만 할 수 있어요'; end if;
  insert into push_outbox (target, title, body, url) values ('admin', '부리핑 알림이 켜졌어요', '새 매물 등록 신청이 오면 이렇게 알려 드려요.', '/?admin=1');
  perform public.push_kick();
end $$;
revoke all on function public.admin_test_push() from public, anon;
grant execute on function public.admin_test_push() to authenticated;

-- 발송 함수(service_role)가 읽고 고칠 표
grant usage on schema public to service_role;
grant select, update on public.push_keys, public.push_outbox, public.listing_private to service_role;
grant select, delete on public.push_subs to service_role;

-- 7) 예약: 매일 09:00(한국 시간) 정리·알림, 10분마다 못 보낸 알림 다시 보내기
select cron.unschedule(jobname) from cron.job where jobname in ('bp-daily','bp-retry');
select cron.schedule('bp-daily', '0 0 * * *', 'select public.push_daily()');
select cron.schedule('bp-retry', '*/10 * * * *', 'select public.push_retry()');

select '알림 설정 완료' as result;
