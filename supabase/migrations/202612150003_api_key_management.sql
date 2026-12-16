alter table public.api_keys
    add column key_prefix text not null default 'sturdy_',
    add column key_suffix text;

revoke insert, update, delete on public.api_keys from authenticated;
grant select on public.api_keys to authenticated;
drop policy if exists api_keys_manage_owner on public.api_keys;