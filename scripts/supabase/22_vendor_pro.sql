-- 22. 세무사·법무사 광고 표시: 등록 자격사 성명, 자격등록번호, 주요 취급 업무(선택형).
-- 이 두 분야는 가격·조건 한 줄과 자유 소개를 서버에서 비우고, 성명·등록번호·소재지가 없으면 게시를 막는다.
-- Supabase 대시보드 > SQL Editor 에 통째로 붙여 넣고 Run 하세요. 여러 번 실행해도 괜찮습니다. (21번 다음에 실행)
alter table public.vendors add column if not exists rep   text;                        -- 등록 세무사·법무사 성명(공개)
alter table public.vendors add column if not exists licno text;                        -- 자격등록번호(공개)
alter table public.vendors add column if not exists works text[] not null default '{}';   -- 주요 취급 업무(정해진 목록에서 고른 것만)

create or replace function public.vendors_guard() returns trigger
language plpgsql set search_path = public as $$
declare ok text[];
begin
  if new.cat in ('tax','legal') then
    new.price := null; new.intro := null; new.about := null;   -- 보수·자유 문구는 싣지 않는다
    ok := case new.cat
      when 'tax'   then array['양도소득세','취득세','증여세','상속세','종합소득세','부가가치세','재산세·종합부동산세','법인세','기장·세무조정']
      else              array['소유권이전등기','근저당권 설정·말소','상속등기','증여등기','전세권·임차권 등기','법인등기','경매·공매 신청 서류','공탁 서류'] end;
    new.works := coalesce((select array_agg(w) from unnest(coalesce(new.works,'{}')) w where w = any(ok)), '{}');
    if new.status = 'live' and (coalesce(btrim(new.rep),'') = '' or coalesce(btrim(new.licno),'') = '' or coalesce(btrim(new.addr),'') = '') then
      raise exception '세무사·법무사는 등록 자격사 성명, 자격등록번호, 소재지를 모두 적어야 게시할 수 있어요';
    end if;
  else
    new.works := '{}';
  end if;
  return new;
end $$;
drop trigger if exists vendors_guard on public.vendors;
create trigger vendors_guard before insert or update on public.vendors for each row execute function public.vendors_guard();

create or replace function public.vendors_public() returns json
language sql stable security definer set search_path = public as $$
  select coalesce(json_agg(json_build_object('id', id, 'cat', cat, 'name', name, 'area', area, 'intro', intro,
           'price', price, 'phone', phone, 'plan', plan, 'rgs', rgs,
           'about', about, 'hours', hours, 'addr', addr, 'bizno', bizno, 'link', link, 'photos', photos,
           'rep', rep, 'licno', licno, 'works', works)
           order by (plan <> 'b') desc, created_at), '[]'::json)
  from vendors
  where status = 'live' and (until is null or until >= (now() at time zone 'Asia/Seoul')::date);
$$;
revoke all on function public.vendors_public() from public;
grant execute on function public.vendors_public() to anon, authenticated;

notify pgrst, 'reload schema';
select '세무사·법무사 표시 설정 완료' as result;
