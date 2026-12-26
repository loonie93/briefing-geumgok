-- 21. 업체 상세 화면: 사진, 자세한 소개, 영업시간, 사업장 주소, 사업자등록번호, 홈페이지 링크.
-- Supabase 대시보드 > SQL Editor 에 통째로 붙여 넣고 Run 하세요. 여러 번 실행해도 괜찮습니다.
-- 먼저 20_vendors.sql 이 실행돼 있어야 합니다.
alter table public.vendors add column if not exists about  text;                       -- 자세한 소개(여러 줄)
alter table public.vendors add column if not exists hours  text;                       -- 영업시간
alter table public.vendors add column if not exists addr   text;                       -- 사업장 주소(공개)
alter table public.vendors add column if not exists bizno  text;                       -- 사업자등록번호(공개)
alter table public.vendors add column if not exists link   text;                       -- 홈페이지·블로그 주소
alter table public.vendors add column if not exists photos text[] not null default '{}';  -- 사진 파일 경로(상품별 5·10·20장)

-- 업체 사진 보관함(공개 읽기). 올리고 지우는 것은 관리자만.
insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types) values
  ('vendor-photos', 'vendor-photos', true, 3145728, array['image/jpeg','image/png','image/webp'])
on conflict (id) do nothing;
drop policy if exists bp_vphotos_insert on storage.objects;
create policy bp_vphotos_insert on storage.objects for insert to authenticated with check (bucket_id = 'vendor-photos' and public.is_admin());
drop policy if exists bp_vphotos_delete on storage.objects;
create policy bp_vphotos_delete on storage.objects for delete to authenticated using (bucket_id = 'vendor-photos' and public.is_admin());

-- 방문자용: 게시 중이고 기한이 남은 업체만, 공개 항목만 돌려준다(메모는 빠진다)
create or replace function public.vendors_public() returns json
language sql stable security definer set search_path = public as $$
  select coalesce(json_agg(json_build_object('id', id, 'cat', cat, 'name', name, 'area', area, 'intro', intro,
           'price', price, 'phone', phone, 'plan', plan, 'rgs', rgs,
           'about', about, 'hours', hours, 'addr', addr, 'bizno', bizno, 'link', link, 'photos', photos)
           order by (plan <> 'b') desc, created_at), '[]'::json)
  from vendors
  where status = 'live' and (until is null or until >= (now() at time zone 'Asia/Seoul')::date);
$$;
revoke all on function public.vendors_public() from public;
grant execute on function public.vendors_public() to anon, authenticated;

notify pgrst, 'reload schema';
select '업체 상세 화면 설정 완료' as result;
