-- 20. 업체 광고: 인테리어·법무사·세무사·이사 업체를 '업체' 탭과 단지 화면에 싣는다.
-- Supabase 대시보드 > SQL Editor 에 통째로 붙여 넣고 Run 하세요. 여러 번 실행해도 괜찮습니다.
-- 광고 신청은 기존 상담 접수(submit_consult)로 들어오고, 관리자가 확인한 뒤 관리 앱에서 직접 올린다.
create table if not exists public.vendors (
  id uuid primary key default gen_random_uuid(),
  created_at timestamptz not null default now(),
  status text not null default 'off' check (status in ('live','off')),
  cat   text not null check (cat in ('interior','legal','tax','move')),
  name  text not null,
  area  text,                 -- 활동 지역(보여 주는 글자)
  intro text,                 -- 한두 줄 소개
  price text,                 -- 대표 가격·조건 한 줄
  phone text not null,        -- 누르면 바로 전화가 걸리는 번호
  plan  text not null default 'b' check (plan in ('b','t','d')),   -- b 기본 · t 상단 고정 · d 단지 화면 노출(상단 고정 포함)
  rgs   text[] not null default '{}',   -- 단지 화면에 노출할 시·군·구 코드(plan d). 비어 있으면 노출하지 않는다
  until date,                 -- 게시 종료일(이 날까지 보인다). 비어 있으면 기한 없음
  memo  text                  -- 관리자 메모(입금 확인 등). 방문자에게 나가지 않는다
);
alter table public.vendors enable row level security;
drop policy if exists vendors_admin on public.vendors;
create policy vendors_admin on public.vendors for all to authenticated using (public.is_admin()) with check (public.is_admin());

-- 방문자용: 게시 중이고 기한이 남은 업체만, 공개 항목만 돌려준다(메모는 빠진다)
create or replace function public.vendors_public() returns json
language sql stable security definer set search_path = public as $$
  select coalesce(json_agg(json_build_object('id', id, 'cat', cat, 'name', name, 'area', area, 'intro', intro,
           'price', price, 'phone', phone, 'plan', plan, 'rgs', rgs) order by (plan <> 'b') desc, created_at), '[]'::json)
  from vendors
  where status = 'live' and (until is null or until >= (now() at time zone 'Asia/Seoul')::date);
$$;
revoke all on function public.vendors_public() from public;
grant execute on function public.vendors_public() to anon, authenticated;

notify pgrst, 'reload schema';
select '업체 광고 설정 완료' as result;
