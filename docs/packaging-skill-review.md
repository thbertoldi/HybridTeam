# Review a local openSUSE skill update

Use [the pinned distribution](engineering-skills.md#review-the-upstream-packaging-skill) as the baseline. The [review tool](../tools/stage_packaging_skill.py) compares the entire `skills/opensuse-packaging` directory plus the root README and license. It reads files locally. It never executes helpers or changes the pin.

## Compare two checkouts

From the repository root, set `base` and `candidate` to local checkout directories and `catalog_json` to a project export. Use two unmodified checkouts when comparing upstream file modes. Staging deliberately removes execute bits. Comparing a checkout to a staged copy will show those differences.

```sh
python3 -B tools/stage_packaging_skill.py "$base" --compare "$candidate" \
  --catalog "$catalog_json" > review.json
```

Exit 0 means identical paths, bytes and file execute bits in scope. Exit 1 returns a JSON change list for review. Exit 2 means the comparison failed, for example because of an invalid baseline, symlink, unsupported file, unreadable export or size limit. The tool accepts up to 4 MiB of contents and 1,024 entries below the skill directory.

Review each changed path, including changes to guidance. `executionSensitive` highlights the entry point, agents, scripts, files with a shebang and files with execute bits on either side. This heuristic cannot rule out other ways to invoke code. The two content digests can match even when a mode changed. Inspect `changes` for that distinction.

### Assess impact

Supply one or more local JSON files after `--catalog`. Each can contain a `CatalogEntry`, an array of entries or a Kubernetes list from a **single cluster**. Omit the option if no export is available. The resulting `catalogImpact` is then `null`.

- `packageSkills` lists skills whose `spec.reference` equals `sha256:<pinned manifest digest>` or the exact upstream `/tree/<pinned commit>/skills/opensuse-packaging` URL.
- `profilePins` lists agents declaring one of those skills in both `components` and `componentVersions` with matching version and explicit namespace. The list includes inactive profiles. A pin alone cannot establish eligibility or actual use.
- `sourceCitations` covers other skills whose instructions cite the commit. The OBS and IBS planning templates cite upstream guidance without importing the distribution.

## Rehearse a refusal

Use a private temporary directory with no concurrent writers. This example changes only a copy and requires no catalog export.

```sh
set -eu
umask 077
work=$(mktemp -d)
tool=tools/stage_packaging_skill.py
python3 -B "$tool" "$base" --out "$work/pinned" > "$work/manifest.json"
cp -R "$work/pinned" "$work/candidate"
python3 -B "$tool" "$work/candidate" --check-copy > "$work/initial.json"
file="$work/candidate/skills/opensuse-packaging/scripts/build-summary.sh"
printf '\n# Synthetic change for review\n' >> "$file"
rc=0
python3 -B "$tool" "$work/pinned" --compare "$work/candidate" > "$work/diff.json" || rc=$?
test "$rc" = 1
cat "$work/diff.json"
rc=0
python3 -B "$tool" "$work/candidate" --check-copy || rc=$?
test "$rc" = 2
```

Run `--check-copy` again on the staged copy immediately before handing it to a reviewer. Stop on any failure. This checks the fixed content pin and rejects executable bits. It provides no signature verification, ongoing protection against later changes, runtime isolation, approval or permission to run a helper.
