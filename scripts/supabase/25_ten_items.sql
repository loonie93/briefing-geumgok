-- 25. 매물 상세(호가·동·층) 비공개 보관: 매주 수집 때 평형마다 낮은 호가 8건을 관리자만 볼 수 있는 표에 넣는다.
-- 공개 사이트 파일(index.html)에는 여전히 넣지 않는다. 관리 앱 매칭 탭에서 줄을 펼칠 때만 관리자 로그인으로 읽는다.
-- Supabase 대시보드 > SQL Editor 에 통째로 붙여 넣고 Run 하세요. 여러 번 실행해도 괜찮습니다(확인 코드는 처음 한 번만 만들어집니다).
create table if not exists public.ten_items (
  week  date not null,           -- 그 주 월요일
  key   text not null,           -- 단지ID|평형키
  n     int  not null default 0, -- 그 주 전체 매물 수
  items jsonb not null default '[]',  -- 낮은 호가부터 8건 [[억, 동, 층], ...]
  updated_at timestamptz not null default now(),
  primary key (week, key)
);
alter table public.ten_items enable row level security;
drop policy if exists ten_items_admin on public.ten_items;
create policy ten_items_admin on public.ten_items for select to authenticated using (public.is_admin());
revoke all on public.ten_items from anon;
grant select on public.ten_items to authenticated;

-- 수집기(GitHub Actions)가 쓰는 확인 코드. 이 표는 누구도 직접 읽을 수 없다(아래 함수만 읽는다).
create table if not exists public.app_secrets (k text primary key, v text not null);
alter table public.app_secrets enable row level security;
revoke all on public.app_secrets from anon, authenticated;
insert into public.app_secrets (k, v)
  values ('ten_ingest', replace(gen_random_uuid()::text || gen_random_uuid()::text, '-', ''))
  on conflict (k) do nothing;

-- 수집기가 부르는 함수: 확인 코드가 맞을 때만 그 주 자료를 넣고, 8주가 지난 자료는 지운다.
create or replace function public.ten_ingest(p_token text, p_week date, p_rows jsonb) returns int
language plpgsql security definer set search_path = public as $$
declare n int;
begin
  if p_token is null or length(p_token) < 32 or p_token <> (select v from app_secrets where k = 'ten_ingest') then
    raise exception '확인 코드가 맞지 않아요';
  end if;
  if p_week is null or jsonb_typeof(p_rows) <> 'array' or jsonb_array_length(p_rows) > 2000 then
    raise exception '자료 형식이 맞지 않아요';
  end if;
  insert into ten_items (week, key, n, items, updated_at)
    select p_week, left(r->>'key', 60), coalesce((r->>'n')::int, 0), coalesce(r->'items', '[]'::jsonb), now()
    from jsonb_array_elements(p_rows) r
    where r->>'key' ~ '^[a-z0-9]+\|[0-9]+$' and jsonb_typeof(r->'items') = 'array' and jsonb_array_length(r->'items') <= 8
  on conflict (week, key) do update set n = excluded.n, items = excluded.items, updated_at = now();
  get diagnostics n = row_count;
  delete from ten_items where week < p_week - 56;
  return n;
end $$;
revoke all on function public.ten_ingest(text, date, jsonb) from public;
grant execute on function public.ten_ingest(text, date, jsonb) to anon, authenticated;

notify pgrst, 'reload schema';
-- 아래에 나오는 값을 GitHub 저장소 Settings > Secrets and variables > Actions 에 TEN_INGEST_TOKEN 이라는 이름으로 넣으세요.
select v as "TEN_INGEST_TOKEN (GitHub 시크릿에 넣을 값)" from public.app_secrets where k = 'ten_ingest';
