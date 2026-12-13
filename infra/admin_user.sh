#!/bin/bash
# Accounts of the admin view (/admin/), from a workstation, over ssh with an account that has sudo on the server.
#
#   bash infra/admin_user.sh ubuntu@map.example.org add anna      # asks the password twice, here
#   bash infra/admin_user.sh ubuntu@map.example.org remove anna
#   bash infra/admin_user.sh ubuntu@map.example.org list
#
# The password is hashed here (openssl passwd -apr1); only the hash is sent. nginx reads the file at each request:
# no reload needed. The name is what the admin view shows next to each decision.
set -euo pipefail
FILE=/etc/nginx/scp-admin.htpasswd
[ $# -ge 2 ] || { sed -n '2,9p' "$0" | sed 's/^# \{0,1\}//'; exit 2; }
HOST="$1"; ACTION="$2"; NAME="${3:-}"
case "$ACTION" in add|remove) [ -n "$NAME" ] || { echo "a name is needed" >&2; exit 2; } ;; list) ;; *) echo "add, remove or list" >&2; exit 2 ;; esac
case "$NAME" in *[!A-Za-z0-9._-]*) echo "name: letters, digits, . _ - only" >&2; exit 2 ;; esac

case "$ACTION" in
  add)
    read -rsp "password for $NAME: " P1; echo
    read -rsp "again: " P2; echo
    [ "$P1" = "$P2" ] || { echo "the two passwords differ" >&2; exit 1; }
    [ ${#P1} -ge 12 ] || { echo "at least 12 characters" >&2; exit 1; }
    HASH=$(openssl passwd -apr1 "$P1")
    unset P1 P2
    # the line goes over stdin: the hash has « $ » signs that no shell must read
    printf '%s:%s\n' "$NAME" "$HASH" | ssh "$HOST" "sudo sh -c 'touch $FILE; grep -v \"^$NAME:\" $FILE > $FILE.tmp || true; \
      cat >> $FILE.tmp; chown root:www-data $FILE.tmp; chmod 640 $FILE.tmp; mv $FILE.tmp $FILE'"
    echo "account $NAME set" ;;
  remove)
    ssh "$HOST" "sudo sh -c 'grep -v \"^$NAME:\" $FILE > $FILE.tmp || true; chown root:www-data $FILE.tmp; chmod 640 $FILE.tmp; mv $FILE.tmp $FILE'"
    echo "account $NAME removed" ;;
  list)
    ssh "$HOST" "sudo cut -d: -f1 $FILE" ;;
esac
