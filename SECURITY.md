# Security

Please report a vulnerability privately to **info@citizenscience.ch**, not in a public issue. Say what you found, how
to reproduce it, and which part is affected (the public map `scp/`, the admin view `admin/` and
`scp-harvest/admin_server.py`, the server setup `infra/`, or the deployment scripts `deploiement/`). We answer within a
week.

What the code relies on, so you know what is in scope:

- The admin view is behind nginx basic auth over HTTPS (`infra/setup_server.sh`); nginx sets the user name, and the
  backend listens on 127.0.0.1 only. Write requests also need the `X-SCP-Admin` header and a same-origin `Origin`.
- No secret is stored in this repository. Server settings (`deploiement/config*.env`), the institutions' folders
  (`context/<id>/`) and all data stay outside git.
