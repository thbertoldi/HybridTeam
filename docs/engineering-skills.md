# Engineering skill templates

Start from a real engineering question and give the reviewer a concrete artifact. Each template is a versioned, editable `SKILL.md`. Picking one copies instructions. Access to a repository, tenant, build service or shell requires a separate grant.

| Template and capability | Supply | Ask the agent to return |
| --- | --- | --- |
| [SUSE Observability](../workspace/ui/src/skills/suse-dashboard-design/SKILL.md) · `observability.dashboard.design` | A redacted dashboard export, target version and metric samples | A small YAML change with panel units, queries, expected values and rollback. Without a compatible export, ask for a panel plan. |
| [OpenTelemetry](../workspace/ui/src/skills/otel-collector-review/SKILL.md) · `otel.pipeline.review` | Collector distribution and ordered configuration | A pipeline review showing where a signal stops, which checks ran and how to test an actual export. |
| [Public OBS](../workspace/ui/src/skills/obs-build-plan/SKILL.md) · `obs.build.prepare` | Package revision, project, repository, architecture and permitted log excerpts | A build plan or diagnosis with a check per target and flavor. Separate local results from remote results. |
| [Internal IBS](../workspace/ui/src/skills/ibs-build-plan/SKILL.md) · `ibs.build.prepare` | Cleared project procedure, destination alias, product stream and redacted results | A scoped plan or a list of missing prerequisites. Keep the internal source, logs and destination inside the approved boundary. |

The OBS procedure can suggest what to inspect. The [Studio build-history check](obs-studio.md#try-it-without-a-cluster) is a separate operation with its own permission. The user chooses when to read. The executor receives no OBS or IBS access from the template.

## Try the workflow

1. In the [local pilot](studio-codex.md#start-github-planning-only), open **Curation → Templates**, find **Review an OpenTelemetry Collector pipeline** and choose **Inspect instructions and limits**. Select **Use template**, check the name and version and choose **Create draft**. Edit the procedure and choose **Preview draft**, then **Download SKILL.md** or **Catalog draft**. The JSON is disabled and has no review.
2. With `--lessons`, **Save private revision** records a pending item. A local review can make a revision available as an optional [project memory reference](project-memory.md). The local Codex profile keeps its existing execution skills. A private decision has no authority in another project.
3. In a configured project, a curator opens **Catalog → Register component → Skill → Start from an engineering template**. **Fill from template** is available on a blank form. Check that the instruction header, ID, description and version agree after editing. **Save for review** writes a [project component](catalog.md). To offer the revision, select **Offer this revision after approval** before saving. Changing the saved specification requires review of the new generation.
4. For execution, a reviewer must approve the enabled skill. A curator pins it alongside a compatible model, harness and runtime in an executor profile. Review the changed profile separately. Check the task plan and the actual run inputs before attributing use. These templates provide written deliverables. They do not configure or invoke external tools.

A practical first task is to review an OTLP trace pipeline that names `debug/missing` when only `debug/fixture` is configured. Ask for the smallest correction, a way to check it with the target binary and one remaining uncertainty. A useful answer identifies the missing exporter and distinguishes configuration validation from evidence of delivered spans. The [controller test](../tests/test_engineering.py) uses a simulated classifier and synthetic reviews to check selection, prompt content and stale revision handling.

## Compare the same pipeline before and after a change

Run the [optional local check](../lab/collector_check.py) with Python 3.11 or later and a trusted Collector executable. The fixture was exercised with SUSE AI OpenTelemetry Collector 0.160.0. It depends on the OTLP receiver, attributes processor, debug exporter and that build's startup and debug log formats.

```sh
python3 -B lab/collector_check.py /path/to/suse-ai-opentelemetry-collector
```

The first pipeline declares a filter for a synthetic attribute but leaves it out of the active trace pipeline. The second enables it. Both must validate. Each starts a short-lived receiver on a loopback port and sends one [OTLP/HTTP](https://opentelemetry.io/docs/specs/otlp/) span to a local debug exporter. Expect one matching span and one retained marker per run, with `restrictedAttribute` going from 1 to 0. The check discards its temporary log and reports the executable digest and counts. It does not test ingestion by a remote backend, model output or an agent's authority to run a command.

## Review the upstream packaging skill

The [openSUSE project](https://github.com/openSUSE/openSUSE-packaging-skill/tree/f24258e2c9494f75f1e878cd9b8f53aa83c5ddaf) distributes the entire `skills/opensuse-packaging` directory under [Apache-2.0](https://github.com/openSUSE/openSUSE-packaging-skill/blob/f24258e2c9494f75f1e878cd9b8f53aa83c5ddaf/LICENSE). Revision `v4.12.1` includes 87 files. Its entry point has 39,634 characters (39,997 UTF-8 bytes) and fits the [Studio inline instruction limit](studio-codex.md#large-skill-revisions). Registering the entry point leaves its scripts and reference files outside the catalog. The OBS and IBS templates are independent planning procedures. They do not replace the upstream package.

Prepare a private review directory from a local checkout. The clone below is only needed if the sources are missing. The [verifier](../tools/stage_packaging_skill.py) itself works offline.

```sh
umask 077
work=$(mktemp -d)
git clone --branch v4.12.1 --depth 1 https://github.com/openSUSE/openSUSE-packaging-skill.git "$work/source"
test "$(git -C "$work/source" rev-parse HEAD)" = f24258e2c9494f75f1e878cd9b8f53aa83c5ddaf
python3 -B tools/stage_packaging_skill.py "$work/source" --out "$work/review" > "$work/pin.json"
python3 -B tools/stage_packaging_skill.py "$work/review" --check-copy > "$work/check.json"
cmp "$work/pin.json" "$work/check.json"
```

Before adopting an update, [compare the two distributions](packaging-skill-review.md). Inspect changed scripts, execute bits and references in the supplied catalog exports. Recheck the staged copy before handing it to a reviewer.

The pinned digest covers the relative names and SHA-256 values of every distributed file, the root README and the license. Use a clean checkout. A missing, changed, additional or linked file in the distribution fails verification. The output directory must be new. Files are copied from the checked bytes with mode `0600`. This is an integrity check for the expected contents. It does not establish signer identity, prevent interpreter invocation or approve a package for execution.

The [upstream instructions](https://github.com/openSUSE/openSUSE-packaging-skill/blob/f24258e2c9494f75f1e878cd9b8f53aa83c5ddaf/skills/opensuse-packaging/SKILL.md) target `geectl`. Check tool versions and source authority per project. Treat [classic OBS builds](https://openbuildservice.org/help/manuals/obs-user-guide/cha-obs-local-building) and internal IBS workflows separately. A public search result cannot establish permission to access an internal project.

## Acceptance checks before a live trial

- **Collector** — Use the [matching Collector binary](https://opentelemetry.io/docs/collector/configuration/) to validate a broken and a corrected pipeline. Then send one synthetic event to an isolated receiver and verify a single export with a forbidden attribute removed. Follow the [sensitive-data guidance](https://opentelemetry.io/docs/security/handling-sensitive-data/).
- **Dashboard** — Inspect a compatible baseline with the [SUSE Observability CLI](https://documentation.suse.com/external-tree/en-us/cloudnative/suse-observability/latest/en/setup/cli/cli-sts.html). Compare expected query results against the same workload before any separately authorized change. Keep one tenant per read.
- **Packaging** — Start with a public build log for a pinned source revision. An OBS-only identity must have no IBS access. Demonstrate read, build and submit as separate decisions. Inspect scripts and their dependencies before granting even a local execution path.
- **Revision control** — Show which profiles use the old revision. Withdraw it after planning and demonstrate that dispatch stops. Retain historical receipts for already completed runs. A transfer to another project requires a new review there.
