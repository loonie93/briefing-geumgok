-- 18. 매물 표시·광고 필수 항목(총 층수·입주 가능일·방 수·욕실 수·방향·관리비)을 매물에 함께 저장한다.
-- Supabase 대시보드 > SQL Editor 에 통째로 붙여 넣고 Run 하세요. 여러 번 실행해도 괜찮습니다.
-- extra 예: {"tf":20,"dir":"남향","rm":3,"bt":2,"mv":"즉시 입주","mf":25,"mn":"일반관리·청소·승강기"}
alter table public.listings add column if not exists extra jsonb;

create or replace function public.submit_listing(
  p_complex text, p_size text, p_price numeric, p_dong text, p_ho int,
  p_lease_dep numeric, p_lease_rent int, p_repair text, p_closing text,
  p_photos jsonb, p_name text, p_phone text, p_deed text, p_push jsonb,
  p_urgent boolean, p_swap jsonb, p_extra jsonb
) returns json language plpgsql security definer set search_path = public as $$
declare r json;
begin
  if p_extra is not null and (jsonb_typeof(p_extra) <> 'object' or length(p_extra::text) > 1000) then
    raise exception '매물 표시 정보가 올바르지 않아요';
  end if;
  r := public.submit_listing(p_complex, p_size, p_price, p_dong, p_ho, p_lease_dep, p_lease_rent,
                             p_repair, p_closing, p_photos, p_name, p_phone, p_deed, p_push, p_urgent, p_swap);
  if p_extra is not null then
    update listings set extra = p_extra where id = (r->>'id')::uuid;
  end if;
  return r;
end $$;
revoke all on function public.submit_listing(text,text,numeric,text,int,numeric,int,text,text,jsonb,text,text,text,jsonb,boolean,jsonb,jsonb) from public;
grant execute on function public.submit_listing(text,text,numeric,text,int,numeric,int,text,text,jsonb,text,text,text,jsonb,boolean,jsonb,jsonb) to anon, authenticated;

notify pgrst, 'reload schema';
