begin;

create table if not exists public.kezlo_training_coordinator (
    job_key text primary key,
    worker_id text,
    lease_expires_at timestamptz,
    last_started_at timestamptz,
    last_completed_at timestamptz,
    last_error text,
    updated_at timestamptz not null default now()
);

alter table public.kezlo_training_coordinator enable row level security;
revoke all on public.kezlo_training_coordinator from anon, authenticated;

create or replace function public.claim_kezlo_training_lease(
    p_worker_id text,
    p_lease_seconds integer default 900,
    p_min_interval_hours integer default 24
)
returns boolean
language plpgsql
security definer
set search_path = ''
as $$
declare
    affected integer := 0;
begin
    if p_worker_id is null or length(p_worker_id) < 8 or p_lease_seconds < 60 then
        return false;
    end if;

    insert into public.kezlo_training_coordinator (
        job_key, worker_id, lease_expires_at, last_started_at, updated_at
    ) values (
        'global-model-training', p_worker_id,
        now() + make_interval(secs => p_lease_seconds), now(), now()
    )
    on conflict (job_key) do update set
        worker_id = excluded.worker_id,
        lease_expires_at = excluded.lease_expires_at,
        last_started_at = now(),
        updated_at = now()
    where (public.kezlo_training_coordinator.lease_expires_at is null
           or public.kezlo_training_coordinator.lease_expires_at < now())
      and (public.kezlo_training_coordinator.last_completed_at is null
           or public.kezlo_training_coordinator.last_completed_at < now() - make_interval(hours => p_min_interval_hours));

    get diagnostics affected = row_count;
    return affected > 0;
end;
$$;

create or replace function public.renew_kezlo_training_lease(
    p_worker_id text,
    p_lease_seconds integer default 900
)
returns boolean
language plpgsql
security definer
set search_path = ''
as $$
declare
    affected integer := 0;
begin
    update public.kezlo_training_coordinator
       set lease_expires_at = now() + make_interval(secs => p_lease_seconds),
           updated_at = now()
     where job_key = 'global-model-training'
       and worker_id = p_worker_id
       and lease_expires_at > now();
    get diagnostics affected = row_count;
    return affected > 0;
end;
$$;

create or replace function public.release_kezlo_training_lease(
    p_worker_id text,
    p_error text default null
)
returns boolean
language plpgsql
security definer
set search_path = ''
as $$
declare
    affected integer := 0;
begin
    update public.kezlo_training_coordinator
       set worker_id = null,
           lease_expires_at = null,
           last_completed_at = case when p_error is null then now() else last_completed_at end,
           last_error = left(p_error, 1000),
           updated_at = now()
     where job_key = 'global-model-training'
       and worker_id = p_worker_id;
    get diagnostics affected = row_count;
    return affected > 0;
end;
$$;

revoke all on function public.claim_kezlo_training_lease(text, integer, integer) from public, anon, authenticated;
revoke all on function public.renew_kezlo_training_lease(text, integer) from public, anon, authenticated;
revoke all on function public.release_kezlo_training_lease(text, text) from public, anon, authenticated;

grant execute on function public.claim_kezlo_training_lease(text, integer, integer) to service_role;
grant execute on function public.renew_kezlo_training_lease(text, integer) to service_role;
grant execute on function public.release_kezlo_training_lease(text, text) to service_role;

commit;
