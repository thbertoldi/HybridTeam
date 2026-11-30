# Fundações da plataforma de agentes na Hack Week 26

**A meta de sexta-feira é entregar uma taxonomia inicial e uma implementação de referência dos componentes da plataforma.** A taxonomia dá nomes comuns às atividades, aos componentes de projeto, às capacidades e à composição dos agentes. A implementação usa esse vocabulário para selecionar, executar e comparar **configurações completas e versionadas**. O primeiro teste começa com uma descrição de atividade, um PR e um histórico vazio. [Taxonomia proposta em YAML](taxonomia.yaml) · [Descrição original da Hack Week](PROPOSTA-2026-10-27.md)

## Da descrição da atividade à configuração do agente

> “Investigue por que o CI deste PR do SUSE AI Factory falhou depois da atualização do chart. Preciso saber o que corrigir e qual linha do relatório sustenta o diagnóstico.”

O desenvolvedor entrega a descrição e a referência ao PR. O core resolve o repositório e o commit e propõe uma classificação que o desenvolvedor pode corrigir. Para este exemplo, a **categoria de tarefa** é *investigação → diagnóstico de CI*. A **categoria do componente de projeto** é *distribuição → chart Helm*, e o componente concreto é `charts/aif-ui`. Essas duas classificações podem evoluir de forma independente. A regra do produto que compara a imagem do chart com a versão da aplicação dá à pessoa que vai revisar um critério concreto de qualidade. [Verificação do AI Factory](https://github.com/SUSE/aif/blob/94d3f556ef3319924217277e35666e1c970a70a4/.github/workflows/ci-charts.yml#L61-L75)

Na proposta de taxonomia 0.1, **capacidades ligam a atividade às configurações**. Diagnosticar exige ler a alteração e o resultado do CI. Reproduzir a falha acrescenta a capacidade de executar uma verificação. Um chart é componente do projeto que recebe o trabalho. A ferramenta que lê esse chart e a skill que orienta sua análise são componentes da configuração do agente. O core deve carregar o vocabulário do arquivo versionado e guardar com a atividade a classificação aceita e a versão utilizada. [Categorias, definições e exemplos do piloto](taxonomia.yaml)

| Informação | Exemplo no piloto | Onde fica |
|---|---|---|
| **Entrada da atividade** | Objetivo, PR e commit investigados, alteração proposta e relatório daquela tentativa de CI. O relatório pode vir anexado ou ser buscado pela ferramenta. | A tarefa preserva a descrição original e referências aos artefatos específicos daquela execução. |
| **Conhecimento organizacional** | Procedimento da equipe para diagnosticar falhas de charts, documentação do produto e regra para imagens de instalações sem internet. | Começar com documentos em Git, identificados por fonte, revisão e seção. Conteúdo que já tem uma fonte mantida pela equipe pode ser referenciado ali. |
| **Restrições operacionais** | Modelos autorizados para o projeto, acesso de leitura ao repositório e limites de tempo ou custo. São exemplos a confirmar com a equipe. | O core aplica a política do projeto ao selecionar e ao executar. A atividade registra qual versão da política orientou a decisão. |
| **Evidência produzida** | Parecer do agente, resultado da ferramenta, trecho citado e avaliação de quem revisou. | O histórico persistente liga essas observações à execução, ao PR e à revisão do agente. |

Essa divisão descreve o papel da informação em cada atividade. Se um PR altera um procedimento, o *diff* do procedimento é entrada daquele trabalho. A versão vigente que a equipe consulta para julgar a mudança é conhecimento de referência.

Para exercitar a seleção, bastam **duas configurações do mesmo agente**. A primeira lê o PR, o workflow e o relatório. A segunda também consegue reproduzir uma verificação em um ambiente isolado. Cada configuração tem identidade e revisão próprias e declara modelo, software de execução (*harness*), ambiente, instruções, skills, ferramentas, fontes de conhecimento, permissões solicitadas e limites. Um mesmo modelo pode participar das duas.

No piloto, regras simples ligam a descrição às capacidades exigidas. O core filtra os perfis autorizados que podem atender ao critério de qualidade. Entre os elegíveis, a preferência proposta é pelo perfil que exige menos privilégios e, em caso de empate, pelo menor custo previsto. O core guarda a justificativa e o que descartou. Se a descrição for ambígua, pede o detalhe que mudaria a escolha. Se nenhum perfil autorizado servir, informa o requisito sem cobertura.

No exemplo, diagnosticar a partir de um relatório disponível favorece a configuração de leitura. Um pedido explícito para **reproduzir** a falha requer a segunda, quando a política permitir. A suficiência é uma hipótese na seleção. O diagnóstico fundamentado e a revisão humana mostram se ela se sustentou naquela atividade.

**RAG é uma hipótese para a recuperação a partir da descrição.** A mesma descrição pode ajudar o seletor a localizar perfis de agente e o executor a localizar procedimentos do produto. Na semana, basta expor uma busca que devolva fontes autorizadas com revisão e trecho. Com poucos documentos, uma busca textual por tarefa e componente já exercita esse contrato. Um índice semântico pode ser comparado depois usando as mesmas consultas.

## Core remoto e histórico de trabalho

```mermaid
flowchart LR
    Dev["Desenvolvedor no terminal"] <-->|"atividade, mensagens e avaliação"| Core
    subgraph Cluster["Kubernetes remoto"]
        Core["API do core e seleção"] -->|"configuração e tarefa"| Executor["Executor do agente"]
        Executor -->|"ações, observações e resultado"| Core
    end
    Core <-->|"candidatos e fontes permitidas"| Git["Perfis e procedimentos versionados"]
    Executor -->|"consultas autorizadas"| Fontes["PR, CI e documentos do produto"]
    Core <-->|"execuções, PRs e revisões humanas"| Banco[("Banco persistente")]
```

O cliente inicial pode ser um terminal. O desenvolvedor envia a atividade, recebe um identificador e pode se desconectar. Ao voltar, vê estado, mensagens e resultado no mesmo histórico. Uma pergunta do agente e a resposta do desenvolvedor pertencem à atividade. O comentário de quem avalia o resultado é registrado com autoria e data. Para o piloto, um banco relacional persistente pode atender às consultas, por exemplo PostgreSQL se a equipe já tiver uma instância. O histórico continua acessível depois que o executor termina.

Para ligar o trabalho ao **PR**, guardar a forja, o repositório, o número e o SHA realmente consultado ou preparado no ambiente. O pedido recebido pode mencionar o PR antes de o agente iniciar. A consulta “em quais PRs este agente foi empregado?” usa as execuções confirmadas. O desenvolvedor pode filtrar pela configuração e sua revisão. A consulta inversa mostra cada tentativa naquele PR, inclusive falhas, com a configuração efetiva e os comentários correspondentes.

Para registrar **o que o agente usou**, guardar o perfil de ferramentas e skills oferecidas e os eventos emitidos durante a execução. Cada chamada observada aponta para a operação, o resultado ou erro e sua origem. Para documentos, distinguir o que a busca encontrou, o trecho entregue ao agente e a fonte que ele citou. Atribuir os eventos ao seletor, ao executor ou à pessoa que agiu. Se um adaptador não expõe o uso de uma skill, a interface mostra *uso desconhecido*. [Interfaces e evidências já examinadas](INTEGRACOES.md)

O revisor pode marcar o resultado como *aceito*, *precisou de correção* ou *rejeitado* e explicar a decisão. A duração da execução, o consumo informado pelo modelo e o esforço de correção, quando disponíveis, ajudam a verificar se a configuração escolhida compensou para a equipe.

## Componentes da implementação de referência

Cada componente abaixo deve realizar uma operação verificável. Os módulos podem compartilhar um único serviço. As entradas e saídas identificadas permitem aproveitar o código e os registros na plataforma futura.

| Componente | O que deve funcionar ao fim da semana |
|---|---|
| **Entrada e classificação da atividade** | Receber a descrição e o PR, propor categorias da taxonomia e aceitar uma correção da pessoa que enviou a tarefa. |
| **Catálogo de configurações** | Carregar os dois perfis a partir de definições versionadas. Mostrar qual modelo, harness, skill, ferramenta e fonte concreta correspondem à revisão escolhida. |
| **Seleção e política** | Cruzar capacidades exigidas e oferecidas. Devolver a configuração e a justificativa ou indicar qual capacidade ficou sem cobertura sob a política vigente. |
| **Consulta ao projeto e ao conhecimento** | Ler o PR e o CI na revisão indicada e recuperar um trecho do procedimento da equipe com sua fonte e versão. |
| **Core e executor remoto** | Iniciar a configuração selecionada no cluster, devolver o identificador da execução e permitir ao desenvolvedor retomar a interação a partir do cliente. |
| **Evidências e histórico** | Persistir a revisão efetivamente executada, as chamadas e seus resultados. Permitir consultar por PR, agente ou configuração depois de encerrado o executor. |
| **Revisão e comparação** | Salvar a avaliação e o comentário de uma pessoa. Exibir, lado a lado, o resultado e a evidência de duas configurações autorizadas para a mesma atividade e o mesmo commit. |

## Ferramentas da dissertação que encurtam o piloto

| Candidato | Decisão para a semana |
|---|---|
| **kagent** | Primeiro candidato para executar no cluster. A arquitetura examinada associa a sessão a uma revisão da configuração. Testar se o core consegue iniciar a sessão, reabri-la e obter uma chamada com seu resultado. [Configuração](https://github.com/kagent-dev/kagent/blob/2261632c9aa9a3beaa749c1df836f85484e50e94/docs/architecture/configuration-and-compilation.md) · [Persistência da sessão](https://github.com/kagent-dev/kagent/blob/2261632c9aa9a3beaa749c1df836f85484e50e94/docs/architecture/persistence-checkpoints-and-forks.md) |
| **OpenHands SDK** | Alternativa se o primeiro teste com kagent travar a execução ou ocultar a evidência necessária. Rodar um executor em um `Job` no mesmo cluster e persistir no core os eventos de cada tentativa. [SDK](https://github.com/OpenHands/software-agent-sdk) · [Ciclo de vida de um Job](https://kubernetes.io/docs/concepts/workloads/controllers/job/) |
| **Omnigent** | Referência de seleção de modelo e harness a partir da primeira mensagem. Para o piloto, registrar também as capacidades requeridas, a política aplicada e a razão da escolha entre os dois perfis. [Análise do roteamento na dissertação](/home/thbertoldi/Documents/Dissertation/research/practice/tools/omnigent.md) |
| **Kortix CompanyOS, Harbor e NeMo Helix** | O fluxo Git da *Software Factory* informa o vínculo com o trabalho revisado. Harbor e NeMo Helix ajudam a planejar como comparar a qualidade das configurações quando houver mais tarefas. O ensaio local com ATIF já ligou chamadas a observações em dois arquivos públicos do Harbor. [Síntese dos produtos](/home/thbertoldi/Documents/Dissertation/research/syntheses/2026-11-25-brain-of-the-firm-avaliacoes-de-produtos.md) · [Ensaio de leitura de ATIF](evidence/atif/verificacao.json) |

## Agenda e aceite

| Dia | Entrega verificável |
|---|---|
| **Segunda** | Rever a taxonomia 0.1 com exemplos do projeto. Confirmar um namespace em cluster remoto, um modelo autorizado e acesso de leitura a um PR. Testar o executor pelo terminal. |
| **Terça** | Carregar a taxonomia e duas configurações versionadas. Receber uma descrição livre, classificar tarefa e componente e justificar a seleção. Mostrar como a escolha muda quando a atividade pede reprodução e como o core responde a uma restrição. |
| **Quarta** | Executar uma atividade sobre o PR. Registrar a revisão efetiva do agente, o SHA do PR, uma ferramenta chamada com sua resposta, a fonte consultada e o parecer. Voltar ao resultado depois de desconectar o cliente. |
| **Quinta** | Aplicar a segunda configuração à mesma atividade e ao mesmo commit sob uma política que autorize ambas. Comparar os resultados, anexar avaliação e comentário e consultar o histórico por PR e por configuração depois de encerrar o executor. |
| **Sexta** | Demonstrar o percurso desde a descrição e conferir cada componente da tabela. Entregar a taxonomia, o código de referência, os dois perfis, os manifestos e um roteiro para repetir a demonstração. Registrar o que se aproveitou das ferramentas existentes e o próximo investimento. |

A estimativa considera cinco dias, uma pessoa conduzindo o piloto e acesso ao cluster e ao modelo no primeiro dia. Uma execução local serve de ensaio enquanto o acesso remoto é resolvido. O aceite inclui conectar um cliente a outro host, demonstrar as operações dos módulos com um PR real e recuperar a versão da taxonomia e a configuração que orientaram cada execução. Categorias adicionais, busca semântica e recomendações informadas pelas avaliações acumuladas podem usar os mesmos módulos e registros na plataforma futura.
