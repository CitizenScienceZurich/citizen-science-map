---
description: Judgment pass of the SCP map — processes the queue of candidates, integrates, checks the perimeter, builds and proposes the deployment
---

# /lance — judgment pass

When the user says "lance", carry out the procedure described in `docs/passe-lance.md`, in order: prepare (server
snapshot, alerts, queue), read and decide, write the decisions, check and build.

Rules to keep:

- Judge on a copy of the server's data; decisions are applied on the server (`docs/passe-lance.md`, top), with the
  user's agreement each time.
- Never correct a data source by hand: an editorial correction is an override with a reason in
  `retours_scp_overrides.json` (data folder of the server); the decisions of the pass go through `appliquer_jugements.py`.
- Store the decisions file in `jugements/YYYY-MM-DD.json` and commit it with the rest.
- Judge on the real abstract, not on the title; check the perimeter (`scp_perimetre`) before keeping a publication;
  a removal cites its source. The public site is in French: write the reasons and card texts in French.
- Before deploying: `bash tests/lancer_tests.sh`, then ask the user's agreement for the deployment and for any
  removal of a card.
- End with a report: what was integrated, discarded, removed, and what remains to be decided.
