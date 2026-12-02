# HybridTeam

**HybridTeam** é uma fábrica de software que combina o trabalho humano e o de agentes e facilita o reuso do conhecimento organizacional. O usuário instala o HybridTeam a partir do catálogo de Blueprints da **SUSE AI Factory**. O Rancher é o painel para o catálogo, as ferramentas e o acesso por projeto em Kubernetes. A experiência desejada no Herdr é conectar-se à instalação da equipe, acompanhar as execuções e responder quando uma atividade precisa de uma pessoa. [Instalação e dependências](deploy/ai-factory/README.md) · [Interfaces do produto](docs/product-interfaces.md)

Uma tarefa de engenharia de software passa por elicitação e resulta numa atividade detalhada. Com o conhecimento, os casos e os recursos permitidos naquele domínio, o planejador recomenda uma configuração de harness para um executor. A avaliação do que aconteceu pode alimentar um novo caso. [Fluxo proposto](docs/framework.md)

| O que abrir | O que já existe |
| --- | --- |
| [Como a plataforma funciona](docs/framework.md) | Da definição de um agente ao plano de execução e à avaliação. Exemplos de um revisor de mudanças e de um autor de correções de documentação. |
| [Do ticket à configuração do executor](docs/task-to-harness.md) | Ideias de desenho e um exemplo local de adaptação de uma configuração. |
| [Catálogo Kubernetes](charts/hybridteam-catalog) · [Extensão Rancher](charts/hybridteam-rancher) | Chart de recursos de catálogo e RBAC no cluster de destino, com um chart para a interface no cluster de gerenciamento. |
| [Apresentação editável](slides/HybridTeam.pptx) | Slides em inglês com a proposta, os componentes e os resultados dos testes. |
| [Arquitetura](docs/architecture.md) | Core em Kubernetes, isolamento de processos e workspaces, políticas por projeto e opções de runtime. |
| [Comparação dos motores de execução](docs/runtime-engines.md) | O que podemos usar de Substrate, `env`, kagent e OpenHands por API, o que foi testado e o que cabe ao HybridTeam implementar. |
| [Papel do OpenHands](docs/openhands-decision.md) | Capacidade já observada nos candidatos e teste que justificaria acrescentar outro adaptador. |
| [Formato e catálogo](docs/catalog.md) | Manifesto versionado, definição Open Agent Spec, Agent Skill e um adaptador executável para kagent. |
| [Ficha de avaliação por execução](lab/agent-evaluation.md) | Critérios de qualidade, permissões e evidência aplicados a dois registros reais. |
| [Sandbox e testes locais](lab/README.md) | Acessos ao kagent e ao OpenHands, comandos de controle e limites observados. |
| [Pauta de planejamento](knowledge/PLANNING-MEETING-AGENDA.md) | Perguntas em inglês para a reunião com o colega. |

## Experimentar na máquina local

A interface do kagent mostra o agente `ci-summary-v0-1-0`. O OpenHands tem uma conversa em que a leitura de um arquivo pode ser conferida nos eventos. Os dois usam o Ollama local. [Catálogo do kagent](http://127.0.0.1:18081/agents) · [OpenHands Canvas](http://127.0.0.1:18080/canvas/)

```sh
./lab/sandbox status
python3 tools/catalog.py list --task ci-report-summary
python3 tools/catalog.py verify
```

O protótipo executa o kagent em um cluster kind dedicado e o OpenHands em um contêiner Docker com workspace próprio. Para a plataforma compartilhada, a proposta é que o desenvolvedor se conecte ao core e a sessão rode no servidor. O Herdr será um cliente remoto da plataforma. O core deverá aplicar as permissões do projeto e registrar o que cada execução realmente usou. [Desenho e decisões em aberto](docs/architecture.md)

## Origem

A proposta foi inscrita como *Sharing and Reusing Specialized AI Agents Across SUSE*. Os primeiros rascunhos usavam *Brain of the Firm*. O plano inicial e a taxonomia continuam disponíveis como histórico. A arquitetura e as fichas acima registram a direção atual. [Proposta original](knowledge/PROPOSTA-2026-10-27.md) · [Taxonomia inicial](knowledge/taxonomia.yaml) · [Plano exploratório](knowledge/PLANO-DA-HACK-WEEK.md) · [Projeto na Hack Week](https://hackweek.opensuse.org/26/projects/sharing-and-reusing-specialized-ai-agents-across-suse)

A caracterização dos agentes aproveita a leitura de Barbaste et al. sobre onze harnesses de código. A dissertação tem pergunta e avaliação próprias. Para o trabalho de implementação, Codex é a ferramenta prevista e Helm Code é uma opção para tarefas menores. [Estudo dos onze sistemas](https://arxiv.org/abs/2609.00006v1)
