create table public.monitor_case_requests (
  user_id uuid not null references auth.users(id) on delete cascade,
  identifier text not null check(length(identifier) between 1 and 64),
  created_at timestamptz not null default now(),
  status text not null default 'pending' check(status in ('pending','followed')),
  case_id text references monitor.legislative_case,
  primary key(user_id,identifier),
  check ((status='followed')=(case_id is not null))
);
alter table public.monitor_case_requests enable row level security;
revoke all on public.monitor_case_requests from public,anon,authenticated;
create policy own_requests on public.monitor_case_requests for select to authenticated
  using(user_id=(select auth.uid()));
grant select on public.monitor_case_requests to authenticated;

-- CASE identifiers are normalized by the collector. A configured but unobserved
-- placeholder and an ambiguous EUR-Lex procedure path cannot resolve a request.
create function monitor.verified_case(p_identifier text) returns text
language sql stable set search_path='' as $$
  select case when count(distinct i.case_id)=1 then min(i.case_id) end
  from monitor.case_identifier i
  where ((i.scheme in ('procedure','COM','CELEX') and i.identifier=p_identifier)
    or (i.scheme='procedure' and p_identifier ~ '^[0-9]{4}_[0-9]{1,4}$'
      and split_part(i.case_id,'(',1)=split_part(p_identifier,'_',1)||'/'||lpad(split_part(p_identifier,'_',2),4,'0')))
    and exists(select from monitor.source_observation o where o.kind='case' and o.entity_key=i.case_id);
$$;
revoke all on function monitor.verified_case(text) from public,anon,authenticated;

-- No external lookups. Only known, evidenced identifiers can start a subscription.
create function public.monitor_follow_or_request(p_identifier text) returns text
language plpgsql security definer set search_path='' as $$
declare
  owner_id uuid:=auth.uid();
  token text:=upper(btrim(p_identifier));
  parts text[];
  matched_case text;
begin
  if owner_id is null then raise exception 'Login påkrævet' using errcode='42501'; end if;
  if token is null or length(token)>64 then raise exception 'Ugyldigt sagsnummer' using errcode='22023'; end if;
  if token ~ '^[0-9]{4}/[0-9]{4}[ ]*\([A-Z]{2,5}\)$' then
    token:=replace(token,' ','');
  elsif token ~ '^[0-9]{4}_[0-9]{1,4}$' then
    parts:=string_to_array(token,'_');
    token:=parts[1] || '_' || (parts[2]::integer)::text;
  elsif token ~ '^COM[ ]*\([0-9]{4}\)[ ]*[0-9]{1,6}([ ]+FINAL)?$' then
    parts:=regexp_match(token,'^COM[ ]*\(([0-9]{4})\)[ ]*([0-9]{1,6})');
    token:='COM ' || (parts[2]::integer)::text || '/' || parts[1] || ' FINAL';
  elsif token ~ '^(CELEX:[ ]*)?[0-9]{5}[A-Z]{1,2}[0-9]{4}(\([0-9]{2}\))?$' then
    token:=regexp_replace(token,'^CELEX:[ ]*','');
  elsif token !~ '^COM [0-9]{1,6}/[0-9]{4} FINAL$' then
    raise exception 'Ugyldigt sagsnummer' using errcode='22023';
  end if;
  matched_case:=monitor.verified_case(token);
  perform pg_advisory_xact_lock(hashtextextended(owner_id::text,312));
  if matched_case is not null then
    insert into public.monitor_watches(user_id,case_id) values(owner_id,matched_case)
      on conflict(user_id,case_id) do update set active=true;
    update public.monitor_case_requests set status='followed',case_id=matched_case
      where user_id=owner_id and identifier=token;
    return 'followed';
  end if;
  if exists(select from public.monitor_case_requests where user_id=owner_id and identifier=token) then
    return 'pending';
  end if;
  if (select count(*) from public.monitor_case_requests where user_id=owner_id and status='pending')>=20 then
    raise exception 'Højst 20 afventende sagsanmodninger pr. bruger' using errcode='22023';
  end if;
  insert into public.monitor_case_requests(user_id,identifier) values(owner_id,token);
  return 'pending';
end $$;

-- Publish verified requests in the same transaction as a successful checkpoint.
-- Existing personal settings survive. Completed requests never re-enable an unfollowed case.
create index pending_requests on public.monitor_case_requests(identifier) where status='pending';
create function monitor.complete_case_requests() returns trigger
language plpgsql security definer set search_path='' as $$
begin
  with matches as materialized (
    select identifier, monitor.verified_case(identifier) as case_id
    from (select distinct identifier from public.monitor_case_requests where status='pending') waiting
  ), resolved as (
    update public.monitor_case_requests r set status='followed',case_id=m.case_id
    from matches m where r.status='pending' and r.identifier=m.identifier and m.case_id is not null
    returning r.user_id,r.case_id
  )
  insert into public.monitor_watches(user_id,case_id) select distinct user_id,case_id from resolved
  on conflict(user_id,case_id) do nothing;
  return new;
end $$;
revoke all on function monitor.complete_case_requests() from public,anon,authenticated;
create trigger resolve_pending_requests after insert on monitor.import_receipt
for each row execute function monitor.complete_case_requests();

-- Provision the operator allowlist through a trusted SQL administration connection.
create table monitor.web_reviewers(user_id uuid primary key references auth.users(id) on delete cascade);
alter table monitor.web_reviewers enable row level security;
revoke all on monitor.web_reviewers from public,anon,authenticated;
create function public.monitor_can_review() returns boolean
language sql stable security definer set search_path='' as $$
  select exists(select from monitor.web_reviewers where user_id=auth.uid())
$$;
create function public.monitor_review_relation(p_relation_id text,p_decision text,p_reason text) returns void
language plpgsql security definer set search_path='' as $$
begin
  if not public.monitor_can_review() then raise exception 'Operatøradgang påkrævet' using errcode='42501'; end if;
  if p_decision is null or p_decision not in ('approved','rejected')
      or p_reason is null or length(btrim(p_reason)) not between 1 and 1000 then
    raise exception 'Ugyldig vurdering eller begrundelse' using errcode='22023';
  end if;
  insert into monitor.relation_review(relation_id,observed,decision,reviewer,reason)
    values(p_relation_id,clock_timestamp(),p_decision::monitor.review_decision,auth.uid()::text,btrim(p_reason));
end $$;
revoke all on function public.monitor_follow_or_request(text), public.monitor_can_review(),
  public.monitor_review_relation(text,text,text) from public,anon,authenticated;
grant execute on function public.monitor_follow_or_request(text), public.monitor_can_review(),
  public.monitor_review_relation(text,text,text) to authenticated;

create view public.monitor_relation_evidence with (security_invoker=true) as
select r.relation_id,r.version_id,r.kind,e.source,e.url,e.locator,e.basis,e.observed
from monitor.relation r join public.monitor_evidence e using(relation_id);
revoke all on public.monitor_relation_evidence from public,anon,authenticated;
grant select on public.monitor_relation_evidence to authenticated;
