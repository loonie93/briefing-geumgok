-- 26. 매물 주별 요약(평형별 최저·최고·건수 등)을 공개 사이트 파일에서 빼서 관리자만 읽는 표로 옮긴다.
-- 수집기는 25번에서 만든 확인 코드(TEN_INGEST_TOKEN)를 그대로 쓴다. 매물 상세(ten_items)는 2주만 보관한다.
-- Supabase 대시보드 > SQL Editor 에 통째로 붙여 넣고 Run 하세요. 여러 번 실행해도 괜찮습니다. (25번 다음에 실행)
create table if not exists public.ten_weeks (
  key  text not null,   -- 단지ID|평형키
  week date not null,   -- 그 주 월요일
  lo numeric, hi numeric, n int, m numeric, tl numeric, th numeric, r1 numeric, r2 numeric,
  updated_at timestamptz not null default now(),
  primary key (key, week)
);
alter table public.ten_weeks enable row level security;
revoke all on public.ten_weeks from anon, authenticated;   -- 직접 읽지 못한다. 아래 함수로만.

-- 수집기가 부르는 함수: 확인 코드가 맞을 때만 넣는다. 가장 최근 주에서 8주가 지난 요약은 지운다.
create or replace function public.ten_weeks_ingest(p_token text, p_rows jsonb) returns int
language plpgsql security definer set search_path = public as $$
declare c int;
begin
  if p_token is null or length(p_token) < 32 or p_token <> (select v from app_secrets where k = 'ten_ingest') then
    raise exception '확인 코드가 맞지 않아요';
  end if;
  if jsonb_typeof(p_rows) <> 'array' or jsonb_array_length(p_rows) > 60000 then raise exception '자료 형식이 맞지 않아요'; end if;
  insert into ten_weeks (key, week, lo, hi, n, m, tl, th, r1, r2, updated_at)
    select left(r->>'key', 60), (r->>'w')::date, (r->>'lo')::numeric, (r->>'hi')::numeric, (r->>'n')::int,
           (r->>'m')::numeric, (r->>'tl')::numeric, (r->>'th')::numeric, (r->>'r1')::numeric, (r->>'r2')::numeric, now()
    from jsonb_array_elements(p_rows) r
    where r->>'key' ~ '^[a-z0-9]+\|[0-9]+$' and r->>'w' ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$'
  on conflict (key, week) do update set lo = excluded.lo, hi = excluded.hi, n = excluded.n, m = excluded.m,
           tl = excluded.tl, th = excluded.th, r1 = excluded.r1, r2 = excluded.r2, updated_at = now();
  get diagnostics c = row_count;
  delete from ten_weeks where week < (select max(week) from ten_weeks) - 56;
  return c;
end $$;
revoke all on function public.ten_weeks_ingest(text, jsonb) from public;
grant execute on function public.ten_weeks_ingest(text, jsonb) to anon, authenticated;

-- 관리 앱이 읽는 함수: 관리자만. { '단지ID|평형키': [{w, lo, hi, n, m, tl, th, r1, r2}, ...] }
create or replace function public.ten_weeks_get() returns json
language plpgsql stable security definer set search_path = public as $$
begin
  if not public.is_admin() then raise exception '관리자만 볼 수 있어요'; end if;
  return (select coalesce(json_object_agg(key, rows), '{}'::json) from (
    select key, json_agg(json_strip_nulls(json_build_object('w', to_char(week, 'YYYY-MM-DD'), 'lo', lo, 'hi', hi, 'n', n,
             'm', m, 'tl', tl, 'th', th, 'r1', r1, 'r2', r2)) order by week) as rows
    from ten_weeks group by key) t);
end $$;
revoke all on function public.ten_weeks_get() from public, anon;
grant execute on function public.ten_weeks_get() to authenticated;

-- 매물 상세(호가·동·층)는 이번 주와 지난주, 2주만 둔다.
create or replace function public.ten_ingest(p_token text, p_week date, p_rows jsonb) returns int
language plpgsql security definer set search_path = public as $$
declare n int;
begin
  if p_token is null or length(p_token) < 32 or p_token <> (select v from app_secrets where k = 'ten_ingest') then
    raise exception '확인 코드가 맞지 않아요';
  end if;
  if p_week is null or jsonb_typeof(p_rows) <> 'array' or jsonb_array_length(p_rows) > 20000 then
    raise exception '자료 형식이 맞지 않아요';
  end if;
  insert into ten_items (week, key, n, items, updated_at)
    select p_week, left(r->>'key', 60), coalesce((r->>'n')::int, 0), coalesce(r->'items', '[]'::jsonb), now()
    from jsonb_array_elements(p_rows) r
    where r->>'key' ~ '^[a-z0-9]+\|[0-9]+$' and jsonb_typeof(r->'items') = 'array' and jsonb_array_length(r->'items') <= 8
  on conflict (week, key) do update set n = excluded.n, items = excluded.items, updated_at = now();
  get diagnostics n = row_count;
  delete from ten_items where week < p_week - 7;
  return n;
end $$;
revoke all on function public.ten_ingest(text, date, jsonb) from public;
grant execute on function public.ten_ingest(text, date, jsonb) to anon, authenticated;
delete from public.ten_items where week < (select max(week) from public.ten_items) - 7;

notify pgrst, 'reload schema';
select '매물 요약 비공개 보관 설정 완료' as result;
