-- 부리핑 서버 설정 (Supabase SQL Editor 에 전체를 붙여넣고 Run)
-- 여러 번 실행해도 안전합니다.

create extension if not exists pgcrypto;

-- 1) 관리자 ---------------------------------------------------------------
create table if not exists public.admins (
  user_id    uuid primary key references auth.users(id) on delete cascade,
  created_at timestamptz not null default now()
);
alter table public.admins enable row level security;
drop policy if exists admins_self on public.admins;
create policy admins_self on public.admins for select to authenticated using (user_id = auth.uid());

create or replace function public.is_admin() returns boolean
language sql stable security definer set search_path = public as $$
  select exists (select 1 from public.admins where user_id = auth.uid())
$$;

-- 2) 관리자가 고친 매물 호가 (모든 이용자에게 적용) ------------------------
create table if not exists public.ask_overrides (
  key        text primary key,              -- '단지ID|평형키'
  lo         numeric not null check (lo > 0),
  hi         numeric not null check (hi >= lo),
  n          int     not null default 0,
  week       date    not null,              -- 적용 주(월요일). 다음 주 자료가 들어오면 자동으로 효력이 끝남
  updated_at timestamptz not null default now()
);
alter table public.ask_overrides enable row level security;
drop policy if exists ask_read on public.ask_overrides;
create policy ask_read on public.ask_overrides for select to anon, authenticated using (true);
drop policy if exists ask_admin on public.ask_overrides;
create policy ask_admin on public.ask_overrides for all to authenticated using (public.is_admin()) with check (public.is_admin());

-- 3) 소유자 등록 매물: 공개되는 정보 ---------------------------------------
create table if not exists public.listings (
  id            uuid primary key default gen_random_uuid(),
  created_at    timestamptz not null default now(),
  complex_id    text    not null,
  size_key      text    not null,
  price         numeric not null check (price > 0 and price <= 300),   -- 억
  dong          text    not null,
  floor         int     not null,
  lease_dep     numeric,                                               -- 세안고 보증금(억), 없으면 null
  lease_rent    int,                                                   -- 월세(만원)
  repair        text    not null check (repair  in ('기본','부분수리','올수리')),
  closing       text    not null check (closing in ('2개월 이내','3개월 이내','6개월 이내')),
  photos        jsonb   not null default '{}'::jsonb,                  -- {"0":"경로", ...} 거실·주방·방1~3·화장실1~2
  status        text    not null default 'pending' check (status in ('pending','approved','rejected','expired','withdrawn')),
  reject_reason text,
  approved_at   timestamptz,
  expires_at    timestamptz,
  extended      int     not null default 0
);
create index if not exists listings_pub on public.listings (status, expires_at);
alter table public.listings enable row level security;
drop policy if exists listings_public on public.listings;
create policy listings_public on public.listings for select to anon, authenticated
  using (status = 'approved' and expires_at > now());
drop policy if exists listings_admin on public.listings;
create policy listings_admin on public.listings for all to authenticated using (public.is_admin()) with check (public.is_admin());

-- 4) 소유자 등록 매물: 공개되지 않는 정보 (관리자만) ------------------------
create table if not exists public.listing_private (
  listing_id  uuid primary key references public.listings(id) on delete cascade,
  ho          int  not null,
  owner_name  text not null,
  phone       text not null,
  deed_path   text,                               -- 등기권리증 사진 경로. 승인·반려 직후 지움
  owner_token uuid not null default gen_random_uuid(),  -- 소유자가 자기 매물을 확인·연장·내릴 때 쓰는 열쇠
  push_sub    jsonb                               -- 소유자 기기의 알림 주소
);
alter table public.listing_private enable row level security;
drop policy if exists lp_admin on public.listing_private;
create policy lp_admin on public.listing_private for all to authenticated using (public.is_admin()) with check (public.is_admin());

-- 5) 알림 받을 기기 (관리자) ------------------------------------------------
create table if not exists public.push_subs (
  endpoint   text primary key,
  sub        jsonb not null,
  user_id    uuid  not null references auth.users(id) on delete cascade,
  created_at timestamptz not null default now()
);
alter table public.push_subs enable row level security;
drop policy if exists push_own on public.push_subs;
create policy push_own on public.push_subs for all to authenticated using (user_id = auth.uid()) with check (user_id = auth.uid());

-- 6) 등록 신청 (로그인 없이 호출) -------------------------------------------
create or replace function public.submit_listing(
  p_complex text, p_size text, p_price numeric, p_dong text, p_ho int,
  p_lease_dep numeric, p_lease_rent int, p_repair text, p_closing text,
  p_photos jsonb, p_name text, p_phone text, p_deed text, p_push jsonb
) returns json language plpgsql security definer set search_path = public as $$
declare v_id uuid; v_tok uuid; v_phone text := regexp_replace(coalesce(p_phone,''), '[^0-9]', '', 'g');
begin
  if v_phone !~ '^01[0-9]{8,9}$' then raise exception '휴대폰번호를 확인해 주세요'; end if;
  if coalesce(trim(p_name),'') = '' or p_deed is null then raise exception '소유자 이름과 등기권리증 사진이 필요해요'; end if;
  if p_ho is null or p_ho <= 0 then raise exception '호수를 확인해 주세요'; end if;
  if (select count(*) from listing_private lp join listings l on l.id = lp.listing_id
       where lp.phone = v_phone and l.status = 'pending') >= 3 then
    raise exception '확인을 기다리는 신청이 이미 있어요';
  end if;
  insert into listings (complex_id, size_key, price, dong, floor, lease_dep, lease_rent, repair, closing, photos)
  values (p_complex, p_size, p_price, trim(p_dong), greatest(p_ho / 100, 1), p_lease_dep, p_lease_rent, p_repair, p_closing, coalesce(p_photos, '{}'::jsonb))
  returning id into v_id;
  insert into listing_private (listing_id, ho, owner_name, phone, deed_path, push_sub)
  values (v_id, p_ho, trim(p_name), v_phone, p_deed, p_push)
  returning owner_token into v_tok;
  return json_build_object('id', v_id, 'token', v_tok);
end $$;

-- 7) 소유자 본인 확인·연장·내림 (등록 때 받은 열쇠로) -----------------------
create or replace function public.my_listing(p_id uuid, p_token uuid) returns json
language sql stable security definer set search_path = public as $$
  select json_build_object('id', l.id, 'status', case when l.status = 'approved' and l.expires_at <= now() then 'expired' else l.status end,
                           'price', l.price, 'reject_reason', l.reject_reason, 'approved_at', l.approved_at, 'expires_at', l.expires_at)
  from listings l join listing_private p on p.listing_id = l.id
  where l.id = p_id and p.owner_token = p_token
$$;

create or replace function public.extend_listing(p_id uuid, p_token uuid) returns timestamptz
language plpgsql security definer set search_path = public as $$
declare v timestamptz;
begin
  update listings l set expires_at = greatest(l.expires_at, now()) + interval '28 days', status = 'approved', extended = l.extended + 1
  from listing_private p
  where p.listing_id = l.id and l.id = p_id and p.owner_token = p_token
    and l.status in ('approved','expired') and l.approved_at is not null
    and l.expires_at - now() <= interval '5 days'          -- 만료 5일 전부터 연장 가능
    and now() - l.expires_at <= interval '14 days'         -- 내려간 뒤 2주까지는 다시 올릴 수 있음
  returning l.expires_at into v;
  if v is null then raise exception '지금은 연장할 수 없어요'; end if;
  return v;
end $$;

create or replace function public.withdraw_listing(p_id uuid, p_token uuid) returns void
language plpgsql security definer set search_path = public as $$
begin
  update listings l set status = 'withdrawn' from listing_private p
  where p.listing_id = l.id and l.id = p_id and p.owner_token = p_token and l.status in ('pending','approved');
end $$;

-- 8) 관리자 승인·반려 -------------------------------------------------------
create or replace function public.admin_decide(p_id uuid, p_ok boolean, p_reason text default null) returns void
language plpgsql security definer set search_path = public as $$
begin
  if not public.is_admin() then raise exception '관리자만 할 수 있어요'; end if;
  if p_ok then
    update listings set status = 'approved', approved_at = now(), expires_at = now() + interval '28 days', reject_reason = null
    where id = p_id and status = 'pending';
  else
    update listings set status = 'rejected', reject_reason = nullif(trim(coalesce(p_reason,'')), '') where id = p_id and status = 'pending';
  end if;
  update listing_private set deed_path = null where listing_id = p_id;   -- 사진 파일은 관리자 화면에서 함께 지움
end $$;

revoke all on function public.submit_listing(text,text,numeric,text,int,numeric,int,text,text,jsonb,text,text,text,jsonb) from public;
revoke all on function public.my_listing(uuid,uuid), public.extend_listing(uuid,uuid), public.withdraw_listing(uuid,uuid), public.admin_decide(uuid,boolean,text) from public;
grant execute on function public.submit_listing(text,text,numeric,text,int,numeric,int,text,text,jsonb,text,text,text,jsonb) to anon, authenticated;
grant execute on function public.my_listing(uuid,uuid), public.extend_listing(uuid,uuid), public.withdraw_listing(uuid,uuid) to anon, authenticated;
grant execute on function public.admin_decide(uuid,boolean,text) to authenticated;
grant execute on function public.is_admin() to anon, authenticated;

-- 9) 사진 보관함 ------------------------------------------------------------
insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types) values
  ('listing-photos', 'listing-photos', true,  3145728, array['image/jpeg','image/png','image/webp']),   -- 매물 사진(공개)
  ('deeds',          'deeds',          false, 5242880, array['image/jpeg','image/png','image/webp'])    -- 등기권리증(비공개)
on conflict (id) do nothing;

drop policy if exists bp_photos_insert on storage.objects;
create policy bp_photos_insert on storage.objects for insert to anon, authenticated with check (bucket_id = 'listing-photos');
drop policy if exists bp_photos_admin on storage.objects;
create policy bp_photos_admin on storage.objects for delete to authenticated using (bucket_id = 'listing-photos' and public.is_admin());
drop policy if exists bp_deeds_insert on storage.objects;
create policy bp_deeds_insert on storage.objects for insert to anon, authenticated with check (bucket_id = 'deeds');
drop policy if exists bp_deeds_read on storage.objects;
create policy bp_deeds_read on storage.objects for select to authenticated using (bucket_id = 'deeds' and public.is_admin());
drop policy if exists bp_deeds_delete on storage.objects;
create policy bp_deeds_delete on storage.objects for delete to authenticated using (bucket_id = 'deeds' and public.is_admin());

-- 10) 표 접근 권한 (새 프로젝트는 자동으로 주어지지 않음. 실제 범위는 위의 행 단위 규칙이 제한) ----
grant usage on schema public to anon, authenticated;
grant select on public.listings, public.ask_overrides to anon, authenticated;
grant insert, update, delete on public.listings, public.ask_overrides to authenticated;
grant select, insert, update, delete on public.listing_private, public.push_subs to authenticated;
grant select on public.admins to authenticated;

select '설정 완료' as result;
