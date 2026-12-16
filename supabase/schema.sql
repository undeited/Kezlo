begin;

drop trigger if exists on_auth_user_created_create_aspen_profile on auth.users;
drop function if exists public.create_aspen_profile_for_new_auth_user();

do $$
begin
    if to_regclass('public.aspen_profiles') is not null then
        if to_regclass('public.kezlo_profiles') is not null then
            raise exception 'Both legacy and Kezlo profile tables exist; merge them before running this migration.';
        end if;
        alter table public.aspen_profiles rename to kezlo_profiles;
    end if;

    if to_regclass('public.aspen_chat_sessions') is not null then
        if to_regclass('public.kezlo_chat_sessions') is not null then
            raise exception 'Both legacy and Kezlo chat tables exist; merge them before running this migration.';
        end if;
        alter table public.aspen_chat_sessions rename to kezlo_chat_sessions;
    end if;
end;
$$;

update auth.users
set raw_user_meta_data =
    (coalesce(raw_user_meta_data, '{}'::jsonb) - 'aspen_username') ||
    case
        when raw_user_meta_data ? 'aspen_username' and not (raw_user_meta_data ? 'username')
            then jsonb_build_object('username', raw_user_meta_data -> 'aspen_username')
        else '{}'::jsonb
    end
where raw_user_meta_data ? 'aspen_username';

update auth.identities
set identity_data =
    (coalesce(identity_data, '{}'::jsonb) - 'aspen_username') ||
    case
        when identity_data ? 'aspen_username' and not (identity_data ? 'username')
            then jsonb_build_object('username', identity_data -> 'aspen_username')
        else '{}'::jsonb
    end
where identity_data ? 'aspen_username';

create table if not exists public.kezlo_profiles (
    id uuid primary key references auth.users (id) on delete cascade,
    username text not null
        check (username ~ '^[A-Za-z0-9_.-]{3,24}$'),
    avatar_data_url text,
    created_at timestamptz not null default now()
);

create unique index if not exists kezlo_profiles_username_ci_uidx
    on public.kezlo_profiles (lower(username));

create table if not exists public.kezlo_chat_sessions (
    user_id uuid not null references auth.users (id) on delete cascade,
    id text not null,
    title text not null default 'Untitled chat',
    messages jsonb not null default '[]'::jsonb
        check (jsonb_typeof(messages) = 'array'),
    updated_at timestamptz not null default now(),
    primary key (user_id, id)
);

create index if not exists kezlo_chat_sessions_updated_idx
    on public.kezlo_chat_sessions (user_id, updated_at desc);

alter table public.kezlo_profiles enable row level security;
alter table public.kezlo_chat_sessions enable row level security;

drop policy if exists "Users can read their own Kezlo profile" on public.kezlo_profiles;
create policy "Users can read their own Kezlo profile"
    on public.kezlo_profiles for select to authenticated
    using ((select auth.uid()) = id);

drop policy if exists "Users can update their own Kezlo avatar" on public.kezlo_profiles;
create policy "Users can update their own Kezlo avatar"
    on public.kezlo_profiles for update to authenticated
    using ((select auth.uid()) = id)
    with check ((select auth.uid()) = id);

drop policy if exists "Users can read their own Kezlo chats" on public.kezlo_chat_sessions;
create policy "Users can read their own Kezlo chats"
    on public.kezlo_chat_sessions for select to authenticated
    using ((select auth.uid()) = user_id);

drop policy if exists "Users can create their own Kezlo chats" on public.kezlo_chat_sessions;
create policy "Users can create their own Kezlo chats"
    on public.kezlo_chat_sessions for insert to authenticated
    with check ((select auth.uid()) = user_id);

drop policy if exists "Users can update their own Kezlo chats" on public.kezlo_chat_sessions;
create policy "Users can update their own Kezlo chats"
    on public.kezlo_chat_sessions for update to authenticated
    using ((select auth.uid()) = user_id)
    with check ((select auth.uid()) = user_id);

drop policy if exists "Users can delete their own Kezlo chats" on public.kezlo_chat_sessions;
create policy "Users can delete their own Kezlo chats"
    on public.kezlo_chat_sessions for delete to authenticated
    using ((select auth.uid()) = user_id);

grant select on table public.kezlo_profiles to authenticated;
grant update (avatar_data_url) on table public.kezlo_profiles to authenticated;
grant select, insert, update, delete on table public.kezlo_chat_sessions to authenticated;

create or replace function public.create_kezlo_profile_for_new_auth_user()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
declare
    requested_username text;
begin
    requested_username := new.raw_user_meta_data ->> 'username';

    if requested_username is null
       or requested_username !~ '^[A-Za-z0-9_.-]{3,24}$' then
        raise exception 'Kezlo username must be 3-24 characters using letters, numbers, underscore, period, or hyphen';
    end if;

    if lower(btrim(requested_username)) = any(array[
        'admin', 'administrator', 'root', 'system', 'support', 'moderator', 'mod',
        'staff', 'owner', 'superuser', 'service', 'security', 'official', 'kezlo',
        'api', 'webmaster', 'operator', 'sysadmin', 'helpdesk', 'billing', 'contact',
        'abuse', 'postmaster', 'null', 'undefined'
    ]) or lower(btrim(requested_username)) ~ '^(admin|administrator|root|system|support|moderator|mod|staff|owner|superuser|service|security|official|kezlo|api|webmaster|operator|sysadmin|helpdesk|billing|contact|abuse|postmaster)([0-9]+|[_.-].*)$' then
        raise exception 'That Kezlo username is reserved and cannot be registered';
    end if;

    insert into public.kezlo_profiles (id, username)
    values (new.id, requested_username);

    return new;
end;
$$;

revoke all on function public.create_kezlo_profile_for_new_auth_user() from public;
drop trigger if exists on_auth_user_created_create_kezlo_profile on auth.users;
create trigger on_auth_user_created_create_kezlo_profile
    after insert on auth.users
    for each row execute procedure public.create_kezlo_profile_for_new_auth_user();

comment on table public.kezlo_profiles is
    'Kezlo usernames and profile pictures. Auth passwords are managed only by Supabase Auth.';
comment on table public.kezlo_chat_sessions is
    'Kezlo chat history protected with per-user row-level security.';
insert into storage.buckets (id, name, public, file_size_limit)
values
    ('kezlo-app-data', 'kezlo-app-data', false, 52428800),
    ('kezlo-workspaces', 'kezlo-workspaces', false, 2097152)
on conflict (id) do update
set public = excluded.public,
    file_size_limit = excluded.file_size_limit;

drop policy if exists "Users can read their own Kezlo workspace files" on storage.objects;
create policy "Users can read their own Kezlo workspace files"
    on storage.objects for select to authenticated
    using (
        bucket_id = 'kezlo-workspaces'
        and (storage.foldername(name))[1] = (select auth.uid()::text)
    );

drop policy if exists "Users can upload their own Kezlo workspace files" on storage.objects;
create policy "Users can upload their own Kezlo workspace files"
    on storage.objects for insert to authenticated
    with check (
        bucket_id = 'kezlo-workspaces'
        and (storage.foldername(name))[1] = (select auth.uid()::text)
    );

drop policy if exists "Users can update their own Kezlo workspace files" on storage.objects;
create policy "Users can update their own Kezlo workspace files"
    on storage.objects for update to authenticated
    using (
        bucket_id = 'kezlo-workspaces'
        and (storage.foldername(name))[1] = (select auth.uid()::text)
    )
    with check (
        bucket_id = 'kezlo-workspaces'
        and (storage.foldername(name))[1] = (select auth.uid()::text)
    );

drop policy if exists "Users can delete their own Kezlo workspace files" on storage.objects;
create policy "Users can delete their own Kezlo workspace files"
    on storage.objects for delete to authenticated
    using (
        bucket_id = 'kezlo-workspaces'
        and (storage.foldername(name))[1] = (select auth.uid()::text)
    );

commit;
