# Release candidate review

The source-file list is an inventory of candidate paths, not an approval.
The exporter reads a committed Git tree, checks its exact file list and
non-executable regular-file modes, applies limited secret indicators and writes a new
directory without Git history or working-tree changes.

```bash
python -m scripts.release_snapshot --commit HEAD --check-only
python -m scripts.release_snapshot --commit HEAD --output ../private-release-candidate
```

The second command creates source/ and manifest.json, with byte lengths and
SHA-256 hashes per file. Keep both private until review is complete.
The scan does not recognize arbitrary client information or prove absence
of secrets; it cannot establish copyright ownership or contractual rights.
It does not sanitize earlier commits, branches, tags, PRs, Actions artifacts
or external copies.

## Manual release gate for the initial private-to-public snapshot

- [ ] Inspect every candidate file, including fixtures, docs, dependency files and benchmark metadata.
- [ ] Verify no client identifiers, internal paths, private datasets, credentials or confidential results are present.
- [ ] Confirm rights to distribute all source and dependencies; choose and add a license after review.
- [ ] Check references to private Actions runs and source commits; explain or replace unavailable links.
- [ ] Build and test from a fresh candidate checkout, including optional integrations and docs quickstarts.
- [ ] Confirm a private vulnerability reporting channel and review repository settings.
- [ ] Obtain explicit owner approval to publish and create a separate new Git repository from the approved source files only.

Publish only reviewed source from a clean distribution repository. Do not transfer
unreviewed development history, upload a package or publish an artifact as a substitute for this review. CI checks the candidate
tree but does not publish an export or mark these manual steps complete.

## Subsequent releases from the public distribution repository

For each new source tag, verify the exact intended commit, review all changes
since the previous tag for confidentiality and distribution rights, run the
full CI suite from that commit, test the installed package and supported
quickstarts, and confirm the version and changelog agree. Do not transfer
private history or unpublished client assets to the distribution repository.
Tag only after release authorization; source release does not imply PyPI or
other package-registry publication.
