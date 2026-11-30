# /// script
# requires-python = ">=3.10"
# dependencies = ["pyagentspec==26.3.1"]
# ///
"""Confere o que duas equipes recuperam dos arquivos de um mesmo agente."""

import hashlib
import json
from importlib.metadata import version
from pathlib import Path

import yaml
from pyagentspec.agent import Agent
from pyagentspec.llms import VllmConfig
from pyagentspec.serialization import AgentSpecDeserializer, AgentSpecSerializer


PASTA = Path(__file__).resolve().parent
EQUIPES = ("equipe-a", "equipe-b")


def conferir_importacao(conteudo, definicao, equipe):
    modelo = VllmConfig(
        id="inferencia",
        name="Inferência da equipe",
        model_id="modelo-de-exemplo",
        url=f"https://{equipe}.example.invalid/v1",
    )
    registro = {"inferencia": modelo}
    leitor = AgentSpecDeserializer()
    agente = leitor.from_yaml(conteudo, components_registry=registro)
    if not isinstance(agente, Agent) or agente.llm_config != modelo:
        raise ValueError(f"O agente importado perdeu o vínculo de {equipe}.")

    exportado = AgentSpecSerializer().to_yaml(agente, disaggregated_components=[modelo])
    relida = yaml.safe_load(exportado)
    for campo in ("id", "name", "system_prompt", "agentspec_version", "llm_config"):
        if relida[campo] != definicao[campo]:
            raise ValueError(f"O campo {campo} mudou na exportação de {equipe}.")
    for origem, destino in zip(definicao["tools"], relida["tools"], strict=True):
        if any(destino[campo] != valor for campo, valor in origem.items()):
            raise ValueError(f"O contrato de {origem['name']} mudou na exportação.")
    reimportado = leitor.from_yaml(exportado, components_registry=registro)
    if reimportado != agente:
        raise ValueError(f"A configuração mudou após exportar e reimportar em {equipe}.")
    return [tool.name for tool in agente.tools]


def main():
    revisoes = []
    definicoes = []
    esperadas = ["consultar_mapa", "solicitar_execucao", "ler_relatorio"]
    for arquivo in ("agente-v1.yaml", "agente-v2.yaml"):
        dados = (PASTA / arquivo).read_bytes()
        conteudo = dados.decode("utf-8")
        definicao = yaml.safe_load(conteudo)
        definicoes.append(definicao)
        try:
            AgentSpecDeserializer().from_yaml(conteudo)
        except ValueError as erro:
            if "inferencia" not in str(erro):
                raise
        else:
            raise ValueError("A importação aceitou a referência de inferência sem vínculo.")
        for equipe in EQUIPES:
            if conferir_importacao(conteudo, definicao, equipe) != esperadas:
                raise ValueError(f"Ferramentas inesperadas em {arquivo}.")
        revisoes.append({
            "arquivo": arquivo,
            "sha256": hashlib.sha256(dados).hexdigest(),
            "derivada_de_sha256": revisoes[0]["sha256"] if revisoes else None,
            "vinculo_ausente_recusado": True,
            "importacao_e_reexportacao_conferidas": list(EQUIPES),
        })

    origem, adaptada = definicoes
    campos = sorted(set(origem) | set(adaptada))
    alterados = [campo for campo in campos if origem.get(campo) != adaptada.get(campo)]
    if alterados != ["system_prompt"]:
        raise ValueError(f"A comparação esperava apenas a mudança de instrução: {alterados}")
    recibo = {
        "sdk": f"pyagentspec {version('pyagentspec')}",
        "agentspec_version": origem["agentspec_version"],
        "agente": origem["id"],
        "campos_alterados": alterados,
        "ferramentas_declaradas": esperadas,
        "revisoes": revisoes,
        "alcance": "Importação e reexportação de definições com vínculos fictícios. Sem invocação de ferramentas ou de modelo.",
    }
    print(json.dumps(recibo, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
