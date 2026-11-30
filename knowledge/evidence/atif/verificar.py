"""Confere chamadas e observações em dois exemplos públicos do Harbor."""

import hashlib
import json
from urllib.request import urlopen


REVISAO = "74cc6312018c349c6bd2400c89a0ac4983ac1085"
EXEMPLOS = [
    "examples/tasks/hello-load-atif-trajectory-task-level/trajectory.json",
    "packages/harbor-atif2otel/tests/fixtures/trajectory_pass.json",
]


def examinar(arquivo):
    url = f"https://raw.githubusercontent.com/harbor-framework/harbor/{REVISAO}/{arquivo}"
    with urlopen(url, timeout=20) as resposta:
        conteudo = resposta.read()
    trajeto = json.loads(conteudo)
    passos = trajeto["steps"]
    chamadas = 0
    observacoes = 0
    for passo in passos:
        declaradas = [acao["tool_call_id"] for acao in passo.get("tool_calls", [])]
        resultados = (passo.get("observation") or {}).get("results", [])
        origens = [obs["source_call_id"] for obs in resultados]
        if len(declaradas) != len(set(declaradas)) or set(origens) != set(declaradas):
            raise ValueError(f"Chamadas e observações divergentes no passo {passo['step_id']}")
        chamadas += len(declaradas)
        observacoes += len(origens)
    if not chamadas:
        raise ValueError("O exemplo não exercitou chamadas de ferramentas.")
    return {
        "fonte": url,
        "sha256": hashlib.sha256(conteudo).hexdigest(),
        "formato_declarado": trajeto["schema_version"],
        "agente": trajeto["agent"]["name"],
        "versao_do_agente": trajeto["agent"]["version"],
        "passos": len(passos),
        "chamadas": chamadas,
        "observacoes_ligadas": observacoes,
    }


if __name__ == "__main__":
    print(json.dumps([examinar(arquivo) for arquivo in EXEMPLOS], ensure_ascii=False, indent=2))
