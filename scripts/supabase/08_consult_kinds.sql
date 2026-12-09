-- 상담 문의가 매수·매도로 나뉘면서 알림 문구에 상담 종류와 단지를 표시 (07 다음에 실행)
create or replace function public.submit_consult(p jsonb) returns void
language plpgsql security definer set search_path = public as $$
declare v_tel text := regexp_replace(coalesce(p->>'연락처',''), '[^0-9]', '', 'g');
  v_kind text := coalesce(nullif(trim(p->>'상담 종류'),''), '상담');
  v_apt text := left(trim(concat_ws(' ', coalesce(p->>'매도희망 단지', p->>'매수희망 단지', p->>'매수희망 단지(평형)'), coalesce(p->>'매도희망 평형', p->>'매수희망 평형'))), 40);
begin
  if jsonb_typeof(p) <> 'object' or length(p::text) > 6000 then raise exception '내용이 너무 길어요'; end if;
  if coalesce(trim(p->>'이름'),'') = '' or length(v_tel) < 8 then raise exception '이름과 연락처를 확인해 주세요'; end if;
  if (select count(*) from consults where created_at > now() - interval '1 day' and regexp_replace(coalesce(data->>'연락처',''), '[^0-9]', '', 'g') = v_tel) >= 5 then
    raise exception '오늘은 이미 여러 번 접수됐어요. 곧 연락드릴게요';
  end if;
  if (select count(*) from consults where created_at > now() - interval '1 hour') >= 60 then raise exception '잠시 뒤 다시 시도해 주세요'; end if;
  insert into consults (data) values (p);
  insert into push_outbox (target, title, body, url)
  values ('admin', '새 ' || left(v_kind, 10) || ' 문의', case when v_apt <> '' then v_apt || ' · ' else '' end || '눌러서 내용을 확인해 주세요', '/?admin=1');
  perform public.push_kick();
end $$;
revoke all on function public.submit_consult(jsonb) from public;
grant execute on function public.submit_consult(jsonb) to anon, authenticated;
select '상담 종류 알림 설정 완료' as result;
