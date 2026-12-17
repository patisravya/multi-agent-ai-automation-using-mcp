-- =============================================================================
-- AgentFlow AI — PostgreSQL Row-Level Security (RLS) Policies for Supabase
-- Run after applying initial Alembic schema migration on PostgreSQL / Supabase.
-- =============================================================================

-- Workspace-scoped tables enforced via app.current_workspace_id session setting
DO $$
DECLARE
    tbl TEXT;
    workspace_tables TEXT[] := ARRAY[
        'members',
        'agents',
        'mcp_servers',
        'mcp_tools',
        'workflows',
        'workflow_nodes',
        'executions',
        'tasks',
        'tool_calls',
        'approvals',
        'traces',
        'schedules',
        'memories',
        'artifacts',
        'audit_logs'
    ];
BEGIN
    FOREACH tbl IN ARRAY workspace_tables LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY;', tbl);
        EXECUTE format('DROP POLICY IF EXISTS workspace_isolation_policy ON %I;', tbl);
        EXECUTE format(
            'CREATE POLICY workspace_isolation_policy ON %I
             USING (
                 current_setting(''app.current_workspace_id'', true) IS NULL
                 OR current_setting(''app.current_workspace_id'', true) = ''''
                 OR workspace_id = current_setting(''app.current_workspace_id'', true)::uuid
             )
             WITH CHECK (
                 current_setting(''app.current_workspace_id'', true) IS NULL
                 OR current_setting(''app.current_workspace_id'', true) = ''''
                 OR workspace_id = current_setting(''app.current_workspace_id'', true)::uuid
             );',
            tbl
        );
    END LOOP;
END $$;
