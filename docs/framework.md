# A shared platform for coding agents

In the proposed platform, a developer receives an assigned issue in Herdr. A planning agent asks about missing details that would change the work, finds a reusable case available to the project and recommends a configuration for a less expensive executor. The developer can inspect the enriched task, what changed from the earlier case, which resources the project permits, and which actions need a person. A developer who starts in the catalog can also select a revision manually. The two paths use the same plan and run API. [Worked example and delivery plan](task-to-harness.md)

## From a definition to one real task

```mermaid
flowchart TB
    Intake["Jira, Bugzilla or manual intake"]
    Dev["Assigned developer in Herdr"]
    subgraph Cluster["Shared Kubernetes cluster"]
      direction TB
      Catalog["Catalog · versioned agents, skills, tools and knowledge"]
      Cases["Shareable cases · task, configuration, evidence and verdict"]
      Elicit["Planner elicits the goal and adapts a shared case"]
      Plan["Run plan · effective permissions, approvals, model and sandbox"]
      Worker["Isolated worker · harness and workspace for this run"]
      Tools["Project tool service · checks each requested operation"]
      Record["Run record · actions, results and checks"]
      Catalog --> Elicit --> Plan
      Cases --> Elicit
      Plan -->|authorized dispatch| Worker
      Worker -->|request| Tools
      Worker -->|session events| Record
      Tools -->|decision and result| Record
    end
    Intake --> Elicit
    Dev <-->|question and answer| Elicit
    Dev -->|manual selection of a catalog revision| Plan
    Plan -->|when approval is required| Human["Authorized human reviewer"]
    Human -->|approval for this scope| Plan
    Record --> Review["Developer reviews the result and links it to the task or PR"]
    Review -->|curated for reuse| Cases
```

**The agent definition** describes purpose, instructions, skills, knowledge sources, tool operations, model and harness requirements, requested permissions and sandbox requirements. Each shared component has an owner, revision and review status. Authors publish drafts, reviewers approve revisions, and project owners grant their use. A curator withdrawing a tool revision can find the agents that depend on it. A receiving team can import the same definition and bind it to its own projects and credentials.

**The run plan** resolves those references for one developer, project and task. It shows the actual model, harness, isolation profile, readable sources, writable paths, allowed destinations and any approval required. If the runtime cannot enforce a required restriction, the core blocks launch. During a run, the service responsible for each tool rejects operations outside the grant. The plan and policy revisions stay attached to the run ID. The cluster holds credentials and executes the work.

**The run record** links the plan to events and outcomes. A skill included in a prompt is recorded as loaded. A knowledge lookup identifies the source revision and passage returned. A tool call identifies the operation, authorization decision and result. When an adapter cannot observe an action, the record says so. Reviewers can find runs by agent revision, task or PR and attach a verdict or comment.

## Two agents a developer could inspect

These are proposed profiles for work on a PR that changes a configuration default. The developer can request either a review or a draft correction.

| Catalog field | Change reviewer | Documentation patch author |
| --- | --- | --- |
| Purpose | Find places where the change and its documentation disagree. | Prepare a documentation patch for the approved change. |
| Skill | Compare defaults and cite the lines that establish a discrepancy. | Update the affected passage and run the documentation check. |
| Knowledge | Reviewed project guide to configuration defaults. | The same guide and the team's documentation style guide. |
| Task input | Patch, base revision and PR head. | PR head, affected passage and requested change. |
| Tools and grants | Read the diff and files at the supplied revision. | Read the checkout, edit allowed documentation paths and run the designated check. |
| Isolation and oversight | Read-only checkout. Return findings to the developer. | Writable scratch workspace. Return a diff. Publishing it requires a separate grant and human approval. A person controls merge. |
| Evidence a reviewer needs | Reported discrepancy with file and revision references. | Patch, check output, changed paths and any approval for publication. |

A *skill* describes a procedure. A *knowledge source* supplies material the agent may consult. A *tool* performs an operation. The PR diff is input to this particular task. These distinctions let a developer see exactly what would change if a team shared the agent with them.

For example, suppose the code changes a default from 30 to 60 seconds and the guide still says 30. The reviewer's plan permits reading the two passages at the PR head. Its report should cite both. If the developer also wants a fix, the author's plan adds a writable documentation path and a check command. The resulting patch can be inspected before anyone authorizes publication.

## What the Hack Week framework should deliver

Two inspectable profiles, a common run preview and a scorecard that both runtimes can populate. Evaluate task quality against a fixture, permissions against observed allow/deny decisions, and component use against runtime evidence. Record model usage and human review effort alongside those results. The local kagent and OpenHands trials give us two real records with different levels of evidence. [Evaluation form and worked examples](../lab/agent-evaluation.md)

kagent and OpenHands are runtime candidates. The cluster must enforce workspace, process and network restrictions independently of the agent prompt. Each project tool must also authorize the requested action. A Rancher extension could present the catalog and reviews. An AI Factory Blueprint could install the core, a selected runtime and its sandbox policies. The core would expose the same agent and run API in either deployment. [Kubernetes isolation options](architecture.md#where-isolation-is-enforced) · [Current portable package](catalog.md)
