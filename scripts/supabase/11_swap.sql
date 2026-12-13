-- 매도·매수 등록: 갈아타기 정보 (관리자만 볼 수 있는 비공개 칸에 저장)
-- Supabase SQL Editor에서 한 번 실행한다. 여러 번 실행해도 안전하다. (10_urgent.sql을 먼저 실행해 둘 것)

alter table public.listings add column if not exists urgent boolean not null default false;
alter table public.listing_private add column if not exists swap jsonb;
alter table public.buyer_private add column if not exists swap jsonb;

-- 매도 등록: 급매 여부 + 갈아타기 정보를 함께 받는다. 기존 함수(14개 인자)를 불러 등록한 뒤 덧붙인다.
create or replace function public.submit_listing(
  p_complex text, p_size text, p_price numeric, p_dong text, p_ho int,
  p_lease_dep numeric, p_lease_rent int, p_repair text, p_closing text,
  p_photos jsonb, p_name text, p_phone text, p_deed text, p_push jsonb,
  p_urgent boolean, p_swap jsonb
) returns json language plpgsql security definer set search_path = public as $$
declare r json;
begin
  if p_swap is not null and length(p_swap::text) > 3000 then raise exception '갈아타기 내용이 너무 길어요'; end if;
  r := public.submit_listing(p_complex, p_size, p_price, p_dong, p_ho, p_lease_dep, p_lease_rent,
                             p_repair, p_closing, p_photos, p_name, p_phone, p_deed, p_push);
  if coalesce(p_urgent, false) then
    update listings set urgent = true where id = (r->>'id')::uuid;
  end if;
  if p_swap is not null then
    update listing_private set swap = p_swap where listing_id = (r->>'id')::uuid;
  end if;
  return r;
end $$;
revoke all on function public.submit_listing(text,text,numeric,text,int,numeric,int,text,text,jsonb,text,text,text,jsonb,boolean,jsonb) from public;
grant execute on function public.submit_listing(text,text,numeric,text,int,numeric,int,text,text,jsonb,text,text,text,jsonb,boolean,jsonb) to anon, authenticated;

-- 매수 등록: 갈아타기 정보를 함께 받는다.
create or replace function public.submit_buyer(
  p_complex text, p_size text, p_price numeric, p_dong text, p_ho text, p_move text, p_name text, p_phone text, p_push jsonb,
  p_swap jsonb
) returns json language plpgsql security definer set search_path = public as $$
declare r json;
begin
  if p_swap is not null and length(p_swap::text) > 3000 then raise exception '갈아타기 내용이 너무 길어요'; end if;
  r := public.submit_buyer(p_complex, p_size, p_price, p_dong, p_ho, p_move, p_name, p_phone, p_push);
  if p_swap is not null then
    update buyer_private set swap = p_swap where buyer_id = (r->>'id')::uuid;
  end if;
  return r;
end $$;
revoke all on function public.submit_buyer(text,text,numeric,text,text,text,text,text,jsonb,jsonb) from public;
grant execute on function public.submit_buyer(text,text,numeric,text,text,text,text,text,jsonb,jsonb) to anon, authenticated;

notify pgrst, 'reload schema';
