-- 접수 관리: 상담·접수 기록에 진행 단계, 메모, 다음 연락일을 붙인다.
-- 05_consults.sql 다음에 실행. 여러 번 실행해도 안전. 관리자만 읽고 고칠 수 있다(기존 consults 규칙 그대로).
alter table public.consults add column if not exists stage   text not null default 'new'
  check (stage in ('new','called','talk','match','deal','end'));   -- 신규·연락함·상담 중·매칭 중·계약·종료
alter table public.consults add column if not exists memo    text;
alter table public.consults add column if not exists next_at date;   -- 다음 연락일
-- 이미 '처리 완료'로 옮겨 둔 건은 종료 단계로 맞춘다
update public.consults set stage = 'end' where done_at is not null and stage = 'new';

select '접수 관리 설정 완료' as result;
