# Servers

Create the server (below) and point the map's domain name to it, then run `./deploy.sh` from the repository: it
prepares the server, creates the accounts and installs the map ([`README.md` § 0](../README.md#0-installing-a-new-instance-step-by-step)).
This folder holds the two scripts it uses and the provider-specific details.

| File | What it does | Run |
|---|---|---|
| `setup_server.sh` | Prepares a fresh Ubuntu 24.04 server: service account `scp`, nginx, HTTPS certificate, admin view service, schedule (off until switched on in the admin view), swap, security updates. Idempotent. | by `./deploy.sh` (or on the server, as root: README § 0, "What the assistant runs") |
| `admin_user.sh` | Adds, removes or lists the accounts of the admin view. The password is hashed on the workstation. | by `./deploy.sh <id> admin add`, `remove` or `list` (or directly, from the workstation) |

One server per institution: `setup_server.sh` uses fixed names (nginx site, admin service, password files).

## Creating a server on AWS Lightsail (console, ~10 min)

1. **Create instance:** Linux/Unix → *OS only* → **Ubuntu 24.04 LTS**, plan with **2 GB RAM**, region **Frankfurt**
   (or the closest one offered).
2. **Networking → Create static IP**, attached to the instance.
3. **Networking → IPv4 firewall:**
   - SSH (22): restrict to your own IP (*Restrict to IP address*);
   - add HTTP (80) and HTTPS (443) from anywhere.
4. **Snapshots → Automatic snapshots:** on.
5. **Account → SSH keys:** download the default key, then on the workstation:

   ```bash
   mv ~/Downloads/LightsailDefaultKey-*.pem ~/.ssh/ && chmod 600 ~/.ssh/LightsailDefaultKey-*.pem
   ```

   The admin login is then `ubuntu@<static IP>`. `./deploy.sh` asks for this key file when it needs it (or load it
   yourself: `ssh-add ~/.ssh/LightsailDefaultKey-<region>.pem`).

Any other provider (for example Switch Cloud) works the same way: an Ubuntu 24.04 VM with 2 GB, a fixed IP, ports 22, 80
and 443 open, an account with `sudo`.

## DNS

At your DNS provider, add an **A** record from the map's name to the server's static IP. Keep the TTL low (e.g. 300)
while testing. Check with `dig +short <domain>`.

`./deploy.sh` keeps each instance's server settings in `deploiement/config.<id>.env` (not in git) and gives
`setup_server.sh` the same ones on every run (`./deploy.sh <id> server`).
