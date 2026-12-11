alter table public.connections
    add column nango_integration_id text
    check (nango_integration_id is null or char_length(nango_integration_id) between 1 and 200);