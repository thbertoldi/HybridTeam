# Task Studio keyboard walkthrough

## Offline regression

Use an existing Studio dependency tree, Node 22, Playwright 1.65.1 and its Chromium browser. The test resolves Playwright from `tests/rancher-ui` or `NODE_PATH`. For an existing browser outside the Playwright cache, set `CHROMIUM_EXECUTABLE_PATH` to its executable. From the repository root run the following commands.

```sh
out=$(mktemp -d /tmp/studio-keys.XXXXXXXX)
npm --offline --prefix workspace/ui run build -- --outDir "$out/dist"
HT_STUDIO_DIST="$out/dist" node --test workspace/lab/check-keyboard.cjs
```

The [keyboard test](check-keyboard.cjs) runs headless at 1280 and 390 pixels wide. It serves the compiled UI and synthetic GET responses inside an offline browser context. Unexpected requests, including writes, fail the test. No login or server is needed.

## Check the workflow with a reviewer

Invite a developer unfamiliar with the cluster. Prepare a disposable training project with the same example tasks as the test. Give the participant edit access to their own tasks and read-only catalog access. Keep the session separate from live work.

1. Starting in Task studio, use only the keyboard. Find **My actions**. Ask which plan belongs to the participant and why the teammate’s **Review timeout rules** is absent.
2. Open **Check retry limits**. Ask the participant to read **Planned revision**, then follow **Retry checks**. Record whether they distinguish the captured 1.2.0 instructions from the current 1.3.0 revision pending review. Leave **Run in Substrate** untouched.
3. Return to Task studio. Open **Define retry behavior** and dismiss the optional Case check. Ask the participant to read the remaining criterion, “Reject negative limits.” Stop before **Confirm brief & plan**. Dismissal here is local.

Record where focus became hard to follow, any prompts needed and whether the participant distinguished inspection from approval. The regression cannot establish human understanding, screen reader announcements, physical mobile keyboard behavior, live permission enforcement or persistence after confirmation.
