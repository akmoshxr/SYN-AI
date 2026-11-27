begin;
create table public.syn_profiles (
 owner_id uuid primary key references auth.users on delete cascade,
 created_at timestamptz not null default now()
);
insert into public.syn_profiles(owner_id) select id from auth.users;
create function public.syn_profile_created() returns trigger language plpgsql security definer set search_path = '' as $$
begin
 insert into public.syn_profiles(owner_id) values(new.id) on conflict do nothing;
 return new;
end $$;
revoke all on function public.syn_profile_created() from public,anon,authenticated;
create trigger syn_profile_created after insert on auth.users for each row execute function public.syn_profile_created();

create table public.syn_documents (
 id uuid primary key default gen_random_uuid(),
 owner_id uuid not null references public.syn_profiles on delete cascade,
 unique(owner_id,id)
);
create table public.syn_versions (
 id uuid primary key default gen_random_uuid(), owner_id uuid not null, document_id uuid not null,
 version integer not null, name text not null, source bytea not null, sha256 text not null,
 foreign key(owner_id,document_id) references public.syn_documents(owner_id,id) on delete cascade,
 unique(document_id,version), unique(owner_id,id)
);
create table public.syn_audits (
 id uuid primary key default gen_random_uuid(), owner_id uuid not null,
 version_id uuid not null unique, result jsonb not null,
 created_at timestamptz not null default now(),
 foreign key(owner_id,version_id) references public.syn_versions(owner_id,id) on delete cascade,
 unique(owner_id,id)
);
create index on public.syn_audits(owner_id,created_at desc);
create table public.syn_defects (
 owner_id uuid not null, audit_id uuid not null, code text not null, detail jsonb not null,
 primary key(audit_id,code),
 foreign key(owner_id,audit_id) references public.syn_audits(owner_id,id) on delete cascade
);
create table public.syn_questions (
 owner_id uuid not null, audit_id uuid not null, ordinal integer not null, detail jsonb not null,
 primary key(owner_id,audit_id,ordinal),
 foreign key(owner_id,audit_id) references public.syn_audits(owner_id,id) on delete cascade
);
create table public.syn_answers (
 owner_id uuid not null default auth.uid(), audit_id uuid not null, ordinal integer not null,
 answer text not null check(length(trim(answer)) between 1 and 10000),
 primary key(owner_id,audit_id,ordinal),
 foreign key(owner_id,audit_id,ordinal) references public.syn_questions on delete cascade
);
do $$
declare t text;
begin
 foreach t in array array['syn_profiles','syn_documents','syn_versions','syn_audits','syn_defects','syn_questions','syn_answers'] loop
 execute format('alter table public.%I enable row level security',t);
 execute format('revoke all on public.%I from public,anon,authenticated',t);
 execute format('grant select on public.%I to authenticated',t);
 execute format('create policy own_read on public.%I for select to authenticated using (owner_id=(select auth.uid()))',t);
 end loop;
end $$;
grant insert(owner_id,audit_id,ordinal,answer), update(owner_id,audit_id,ordinal,answer) on public.syn_answers to authenticated;
create policy own_insert on public.syn_answers for insert to authenticated with check(owner_id=(select auth.uid()));
create policy own_update on public.syn_answers for update to authenticated using(owner_id=(select auth.uid())) with check(owner_id=(select auth.uid()));

create function public.syn_save_audit(p_owner uuid,p_document uuid,p_name text,p_source text,p_result jsonb)
returns uuid language plpgsql security definer set search_path='' as $$
declare doc uuid; ver uuid; audit uuid; num integer;
begin
 if p_document is null then
   insert into public.syn_documents(owner_id) values(p_owner) returning id into doc;
 else
   select id into strict doc from public.syn_documents where id=p_document and owner_id=p_owner for update;
 end if;
 select coalesce(max(version),0)+1 into num from public.syn_versions where document_id=doc;
 insert into public.syn_versions(owner_id,document_id,version,name,source,sha256)
 values(p_owner,doc,num,p_name,decode(p_source,'base64'),p_result->>'sha256') returning id into ver;
 insert into public.syn_audits(owner_id,version_id,result) values(p_owner,ver,p_result) returning id into audit;
 insert into public.syn_defects select p_owner,audit,d->>'id',d from jsonb_array_elements(p_result->'defects') d;
 insert into public.syn_questions select p_owner,audit,(n-1)::integer,q
 from jsonb_array_elements(p_result->'clarifications') with ordinality as x(q,n);
 return audit;
end $$;
revoke all on function public.syn_save_audit(uuid,uuid,text,text,jsonb) from public,anon,authenticated;
grant execute on function public.syn_save_audit(uuid,uuid,text,text,jsonb) to service_role;
notify pgrst, 'reload schema';
commit;
