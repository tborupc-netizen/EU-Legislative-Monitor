-- Whether "Luk sag" would only remove the case from the caller's own overview: another user follows
-- the case or has an open request for it. The same test monitor_close_case makes once the caller's
-- own watch and requests are gone (20261204000100_close_case.sql), so the dialog can say beforehand
-- whether the case's data will be deleted. The answer can change before the user confirms; the
-- result page reports what monitor_close_case actually did.
--
-- Answers only for a case the caller follows (null otherwise) and only yes or no: never who or how
-- many. RLS keeps other users' watches and requests unreadable.
create function public.monitor_case_followed_by_others(p_case text) returns boolean
language sql stable security definer set search_path='' as $$
  select case when exists (select from public.monitor_watches
                           where user_id=(select auth.uid()) and case_id=p_case)
    then exists (select from public.monitor_watches
                 where case_id=p_case and user_id<>(select auth.uid()))
      or exists (select from public.monitor_case_requests
                 where case_id=p_case and status<>'cancelled' and user_id<>(select auth.uid()))
  end
$$;
revoke all on function public.monitor_case_followed_by_others(text) from public, anon, authenticated;
grant execute on function public.monitor_case_followed_by_others(text) to authenticated;
