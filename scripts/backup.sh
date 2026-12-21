#!/bin/sh
set -eu
umask 077

snapshot() (
    kind=$1
    root="/backups/$kind"
    mkdir -p "$root"
    tmp=$(mktemp -d "$root/.writing-XXXXXX")
    verify=$(mktemp -d)
    chown postgres "$verify"
    trap 'gosu postgres pg_ctl -D "$verify/data" -m immediate stop >/dev/null 2>&1 || true
          rm -rf "$verify" "$tmp"' EXIT
    gosu postgres initdb -D "$verify/data" -U postgres --auth-local=trust --auth-host=reject >/dev/null
    gosu postgres pg_ctl -D "$verify/data" -l "$verify/server.log" -o "-k $verify -c listen_addresses=''" -w start >/dev/null
    for db in access tasks_print submissions; do
        pg_dump -h postgres -U postgres -Fc -f "$tmp/$db.dump" "$db"
        createdb -h "$verify" -U postgres "$db"
        pg_restore -h "$verify" -U postgres -d "$db" --no-owner --no-acl --exit-on-error "$tmp/$db.dump"
        psql -h "$verify" -U postgres -d "$db" -v ON_ERROR_STOP=1 -Atc 'SELECT count(*) FROM pg_tables WHERE schemaname = current_schema()' > "$tmp/$db.tables"
    done
    (cd "$tmp" && sha256sum ./*.dump > SHA256SUMS && sha256sum -c SHA256SUMS)
    target="$root/$(date -u +%Y%m%dT%H%M%SZ)-${tmp##*-}"
    mv "$tmp" "$target"
    echo "Проверено восстановление трёх баз: $target"
    if [ "$kind" = regular ]; then
        ls -1dr "$root"/20* | tail -n +4 | while read -r old; do
            case "$old" in /backups/regular/20*) rm -rf "$old" ;; esac
        done
    fi
)

case "$1" in
    protected|regular) snapshot "$1" ;;
    schedule) while true; do snapshot regular; sleep 86400; done ;;
    *) exit 2 ;;
esac
