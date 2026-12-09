-- 부리핑 회원 (08 다음에 실행. 여러 번 실행해도 안전)
-- 매물 등록·매수 등록·상담(중개)의뢰·매물 호가 알림은 로그인한 회원만. 등록 건을 계정에 묶어 다른 기기에서도 보이게 함
alter table public.listings   add column if not exists user_id uuid references auth.users(id) on delete set null;
alter table public.buyers     add column if not exists user_id uuid references auth.users(id) on delete set null;
alter table public.consults   add column if not exists user_id uuid references auth.users(id) on delete set null;
alter table public.ask_alerts add column if not exists user_id uuid references auth.users(id) on delete cascade;
create index if not exists listings_user on public.listings (user_id);
create index if not exists buyers_user on public.buyers (user_id);

-- 접수할 때 로그인 여부를 확인하고 계정을 기록
create or replace function public.require_login() returns trigger
language plpgsql security definer set search_path = public as $$
begin
  if auth.uid() is null then raise exception '로그인이 필요해요'; end if;
  new.user_id := auth.uid();
  return new;
end $$;
drop trigger if exists listings_login on public.listings;
create trigger listings_login before insert on public.listings for each row execute function public.require_login();
drop trigger if exists buyers_login on public.buyers;
create trigger buyers_login before insert on public.buyers for each row execute function public.require_login();
drop trigger if exists consults_login on public.consults;
create trigger consults_login before insert on public.consults for each row execute function public.require_login();
drop trigger if exists ask_alerts_login on public.ask_alerts;
create trigger ask_alerts_login before insert on public.ask_alerts for each row execute function public.require_login();

-- 로그인 전에 이 기기에서 등록해 둔 건을 계정으로 옮김 (등록 때 받은 열쇠가 맞는 것만)
create or replace function public.claim_items(p_listings jsonb, p_buyers jsonb) returns void
language plpgsql security definer set search_path = public as $$
begin
  if auth.uid() is null then raise exception '로그인이 필요해요'; end if;
  update listings l set user_id = auth.uid() from listing_private p, jsonb_array_elements(coalesce(p_listings,'[]'::jsonb)) x
   where p.listing_id = l.id and l.user_id is null and l.id::text = x->>'id' and p.owner_token::text = x->>'token';
  update buyers b set user_id = auth.uid() from buyer_private p, jsonb_array_elements(coalesce(p_buyers,'[]'::jsonb)) x
   where p.buyer_id = b.id and b.user_id is null and b.id::text = x->>'id' and p.token::text = x->>'token';
end $$;

-- 내 계정으로 등록한 매물·매수 등록 (다른 기기에서 로그인했을 때 불러옴)
create or replace function public.my_account_items() returns json
language sql stable security definer set search_path = public as $$
  select json_build_object(
    'listings', coalesce((select json_agg(json_build_object('id', l.id, 'token', p.owner_token, 'key', l.complex_id || '|' || l.size_key, 'price', l.price, 'created_at', l.created_at,
        'status', case when l.status = 'approved' and l.expires_at <= now() then 'expired' else l.status end))
      from listings l join listing_private p on p.listing_id = l.id where l.user_id = auth.uid() and l.status <> 'withdrawn'), '[]'::json),
    'buyers', coalesce((select json_agg(json_build_object('id', b.id, 'token', p.token, 'key', b.complex_id || '|' || b.size_key, 'price', b.price, 'created_at', b.created_at,
        'status', case when b.status = 'approved' and b.expires_at <= now() then 'expired' else b.status end))
      from buyers b join buyer_private p on p.buyer_id = b.id where b.user_id = auth.uid() and b.status <> 'withdrawn'), '[]'::json))
$$;

-- 회원 탈퇴: 매수 등록·호가 알림 조건은 바로 삭제, 매물은 내린 뒤 사진과 함께 삭제되도록 표시, 계정 삭제
create or replace function public.delete_my_account() returns void
language plpgsql security definer set search_path = public as $$
declare v uuid := auth.uid();
begin
  if v is null then raise exception '로그인이 필요해요'; end if;
  if exists (select 1 from admins where user_id = v) then raise exception '관리자 계정은 여기에서 탈퇴할 수 없어요'; end if;
  delete from buyers where user_id = v;
  delete from ask_alerts where user_id = v;
  update listings set status = 'withdrawn' where user_id = v and status in ('pending','approved');
  update listings set closed_at = now() - interval '31 days' where user_id = v;   -- 다음 정리 때 사진 파일과 함께 삭제
  delete from push_subs where user_id = v;
  delete from auth.users where id = v;
  perform public.push_kick();
end $$;

revoke all on function public.claim_items(jsonb, jsonb), public.my_account_items(), public.delete_my_account(), public.require_login() from public, anon;
grant execute on function public.claim_items(jsonb, jsonb), public.my_account_items(), public.delete_my_account() to authenticated;

select '회원 설정 완료' as result;
