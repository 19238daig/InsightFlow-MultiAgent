-- Apply only to a new demonstration database. The primary key enforces one closed ticket per ID.
CREATE SCHEMA support;
CREATE TABLE support.closed_tickets (
    ticket_id text PRIMARY KEY CHECK (length(trim(ticket_id)) > 0),
    closed_on date NOT NULL,
    queue text NOT NULL,
    handling_hours numeric NOT NULL CHECK (handling_hours >= 0 AND handling_hours < 'Infinity'::numeric)
);
INSERT INTO support.closed_tickets VALUES
    ('AF-001','2025-03-10','一线',48), ('AF-002','2025-03-11','二线',49),
    ('AF-003','2025-08-01','一线',24), ('AF-004','2025-08-02','一线',25),
    ('AF-005','2025-08-03','二线',16);
