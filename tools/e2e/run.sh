#!/bin/sh
# Every scenario script, one after the other, against a throwaway Odoo with
# pan_documents, Contacts, Sales and Project and Odoo's demo data (admin/admin).
#   BASE=http://127.0.0.1:8123 DB=documents tools/e2e/run.sh [script ...]
cd "$(dirname "$0")" || exit 2
failed=0
for name in ${*:-rights links chatter folders mistakes screens files hasty}; do
    node "$name.cjs" || failed=1
done
exit $failed
