-- 매도 등록: 급매 표시
-- Supabase SQL Editor에서 한 번 실행한다. 여러 번 실행해도 안전하다.

-- 1) 매물에 급매 여부 칸 추가 (기존 매물은 모두 false)
alter table public.listings add column if not exists urgent boolean not null default false;

-- 2) 급매 여부를 함께 받는 등록 함수. 기존 submit_listing(14개 인자)은 그대로 두고,
--    그 함수를 불러 등록한 다음 급매 표시만 더한다.
create or replace function public.submit_listing(
  p_complex text, p_size text, p_price numeric, p_dong text, p_ho int,
  p_lease_dep numeric, p_lease_rent int, p_repair text, p_closing text,
  p_photos jsonb, p_name text, p_phone text, p_deed text, p_push jsonb,
  p_urgent boolean
) returns json language plpgsql security definer set search_path = public as $$
declare r json;
begin
  r := public.submit_listing(p_complex, p_size, p_price, p_dong, p_ho, p_lease_dep, p_lease_rent,
                             p_repair, p_closing, p_photos, p_name, p_phone, p_deed, p_push);
  if coalesce(p_urgent, false) then
    update listings set urgent = true where id = (r->>'id')::uuid;
  end if;
  return r;
end $$;

revoke all on function public.submit_listing(text,text,numeric,text,int,numeric,int,text,text,jsonb,text,text,text,jsonb,boolean) from public;
grant execute on function public.submit_listing(text,text,numeric,text,int,numeric,int,text,text,jsonb,text,text,text,jsonb,boolean) to anon, authenticated;

-- 3) 관리자가 급매 표시를 켜고 끌 수 있게 (승인 화면에서 사용)
create or replace function public.set_listing_urgent(p_id uuid, p_urgent boolean) returns void
language plpgsql security definer set search_path = public as $$
begin
  if not public.is_admin() then raise exception '권한이 없어요'; end if;
  update listings set urgent = coalesce(p_urgent, false) where id = p_id;
end $$;
revoke all on function public.set_listing_urgent(uuid, boolean) from public;
grant execute on function public.set_listing_urgent(uuid, boolean) to authenticated;

notify pgrst, 'reload schema';
