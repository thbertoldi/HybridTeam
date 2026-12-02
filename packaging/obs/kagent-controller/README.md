# kagent controller image

The [OBS package](https://build.opensuse.org/package/show/home:thbertoldi:HybridTeam/kagent-controller) builds kagent 1.0.1 for x86_64 using SUSE BCI 15.7 and Go 1.27. The image runs `/app` as UID and GID 65532.

```text
registry.opensuse.org/home/thbertoldi/hybridteam/containers/hybridteam/kagent-controller@sha256:a773869b938a81b4420e8dcb1ab4605e36161396dd86a71d399958be65aa0bd8
```

Run `./prepare-sources.sh OSC_CHECKOUT` to prepare the [upstream source](https://github.com/kagent-dev/kagent/tree/558e3d761d8ed2b0d23bfef1867a9d1915210121) and vendored Go modules. The container build uses `GOPROXY=off` and `-mod=vendor`.
