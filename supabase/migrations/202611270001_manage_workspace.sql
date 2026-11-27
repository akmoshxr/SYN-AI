begin;

-- Summary data is exposed through the authenticated API only. The service role
-- is used after the backend has verified the caller's Supabase session.
create function public.syn_profile_summary(p_owner uuid) returns jsonb
language sql stable security definer set search_path = '' as $$
 select jsonb_build_object(
   'audits', (select count(*) from public.syn_audits where owner_id = p_owner),
   'documents', (select count(*) from public.syn_documents where owner_id = p_owner),
   'created_at', (select created_at from public.syn_profiles where owner_id = p_owner)
 )
$$;
revoke all on function public.syn_profile_summary(uuid) from public, anon, authenticated;
grant execute on function public.syn_profile_summary(uuid) to service_role;

-- Delete one report and the source version attached to that report. Keep the
-- document and its other versions when they still have reports.
create function public.syn_delete_audit(p_owner uuid, p_audit uuid) returns boolean
language plpgsql security definer set search_path = '' as $$
declare
  ver uuid;
  doc uuid;
begin
  select a.version_id, v.document_id into ver, doc
  from public.syn_audits a
  join public.syn_versions v on v.id = a.version_id and v.owner_id = a.owner_id
  where a.owner_id = p_owner and a.id = p_audit
  for update of a, v;

  if ver is null then
    return false;
  end if;

  delete from public.syn_audits where owner_id = p_owner and id = p_audit;
  delete from public.syn_versions where owner_id = p_owner and id = ver;

  if not exists (select 1 from public.syn_versions where owner_id = p_owner and document_id = doc) then
    delete from public.syn_documents where owner_id = p_owner and id = doc;
  end if;

  return true;
end
$$;
revoke all on function public.syn_delete_audit(uuid, uuid) from public, anon, authenticated;
grant execute on function public.syn_delete_audit(uuid, uuid) to service_role;

notify pgrst, 'reload schema';
commit;
