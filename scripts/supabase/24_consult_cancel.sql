-- 24. 내 접수에서 이용자가 직접 접수 취소: 조회번호 + 전화번호 뒤 4자리가 맞으면 그 접수를 '종료'로 바꾸고 메모에 [이용자 취소]를 남긴다.
-- 기록을 지우지는 않는다(관리 앱에서 취소된 것을 볼 수 있게). 계약·종료 단계는 취소할 수 없다.
-- Supabase 대시보드 > SQL Editor 에 통째로 붙여 넣고 Run 하세요. 여러 번 실행해도 괜찮습니다. (23번 다음에 실행)
create or replace function public.consult_cancel(p_code text, p_tel4 text) returns boolean
language plpgsql security definer set search_path = public as $$
declare v_id uuid;
begin
  if p_code !~ '^[A-Z2-9]{8}$' or p_tel4 !~ '^[0-9]{4}$' then return false; end if;
  select id into v_id from consults
   where data->>'조회번호' = p_code
     and right(regexp_replace(coalesce(data->>'연락처',''), '[^0-9]', '', 'g'), 4) = p_tel4
     and coalesce(stage,'new') in ('new','called','talk','match')
   order by created_at desc limit 1;
  if v_id is null then return false; end if;
  update consults set stage = 'end', done_at = coalesce(done_at, now()), next_at = null,
         memo = left('[이용자 취소 ' || to_char(now() at time zone 'Asia/Seoul', 'MM.DD HH24:MI') || '] ' || coalesce(memo,''), 2000)
   where id = v_id;
  return true;
end $$;
revoke all on function public.consult_cancel(text, text) from public;
grant execute on function public.consult_cancel(text, text) to anon, authenticated;

-- 진행 단계 조회에 '이용자가 취소했는지'를 함께 돌려준다
create or replace function public.consult_status(p_code text, p_tel4 text) returns json
language sql stable security definer set search_path = public as $$
  select json_build_object('kind', left(coalesce(data->>'상담 종류','상담'), 20), 'at', created_at, 'stage', coalesce(stage,'new'),
                           'canceled', coalesce(memo,'') like '[이용자 취소%')
  from consults
  where p_code ~ '^[A-Z2-9]{8}$' and p_tel4 ~ '^[0-9]{4}$'
    and data->>'조회번호' = p_code
    and right(regexp_replace(coalesce(data->>'연락처',''), '[^0-9]', '', 'g'), 4) = p_tel4
  order by created_at desc limit 1;
$$;
revoke all on function public.consult_status(text, text) from public;
grant execute on function public.consult_status(text, text) to anon, authenticated;

notify pgrst, 'reload schema';
select '내 접수 취소 설정 완료' as result;
