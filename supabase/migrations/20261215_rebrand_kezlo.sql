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

commit;
