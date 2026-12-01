# HybridTeam

**HybridTeam** é o projeto da Hack Week 26 para criar, catalogar e compartilhar configurações de agentes e executá-las em um ambiente controlado. O primeiro agente resume um relatório de CI. Seu pacote identifica a revisão da definição, da skill e o vínculo de modelo que o ambiente precisa fornecer. [Pacote de exemplo](catalog/ci-summary/0.1.0/package.yaml)

| O que abrir | O que já existe |
| --- | --- |
| [Apresentação editável](slides/HybridTeam.pptx) | Slides em inglês com a proposta, os componentes e os resultados dos testes. |
| [Arquitetura](docs/architecture.md) | Core em Kubernetes, permissões, curadoria, histórico por agente ou PR e [integração proposta com o SUSE AI Factory](docs/architecture.md#where-suse-ai-factory-fits). |
| [Comparação dos motores de execução](docs/runtime-engines.md) | O que podemos usar de Substrate, `env`, kagent e OpenHands por API, o que foi testado e o que cabe ao HybridTeam implementar. |
| [Formato e catálogo](docs/catalog.md) | Manifesto versionado, definição Open Agent Spec, Agent Skill e um adaptador executável para kagent. |
| [Sandbox e fichas de avaliação](lab/README.md) | Acessos locais, comandos de controle e duas fichas com resultados e limites observados. |
| [Pauta de planejamento](knowledge/PLANNING-MEETING-AGENDA.md) | Perguntas em inglês para a reunião com o colega. |

## Experimentar na máquina local

A interface do kagent mostra o agente `ci-summary-v0-1-0`. O OpenHands tem uma conversa em que a leitura de um arquivo pode ser conferida nos eventos. Os dois usam o Ollama local. [Catálogo do kagent](http://127.0.0.1:18081/agents) · [OpenHands Canvas](http://127.0.0.1:18080/canvas/)

```sh
./lab/sandbox status
python3 tools/catalog.py list --task ci-report-summary
python3 tools/catalog.py verify
```

O protótipo executa o kagent em um cluster kind dedicado e o OpenHands em um contêiner Docker com workspace próprio. Para a plataforma compartilhada, a proposta é que o desenvolvedor se conecte ao core e a sessão rode no servidor. Herdr é um candidato a cliente. O core deverá aplicar as permissões do projeto e registrar o que cada execução realmente usou. [Desenho e decisões em aberto](docs/architecture.md)

## Origem

A proposta foi inscrita como *Sharing and Reusing Specialized AI Agents Across SUSE*. Os primeiros rascunhos usavam *Brain of the Firm*. O plano inicial e a taxonomia continuam disponíveis como histórico. A arquitetura e as fichas acima registram a direção atual. [Proposta original](knowledge/PROPOSTA-2026-10-27.md) · [Taxonomia inicial](knowledge/taxonomia.yaml) · [Plano exploratório](knowledge/PLANO-DA-HACK-WEEK.md) · [Projeto na Hack Week](https://hackweek.opensuse.org/26/projects/sharing-and-reusing-specialized-ai-agents-across-suse)

A caracterização dos agentes aproveita a leitura de Barbaste et al. sobre onze harnesses de código. A dissertação tem pergunta e avaliação próprias. Para o trabalho de implementação, Codex é a ferramenta prevista e Helm Code é uma opção para tarefas menores. [Estudo dos onze sistemas](https://arxiv.org/abs/2609.00006v1)
