# Security

Local mode binds to loopback and is intended for a trusted workstation. Platform mode adds account authentication, workspace authorization and owner/analyst/viewer roles. Exposing a deployment requires HTTPS, appropriate network access controls and an enabled account platform.

- Keep model keys, database credentials, signing material and deployment environment files outside Git. Use `.env.example` as a blank template.
- Do not publish datasets, knowledge-base uploads, user sessions, memory records, reports, execution output, logs, certificates or database backups.
- Generated Python runs in the restricted Docker sandbox. The trusted Worker controls the Docker socket; generated code receives selected inputs and an isolated output directory.
- Business SQL uses independent read-only identities. Platform metadata and administrative migration identities are separate.
- Leased Workers require PostgreSQL metadata, PostgreSQL checkpoints and the same restricted shared filesystem. Fencing prevents stale executions publishing authoritative results; external requests are not exactly-once.
- Run `python scripts/check_publication.py` against the actual Git index before publication. Review staged paths and content as well as automated findings.

If credentials are exposed, rotate them at the issuer and remove them from the entire repository history. Report vulnerabilities without posting live credentials, private data or sensitive runtime logs in public issues.
