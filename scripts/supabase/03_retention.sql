-- 부리핑 보유 기간: 게시가 끝난(반려·내림·기간 만료) 매물은 30일 뒤 삭제 (02_push.sql 다음에 실행. 여러 번 실행해도 안전)
alter table public.listings add column if not exists closed_at timestamptz;   -- 게시가 끝난 시각

create or replace function public.listings_closed() returns trigger
language plpgsql as $$
begin
  if new.status in ('rejected','withdrawn','expired') then
    if old.status is distinct from new.status then new.closed_at := now(); end if;
  else
    new.closed_at := null;      -- 연장해서 다시 게시되면 기한을 지움
  end if;
  return new;
end $$;
drop trigger if exists listings_closed_upd on public.listings;
create trigger listings_closed_upd before update of status on public.listings for each row execute function public.listings_closed();

update public.listings set closed_at = now() where status in ('rejected','withdrawn','expired') and closed_at is null;

-- 삭제는 발송 함수가 맡는다(사진 파일을 먼저 지운 뒤 행을 지움)
grant select, delete on public.listings to service_role;

select '보유 기간 설정 완료' as result, (select count(*) from public.listings where closed_at is not null) as closed_rows;
