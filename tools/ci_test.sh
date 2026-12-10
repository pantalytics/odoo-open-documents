#!/usr/bin/env bash
# Install pan_documents with Sales and Project in a fresh database, run its
# tests and OCA dms's, then uninstall it and check the uninstall was clean.
#
# Default: the official Odoo image, Docker only (CI and laptops).
# ODOO_SRC=/path/to/odoo ODOO_PYTHON=/path/to/python: a local Odoo instead,
#   against the Postgres in DB_HOST/DB_USER/DB_PASSWORD (default localhost,
#   odoo, odoo). For a cloud session without Docker.
# OCA_DMS: a checkout of OCA/dms to use instead of cloning one.
# OCA_DMS_REF: the branch or commit to clone (default the series).
# ODOO_IMAGE / PG_IMAGE override the images (e.g. a registry mirror).
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
series="$(python3 -c "import ast;print('.'.join(ast.literal_eval(open('$here/pan_documents/__manifest__.py').read())['version'].split('.')[:2]))")"
work="$(mktemp -d)"
log="$work/odoo.log"
ulog="$work/uninstall.log"
net="pan-documents-ci-$$"
cleanup() {
  docker rm -f "$net-db" >/dev/null 2>&1 || true
  docker network rm "$net" >/dev/null 2>&1 || true
  rm -rf "$work"
}
trap cleanup EXIT

oca="${OCA_DMS:-}"
if [[ -z "$oca" ]]; then
  oca="$work/oca-dms"
  git init -q "$oca"
  git -C "$oca" fetch -q --depth 1 https://github.com/OCA/dms "${OCA_DMS_REF:-$series}"
  git -C "$oca" checkout -q FETCH_HEAD
fi
echo "OCA/dms at $(git -C "$oca" rev-parse HEAD 2>/dev/null || echo unknown)"

# Sales and Project are optional for the module and required for its tests.
odoo_args=(-i pan_documents,sale,project --test-enable --test-tags="/pan_documents,/dms"
  --stop-after-init --log-level=test)
uninstall='env["ir.module.module"].search([("name", "=", "pan_documents")]).button_immediate_uninstall()
env.cr.commit()
state = env["ir.module.module"].search([("name", "=", "pan_documents")]).state
left = env["ir.ui.view"].search_count([("name", "like", ".form.pan_documents")])
print("pan_documents after uninstall:", state, "views left:", left, "folders kept:", env["dms.directory"].search_count([]))
assert state == "uninstalled" and not left'

if [[ -n "${ODOO_SRC:-}" ]]; then
  db="documents_ci_$$"
  odoo=("${ODOO_PYTHON:-python3}" "$ODOO_SRC/odoo-bin")
  conn=(-d "$db" --db_host="${DB_HOST:-localhost}" --db_user="${DB_USER:-odoo}" --db_password="${DB_PASSWORD:-odoo}"
    --addons-path="$ODOO_SRC/addons,$oca,$here")
  drop() { PGPASSWORD="${DB_PASSWORD:-odoo}" dropdb -h "${DB_HOST:-localhost}" -U "${DB_USER:-odoo}" --if-exists "$db" || true; }
  trap 'drop; cleanup' EXIT
  "${odoo[@]}" "${conn[@]}" --http-port="${HTTP_PORT:-18669}" "${odoo_args[@]}" 2>&1 | tee "$log"
  echo "$uninstall" | "${odoo[@]}" shell "${conn[@]}" --no-http 2>&1 | tee "$ulog"
else
  odoo_image="${ODOO_IMAGE:-odoo:$series}"
  pg_image="${PG_IMAGE:-postgres:16}"
  docker network create "$net" >/dev/null
  docker run -d --name "$net-db" --network "$net" \
    -e POSTGRES_USER=odoo -e POSTGRES_PASSWORD=odoo -e POSTGRES_DB=postgres "$pg_image" >/dev/null
  for _ in $(seq 1 30); do docker exec "$net-db" pg_isready -U odoo >/dev/null 2>&1 && break; sleep 1; done
  # The image's entrypoint takes the database from HOST / USER / PASSWORD.
  run=(docker run --rm -i --network "$net" -v "$here:/mnt/extra-addons:ro" -v "$oca:/mnt/oca:ro"
    -e HOST="$net-db" -e USER=odoo -e PASSWORD=odoo "$odoo_image")
  paths=(--addons-path=/usr/lib/python3/dist-packages/odoo/addons,/mnt/oca,/mnt/extra-addons)
  "${run[@]}" odoo -d ci "${paths[@]}" "${odoo_args[@]}" 2>&1 | tee "$log"
  echo "$uninstall" | "${run[@]}" odoo shell -d ci "${paths[@]}" --no-http 2>&1 | tee "$ulog"
fi

summary="$(grep -E "[0-9]+ failed, [0-9]+ error\(s\) of [0-9]+ tests" "$log" | tail -1 || true)"
echo "summary: ${summary:-none}"
[[ -n "$summary" ]] || { echo "No test summary: the tests did not run."; exit 1; }
[[ "$summary" =~ \ 0\ failed,\ 0\ error ]] || exit 1
[[ ! "$summary" =~ of\ 0\ tests ]] || { echo "Zero tests ran."; exit 1; }
grep -q "pan_documents.tests" "$log" || { echo "pan_documents's own tests did not run."; exit 1; }
! grep -q "pan_documents: .* is not installed" "$log" || { echo "A test skipped itself: an app is missing."; exit 1; }
! grep -qE " (ERROR|CRITICAL) " "$log" || { echo "The test run logged an error."; exit 1; }
grep -q "pan_documents after uninstall: uninstalled views left: 0" "$ulog" || { echo "The uninstall did not finish cleanly."; exit 1; }
! grep -qE " (ERROR|CRITICAL) |Traceback" "$ulog" || { echo "The uninstall logged an error."; exit 1; }
echo "Uninstall clean."
