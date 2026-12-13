# Decisions of the judgment passes

One file per pass: `YYYY-MM-DD.json`, in the format described in `docs/passe-lance.md` (§ 3). It is the file that
`scp-harvest/appliquer_jugements.py` reads.

Keeping them here, under git, serves two purposes: knowing afterwards why a resource was kept or discarded (each
decision carries its reason), and being able to reapply a pass if a conflict with cron forces you to start again
from the server's data (`README.md`, § 6).

This folder is not sent to the server: a deployment copies only `scp/` and `scp-harvest/` there.
