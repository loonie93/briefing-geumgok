-- 간편 매도 접수(상담 기록에 '상담 종류' = '간편 매도 접수'로 저장)의 평형별 건수를 누구나 볼 수 있게 한다.
-- 05_consults.sql 다음에 실행. 여러 번 실행해도 안전. 이름·연락처 같은 내용은 내보내지 않고 건수만 준다.
-- 세는 대상: 최근 60일 안에 접수됐고 관리자가 아직 '처리 완료'로 표시하지 않은 건
create or replace function public.lead_stats() returns json
language sql stable security definer set search_path = public as $$
  select coalesce(json_agg(json_build_object('key', k, 'n', n)), '[]'::json)
  from (select (data->>'단지ID') || '|' || (data->>'평형키') as k, count(*) as n
        from consults
        where data->>'상담 종류' = '간편 매도 접수' and done_at is null
          and created_at > now() - interval '60 days'
          and coalesce(data->>'단지ID','') <> '' and coalesce(data->>'평형키','') <> ''
        group by 1) t
$$;
revoke all on function public.lead_stats() from public;
grant execute on function public.lead_stats() to anon, authenticated;

select '간편 매도 접수 건수 설정 완료' as result;
