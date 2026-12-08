-- 상담 문의를 서버에 저장하고 관리자 기기로 알림 (04 다음에 실행. 여러 번 실행해도 안전)
create table if not exists public.consults (
  id         uuid primary key default gen_random_uuid(),
  created_at timestamptz not null default now(),
  data       jsonb not null,          -- 양식에 넣은 항목 그대로 {"이름":..., "연락처":..., ...}
  done_at    timestamptz              -- 관리자가 처리 완료로 표시한 시각
);
alter table public.consults enable row level security;
drop policy if exists consults_admin on public.consults;
create policy consults_admin on public.consults for all to authenticated using (public.is_admin()) with check (public.is_admin());
grant select, update, delete on public.consults to authenticated;

create or replace function public.submit_consult(p jsonb) returns void
language plpgsql security definer set search_path = public as $$
declare v_tel text := regexp_replace(coalesce(p->>'연락처',''), '[^0-9]', '', 'g'); v_apt text := left(coalesce(nullif(trim(p->>'매수희망 단지(평형)'),''), ''), 40);
begin
  if jsonb_typeof(p) <> 'object' or length(p::text) > 6000 then raise exception '내용이 너무 길어요'; end if;
  if coalesce(trim(p->>'이름'),'') = '' or length(v_tel) < 8 then raise exception '이름과 연락처를 확인해 주세요'; end if;
  if (select count(*) from consults where created_at > now() - interval '1 day' and regexp_replace(coalesce(data->>'연락처',''), '[^0-9]', '', 'g') = v_tel) >= 5 then
    raise exception '오늘은 이미 여러 번 접수됐어요. 곧 연락드릴게요';
  end if;
  if (select count(*) from consults where created_at > now() - interval '1 hour') >= 60 then raise exception '잠시 뒤 다시 시도해 주세요'; end if;
  insert into consults (data) values (p);
  insert into push_outbox (target, title, body, url)
  values ('admin', '새 상담 문의', case when v_apt <> '' then v_apt || ' · ' else '' end || '눌러서 내용을 확인해 주세요', '/?admin=1');
  perform public.push_kick();
end $$;
revoke all on function public.submit_consult(jsonb) from public;
grant execute on function public.submit_consult(jsonb) to anon, authenticated;
drop function if exists public.consult_ping();

-- 하루 한 번 정리에 추가: 처리(또는 접수) 후 1년 지난 상담 기록 삭제
create or replace function public.push_daily() returns void
language plpgsql security definer set search_path = public as $$
begin
  update listings set status = 'expired' where status = 'approved' and expires_at <= now();
  with r as (
    update listings set reminded_at = now()
    where status = 'approved' and reminded_at is null and expires_at > now() and expires_at - now() <= interval '5 days'
    returning id, price, expires_at)
  insert into push_outbox (target, listing_id, title, body, url)
  select 'owner', id, '매물 게시가 곧 끝나요',
         public.eok(price) || ' 매물이 ' || to_char(expires_at at time zone 'Asia/Seoul', 'FMMM"월" FMDD"일"') || '에 내려가요. 눌러서 4주 연장할 수 있어요.', '/?my=' || id
  from r;
  delete from push_outbox where created_at < now() - interval '30 days';
  delete from consults where coalesce(done_at, created_at) < now() - interval '1 year';
  perform public.push_kick();
end $$;
revoke all on function public.push_daily() from public, anon, authenticated;

select '상담 저장 설정 완료' as result;
