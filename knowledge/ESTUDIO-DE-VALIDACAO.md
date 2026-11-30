# Estúdio de validação de agentes

**Possível evolução do core.** A primeira execução da Hack Week pode partir diretamente da descrição de uma atividade de infraestrutura de IA. O agente que investiga falhas de integração contínua com a documentação e os procedimentos do produto é um exemplo da proposta de outubro. À medida que as equipes registrarem execuções e avaliações, o estúdio poderá usar esse histórico para comparar configurações e apoiar o reuso. [Plano das fundações da plataforma](PLANO-DA-HACK-WEEK.md) · [Proposta compartilhada por Thiago](PROPOSTA-2026-10-27.md)

## Uma tarefa que faz sentido na SUSE

O repositório do SUSE AI Factory já tem uma verificação que compara a versão do componente com a imagem indicada para instalações sem acesso à internet. Ela aparece no fluxo de CI dos charts, na etapa *Guard the image annotation against appVersion drift*, conferida na revisão local `94d3f556ef33`. [Verificação existente no repositório](/home/thbertoldi/suse/aif/.github/workflows/ci-charts.yml)

**Exemplo candidato.** Diante de uma mudança de versão, o agente sabe identificar quando consultar essa verificação? Consegue apontar a evidência que sustenta seu diagnóstico? A verificação existe no projeto. A atuação do agente nessa tarefa ainda precisa ser observada.

## O que a equipe poderia fazer quando houver histórico

1. **Selecionar.** A partir da tarefa atual, recuperar um caso anterior e examinar qual agente foi usado, em que versão, com qual resultado e com que avaliação da equipe.
2. **Adaptar e compartilhar.** Reaproveitar a versão ou derivar outra. Por exemplo, se o segundo repositório publica seu relatório de CI em outro lugar, atualizar no agente a referência usada para encontrá-lo. Registrar o que mudou e por quê ajuda a próxima equipe a interpretar a variante.
3. **Comparar.** Aplicar as versões ao mesmo conjunto de tarefas representativas. O benchmark pode conferir se o agente escolheu a verificação pertinente e se o parecer corresponde à evidência. A escolha das tarefas concretas cabe às equipes.
4. **Reter a experiência.** Depois da aplicação no trabalho, guardar qual versão a equipe usou, quais correções precisou fazer e em que condições voltaria a escolhê-la. Esses registros podem orientar uma prática compartilhada. [Integrações de skills, ferramentas e registros de execução](INTEGRACOES.md)

Para compartilhar o agente, a equipe precisa reconhecer a versão e encontrar suas instruções, ferramentas e fontes de conhecimento. Quando o modelo influenciar a comparação, o caso pode identificar qual foi usado. Se a equipe optar por hospedar o próprio modelo no SUSE AI Factory, a GPU entra como recurso dessa hospedagem. O detalhamento dessa infraestrutura pode esperar até haver uma tarefa que o exija.
