"""Additive SLA storage and default policy initialization."""

DEFAULT_POLICIES = (
    ('Urgent', 15, 240),
    ('High', 60, 480),
    ('Medium', 240, 1440),
    ('Low', 480, 4320),
)


def init_sla(conn):
    """Create missing tables and seed defaults without overwriting configured policies."""
    conn.execute("""
        CREATE TABLE IF NOT EXISTS sla_policies (
            priority TEXT PRIMARY KEY CHECK (priority IN ('Urgent', 'High', 'Medium', 'Low')),
            response_minutes INTEGER NOT NULL CHECK (response_minutes BETWEEN 1 AND 525600),
            resolution_minutes INTEGER NOT NULL CHECK (
                resolution_minutes BETWEEN response_minutes AND 525600
            ),
            updated_at TEXT,
            updated_by INTEGER REFERENCES users(id) ON DELETE RESTRICT
        )
    """)
    conn.executemany(
        """INSERT OR IGNORE INTO sla_policies
           (priority, response_minutes, resolution_minutes) VALUES (?, ?, ?)""",
        DEFAULT_POLICIES,
    )
    # A pending ticket may have received a qualifying reply before its clock starts.
    # Store that reply, but never manufacture timestamps from historical records.
    conn.execute("""
        CREATE TABLE IF NOT EXISTS ticket_sla (
            ticket_id INTEGER PRIMARY KEY REFERENCES tickets(id) ON DELETE RESTRICT,
            policy_priority TEXT REFERENCES sla_policies(priority) ON DELETE RESTRICT,
            started_at TEXT,
            response_minutes INTEGER,
            resolution_minutes INTEGER,
            response_due_at TEXT,
            resolution_due_at TEXT,
            first_response_at TEXT,
            resolved_at TEXT,
            CHECK (
                (started_at IS NULL AND policy_priority IS NULL AND response_minutes IS NULL
                 AND resolution_minutes IS NULL AND response_due_at IS NULL
                 AND resolution_due_at IS NULL)
                OR
                (started_at IS NOT NULL AND policy_priority IS NOT NULL
                 AND response_minutes IS NOT NULL AND resolution_minutes IS NOT NULL
                 AND response_due_at IS NOT NULL AND resolution_due_at IS NOT NULL)
            )
        )
    """)
