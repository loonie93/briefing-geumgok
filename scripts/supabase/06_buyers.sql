-- 부리핑 매수 등록 (05 다음에 실행. 여러 번 실행해도 안전)
create table if not exists public.buyers (
  id            uuid primary key default gen_random_uuid(),
  created_at    timestamptz not null default now(),
  complex_id    text    not null,
  size_key      text    not null,
  price         numeric not null check (price > 0 and price <= 300),   -- 매수 희망가(억)
  dong          text,                                                  -- 희망 동 (없으면 null)
  ho            text,                                                  -- 희망 호수·층 (없으면 null)
  move_in       text    not null,                                      -- 입주 희망 시기
  status        text    not null default 'pending' check (status in ('pending','approved','rejected','expired','withdrawn')),
  reject_reason text,
  approved_at   timestamptz,
  expires_at    timestamptz,
  reminded_at   timestamptz,
  closed_at     timestamptz,
  extended      int not null default 0
);
create index if not exists buyers_pub on public.buyers (status, expires_at);
alter table public.buyers enable row level security;
drop policy if exists buyers_admin on public.buyers;
create policy buyers_admin on public.buyers for all to authenticated using (public.is_admin()) with check (public.is_admin());

create table if not exists public.buyer_private (
  buyer_id uuid primary key references public.buyers(id) on delete cascade,
  name     text not null,
  phone    text not null,
  token    uuid not null default gen_random_uuid(),
  push_sub jsonb
);
alter table public.buyer_private enable row level security;
drop policy if exists bp_admin on public.buyer_private;
create policy bp_admin on public.buyer_private for all to authenticated using (public.is_admin()) with check (public.is_admin());

grant select, insert, update, delete on public.buyers, public.buyer_private to authenticated;
grant select, update on public.buyer_private to service_role;

-- 알림 대기열: 매수자에게 가는 알림
alter table public.push_outbox add column if not exists buyer_id uuid references public.buyers(id) on delete cascade;
alter table public.push_outbox drop constraint if exists push_outbox_target_check;
alter table public.push_outbox add constraint push_outbox_target_check check (target in ('admin','owner','buyer'));

-- 공개되는 것: 평형별 대기 인원과 희망가 범위만
create or replace function public.buyer_stats() returns json
language sql stable security definer set search_path = public as $$
  select coalesce(json_agg(json_build_object('key', k, 'n', n, 'lo', lo, 'hi', hi)), '[]'::json)
  from (select complex_id || '|' || size_key as k, count(*) as n, min(price) as lo, max(price) as hi
        from buyers where status = 'approved' and expires_at > now() group by 1) t
$$;

create or replace function public.submit_buyer(
  p_complex text, p_size text, p_price numeric, p_dong text, p_ho text, p_move text, p_name text, p_phone text, p_push jsonb
) returns json language plpgsql security definer set search_path = public as $$
declare v_id uuid; v_tok uuid; v_phone text := regexp_replace(coalesce(p_phone,''), '[^0-9]', '', 'g');
begin
  if v_phone !~ '^01[0-9]{8,9}$' then raise exception '휴대폰번호를 확인해 주세요'; end if;
  if coalesce(trim(p_name),'') = '' then raise exception '이름을 넣어 주세요'; end if;
  if coalesce(trim(p_move),'') = '' then raise exception '입주 희망 시기를 골라 주세요'; end if;
  if (select count(*) from buyer_private bp join buyers b on b.id = bp.buyer_id
       where bp.phone = v_phone and b.status in ('pending','approved') and b.created_at > now() - interval '28 days') >= 5 then
    raise exception '이미 여러 건이 등록돼 있어요';
  end if;
  insert into buyers (complex_id, size_key, price, dong, ho, move_in)
  values (p_complex, p_size, p_price, nullif(left(trim(coalesce(p_dong,'')),20),''), nullif(left(trim(coalesce(p_ho,'')),20),''), left(trim(p_move),20))
  returning id into v_id;
  insert into buyer_private (buyer_id, name, phone, push_sub) values (v_id, left(trim(p_name),30), v_phone, p_push) returning token into v_tok;
  return json_build_object('id', v_id, 'token', v_tok);
end $$;

create or replace function public.my_buyer(p_id uuid, p_token uuid) returns json
language sql stable security definer set search_path = public as $$
  select json_build_object('id', b.id, 'status', case when b.status = 'approved' and b.expires_at <= now() then 'expired' else b.status end,
                           'price', b.price, 'reject_reason', b.reject_reason, 'expires_at', b.expires_at)
  from buyers b join buyer_private p on p.buyer_id = b.id where b.id = p_id and p.token = p_token
$$;

create or replace function public.extend_buyer(p_id uuid, p_token uuid) returns timestamptz
language plpgsql security definer set search_path = public as $$
declare v timestamptz;
begin
  update buyers b set expires_at = greatest(b.expires_at, now()) + interval '28 days', status = 'approved', extended = b.extended + 1, reminded_at = null
  from buyer_private p
  where p.buyer_id = b.id and b.id = p_id and p.token = p_token and b.status in ('approved','expired') and b.approved_at is not null
    and b.expires_at - now() <= interval '5 days' and now() - b.expires_at <= interval '14 days'
  returning b.expires_at into v;
  if v is null then raise exception '지금은 연장할 수 없어요'; end if;
  return v;
end $$;

create or replace function public.withdraw_buyer(p_id uuid, p_token uuid) returns void
language plpgsql security definer set search_path = public as $$
begin
  update buyers b set status = 'withdrawn' from buyer_private p
  where p.buyer_id = b.id and b.id = p_id and p.token = p_token and b.status in ('pending','approved');
end $$;

create or replace function public.set_buyer_push(p_id uuid, p_token uuid, p_push jsonb) returns void
language plpgsql security definer set search_path = public as $$
begin
  update buyer_private set push_sub = p_push where buyer_id = p_id and token = p_token;
  if not found then raise exception '등록 내용을 찾지 못했어요'; end if;
end $$;

create or replace function public.admin_decide_buyer(p_id uuid, p_ok boolean, p_reason text default null) returns void
language plpgsql security definer set search_path = public as $$
begin
  if not public.is_admin() then raise exception '관리자만 할 수 있어요'; end if;
  if p_ok then
    update buyers set status = 'approved', approved_at = now(), expires_at = now() + interval '28 days', reject_reason = null where id = p_id and status = 'pending';
  else
    update buyers set status = 'rejected', reject_reason = nullif(trim(coalesce(p_reason,'')), '') where id = p_id and status = 'pending';
  end if;
end $$;

-- 게시 종료 시각 기록
create or replace function public.buyers_closed() returns trigger language plpgsql as $$
begin
  if new.status in ('rejected','withdrawn','expired') then
    if old.status is distinct from new.status then new.closed_at := now(); end if;
  else new.closed_at := null; end if;
  return new;
end $$;
drop trigger if exists buyers_closed_upd on public.buyers;
create trigger buyers_closed_upd before update of status on public.buyers for each row execute function public.buyers_closed();

-- 매수 등록 알림 + 가격이 맞는 매도 매물이 있으면 알림
create or replace function public.buyers_push() returns trigger
language plpgsql security definer set search_path = public as $$
declare u text := '/?buy=' || new.id; v_low numeric;
begin
  if tg_op = 'INSERT' then
    insert into push_outbox (target, title, body, url) values ('admin', '새 매수 등록', public.eok(new.price) || ' 희망 · 눌러서 확인해 주세요', '/?admin=1');
  elsif new.status is distinct from old.status then
    if old.status = 'pending' and new.status = 'approved' then
      insert into push_outbox (target, buyer_id, title, body, url)
      values ('buyer', new.id, '매수 등록이 반영됐어요', public.eok(new.price) || ' 희망으로 ' || to_char(new.expires_at at time zone 'Asia/Seoul', 'FMMM"월" FMDD"일"') || '까지 대기 목록에 올라가요.', u);
      select min(price) into v_low from listings where complex_id = new.complex_id and size_key = new.size_key and status = 'approved' and expires_at > now();
      if v_low is not null then
        insert into push_outbox (target, listing_id, title, body, url)
        select 'owner', id, '매수 대기자가 생겼어요', '등록하신 평형에 매수를 기다리는 분이 있어요. 부리핑이 연락드릴 수 있어요.', '/?my=' || id
        from listings where complex_id = new.complex_id and size_key = new.size_key and status = 'approved' and expires_at > now();
        if v_low <= new.price then
          insert into push_outbox (target, title, body, url) values ('admin', '가격이 맞는 매수·매도가 있어요', '매도 ' || public.eok(v_low) || ' · 매수 희망 ' || public.eok(new.price), '/?admin=1');
          insert into push_outbox (target, buyer_id, title, body, url) values ('buyer', new.id, '희망가에 맞는 매물이 있어요', public.eok(v_low) || ' 매물이 올라와 있어요. 눌러서 확인해 보세요.', '/?d=' || new.complex_id || '-' || new.size_key);
        end if;
      end if;
    elsif old.status = 'pending' and new.status = 'rejected' then
      insert into push_outbox (target, buyer_id, title, body, url) values ('buyer', new.id, '매수 등록이 반려됐어요', '사유: ' || coalesce(new.reject_reason, '확인이 어려웠어요'), u);
    elsif old.status = 'approved' and new.status = 'expired' then
      insert into push_outbox (target, buyer_id, title, body, url) values ('buyer', new.id, '매수 등록 기간이 끝났어요', '2주 안에는 눌러서 4주 더 올릴 수 있어요.', u);
    else return new; end if;
  else return new; end if;
  perform public.push_kick();
  return new;
end $$;
drop trigger if exists buyers_push_ins on public.buyers;
create trigger buyers_push_ins after insert on public.buyers for each row execute function public.buyers_push();
drop trigger if exists buyers_push_upd on public.buyers;
create trigger buyers_push_upd after update of status on public.buyers for each row execute function public.buyers_push();

-- 매도 매물이 승인되면: 희망가가 맞는 매수 대기자와 관리자에게 알림
create or replace function public.listings_match() returns trigger
language plpgsql security definer set search_path = public as $$
declare v_n int;
begin
  if old.status = 'pending' and new.status = 'approved' then
    with m as (
      insert into push_outbox (target, buyer_id, title, body, url)
      select 'buyer', b.id, '희망가에 맞는 매물이 올라왔어요', public.eok(new.price) || ' 매물이 등록됐어요. 눌러서 확인해 보세요.', '/?d=' || new.complex_id || '-' || new.size_key
      from buyers b where b.complex_id = new.complex_id and b.size_key = new.size_key and b.status = 'approved' and b.expires_at > now() and b.price >= new.price
      returning 1)
    select count(*) into v_n from m;
    if v_n > 0 then
      insert into push_outbox (target, title, body, url) values ('admin', '가격이 맞는 매수·매도가 있어요', '매도 ' || public.eok(new.price) || ' · 매수 대기 ' || v_n || '명', '/?admin=1');
      perform public.push_kick();
    end if;
  end if;
  return new;
end $$;
drop trigger if exists listings_match_upd on public.listings;
create trigger listings_match_upd after update of status on public.listings for each row execute function public.listings_match();

-- 하루 한 번 정리에 매수 등록 추가: 기한 만료, 만료 5일 전 알림, 종료 30일 뒤 삭제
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
  perform public.push_kick();
end $$;

revoke all on function public.push_daily(), public.buyers_push(), public.listings_match(), public.buyers_closed() from public, anon, authenticated;
revoke all on function public.submit_buyer(text,text,numeric,text,text,text,text,text,jsonb), public.my_buyer(uuid,uuid), public.extend_buyer(uuid,uuid), public.withdraw_buyer(uuid,uuid), public.set_buyer_push(uuid,uuid,jsonb), public.admin_decide_buyer(uuid,boolean,text), public.buyer_stats() from public;
grant execute on function public.submit_buyer(text,text,numeric,text,text,text,text,text,jsonb), public.my_buyer(uuid,uuid), public.extend_buyer(uuid,uuid), public.withdraw_buyer(uuid,uuid), public.set_buyer_push(uuid,uuid,jsonb), public.buyer_stats() to anon, authenticated;
grant execute on function public.admin_decide_buyer(uuid,boolean,text) to authenticated;

select '매수 등록 설정 완료' as result;
