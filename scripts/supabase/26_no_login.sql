-- 가입 없는 정식 매물·매수 등록 (09 다음 아무 때나 실행. 여러 번 실행해도 안전)
-- 매물 등록·매수 등록을 로그인 없이 받는다. 로그인한 사람이 등록하면 지금처럼 계정에 묶인다.
-- 수정·연장·내리기는 등록 때 받은 열쇠로 하므로 그대로다. 상담·매물 알림 쪽은 건드리지 않는다.
create or replace function public.tag_user() returns trigger
language plpgsql security definer set search_path = public as $$
begin
  new.user_id := auth.uid();   -- 로그인하지 않았으면 비워 둔다
  return new;
end $$;
drop trigger if exists listings_login on public.listings;
create trigger listings_login before insert on public.listings for each row execute function public.tag_user();
drop trigger if exists buyers_login on public.buyers;
create trigger buyers_login before insert on public.buyers for each row execute function public.tag_user();
