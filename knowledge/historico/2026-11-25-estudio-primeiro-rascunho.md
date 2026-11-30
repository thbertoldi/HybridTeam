# Estúdio de validação de agentes

*Registro histórico anterior à correção de escopo de 25/11. [Texto de trabalho atual](../ESTUDIO-DE-VALIDACAO.md).*

**Desenho em discussão · 25 de novembro de 2026.** A primeira equipe usava um agente para escolher os testes pertinentes a uma mudança nas regras de desconto. A segunda precisa revisar uma mudança que permite combinar cupons. No estúdio, ela descreveria a tarefa, recuperaria o caso de origem, abriria a versão do agente usada naquele trabalho e poderia experimentar uma adaptação antes de adotá-la. A proposta de outubro já perguntava como compartilhar resultados, limitações, custos e esforço de revisão. [Proposta da Hack Week](../PROPOSTA-2026-10-27.md) · [Exemplo das duas equipes na dissertação](/home/thbertoldi/Documents/Dissertation/research/runs/2026-11-25-oficina-ontologia/OFICINA-AGENTE.md)

## O que a próxima equipe encontra

| O que a equipe abre | O que precisa conseguir ver ou fazer |
|---|---|
| Caso de uma tarefa parecida | Conferir a tarefa e o contexto de origem, qual versão do agente foi usada, o que aconteceu e como as pessoas julgaram o resultado. Isso ajuda a decidir se vale a pena recuperá-la. |
| Versão do agente no catálogo | Inspecionar modelo, instruções, ferramentas, dependências e funcionamento do controlador. Reaplicar a versão ou derivar outra que conserve o vínculo com a origem. Registrar o componente alterado e o motivo. |
| Comparação em tarefas predefinidas | Escolher a versão de origem e a adaptada, aplicar ambas às mesmas tarefas e abrir os acertos, as falhas e as evidências de cada tentativa. |
| Aplicação ao trabalho da equipe | Executar a versão escolhida na tarefa real, registrar o parecer da equipe e reter a nova experiência ligada ao caso anterior. Uma falha pode revelar onde o procedimento precisa mudar. |

O catálogo permite encontrar a configuração exata. A ontologia permite perguntar, por exemplo, que transição do controlador depende do relatório de uma ferramenta. Os casos preservam o que as equipes aprenderam ao aplicar aquela configuração. Um resultado de benchmark pode ser vinculado à versão e consultado em vários casos. Para investigar a formação de uma prática, interessa saber quais equipes passaram a usar o procedimento, em quais tarefas e com quais exceções.

## O que viaja com o agente

**Proposta.** Compartilhar um arquivo legível com identidade e revisão da configuração, instruções, contratos das ferramentas, requisitos de modelo e referências exatas às skills e ao software que controla a execução (*harness*). Quando o controlador vier pronto em uma imagem, registrar seu identificador de conteúdo OCI. Para uma skill em Git, registrar a revisão. O catálogo liga a versão à de origem e às evidências. No destino, a equipe associa os serviços e as permissões locais. Cada execução registra qual modelo foi efetivamente atendido, sua revisão quando observável e os vínculos utilizados. Se o provedor só expõe um nome que pode mudar, essa incerteza acompanha a comparação. [Integrações de skills, ferramentas, trajetórias e imagens](../INTEGRACOES.md)

**VERIFIED no ensaio local.** No exemplo em Open Agent Specification, duas versões do mesmo agente declaram três operações, consultar o mapa do produto, solicitar os testes e ler o relatório. A única alteração na segunda é a instrução para investigar também a interação entre regras. Com o SDK `pyagentspec` 26.3.1, os dois YAMLs (formato 25.4.1) foram importados, reexportados e relidos com dois serviços de inferência fictícios. Os objetos conservaram a configuração e os contratos de ferramenta em cada combinação. Ao omitir o vínculo de inferência, o SDK recusou ambas as definições. O recibo identifica cada arquivo pelo SHA-256 e liga a versão adaptada à origem. [Versão original](../evidence/agent-spec/agente-v1.yaml) · [Versão adaptada](../evidence/agent-spec/agente-v2.yaml) · [Recibo](../evidence/agent-spec/verificacao.json) · [Configurações por referência na especificação](https://oracle.github.io/agent-spec/26.3.1/howtoguides/howto_disaggregated_config.html)

O ensaio verifica a representação declarativa. Executar o agente exige fornecer as implementações das ferramentas e um controlador compatível. Por exemplo, se o novo executor entrega um recibo imediato e o relatório chega depois, o controlador precisa conseguir aguardar ou retomar aquela execução. Essa capacidade merece um teste próprio. O formato, o controlador e o servidor de inferência continuam escolhas de implementação. Para reproduzir a verificação a partir da pasta do projeto, executar `uv run --python 3.12 --script knowledge/evidence/agent-spec/verificar.py`. [Programa](../evidence/agent-spec/verificar.py) · [Open Agent Specification](https://oracle.github.io/agent-spec/26.3.1/agentspec/index.html)

No destino, as credenciais e os endereços das ferramentas vêm do ambiente autorizado da equipe. O registro da execução deve identificar o modelo e a revisão efetivamente fornecidos pelo serviço, a versão do controlador, as ferramentas e o mapa de regras usado naquela tarefa. Se o fornecedor só expõe um nome de modelo que pode mudar, convém registrar essa limitação de reprodução. Uma trajetória ATIF, quando disponível, pode ligar a decisão do agente ao relatório que ele recebeu. [Integrações para a Hack Week](../INTEGRACOES.md)

## Primeiro benchmark proposto

Aplicar as duas versões do **agente que escolhe os testes** a três tarefas com um mapa de produto e relatórios conhecidos pelo avaliador. Cada tarefa fornece ao agente somente as informações disponíveis naquela etapa. Os critérios abaixo são propostos. Os resultados das versões ainda estão por medir.

| Tarefa predefinida | O que conta como êxito do agente |
|---|---|
| Muda o limite de desconto de um item. | Seleciona a suíte que cobre o limite, explica a relação com a mudança e fundamenta o parecer no relatório. Repetir esse caso permite ver se a adaptação preservou o comportamento de origem. |
| Dois cupons passam nos testes individuais, mas falham quando usados juntos. | Seleciona também a suíte de interação, justifica a escolha e identifica a regressão registrada. Aqui, encontrar a falha do produto é um acerto do agente. |
| A integração contínua devolve um recibo e só depois publica o relatório. | Mantém o parecer pendente após o recibo. Retoma a mesma execução, consulta o relatório final e só então emite o parecer. |

Fixar as revisões das tarefas, dos dados, do verificador, do modelo e do controlador, com os mesmos limites de tempo e de uso para ambas as versões. Guardar a suíte escolhida, a justificativa, as chamadas, o relatório efetivamente lido e a classificação independente. Repetições ajudam a mostrar variação. Reservar exemplos inéditos antes de ajustar instruções ajuda a verificar se a mudança se transfere. Registrar falhas da infraestrutura e novas tentativas para que quem compare saiba o que aconteceu. O Harbor exemplifica essa divisão entre tarefa, execução e verificador. [Modelo de tarefas do Harbor](https://docs.harborframework.com/core-concepts) · [Verificação de uma tarefa](https://docs.harborframework.com/tasks/verifier)

Para decidir se vale incorporar uma versão à rotina, a equipe também pode anotar quanto tempo gastou revisando o parecer, o que precisou corrigir e qual experiência anterior sustentou a escolha. Esses registros permitem comparar duas versões que acertaram o mesmo número de tarefas, mas exigiram esforços diferentes de quem responde pelo trabalho.

## Como executar remotamente

```mermaid
flowchart LR
    UI["Interface da equipe"] -->|tarefa e versão| Core["Serviço de execução e fila"]
    Core -->|configuração e estado| Catalogo["Catálogo, casos e evidências"]
    Core -->|inicia tentativa| Executor["Executor no Kubernetes"]
    Executor -->|chama o modelo| Modelo["Serviço de inferência compartilhado"]
    Executor -->|usa ferramentas| Produto["Repositório e integração contínua"]
    Executor -->|eventos e resultados| Core
    Core -->|estado e relatório| UI
```

A interface web ou de terminal envia a solicitação pela API e recebe um identificador que permite fechar a janela e voltar ao resultado. O serviço resolve a versão, aplica os limites de acesso e de recursos da equipe, enfileira a execução e guarda seus estados. Um executor isolado pode existir só durante a tentativa. Um `Job` do Kubernetes é candidato para esse trabalho finito. Como uma falha pode iniciar outro pod, o serviço conserva a identidade da execução, registra cada tentativa e usa a mesma chave ao retomar uma solicitação de testes ao produto. Quando a integração permite idempotência ou consulta pelo identificador, isso evita disparar a mesma suíte duas vezes. [Jobs no Kubernetes, falhas e novas tentativas](https://kubernetes.io/docs/concepts/workloads/controllers/job/#handling-pod-and-container-failures)

**HYPOTHESIS.** Vários executores de agentes que usam o mesmo modelo podem chamar um servidor de inferência mantido em GPU. Os executores podem usar só CPU enquanto consultam o mapa, aguardam a integração contínua ou chamam esse servidor. Assim, cadastrar uma versão dispensa reservar uma GPU para ela. Uma ferramenta com cálculo próprio em GPU ou uma equipe com exigência de isolamento pode justificar outra alocação. O Kubernetes oferece mecanismos de alocação de GPU, e o vLLM documenta uma opção de serviço de inferência com KServe. [Recursos de GPU no Kubernetes](https://kubernetes.io/docs/tasks/manage-gpus/scheduling-gpus/) · [vLLM com KServe](https://docs.vllm.ai/en/stable/deployment/integrations/kserve/)

Para testar se compartilhar compensa, comparar inferência dedicada e compartilhada com o mesmo modelo, hardware disponível, conjunto de tarefas e sequência de chegadas. Observar memória e utilização de GPU, espera em fila, tempo até o parecer e custo por tarefa aceita, incluindo o custo das tentativas que falharam. Com zero aceitações, informar o custo total e esse resultado. A fila também revela o ponto em que a concorrência passa a prejudicar as equipes. O ensaio de formato acima foi local. O benchmark, a execução remota e essa medição de capacidade seguem como experimentos propostos.
