-- 평형별 알림 창: 매물 알림(살 때)·매수 알림(팔 때)을 로그인 없이 받게 한다. 16_watch.sql, 15_crm.sql 다음에 실행. 여러 번 실행해도 안전.
--   kind 'lst' : key = '단지ID|평형키' → 그 평형에 소유자 매물이 공개 승인되면 알림
--   kind 'buy' : key = '단지ID|평형키' → 그 평형을 사려는 사람이 확인되면 알림(가격과 건수만. 이름·연락처는 보내지 않는다)
--   opt  'all' 전부 · 'rec' 적정 거래가 이하(매물)/이상(매수) · 'lo' 적정 하한가 이하(매물) · 'hi' 적정 상한가 이상(매수) · 'p' 직접 정한 가격(price, 억) 이하(매물)/이상(매수)
-- 발송 함수(push)도 새 코드로 다시 배포해야 한다.
alter table public.watch_subs add column if not exists opt text not null default 'all';
alter table public.watch_subs add column if not exists price numeric;   -- opt 'p'일 때 기준 가격(억)
alter table public.watch_subs drop constraint if exists watch_subs_kind_check;
alter table public.watch_subs add constraint watch_subs_kind_check check (kind in ('fav','own','lst','buy'));

create or replace function public.sync_watch(p_sub jsonb, p_items jsonb) returns int
language plpgsql security definer set search_path = public as $$
declare v_ep text := p_sub->>'endpoint'; a jsonb; n int := 0; v_opt text; v_price numeric;
begin
  if v_ep is null or v_ep !~ '^https://' or length(v_ep) > 1000 or p_sub->'keys'->>'p256dh' is null or p_sub->'keys'->>'auth' is null then raise exception '알림 주소가 올바르지 않아요'; end if;
  if jsonb_typeof(p_items) <> 'array' or jsonb_array_length(p_items) > 80 or length(p_items::text) > 16000 then raise exception '알림은 80개까지 받을 수 있어요'; end if;
  delete from watch_subs where endpoint = v_ep
    and (kind, key) not in (select x->>'kind', x->>'key' from jsonb_array_elements(p_items) x);
  for a in select * from jsonb_array_elements(p_items) loop
    if a->>'kind' not in ('fav','own','lst','buy') then continue; end if;
    if a->>'kind' = 'fav' and coalesce(a->>'key','') !~ '^[A-Za-z0-9_]{1,40}$' then continue; end if;
    if a->>'kind' <> 'fav' and coalesce(a->>'key','') !~ '^[A-Za-z0-9_]{1,40}\|[A-Za-z0-9_.]{1,12}$' then continue; end if;
    v_opt := case when a->>'opt' in ('all','rec','lo','hi','p') then a->>'opt' else 'all' end;
    v_price := case when v_opt = 'p' and coalesce(a->>'price','') ~ '^[0-9]{1,4}(\.[0-9]{1,4})?$' then (a->>'price')::numeric else null end;
    if v_opt = 'p' and v_price is null then v_opt := 'all'; end if;
    insert into watch_subs (endpoint, kind, key, sub, opt, price) values (v_ep, a->>'kind', a->>'key', p_sub, v_opt, v_price)
    on conflict (endpoint, kind, key) do update set sub = excluded.sub, opt = excluded.opt, price = excluded.price, updated_at = now();
    n := n + 1;
  end loop;
  return n;
end $$;
revoke all on function public.sync_watch(jsonb, jsonb) from public;
grant execute on function public.sync_watch(jsonb, jsonb) to anon, authenticated;

-- 발송 대기열에 '알림 건 사람들에게' 보내는 종류를 더한다
alter table public.push_outbox add column if not exists wkind  text;
alter table public.push_outbox add column if not exists wkey   text;
alter table public.push_outbox add column if not exists wprice numeric;
alter table public.push_outbox drop constraint if exists push_outbox_target_check;
alter table public.push_outbox add constraint push_outbox_target_check check (target in ('admin','owner','buyer','watch'));

-- 매물 알림: 소유자 매물이 공개 승인되면
create or replace function public.listings_watch() returns trigger
language plpgsql security definer set search_path = public as $$
begin
  if old.status = 'pending' and new.status = 'approved' then
    insert into push_outbox (target, wkind, wkey, wprice, title, body, url)
    values ('watch', 'lst', new.complex_id || '|' || new.size_key, new.price, '알림 건 평형에 매물이 나왔어요',
            public.eok(new.price) || ' 매물이 등록됐어요. 눌러서 확인해 보세요.', '/?d=' || new.complex_id || '-' || new.size_key);
  end if;
  return new;
end $$;
drop trigger if exists listings_watch_upd on public.listings;
create trigger listings_watch_upd after update of status on public.listings for each row execute function public.listings_watch();

-- 매수 알림 ①: 간편 매수 접수를 관리자가 확인해 '연락함·상담 중·매칭 중'으로 옮기면(허위 접수로 알림이 나가지 않게, 접수 즉시는 보내지 않는다)
create or replace function public.consults_watch() returns trigger
language plpgsql security definer set search_path = public as $$
declare v_id text := new.data->>'단지ID'; v_k text := new.data->>'평형키';
        v_p numeric := nullif(regexp_replace(coalesce(new.data->>'희망가(억)', ''), '[^0-9.]', '', 'g'), '')::numeric;
begin
  if new.data->>'상담 종류' = '간편 매수 접수' and old.stage = 'new' and new.stage in ('called','talk','match')
     and coalesce(v_id, '') <> '' and coalesce(v_k, '') <> '' then
    insert into push_outbox (target, wkind, wkey, wprice, title, body, url)
    values ('watch', 'buy', v_id || '|' || v_k, v_p, '이 평형을 사려는 분이 있어요',
            case when v_p is not null then public.eok(v_p) || '에 사려는 분이 접수했어요. ' else '사려는 분이 접수했어요. ' end || '집을 내놓을 생각이 있으면 눌러서 부리핑에 맡겨 보세요.',
            '/?d=' || v_id || '-' || v_k);
  end if;
  return new;
exception when others then return new;   -- 알림 때문에 접수 관리가 막히지 않게
end $$;
drop trigger if exists consults_watch_upd on public.consults;
create trigger consults_watch_upd after update of stage on public.consults for each row execute function public.consults_watch();

-- 매수 알림 ②: 정식 매수 등록이 승인되면
create or replace function public.buyers_watch() returns trigger
language plpgsql security definer set search_path = public as $$
begin
  if old.status = 'pending' and new.status = 'approved' then
    insert into push_outbox (target, wkind, wkey, wprice, title, body, url)
    values ('watch', 'buy', new.complex_id || '|' || new.size_key, new.price, '이 평형을 사려는 분이 있어요',
            public.eok(new.price) || '에 사려는 분이 등록했어요. 집을 내놓을 생각이 있으면 눌러서 부리핑에 맡겨 보세요.', '/?d=' || new.complex_id || '-' || new.size_key);
  end if;
  return new;
end $$;
drop trigger if exists buyers_watch_upd on public.buyers;
create trigger buyers_watch_upd after update of status on public.buyers for each row execute function public.buyers_watch();

select '평형별 알림 설정 완료' as result;
