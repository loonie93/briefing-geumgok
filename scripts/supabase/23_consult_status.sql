-- 23. 내 접수 진행 상황 조회: 접수할 때 만든 조회번호 + 전화번호 뒤 4자리로 '진행 단계'만 돌려준다.
-- 이름·연락처·접수 내용·메모는 돌려주지 않는다. Supabase 대시보드 > SQL Editor 에 통째로 붙여 넣고 Run 하세요. 여러 번 실행해도 괜찮습니다.
create index if not exists consults_code on public.consults ((data->>'조회번호'));

create or replace function public.consult_status(p_code text, p_tel4 text) returns json
language sql stable security definer set search_path = public as $$
  select json_build_object('kind', left(coalesce(data->>'상담 종류','상담'), 20), 'at', created_at, 'stage', coalesce(stage,'new'))
  from consults
  where p_code ~ '^[A-Z2-9]{8}$' and p_tel4 ~ '^[0-9]{4}$'
    and data->>'조회번호' = p_code
    and right(regexp_replace(coalesce(data->>'연락처',''), '[^0-9]', '', 'g'), 4) = p_tel4
  order by created_at desc limit 1;
$$;
revoke all on function public.consult_status(text, text) from public;
grant execute on function public.consult_status(text, text) to anon, authenticated;

notify pgrst, 'reload schema';
select '내 접수 조회 설정 완료' as result;
