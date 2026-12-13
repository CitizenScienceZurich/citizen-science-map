# Servers

The complete procedure — server, domain, institution folder, server preparation, accounts, installation, first harvest,
automatic updates — is in the main [`README.md` § 0](../README.md#0-installing-a-new-instance-step-by-step). This
folder holds the two scripts it uses and the provider-specific details.

| File | What it does | Run |
|---|---|---|
| `setup_server.sh` | Prepares a fresh Ubuntu 24.04 server: service account `scp`, nginx, HTTPS certificate, admin view service, schedule (off until switched on in the admin view), swap, security updates. Idempotent. | on the server, as root (README § 0, step 3) |
| `admin_user.sh` | Adds, removes or lists the accounts of the admin view. The password is hashed on the workstation. | on the workstation (README § 0, step 4) |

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

   The admin login is then `ubuntu@<static IP>`, with `-i ~/.ssh/LightsailDefaultKey-<region>.pem` on `ssh` and `scp`
   (or add the key to the agent once: `ssh-add ~/.ssh/LightsailDefaultKey-<region>.pem`).

Any other provider (for example Switch Cloud) works the same way: an Ubuntu 24.04 VM with 2 GB, a fixed IP, ports 22, 80
and 443 open, an account with `sudo`.

## DNS

At your DNS provider, add an **A** record from the map's name to the server's static IP. Keep the TTL low (e.g. 300)
while testing. Check with `dig +short <domain>`.

Keep, for each instance, the exact `setup_server.sh` command you used (README § 0, step 3) next to its deployment
settings (`deploiement/config.<id>.env`, not in git): every later run needs the same settings.
