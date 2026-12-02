# Local Kubernetes lab

`./lab/sandbox` uses the workstation's dedicated HybridTeam kubeconfig and service units.

```sh
./lab/sandbox start
./lab/sandbox status
./lab/sandbox kubectl -n hybridteam-system get catalogentries.hybridteam.local
./lab/sandbox stop
```

On this workstation the controller uses `config.substrate.apiEndpoint=passthrough:///api.ate-system.svc:443`. The Service DNS name and TLS verification are retained.
