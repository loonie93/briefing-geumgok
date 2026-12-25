-- 19. 가격 의견: 단지 화면의 적정 거래가 아래에서 방문자가 "낮아요 / 적당해요 / 높아요"를 고르고, 평형별 비율을 함께 본다.
-- Supabase 대시보드 > SQL Editor 에 통째로 붙여 넣고 Run 하세요. 여러 번 실행해도 괜찮습니다.
-- 저장하는 것: 단지·평형, 기기에서 만든 무작위 방문 번호, 고른 값(0 낮다·1 적당·2 높다), 그때의 적정 거래가, 시각. 이름·연락처·계정은 저장하지 않는다.
create table if not exists public.price_votes (
  key text not null,
  vid text not null,
  v   smallint not null check (v in (0,1,2)),
  rec numeric,
  at  timestamptz not null default now(),
  primary key (key, vid)
);
alter table public.price_votes enable row level security;   -- 허용 규칙 없음: 아래 함수로만 넣고 읽는다

-- p_v 가 비어 있으면 읽기만 한다. 한 기기는 평형마다 한 표(다시 고르면 바뀐다), 하루 200표까지.
create or replace function public.price_vote(p_key text, p_vid text, p_v int default null, p_rec numeric default null) returns json
language plpgsql security definer set search_path = public as $$
declare n int; r json;
begin
  if p_key is null or length(p_key) < 3 or length(p_key) > 80 then return null; end if;
  if p_v is not null and p_v in (0,1,2) and p_vid ~ '^[a-z0-9]{10,32}$' then
    select count(*) into n from price_votes where vid = p_vid and at > now() - interval '1 day';
    if n < 200 then
      insert into price_votes (key, vid, v, rec) values (p_key, p_vid, p_v, p_rec)
      on conflict (key, vid) do update set v = excluded.v, rec = excluded.rec, at = now();
    end if;
  end if;
  select json_build_object(
    'c', json_build_array(count(*) filter (where v = 0), count(*) filter (where v = 1), count(*) filter (where v = 2)),
    'my', (select v from price_votes where key = p_key and vid = p_vid))
  into r from price_votes where key = p_key and at > now() - interval '180 days';
  return r;
end $$;
revoke all on function public.price_vote(text, text, int, numeric) from public;
grant execute on function public.price_vote(text, text, int, numeric) to anon, authenticated;

notify pgrst, 'reload schema';
