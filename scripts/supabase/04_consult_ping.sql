-- 상담 문의가 접수되면 관리자 기기로 알림 (내용·개인정보는 서버에 저장하지 않고 "문의가 왔다"는 사실만 알림)
create or replace function public.consult_ping() returns void
language plpgsql security definer set search_path = public as $$
begin
  -- 장난 호출 방지: 1분에 1건, 하루 30건까지만
  if exists (select 1 from push_outbox where title = '새 상담 문의' and created_at > now() - interval '1 minute') then return; end if;
  if (select count(*) from push_outbox where title = '새 상담 문의' and created_at > now() - interval '1 day') >= 30 then return; end if;
  insert into push_outbox (target, title, body, url) values ('admin', '새 상담 문의', '상담 요청이 들어왔어요. 이메일에서 내용을 확인해 주세요.', '/');
  perform public.push_kick();
end $$;
revoke all on function public.consult_ping() from public;
grant execute on function public.consult_ping() to anon, authenticated;
select '상담 알림 설정 완료' as result;
