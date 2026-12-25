#!/bin/sh
# The end of the judges' demo, in Cloud Shell (WEB-062, RUNBOOK.md, E). Deletes for good, in the demo's own project and nowhere else.
#   sh end.sh server    the server and its disks
#   sh end.sh backups   the backups, and the recycle bin behind them
#   sh end.sh rest      the address, the secrets and the project, when nothing of a judge is left
set -eu
stop() { echo "STOP: $1. Nothing was deleted." >&2; exit 1; }
case ${1:-} in server | backups | rest) ;; *) stop "say what: server, backups or rest" ;; esac
PROJECT="" REGION="" ZONE=""
[ -r "$HOME/demo.env" ] || stop "demo.env is not there (B1)"
(. "$HOME/demo.env") 2> /dev/null || stop "demo.env names no project (B1)"
. "$HOME/demo.env"
[ -n "$PROJECT" ] && [ -n "$REGION" ] && [ -n "$ZONE" ] || stop "demo.env names no project, no region or no zone (B1)"
g() { gcloud "$@" --project="$PROJECT" --quiet; }  # the project stands in every call, whatever Cloud Shell has chosen
servers() { g compute instances list --format='value(name)'; }
disks() { g compute disks list --format='value(name)'; }
backups() { g compute snapshots list --format='value(name)'; }
bin() { g beta compute recoverable-snapshots list --format='value(name)'; }

# Only the demo's project has an account for the demo's server (B2).
g iam service-accounts describe "demo-vm@$PROJECT.iam.gserviceaccount.com" > /dev/null || stop "$PROJECT is not the demo's project, or Google does not answer"
name=$(gcloud projects describe "$PROJECT" --format='value(name)')
look() { servers=$(servers); d=$(disks); b=$(backups); r=$(bin); kept=$(echo $d $b $r); }  # one by one: a list that Google does not give ends all of it
look
[ "$1" != rest ] || [ -z "$servers$kept" ] || stop "first the server and the backups; still there: $servers $kept"
echo "Project $name, ID $PROJECT. Servers: ${servers:-none}. Disks, backups, recycle bin: ${kept:-none}."
printf 'What belongs to "%s" is deleted for good. To go on, type the ID of the project: ' "$1"
read -r typed || typed=""
[ "$typed" = "$PROJECT" ] || stop "that is not $PROJECT"

case $1 in
  server)
    if [ -n "$servers" ]; then
      g compute instances update demo-vm --zone="$ZONE" --no-deletion-protection
      g compute instances delete demo-vm --zone="$ZONE"
    fi
    all=$(disks); for x in $all; do g compute disks delete "$x" --zone="$ZONE"; done
    look; left=$(echo $servers $d) ;;
  backups)
    all=$(backups); for x in $all; do g compute snapshots delete "$x"; done
    all=$(bin); for x in $all; do g beta compute recoverable-snapshots delete "$x"; done
    look; left=$(echo $b $r) ;;
  rest)
    all=$(g compute addresses list --format='value(name)'); for x in $all; do g compute addresses delete "$x" --region="$REGION"; done
    all=$(g secrets list --format='value(name)'); for x in $all; do g secrets delete "$x"; done
    gcloud projects delete "$PROJECT" --quiet
    left="" ;;
esac
[ -z "$left" ] || { echo "NOT DONE. Still there: $left" >&2; exit 1; }
echo "DONE: $1"
