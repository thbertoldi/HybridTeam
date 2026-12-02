# HybridTeam

**HybridTeam** é o nome de trabalho do projeto da Hack Week 26. A proposta começa com uma tarefa de engenharia de software. Um modelo de maior capacidade esclarece o pedido com a pessoa responsável, consulta casos que o projeto pode reutilizar e recomenda uma configuração de execução. A pessoa vê o que foi reaproveitado, o que mudou e quais recursos o executor poderá usar no cluster. A avaliação da entrega alimenta o próximo caso. [Fluxo e exemplos](docs/framework.md)

| O que abrir | O que já existe |
| --- | --- |
| [Como a plataforma funciona](docs/framework.md) | Da definição de um agente ao plano de execução e à avaliação. Exemplos de um revisor de mudanças e de um autor de correções de documentação. |
| [Do ticket à configuração do executor](docs/task-to-harness.md) | Decisões, recorte da primeira demonstração e exemplo local que adapta um caso de CI registrado. |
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

O protótipo executa o kagent em um cluster kind dedicado e o OpenHands em um contêiner Docker com workspace próprio. Para a plataforma compartilhada, a proposta é que o desenvolvedor se conecte ao core e a sessão rode no servidor. Herdr é um candidato a cliente. O core deverá aplicar as permissões do projeto e registrar o que cada execução realmente usou. [Desenho e decisões em aberto](docs/architecture.md)

## Origem

A proposta foi inscrita como *Sharing and Reusing Specialized AI Agents Across SUSE*. Os primeiros rascunhos usavam *Brain of the Firm*. O plano inicial e a taxonomia continuam disponíveis como histórico. A arquitetura e as fichas acima registram a direção atual. [Proposta original](knowledge/PROPOSTA-2026-10-27.md) · [Taxonomia inicial](knowledge/taxonomia.yaml) · [Plano exploratório](knowledge/PLANO-DA-HACK-WEEK.md) · [Projeto na Hack Week](https://hackweek.opensuse.org/26/projects/sharing-and-reusing-specialized-ai-agents-across-suse)

A caracterização dos agentes aproveita a leitura de Barbaste et al. sobre onze harnesses de código. A dissertação tem pergunta e avaliação próprias. Para o trabalho de implementação, Codex é a ferramenta prevista e Helm Code é uma opção para tarefas menores. [Estudo dos onze sistemas](https://arxiv.org/abs/2609.00006v1)
